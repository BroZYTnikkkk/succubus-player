# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Mornye extensions come from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""Mornye extensions for the whole plugin: one manager, work off the UI thread, a .sflx from any chat."""

from .player import names, part
import os
import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass
from ui.bulletin import BulletinHelper

tr = part("i18n").tr
PANEL_LIBRARY, _ctx, _log = names("common", "PANEL_LIBRARY", "_ctx", "_log")

FROM_NETWORK = 1  # Lyrics.source: found online, 0 is the song's own tags
TYPE_NAMES = {"download_provider": tr("Скачивание"),"metadata_provider": tr("Метаданные"), "lyrics_provider": tr("Тексты")}

# what the extension code says when something fails, in the words this plugin uses
ERRORS = (
    ("checksum mismatch", tr("Файл расширения не совпал с каталогом. Попробуй ещё раз позже.")),
    ("cannot downgrade", tr("Установлена более новая версия этого расширения.")),
    ("registry not found", tr("По этой ссылке нет каталога расширений. Нужна ссылка на GitHub-репозиторий или registry.json.")),
    ("invalid registry", tr("По этой ссылке не каталог расширений: в файле нет списка extensions.")),
    ("must use https", tr("Ссылка должна начинаться с https://.")),
    ("manifest", tr("Файл не похож на расширение Mornye: в нём нет верного manifest.json.")),
    ("too large", tr("Расширение слишком большое: больше 256 МБ.")),
)


def describe(error):
    text = str(error)
    low = text.lower()
    for key, message in ERRORS:
        if key in low:
            return message
    if "timed out" in low or "connection" in low or "resolve" in low or "network" in low:
        return tr("Нет связи с сервером. Проверь интернет и попробуй ещё раз.")
    return text


def type_names(types):
    return ", ".join(TYPE_NAMES.get(t, t) for t in types)


STAGES = {"checking_session": tr("Проверяю сессию"), "resolving_metadata": tr("Ищу данные песни"), "resolving_stream": tr("Ищу поток"),
          "downloading": tr("Скачиваю"), "finalizing": tr("Сохраняю")}
QUALITIES = (("LOSSLESS", tr("Lossless, 16 бит")), ("HI_RES_LOSSLESS", tr("Hi-Res Lossless, 24 бит")), ("HI_RES", "Hi-Res"),
             ("HIGH", tr("Высокое, до 320 кбит/с")), ("LOW", tr("Низкое")))


HEALTH_TTL = 600  # seconds a service's health is trusted; an unknown one is asked again sooner
HEALTH_UNKNOWN_TTL = 120
TRANSIENT = ("timeout", "timed out", "temporar", "try again", "unavailable", "rate limit")


def _health_word(value):
    """A status word from a service's answer, the way Mornye's health.rs reads it."""
    text = str(value or "").strip().lower()
    if text in ("degraded", "partial", "warning"):
        return "degraded"
    if text in ("down", "offline", "error", "failed", "unhealthy"):
        return "offline"
    return "online"


def _health_code(code, message=""):
    if 200 <= code < 300:
        return "online"
    if code in (401, 403):
        return "degraded"
    if code in (408, 429, 502, 503, 504) or any(word in str(message).lower() for word in TRANSIENT):
        return "unknown"
    return "offline"


def check_one(manifest, check):
    """One health check of a manifest: GET or HEAD over https to a host the extension may reach."""
    import requests
    from urllib.parse import urlsplit
    url = str(check.get("url") or "")
    parts = urlsplit(url)
    if parts.scheme != "https" or not manifest.is_domain_allowed(parts.hostname or ""):
        return "offline"
    method = "HEAD" if str(check.get("method") or "GET").upper() == "HEAD" else "GET"
    timeout = max(1.0, float(check.get("timeoutMs") or check.get("timeout_ms") or 4000) / 1000.0)
    try:
        response = requests.request(method, url, timeout=timeout, headers={"Accept": "application/json"})
    except requests.exceptions.Timeout:
        return "unknown"
    except requests.exceptions.ConnectionError as e:
        return "unknown" if any(word in str(e).lower() for word in TRANSIENT) else "offline"
    if not 200 <= response.status_code < 300:
        return "offline"
    if method == "HEAD":
        return "online"
    try:
        body = response.json()
    except Exception:
        return "online"
    if not isinstance(body, dict):
        return "online"
    key = str(check.get("serviceKey") or check.get("service_key") or "")
    services = body.get("services")
    if key and isinstance(services, dict) and key in services:
        entry = services[key]
        if isinstance(entry, dict):
            if isinstance(entry.get("status"), int):
                return _health_code(entry["status"], entry.get("message") or "")
            if isinstance(entry.get("ok"), bool):
                return "online" if entry["ok"] else "offline"
            return _health_word(entry.get("status"))
        return _health_word(entry)
    return _health_word(body.get("status"))


def check_health(manifest):
    """A service's state from all its checks: "online", "degraded", "unknown", "offline"; None without checks."""
    raw = manifest.raw if isinstance(manifest.raw, dict) else {}
    checks = [c for c in (raw.get("serviceHealth") or raw.get("service_health") or []) if isinstance(c, dict) and c.get("url")]
    if not checks:
        return None
    status = "online"
    for check in checks:
        one = check_one(manifest, check)
        required = bool(check.get("required", True))
        if one == "offline":
            status = "offline" if required else ("degraded" if status != "offline" else status)
        elif one == "degraded" and status == "online":
            status = "degraded"
        elif one == "unknown" and status == "online":
            status = "unknown"
    return status


class ScanDone(dynamic_proxy(jclass("android.media.MediaScannerConnection$OnScanCompletedListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onScanCompleted(self, path, uri):
        action, self.action = self.action, None
        if action is not None:
            action()


FOLDER_KEY = "download_folder"  # the folder chosen in the download settings (folder_ui.py); empty: DEFAULT_FOLDER


def default_folder():
    """Music/Mornye, the folder Mornye Player uses too."""
    Environment = jclass("android.os.Environment")
    return os.path.join(str(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC).getAbsolutePath()), "Mornye")


def writable(path):
    """Raises when the player cannot put a song there."""
    os.makedirs(path, exist_ok=True)
    # without "all files" access Android lets an app make only media files in Music/: a probe without an audio
    # extension would be refused there
    probe = os.path.join(path, "sculpt-write-check.mp3")
    open(probe, "w").close()
    os.remove(probe)


def download_dir(plugin=None):
    """The chosen folder; else Music/Mornye; the app's own folder when neither can be written."""
    chosen = str(plugin.get_setting(FOLDER_KEY, "") or "") if plugin is not None else ""
    if chosen:
        try:
            writable(chosen)
            return chosen
        except Exception as e:
            _log("download folder %s: %s" % (chosen, e))  # an SD card taken out, a folder deleted: the default one
    path = default_folder()
    try:
        writable(path)
        return path
    except Exception:
        fallback = os.path.join(str(_ctx().getExternalFilesDir(None).getAbsolutePath()), "Music")
        os.makedirs(fallback, exist_ok=True)
        return fallback


LISTEN_KEEP = 25  # songs heard without saving that stay in the cache
CHAT_KEEP_HOURS = 6  # a song fetched to send to a chat stays this long in the cache: its upload has long ended by then


def primary_artist(text):
    """The first credited author: "A feat. B", "A & B", "A, B" give A."""
    import re
    return re.split(r"\s*(?:,|;|&| feat\.? | ft\.? | x )\s*", str(text or ""), flags=re.I)[0].strip()


def song_keys(title, artist, isrc=None):
    """What names a song across services and the phone: its ISRC, and its title without the words in brackets with
    its first author (Mornye's _trackKeys)."""
    import re
    keys = []
    if isrc and str(isrc).strip():
        keys.append("isrc:" + str(isrc).strip().upper())
    name = re.sub(r"\s*[(\[].*?[)\]]", "", str(title or "").casefold())
    keys.append("name:%s|%s" % (" ".join(name.split()), primary_artist(artist).casefold()))
    return keys


def lyrics_text(value):
    """An extension's lines as the text exteraGram's parser reads: LRC when they are timed, plain lines when not."""
    lines = [line for line in value.get("lines") or [] if isinstance(line, dict)]
    timed = str(value.get("syncType") or "").upper() != "UNSYNCED" and any(int(line.get("startTimeMs") or 0) > 0 for line in lines)
    out = []
    for line in lines:
        words = " ".join(str(line.get("words") or "").split())
        if timed:
            ms = int(line.get("startTimeMs") or 0)
            out.append("[%02d:%02d.%02d]%s" % (ms // 60000, ms // 1000 % 60, ms % 1000 // 10, words))
        elif words:
            out.append(words)
    return "\n".join(out)


class Extensions:
    def __init__(self, plugin):
        self.plugin = plugin
        self.lock = threading.Lock()
        self.manager = None
        self.queue = None
        self.listeners = []  # called on the UI thread when a download changes
        self.change_posted = False
        self.health_cache = {}  # ext -> (status, when)
        self.root = os.path.join(plugin.music.dir, "extensions")
        self.listen_ctx = None  # the song being fetched to listen to: a newer tap cancels it

    def health(self, ext):
        """A download service's state, from its own health checks; cached for ten minutes. Off the UI thread."""
        import time
        cached = self.health_cache.get(ext)
        if cached is not None:
            status, when = cached
            if time.time() - when < (HEALTH_UNKNOWN_TTL if status == "unknown" else HEALTH_TTL):
                return status
        manifest = self.get().manifest(ext)
        status = check_health(manifest) if manifest is not None else None
        self.health_cache[ext] = (status, time.time())
        return status

    # -- downloads

    def downloads(self):
        """The download queue, made on first use; it picks up what was left unfinished. Call off the UI thread."""
        manager = self.get()
        with self.lock:
            if self.queue is None:
                from .ext.downloads import DownloadQueue
                self.queue = DownloadQueue(manager, lambda: download_dir(self.plugin), on_change=self.changed, on_done=self.done)
            return self.queue

    def active_count(self):
        """How many downloads wait or run; 0 before the queue is made. Cheap enough for the UI thread."""
        queue = self.queue
        if queue is None:
            return 0
        with queue.lock:
            return sum(1 for item in queue.items if item.get("status") in ("queued", "running"))

    # -- listening without saving (P-59): the song goes to the cache, not to the library

    def listen_dir(self):
        return os.path.join(str(_ctx().getCacheDir().getAbsolutePath()), "sculpt_listen")

    def is_listened(self, path):
        """Whether the file is a song heard without saving (it is not in the library)."""
        return bool(path) and os.path.dirname(os.path.abspath(str(path))) == self.listen_dir()

    def listen(self, track, progress=None):
        """A service's song fetched to play at once: the download queue's own way (its service, quality and
        fallback), into the cache, where Android does not look for music. The fetch before it, if still running,
        stops. Returns the planner's result ({"success", "file_path", ...}). Off the UI thread."""
        from .ext.downloads import DownloadPlanner, request_for, tag_download
        from .ext.ext_runtime import CallContext
        manager = self.get()
        old = self.listen_ctx
        if old is not None:
            old.cancel()
        ctx = CallContext("listen", on_progress=progress)
        self.listen_ctx = ctx
        folder = self.listen_dir()
        os.makedirs(folder, exist_ok=True)
        try:
            request = request_for(manager, dict(track), service=self.listen_service(manager, track, ctx))
            request["skip_checks"] = True  # a service that wants its check is passed over while another has the song
            result = DownloadPlanner(manager, folder).run(request, ctx)
        except Exception as e:
            result = {"success": False, "error": str(e), "error_type": ""}
        finally:
            if self.listen_ctx is ctx:
                self.listen_ctx = None
        if ctx.cancelled:
            return {"success": False, "error": "", "error_type": "cancelled"}
        if not result.get("success"):
            return result
        # the planner notes a download's ISRC as a song on the phone; a cached one is not
        isrc = str(result.get("isrc") or "").upper()
        if isrc and str(manager.isrc_index.get(isrc) or "").startswith(folder):
            with manager.lock:
                manager.isrc_index.pop(isrc, None)
            manager.save_isrc_index()
        if not result.get("already_exists"):
            tag_download(result["file_path"], result)
        self.trim_listened(result["file_path"])
        return result

    def chat_dir(self):
        """Songs fetched only to send to a chat: the cache, apart from those heard without saving."""
        return os.path.join(str(_ctx().getCacheDir().getAbsolutePath()), "sculpt_to_chat")

    def fetch_for_chat(self, track, service=None, quality=None):
        """A service's song fetched to send to a chat, not kept on the phone: into the cache, where Android does not
        look for music and the library never sees it. Older ones go (CHAT_KEEP_HOURS). service and quality: the ones
        picked in the download sheet (a quick lossy copy just to show a song, say); None: as listening picks them.
        Off the UI thread."""
        from .ext.downloads import DownloadPlanner, request_for, tag_download
        from .ext.ext_runtime import CallContext
        manager = self.get()
        folder = self.chat_dir()
        os.makedirs(folder, exist_ok=True)
        self.trim_chat_dir()
        ctx = CallContext("to_chat")
        try:
            if service:
                request = request_for(manager, dict(track), service=service, quality=quality or None)
            else:
                request = request_for(manager, dict(track), service=self.listen_service(manager, track, ctx))
            request["skip_checks"] = True
            result = DownloadPlanner(manager, folder).run(request, ctx)
        except Exception as e:
            result = {"success": False, "error": str(e), "error_type": ""}
        if not result.get("success"):
            return result
        isrc = str(result.get("isrc") or "").upper()
        if isrc and str(manager.isrc_index.get(isrc) or "").startswith(folder):
            with manager.lock:
                manager.isrc_index.pop(isrc, None)
            manager.save_isrc_index()
        if not result.get("already_exists"):
            tag_download(result["file_path"], result)
        return result

    def trim_chat_dir(self):
        folder = self.chat_dir()
        limit = time.time() - CHAT_KEEP_HOURS * 3600
        try:
            names = [os.path.join(folder, n) for n in os.listdir(folder)]
        except OSError:
            return
        for path in names:
            try:
                if os.path.isfile(path) and os.path.getmtime(path) < limit:
                    os.remove(path)
            except OSError:
                pass

    @staticmethod
    def listen_service(manager, track, ctx):
        """The service to listen from: the usual one, unless it wants its session check first and fallback is on;
        then the next download service that needs no check. None: the usual one (the check is asked for then)."""
        from .ext.downloads import request_for
        first = request_for(manager, dict(track)).get("service") or ""
        if not manager.state.get("auto_fallback", True):
            return None
        order = [first] + [ext for ext in manager.priorities("download") if ext != first]
        for ext in order:
            manifest = manager.manifest(ext)
            if manifest is None or not manager.is_enabled(ext) or not manifest.has_type("download_provider"):
                continue
            try:
                if not manager.preflight(ext, ctx):
                    return ext
            except Exception as e:
                _log("listen: %s preflight failed: %s" % (ext, e))
            if ctx.cancelled:
                return None
        return None

    def verify_service(self, ext, say, then=None):
        """The service's session check (the one Downloads offers), then() after it passed. On the UI thread."""
        from .verify import verify
        manager = self.manager
        manifest = manager.manifest(ext) if manager is not None else None
        verify(self.plugin, ext, getattr(manifest, "display_name", None) or ext, say, then)

    def trim_listened(self, keep):
        """The newest LISTEN_KEEP songs stay in the cache, so a song heard again plays at once; older ones go."""
        folder = self.listen_dir()
        try:
            names = [os.path.join(folder, n) for n in os.listdir(folder)]
            files = sorted((p for p in names if os.path.isfile(p)), key=os.path.getmtime, reverse=True)
        except OSError:
            return
        for path in files[LISTEN_KEEP:]:
            if path != keep:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def save_listened(self, path):
        """A song heard without saving goes to the downloads folder and into the library. Returns its new path.
        Off the UI thread."""
        import shutil
        folder = download_dir(self.plugin)
        name = os.path.basename(path)
        target = os.path.join(folder, name)
        stem, ext = os.path.splitext(name)
        number = 2
        while os.path.exists(target):
            target = os.path.join(folder, "%s (%d)%s" % (stem, number, ext))
            number += 1
        # a copy: the queue still plays the cached file, which leaves the cache in its turn
        shutil.copyfile(path, target)
        self.done({"title": stem}, {"success": True, "file_path": target})
        return target

    def changed(self):
        """From a download's thread, many times a second while it runs: the screens hear of it at most 4 times a second."""
        if self.change_posted:
            return
        self.change_posted = True

        def tell():
            self.change_posted = False
            for listener in list(self.listeners):
                try:
                    listener()
                except Exception as e:
                    _log("download listener: %s" % e)

        run_on_ui_thread(tell, 250)

    def done(self, item, result):
        """A finished download: Android indexes the file, the library looks again, and the song plays if asked."""
        if not result.get("success"):
            return
        path = result.get("file_path") or ""
        play = bool(item.get("play"))
        title = item.get("title") or os.path.basename(path)

        def scanned():
            track = self.plugin.music.by_path.get(path)
            player = self.plugin.player
            if play and track is not None and player is not None:
                if player.library is None:
                    player.show_tab(PANEL_LIBRARY)
                player.library.play([track], 0, tr("Скачанное"))
            elif player is None:
                BulletinHelper.show_success(tr("Скачано: «%s». Песня уже в медиатеке.") % title)

        def index():
            try:
                jclass("android.media.MediaScannerConnection").scanFile(
                    _ctx(), jarray(jclass("java.lang.String"))([path]), None,
                    ScanDone(lambda: run_on_ui_thread(lambda: self.plugin.music.scan(scanned))))
            except Exception as e:
                _log("scan download: %s" % e)
                self.plugin.music.scan(scanned)

        run_on_ui_thread(index)

    def get(self):
        """The manager, made on first use: it reads the installed packages from disk. Call off the UI thread."""
        with self.lock:
            if self.manager is None:
                from .ext.ext_manager import ExtensionManager
                self.manager = ExtensionManager(self.root)
            return self.manager

    def lyrics_for(self, query):
        """On exteraGram's lyrics thread: the song's lyrics from the extensions, or None to let LRCLIB answer."""
        manager = self.get()
        if not manager.priorities("lyrics"):
            return None
        duration = int(query.duration())
        value = manager.lyrics(str(query.title() or ""), str(query.artist() or ""), str(query.album() or ""), duration)
        if not value:
            return None
        Lyrics = jclass("com.exteragram.messenger.player.lyrics.Lyrics")
        name = str(value.get("provider") or tr("Расширение"))
        if value.get("instrumental") is True:
            return Lyrics.instrumental(FROM_NETWORK, name)
        text = lyrics_text(value)
        return Lyrics.parse(text, FROM_NETWORK, name) if text else None

    def find_lyrics(self, title, artist, album, duration):
        """The tag editor's lyrics search (the player's tag_ui): (text, provider) from the lyrics extensions, or None.
        Off the UI thread."""
        value = self.get().lyrics(title, artist, album, duration)
        text = lyrics_text(value) if value else ""
        return (text, str(value.get("provider") or tr("расширения"))) if text else None

    def find_album(self, album, artist, count=0):
        """The library's album on a service, for its missing songs: (ext, item) or None. The name must match without
        the words in brackets ("Deluxe", "Remastered"), the author too where the service names one, and the album must
        hold at least as many songs as the phone has. Up to three search services, the chosen one first. Off the UI
        thread."""
        import re
        manager = self.get()

        def norm(text):
            raw = str(text or "").casefold()
            text = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", raw)
            return " ".join(re.sub(r"[^\w]+", " ", text).split()) or "".join(raw.split())  # "?" stays "?"

        want, who = norm(album), norm(artist)
        if not want:
            return None
        chosen = manager.search_provider()
        order = ([chosen] if chosen else []) + [e for e in manager.search_providers() if e != chosen]
        for ext in order[:3]:
            man = manager.manifest(ext)
            behavior = (man.search_behavior or {}) if man is not None else {}
            filters = [str(f.get("id")) for f in behavior.get("filters") or [] if isinstance(f, dict)]
            album_filter = next((f for f in filters if "album" in f.lower()), None)
            try:
                _, items = manager.search(("%s %s" % (artist or "", album)).strip(), album_filter, ext)
            except Exception as e:
                _log("find album %s: %s" % (ext, e))
                continue
            for item in items or []:
                if not isinstance(item, dict) or str(item.get("item_type") or "").lower() != "album":
                    continue
                if norm(item.get("name")) != want:
                    continue
                artists = norm(item.get("artists") or item.get("artist"))
                if who and artists and who not in artists and artists not in who:
                    continue
                total = int(item.get("total_tracks") or item.get("track_count") or 0)
                if total and total < count:
                    continue
                item.setdefault("provider_id", ext)
                return ext, item
        return None

    def find_song_links(self, title, artist, limit=5):
        """Where the song is on the services, for sharing its link: [(service name, url)]. The metadata extensions in
        their order, each asked once: the same title (or the same without the words in brackets), by an author the
        song names; the link the extension gave, or its manifest's capabilities.shareUrlTemplates.track. Off the UI
        thread."""
        import re
        manager = self.get()

        def norm(text, plain=False):
            text = str(text or "").casefold()
            if plain:
                text = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", text).split(" - ")[0]
            return " ".join(re.sub(r"[^\w]+", " ", text).split())

        def link(man, track):
            for value in (track.get("external_urls"), track.get("url"), track.get("share_url")):
                if isinstance(value, str) and value.strip().startswith(("https://", "http://")):
                    return value.strip()
            for key, value in (track.get("external_links") or {}).items() if isinstance(track.get("external_links"), dict) else ():
                if ("track" in key.lower() or "song" in key.lower()) and isinstance(value, str) and value.startswith("http"):
                    return value
            track_id = str(track.get("id") or "").strip()
            if ":" in track_id and all(track_id.split(":", 1)):
                track_id = track_id.split(":", 1)[1]
            templates = (man.capabilities or {}).get("shareUrlTemplates") or {}
            template = str(templates.get("track") or "").strip() if isinstance(templates, dict) else ""
            return template.replace("{id}", track_id) if template and track_id else ""

        full, plain, who = norm(title), norm(title, True), norm(artist)
        found = []
        for ext in manager.priorities("metadata")[:limit]:
            man = manager.manifest(ext)
            if man is None:
                continue
            try:
                value = manager.provider_call(ext, "searchTracks", [("%s %s" % (artist or "", title)).strip(), 10], 20000)
            except Exception as e:
                _log("song link %s: %s" % (ext, e))
                continue
            best = None
            for track in (value or {}).get("tracks") or []:
                if not isinstance(track, dict) or str(track.get("item_type") or "track").lower() not in ("track", "song"):
                    continue
                name = track.get("name")
                score = 2 if full and norm(name) == full else 1 if plain and norm(name, True) == plain else 0
                if not score:
                    continue
                artists = norm(track.get("artists"))
                if who and (not artists or (who not in artists and artists not in who)):
                    continue
                if best is None or score > best[0]:
                    best = (score, track)
            url = link(man, best[1]) if best else ""
            if url:
                found.append((man.display_name, url))
        return found

    def find_related(self, seeds, limit=30, skip=()):
        """Songs like `seeds` (dicts with title, artist, album, duration; most important first), the way Mornye 5.5
        suggests them: an extension with capabilities.relatedTracks, asked with up to three seeds; without one, the first
        metadata provider searched by the seeds' first authors, their answers by turns. Returns (extension id, tracks,
        related) with the seeds, the `skip` keys (song_key) and repeats left out; (None, [], False) when nothing can
        suggest. Off the UI thread."""
        manager = self.get()
        seeds = [s for s in seeds if s.get("title")][:3]
        if not seeds:
            return None, [], False
        seen = set(skip)
        for seed in seeds:
            seen.update(song_keys(seed.get("title"), seed.get("artist"), seed.get("isrc")))

        def keep(tracks):
            kept = []
            for track in tracks:
                if not isinstance(track, dict) or not str(track.get("name") or "").strip():
                    continue
                keys = song_keys(track.get("name"), track.get("artists") or track.get("artist"), track.get("isrc"))
                if any(k in seen for k in keys):
                    continue
                seen.update(keys)
                kept.append(track)
                if len(kept) == limit:
                    break
            return kept

        for ext in manager.related_providers()[:2]:
            asked = [{"id": "", "name": s.get("title") or "", "artists": s.get("artist") or "", "album_name": s.get("album") or "",
                      "isrc": s.get("isrc") or "", "duration_ms": int(s.get("duration") or 0) * 1000, "provider_id": ""}
                     for s in seeds]
            try:
                value = manager.provider_call(ext, "getRelatedTracks", [asked, {"limit": min(50, limit * 2)}], 30000)
            except Exception as e:
                _log("related %s: %s" % (ext, e))
                continue
            found = keep(value if isinstance(value, list) else [])
            if found:
                return ext, found, True
        search = manager.priorities("metadata")
        if not search:
            return None, [], False
        ext = search[0]
        # the first author of each seed, then the others they are credited with ("A, B & C"), up to three searches
        import re
        artists = []
        for credited in ([primary_artist(s.get("artist"))] for s in seeds), (
                re.split(r"\s*(?:,|;|&| feat\.? | ft\.? | x )\s*", str(s.get("artist") or ""), flags=re.I) for s in seeds):
            for names in credited:
                for name in names:
                    name = name.strip()
                    if name and name.casefold() not in [a.casefold() for a in artists]:
                        artists.append(name)
        lists = []
        for artist in artists[:3]:
            try:
                value = manager.provider_call(ext, "searchTracks", [artist, 20], 20000)
            except Exception as e:
                _log("related search %s: %s" % (ext, e))
                continue
            want = artist.casefold()
            lists.append([t for t in (value or {}).get("tracks") or []
                          if isinstance(t, dict) and want in str(t.get("artists") or "").casefold()])
        mixed = [lst[i] for i in range(max([len(lst) for lst in lists] or [0])) for lst in lists if i < len(lst)]
        return ext, keep(mixed), False

    def work(self, task, done=None, failed=None):
        """task(manager) on its own thread; done(result) or failed(message) back on the UI thread."""

        def run():
            try:
                result = task(self.get())
            except Exception as e:
                _log("extensions: %s" % e)
                message = describe(e)
                if failed is not None:
                    run_on_ui_thread(lambda: failed(message))
                return
            if done is not None:
                run_on_ui_thread(lambda: done(result))

        threading.Thread(target=run, name="sculpt-ext", daemon=True).start()

    def close(self):
        with self.lock:
            manager, self.manager = self.manager, None
            queue, self.queue = self.queue, None
        self.listeners = []
        if queue is not None:
            # the queue's two workers wait on it forever; with nothing left queued they stay asleep
            queue.on_change = None
            queue.on_done = None
        if manager is not None:
            try:
                manager.close()
            except Exception:
                pass

    # -- a .sflx tapped in any chat (plugin.OpenFileHook)

    def install_path(self, path):
        """An .sflx on the disk: a file tapped in a chat (plugin.OpenFileHook) or the message menu."""

        def installed(ext):
            manifest = self.get().manifest(ext)
            name = manifest.display_name if manifest is not None else ext
            BulletinHelper.show_success(tr("Расширение «%s» установлено. Оно во вкладке «Модули» плеера, в «Расширениях».") % name)
            player = self.plugin.player
            if player is not None:
                for _, stack in player.stacks():
                    if stack is not None:
                        stack.data_changed()

        self.work(lambda manager: manager.install_file(path), installed,
                  lambda text: BulletinHelper.show_error(tr("Расширение не установлено. ") + text))
