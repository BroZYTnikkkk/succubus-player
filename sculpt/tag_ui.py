# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Metadata search goes through Mornye extensions (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""The tag editor with hints from the services, and the list of songs whose tags need a look."""

import os
import re
import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jbyte, jclass

from .i18n import tr
from . import tags
from .common import UNKNOWN_ARTIST, _dp, _log, fence_scroll_to
from .rows import EditorAction, RemoteRows, seconds_of
from .library_ui import TextChanged

SEARCH_PROVIDERS = 2  # metadata providers asked, in priority order, until this many answered
CANDIDATES = 8
SLOW_SECONDS = 10  # an extension that failed after this long is left out of the rest of a batch
PILL_KEYS = ("title", "artist", "album", "albumartist", "date", "genre", "tracknumber", "discnumber", "isrc", "cover")
PILL_NAMES = {"title": tr("Название"), "artist": tr("Исполнитель"), "album": tr("Альбом"), "albumartist": tr("Исполнитель альбома"),
              "date": tr("Год"), "genre": tr("Жанр"), "tracknumber": tr("Дорожка"), "discnumber": tr("Диск"), "isrc": "ISRC", "cover": tr("Обложка")}


def lrclib(title, artist, duration):
    """LRCLIB's lyrics for the song, None when it has none. Off the UI thread."""
    import requests
    headers = {"User-Agent": "SuccubusPlayer (exteraGram plugin)"}
    params = {"track_name": title, "artist_name": artist}
    if duration:
        params["duration"] = int(duration)
    try:
        answer = requests.get("https://lrclib.net/api/get", params=params, headers=headers, timeout=12)
        data = answer.json() if answer.status_code == 200 else None
        if not data:
            answer = requests.get("https://lrclib.net/api/search", params={"q": "%s %s" % (artist, title)}, headers=headers, timeout=12)
            items = answer.json() if answer.status_code == 200 else []
            data = items[0] if items else None
    except Exception as e:
        _log("lrclib: %s" % e)
        return None
    text = (data.get("syncedLyrics") or data.get("plainLyrics") or "") if isinstance(data, dict) else ""
    return text or None


def background(task, done, failed):
    """task() on its own thread (saving a tag needs no extension manager); done(result) or failed(text) on the UI thread."""
    def run():
        try:
            result = task()
        except Exception as e:
            _log("tags: task failed: %s: %s" % (type(e).__name__, e))
            text = str(e) or type(e).__name__
            run_on_ui_thread(lambda: failed(text))
            return
        run_on_ui_thread(lambda: done(result))

    threading.Thread(target=run, name="sculpt-tags", daemon=True).start()


UNKNOWN_VALUES = frozenset({"unknown", "<unknown>", "unknown artist", "unknown title", "unknown album", "untitled"})


def broken(text):
    """Letters a wrong encoding turned into question marks: "??" in a row, or more question marks than a title has."""
    text = text or ""
    return "??" in text or text.count("?") >= 3


def is_unknown(text):
    """Placeholder words players and rippers write when a tag is missing."""
    return (text or "").strip().casefold() in UNKNOWN_VALUES


def is_file_name(title, artist, path):
    """Whether a title is only the file's name. A file named just like its song is fine, so with a real author the
    title has to look like a file name: underscores, an extension, or the author in it."""
    name = os.path.basename(path or "")
    stem = os.path.splitext(name)[0]
    title, artist = (title or "").strip(), (artist or "").strip()
    if not stem or title not in (stem, name):
        return False
    if not artist or artist == UNKNOWN_ARTIST or is_unknown(artist):
        return True
    return title == name or "_" in title or (" - " in title and artist.casefold() in title.casefold())


def cover_missing(covers, path, check_disk=False):
    """True when covers already knows the file has no picture. check_disk=False stays in memory (UI-thread safe)."""
    if covers is None or not path:
        return False
    if check_disk:
        known, jpg = covers.cached(path)
        return bool(known) and jpg is None
    return path in covers.known and covers.known[path] is None


def tag_issues(track, covers=None, check_disk=False):
    """Short labels of what is empty or broken in track's tags; empty list when nothing needs a look."""
    issues = []
    path = track.get("path") or ""
    title = (track.get("title") or "").strip()
    artist = (track.get("artist") or "").strip()
    album = (track.get("album") or "").strip()
    if not title:
        issues.append(tr("нет названия"))
    elif is_unknown(title):
        issues.append(tr("«%s» в названии") % title)
    elif is_file_name(title, artist, path):
        issues.append(tr("имя файла вместо названия"))
    if not artist or artist == UNKNOWN_ARTIST:
        issues.append(tr("нет исполнителя"))
    elif is_unknown(artist):
        issues.append(tr("«%s» в исполнителе") % artist)
    if not album:
        issues.append(tr("нет альбома"))
    elif is_unknown(album):
        issues.append(tr("«%s» в альбоме") % album)
    if broken(title) or broken(artist) or broken(album):
        issues.append(tr("битая кодировка"))
    if cover_missing(covers, path, check_disk=check_disk):
        issues.append(tr("нет обложки"))
    return issues


def needs_look(track, covers=None, check_disk=False):
    """A song whose tags are likely wrong or missing: no album, no real author, a "?" left by a broken encoding."""
    return bool(tag_issues(track, covers, check_disk=check_disk))


def search_query(track, before=None, path=None):
    """Default metadata search query for a song, skipping placeholder and broken values."""
    track = track or {}
    before = before or {}
    path = path or track.get("path") or ""
    stem = os.path.splitext(os.path.basename(path))[0] if path else ""
    artist = (before.get("artist") or track.get("artist") or "").strip()
    if artist == UNKNOWN_ARTIST or is_unknown(artist) or broken(artist):
        artist = ""
    title = (before.get("title") or track.get("title") or "").strip()
    if not title or is_unknown(title) or broken(title):
        title = stem
    return ("%s %s" % (artist, title)).strip() or stem


def search_metadata(manager, query, duration=0, providers=SEARCH_PROVIDERS, limit=CANDIDATES, stop=None, tries=0, slow=None):
    """Asks metadata extensions in priority order for tracks matching query, sorted by duration closeness.
    For many songs in a row: tries caps how many answer or hang for one song (one that refuses at once, waiting for a
    login, does not count), slow is a set kept between the calls with the extensions that hung. Call off the UI thread."""
    found, asked, tried = [], 0, 0
    names = [ext for ext in manager.priorities("metadata") if not slow or ext not in slow]
    for ext in names:
        if tries and tried >= tries:
            break
        if stop is not None and stop.is_set():
            break
        started = time.time()
        try:
            value = manager.provider_call(ext, "searchTracks", [query, 6], 30000)
        except Exception as e:
            spent = time.time() - started
            _log("tags: search in %s failed after %.1f s: %s" % (ext, spent, e))
            if spent > SLOW_SECONDS:
                tried += 1
                if slow is not None:
                    slow.add(ext)
            continue
        tried += 1
        items = [i for i in ((value or {}).get("tracks") or []) if isinstance(i, dict)]
        manifest = manager.manifest(ext)
        service = manifest.display_name if manifest is not None else ext
        for item in items:
            item["service_name"] = service
        found += items
        asked += 1 if items else 0
        if asked >= providers:
            break
    if duration:
        # the same recording runs the same length: within ten seconds goes first
        found.sort(key=lambda i: abs(int(i.get("duration_ms") or 0) // 1000 - int(duration)) > 10)
    return found[:limit]


class BackKey(dynamic_proxy(jclass("android.content.DialogInterface$OnKeyListener"))):
    """The back key of the editor's window: action() decides (unsaved changes ask first)."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def onKey(self, dialog, code, event):
        if code != 4:  # KEYCODE_BACK
            return False
        if event.getAction() == 1 and self.action is not None:  # ACTION_UP
            self.action()
        return True


class TagWindow:
    """The tag editor across the whole screen, over the player and whatever tab is open (BroNik 2026-12-16: "на весь
    экран"): a window of its own, so the keyboard pushes the fields up instead of covering them."""

    def __init__(self, player, path):
        self.player = player
        self.path = path
        self.screen = None
        self.dialog = None
        self.keys = None
        self.frame = None

    def show(self):
        from .common import PANEL_LIBRARY
        from .song_info import Dismissed
        player = self.player
        context = player.context
        # the page's helpers (colors, icons, plates) and the songs' data are the library's
        owner = player.ensure_stack(PANEL_LIBRARY, player.plugin.sheet_fields.get(player.sheet, "colors"))
        self.screen = TagScreen(owner, self.path, close=self.close)
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        from . import m3e
        if m3e.has(player.plugin, "lists"):
            solid = int(m3e.tonal_palette(owner.colors)["surface"])
        else:
            solid = ColorUtils.setAlphaComponent(owner.color("background"), 255)
        FrameLayout = jclass("android.widget.FrameLayout")
        frame = FrameLayout(context)
        frame.setBackgroundColor(solid)
        frame.addView(self.screen.view, FrameLayout.LayoutParams(-1, -1))
        # Android 15 lays a window under the status and navigation bars whatever it asks: they become padding
        # (BroNik 2026-12-17: the title and Save were under the clock)
        from .sheets import _Insets
        frame.setOnApplyWindowInsetsListener(_Insets(frame))
        self.frame = frame
        dialog = jclass("android.app.Dialog")(context, jclass("android.R$style").Theme_Black_NoTitleBar)
        dialog.setContentView(frame)
        dialog.setOnDismissListener(Dismissed(self.release))
        self.keys = BackKey(lambda: self.screen is not None and self.screen.guarded(self.screen.request_close))
        dialog.setOnKeyListener(self.keys)
        self.dialog = dialog
        dialog.show()
        window = dialog.getWindow()
        window.setBackgroundDrawable(jclass("android.graphics.drawable.ColorDrawable")(solid))
        window.setLayout(-1, -1)
        window.setSoftInputMode(16)  # SOFT_INPUT_ADJUST_RESIZE: the field typed in stays above the keyboard
        try:
            window.addFlags(-2147483648)  # FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS
            window.setStatusBarColor(solid)
            window.setNavigationBarColor(solid)
            flags = 0x400 | 0x200 | 0x100  # under the status and navigation bars on every Android: _Insets pads the frame
            if ColorUtils.calculateLuminance(solid) > 0.5:
                flags |= 8192 | 16  # dark status and navigation icons
            window.getDecorView().setSystemUiVisibility(flags)
        except Exception as e:
            _log("tags: bars: %s" % e)
        player.tag_window = self

    def close(self):
        if self.dialog is not None:
            self.dialog.dismiss()

    def release(self):
        if self.frame is not None:
            self.frame.setOnApplyWindowInsetsListener(None)
            self.frame = None
        if self.screen is not None:
            self.screen.dispose()
        self.screen = None
        self.dialog = None
        if self.keys is not None:
            self.keys.action = None
        if getattr(self.player, "tag_window", None) is self:
            self.player.tag_window = None


# the fields as the editor shows them: alone on a line, two to a line, then folded under "Ещё теги"
MAIN_KEYS = ("title", "artist", "album", "albumartist")
PAIR_KEYS = (("date", "genre"), ("tracknumber", "discnumber"))
MORE_KEYS = ("isrc", "composer", "lyricist", "organization", "copyright", "bpm", "comment")
NUMBER_KEYS = ("date", "bpm")
COVER_SIDE = 120  # dp: the cover on top of the editor


def picture_facts(data):
    """(width, height, kind, bytes) of a picture's data (Java byte[] or Python bytes); None when it is no picture."""
    if data is None or len(data) == 0:
        return None
    python = isinstance(data, (bytes, bytearray))
    raw = jarray(jbyte)(data) if python else data
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inJustDecodeBounds = True
    jclass("android.graphics.BitmapFactory").decodeByteArray(raw, 0, len(data), options)
    if options.outWidth <= 0:
        return None
    first = list(bytes(data[:4])) if python else [int(raw[i]) & 0xff for i in range(min(4, len(data)))]
    if first[:2] == [0xff, 0xd8]:
        kind = "JPEG"
    elif first[:4] == [0x89, 0x50, 0x4e, 0x47]:
        kind = "PNG"
    elif first[:4] == [0x52, 0x49, 0x46, 0x46]:
        kind = "WebP"
    else:
        kind = str(options.outMimeType or "").replace("image/", "").upper()
    return int(options.outWidth), int(options.outHeight), kind, len(data)


def facts_label(facts):
    from .song_info import size_label
    width, height, kind, size = facts
    return " · ".join(p for p in ("%d × %d" % (width, height), kind, size_label(size)) if p)


def embedded_picture(path):
    retriever = jclass("android.media.MediaMetadataRetriever")()
    try:
        retriever.setDataSource(path)
        return retriever.getEmbeddedPicture()
    finally:
        retriever.release()


class TagScreen(RemoteRows):
    """A song's tags in a window across the screen (TagWindow): the cover with its size and the file's sound on top,
    "Save" always in the header, each tag on a plate that shows what it was and goes back with one tap once changed.
    "Search the internet", folded under the cover, finds the song in the services; its pills choose what to take."""

    def __init__(self, owner, path, close=None):
        super().__init__(owner, tr("Теги"))
        self.path = path
        self.close_window = close or owner.back
        self.track = owner.data.by_path.get(path, {})
        self.before = tags.read(path)
        self.labels = dict(tags.FIELDS)
        self.fields = {}
        self.field_marks = {}  # key: (name label, revert button, "было" line)
        self.cover_url = None
        self.cover_bytes = None
        self.cover_facts = None  # the file's own picture: (width, height, kind, bytes)
        self.new_facts = None
        self.file_read = False
        self.access_asked = False
        self.saving = False
        self.query_field = None
        self.query_action = None
        self.open = False
        self.searched = False
        self.warning = None
        self.save_button = None
        self.chosen = {key for key in PILL_KEYS if self.is_empty(key)}
        self.page()
        self.set_subtitle(os.path.basename(path))
        self.build_hero()
        self.build_search()
        self.start_body()
        self.build_fields()
        self.read_file()

    def header(self, large=False, trailing=None):
        """A cross to leave (unsaved changes ask first), the file's name, "Save" always at hand."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(8), _dp(8), _dp(12), _dp(8))
        row.addView(self.icon_button(("msg_close", "ic_close_white"), tr("Закрыть"), self.request_close), owner.params(40, 40))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        self.title_view = self.heavy_label(20, "text", False)
        self.title_view.setText(self.title_text)
        column.addView(self.title_view)
        self.subtitle_view = self.label(12, "textSecondary")
        self.subtitle_view.setSingleLine(True)
        self.subtitle_view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").MIDDLE)
        column.addView(self.subtitle_view)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(8))
        place.setMarginEnd(_dp(8))
        row.addView(column, place)
        self.save_button = self.pill(tr("Сохранить"), True, self.save)
        self.save_button.setContentDescription(tr("Записать теги в файл"))
        row.addView(self.save_button, Params(-2, -2))
        return row

    def say(self, text, animation="info"):
        """A bulletin would show in the player, under this window."""
        jclass("android.widget.Toast").makeText(self.owner.context, text, 0).show()

    def is_empty(self, key):
        """Empty for "choose the empty ones": nothing or a zero (what an M4A stores for no number); the cover when
        the file has none."""
        if key == "cover":
            known, jpg = self.owner.data.covers.cached(self.path)
            return bool(known) and jpg is None
        return str(self.before.get(key) or "").strip() in ("", "0", "0/0")

    # -- the top: the cover, the names, the file

    def build_hero(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        Truncate = jclass("android.text.TextUtils$TruncateAt")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setPadding(_dp(20), _dp(8), _dp(20), _dp(4))
        self.cover_frame = jclass("android.widget.FrameLayout")(owner.context)
        self.cover_frame.setContentDescription(tr("Заменить обложку"))
        self.click(self.cover_frame, self.choose_cover)
        row.addView(self.cover_frame, owner.params(COVER_SIDE, COVER_SIDE))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(16))
        row.addView(column, place)
        self.hero_title = self.label(18, "text", True)
        self.hero_title.setMaxLines(2)
        self.hero_title.setEllipsize(Truncate.END)
        column.addView(self.hero_title)
        self.hero_artist = self.label(14, "textSecondary")
        self.hero_artist.setSingleLine(True)
        self.hero_artist.setEllipsize(Truncate.END)
        column.addView(self.hero_artist)
        self.sound_line = self.label(13, "accent", True)
        place = Params(-1, -2)
        place.topMargin = _dp(8)
        column.addView(self.sound_line, place)
        self.file_line = self.label(12, "textSecondary")
        column.addView(self.file_line)
        self.folder_line = self.label(12, "textSecondary")
        self.folder_line.setSingleLine(True)
        self.folder_line.setEllipsize(Truncate.MIDDLE)
        column.addView(self.folder_line)
        self.content.addView(row, Params(-1, -2))
        # the cover's own line: its size in pixels, kind and weight; what replaces it; the buttons for it
        bar = jclass("android.widget.LinearLayout")(owner.context)
        bar.setOrientation(0)
        bar.setGravity(16)
        bar.setPadding(_dp(14), _dp(10), _dp(14), _dp(10))
        self.back(bar, "surfaceContainer", _dp(16))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("msg_photos", "msg_gallery"))
        self.tint_icon(icon, "accent")
        bar.addView(icon, owner.params(22, 22))
        self.cover_info = self.label(14, "text")
        self.cover_info.setSingleLine(False)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(12))
        bar.addView(self.cover_info, place)
        place = Params(-1, -2)
        place.setMargins(_dp(16), _dp(10), _dp(16), _dp(6))
        self.content.addView(bar, place)
        buttons = jclass("android.widget.LinearLayout")(owner.context)
        buttons.setOrientation(0)
        buttons.setPadding(_dp(16), 0, _dp(16), _dp(4))
        replace = self.pill(tr("Заменить обложку"), False, self.choose_cover)
        replace.setContentDescription(tr("Выбрать картинку обложки из памяти телефона"))
        buttons.addView(replace, Params(-2, -2))
        self.keep_button = self.pill(tr("Вернуть прежнюю"), False, self.keep_cover)
        at = Params(-2, -2)
        at.setMarginStart(_dp(8))
        buttons.addView(self.keep_button, at)
        self.content.addView(buttons, Params(-1, -2))
        self.hero_names()
        self.paint_cover()

    def hero_names(self):
        def now(key):
            field = self.fields.get(key)
            return str(field.getText()).strip() if field is not None else (self.before.get(key) or "")

        self.hero_title.setText(now("title") or os.path.splitext(os.path.basename(self.path))[0])
        self.hero_artist.setText(now("artist") or tr("Исполнитель не указан"))

    def read_file(self):
        """The file's sound and picture, read off the UI thread: mutagen and a 4K cover take a moment."""
        path = self.path
        self.sound_line.setText(tr("Читаю файл…"))

        def task():
            from .song_info import read_file
            data = read_file(path)
            facts = None
            try:
                facts = picture_facts(embedded_picture(path))
            except Exception as e:
                _log("tags: cover of %s: %s" % (os.path.basename(path), e))
            return data, facts

        def done(result):
            if self.alive:
                self.guarded(self.show_file, *result)

        def failed(text):
            if self.alive:
                self.sound_line.setText(tr("Файл не прочитан. %s") % text)

        background(task, done, failed)

    def show_file(self, data, facts):
        from .song_info import clock, size_label
        sound = [str(data.get("codec") or data.get("format") or "")]
        if data.get("sample_rate"):
            sound.append(tr("%s кГц") % ("%g" % round(data["sample_rate"] / 1000.0, 1)))
        if data.get("bitrate"):
            sound.append(tr("%d кбит/с") % (int(data["bitrate"]) // 1000))
        channels = int(data.get("channels") or 0)
        if channels:
            sound.append(tr("моно") if channels == 1 else tr("стерео") if channels == 2 else tr("каналов: %d") % channels)
        self.sound_line.setText(" · ".join(p for p in sound if p) or tr("Звук не прочитан"))
        length = int(data.get("length") or 0)
        info = [clock(length) if length else "", size_label(int(data["size"])) if data.get("size") else "",
                str(data.get("format") or "")]
        self.file_line.setText(" · ".join(p for p in info if p))
        self.folder_line.setText(os.path.dirname(self.path))
        self.cover_facts = facts
        self.file_read = True
        self.paint_cover()

    def paint_cover(self):
        """The cover the file will have: the chosen one, or its own; its size in pixels in the line under it."""
        owner = self.owner
        self.cover_frame.removeAllViews()
        side = COVER_SIDE
        pending = bool(self.cover_url or self.cover_bytes)
        if self.cover_bytes:
            view = owner.cover_view(12, side)
            data = self.cover_bytes
            options = jclass("android.graphics.BitmapFactory$Options")()
            if self.new_facts is not None:
                options.inSampleSize = max(1, min(self.new_facts[0], self.new_facts[1]) // max(1, _dp(side)))
            bitmap = jclass("android.graphics.BitmapFactory").decodeByteArray(jarray(jbyte)(data), 0, len(data), options)
            if bitmap is not None:
                view.setImageBitmap(bitmap)
        elif self.cover_url:
            view = self.remote_image({"cover_url": self.cover_url}, size=side)
        else:
            view = owner.cover_view(12, side)
            owner.bind_cover(view, self.path, side)
        self.cover_frame.addView(view, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        self.keep_button.setVisibility(0 if pending else 8)
        old = facts_label(self.cover_facts) if self.cover_facts else None
        if pending:
            text = tr("Новая обложка: %s") % (facts_label(self.new_facts) if self.new_facts else tr("загружаю…"))
            if old:
                text += "\n" + tr("была: %s") % old
        elif old:
            text = tr("Обложка: %s") % old
        else:
            text = tr("В файле нет обложки") if self.file_read else tr("Обложка: читаю…")
        self.cover_info.setText(text)
        self.update_save()

    def keep_cover(self):
        self.cover_url = None
        self.cover_bytes = None
        self.new_facts = None
        self.paint_cover()

    def take_remote_cover(self, url):
        """A cover from a service: downloaded at once, so its size shows before "Save"."""
        self.cover_url = url
        self.cover_bytes = None
        self.new_facts = None
        self.paint_cover()

        def done(data):
            if not self.alive or self.cover_url != url:
                return
            if not data:
                self.say(tr("Не получилось скачать обложку. Выбери другую или сохрани без неё."))
                return
            self.cover_bytes = bytes(data)
            self.new_facts = picture_facts(self.cover_bytes)
            self.paint_cover()

        def failed(text):
            if self.alive:
                self.say(text)

        background(lambda: tags.fetch_cover(url), done, failed)

    # -- "search the internet"

    def build_search(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), _dp(12), _dp(16), _dp(12))
        head.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(20)))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, "accent")
        head.addView(icon, owner.params(22, 22))
        title = self.label(16, "text", True)
        title.setText(tr("Поиск в интернете"))
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(12))
        head.addView(title, at)
        self.fold_arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(self.fold_arrow, ("arrow_more", "msg_arrow_more"))
        self.tint_icon(self.fold_arrow, "textSecondary")
        head.addView(self.fold_arrow, owner.params(20, 20))
        head.setContentDescription(tr("Поиск в интернете, развернуть"))
        self.click(head, self.toggle_search)
        place = Params(-1, -2)
        place.setMargins(_dp(12), _dp(8), _dp(12), _dp(4))
        self.content.addView(head, place)
        self.search_box = jclass("android.widget.LinearLayout")(owner.context)
        self.search_box.setOrientation(1)
        self.search_box.setVisibility(8)
        self.content.addView(self.search_box, Params(-1, -2))
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(16), 0, _dp(4), 0)
        pill.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(24)))
        self.query_field = jclass("android.widget.EditText")(owner.context)
        self.query_field.setText(search_query(self.track, self.before, self.path))
        self.query_field.setTextSize(2, 15.0)
        self.query_field.setSingleLine(True)
        self.query_field.setBackground(None)
        self.query_field.setImeOptions(3)
        self.query_field.setTextColor(owner.color("text"))
        self.query_field.setHintTextColor(owner.color("textSecondary"))
        self.query_field.setHint(tr("Исполнитель и название"))
        self.query_action = EditorAction(lambda: self.guarded(self.search))
        self.query_field.setOnEditorActionListener(self.query_action)
        pill.addView(self.query_field, Params(0, -1, 1.0))
        pill.addView(self.icon_button(("outline_search_1_24", "msg_search"), tr("Искать"), self.search), owner.params(40, 40))
        place = Params(-1, _dp(48))
        place.setMargins(_dp(16), _dp(8), _dp(16), _dp(4))
        self.search_box.addView(pill, place)
        label = self.label(13, "textSecondary")
        label.setText(tr("Что взять из найденного:"))
        place = Params(-1, -2)
        place.setMargins(_dp(20), _dp(10), _dp(20), _dp(6))
        self.search_box.addView(label, place)
        self.pills = jclass("android.widget.LinearLayout")(owner.context)
        self.pills.setOrientation(1)
        self.pills.setPadding(_dp(16), 0, _dp(16), 0)
        self.search_box.addView(self.pills, Params(-1, -2))
        quick = jclass("android.widget.LinearLayout")(owner.context)
        quick.setOrientation(0)
        quick.setPadding(_dp(16), _dp(4), _dp(16), _dp(4))
        for text, action in ((tr("Выбрать всё"), self.choose_all), (tr("Убрать всё"), self.choose_none), (tr("Выбрать пустые"), self.choose_empty)):
            at = Params(-2, -2)
            at.setMarginEnd(_dp(8))
            quick.addView(self.pill(text, False, action), at)
        scroller = jclass("android.widget.HorizontalScrollView")(owner.context)
        scroller.setHorizontalScrollBarEnabled(False)
        scroller.addView(quick)
        self.search_box.addView(scroller, Params(-1, -2))
        self.hints = jclass("android.widget.LinearLayout")(owner.context)
        self.hints.setOrientation(1)
        self.search_box.addView(self.hints, Params(-1, -2))
        self.draw_pills()

    def toggle_search(self):
        self.open = not self.open
        self.search_box.setVisibility(0 if self.open else 8)
        self.fold_arrow.setRotation(180.0 if self.open else 0.0)
        if self.open and not self.searched:
            self.search()

    def on_width_changed(self):
        self.draw_pills()

    def draw_pills(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.pills.removeAllViews()
        width = owner.screen_width() - _dp(32)
        spec = jclass("android.view.View$MeasureSpec").makeMeasureSpec(0, 0)
        line, used = None, 0
        for key in PILL_KEYS:
            chosen = key in self.chosen
            chip = self.pill(PILL_NAMES[key], chosen, lambda k=key: self.flip(k), chip=True)
            chip.setContentDescription("%s, %s" % (PILL_NAMES[key], tr("брать") if chosen else tr("не брать")))
            chip.measure(spec, spec)
            need = int(chip.getMeasuredWidth()) + _dp(8)
            if line is None or used + need > width:
                line = jclass("android.widget.LinearLayout")(owner.context)
                line.setOrientation(0)
                place = Params(-1, -2)
                place.bottomMargin = _dp(8)
                self.pills.addView(line, place)
                used = 0
            at = Params(-2, -2)
            at.setMarginEnd(_dp(8))
            line.addView(chip, at)
            used += need

    def flip(self, key):
        self.chosen ^= {key}
        self.draw_pills()

    def choose_all(self):
        self.chosen = set(PILL_KEYS)
        self.draw_pills()

    def choose_none(self):
        self.chosen = set()
        self.draw_pills()

    def choose_empty(self):
        self.chosen = {key for key in PILL_KEYS if self.is_empty(key)}
        self.draw_pills()

    def search(self):
        query = str(self.query_field.getText()).strip()
        if not query:
            return
        self.searched = True
        try:
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.query_field)
        except Exception:
            pass
        self.hints.removeAllViews()
        if getattr(self.owner.plugin, "extensions", None) is None:  # the services are the module mornye_search's
            self.note(self.hints, tr("Подсказки из сервисов — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return
        self.note(self.hints, tr("Ищу «%s» в сервисах…") % query)
        length = int(self.track.get("duration") or 0)

        self.run(lambda manager: search_metadata(manager, query, length), self.show_hints,
                 lambda text: (self.hints.removeAllViews(), self.note(self.hints, tr("Не получилось найти. %s") % text)))

    def show_hints(self, items):
        self.hints.removeAllViews()
        if not items:
            self.note(self.hints, tr("Сервисы ничего не нашли. Измени запрос или впиши теги сам."))
            return
        plate = self.card(self.hints, tr("Найдено"))
        for item in items:
            details = " · ".join(p for p in (item.get("artists"), item.get("album_name"), str(item.get("release_date") or "")[:4],
                                             seconds_of(item), item.get("service_name")) if p)
            self.item_row(plate, item.get("name") or "", details, lambda i=item: self.fill(i), image=self.remote_image(item))

    def fill(self, item):
        if not self.chosen:
            self.say(tr("Отметь, что взять: пиллы над результатами."))
            return
        taken = 0
        for key, value in tags.from_item(item).items():
            if value and key in self.chosen and key in self.fields:
                self.fields[key].setText(value)
                taken += 1
        if "cover" in self.chosen and item.get("cover_url"):
            self.take_remote_cover(str(item["cover_url"]))
            taken += 1
        self.say(tr("Взято из «%s»: %d. Проверь и нажми «Сохранить».") % (item.get("service_name") or tr("сервиса"), taken))

    # -- the fields

    def add_field(self, container, key, weight=None):
        """A tag on a plate: its name, the field, and once changed what it was and a button that brings it back."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        label_text = self.labels.get(key, key)
        box = jclass("android.widget.LinearLayout")(owner.context)
        box.setOrientation(1)
        box.setPadding(_dp(14), _dp(6), _dp(4), _dp(8))
        self.back(box, "surfaceContainer", _dp(14))
        top = jclass("android.widget.LinearLayout")(owner.context)
        top.setOrientation(0)
        top.setGravity(16)
        name = self.label(12, "textSecondary", True)
        name.setText(label_text)
        top.addView(name, Params(0, -2, 1.0))
        revert = self.icon_button(("msg_retry", "msg_reset"), tr("Вернуть как было: %s") % label_text, self.revert, key)
        revert.setVisibility(4)
        top.addView(revert, owner.params(32, 28))
        box.addView(top, Params(-1, -2))
        field = jclass("android.widget.EditText")(owner.context)
        before = self.before.get(key) or ""
        field.setText(before)
        field.setTextSize(2, 16.0)
        field.setBackground(None)
        field.setPadding(0, _dp(2), _dp(10), _dp(2))
        if key in tags.MULTILINE:
            field.setSingleLine(False)
            if key == "lyrics":
                field.setMinLines(6)
            else:
                field.setMaxLines(8)
        else:
            field.setSingleLine(True)
        if key in NUMBER_KEYS:
            field.setInputType(2)  # TYPE_CLASS_NUMBER
        self.tint_text(field, "text")
        field.setHintTextColor(owner.color("textSecondary"))
        field.setHint(tr("пусто"))
        field.setContentDescription(label_text)
        box.addView(field, Params(-1, -2))
        was = self.label(12, "textSecondary")
        was.setSingleLine(True)
        was.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        was.setText(tr("было: %s") % (before or tr("пусто")))
        was.setVisibility(8)
        box.addView(was, Params(-1, -2))
        watcher = TextChanged(lambda text, k=key: self.guarded(self.edited, k))
        field.addTextChangedListener(watcher)
        self.watchers.append((field, watcher))
        if weight is None:
            place = Params(-1, -2)
            place.setMargins(_dp(16), _dp(4), _dp(16), _dp(4))
        else:
            place = Params(0, -2, 1.0)
            place.setMargins(_dp(4), 0, _dp(4), 0)
        container.addView(box, place)
        self.fields[key] = field
        self.field_marks[key] = (name, revert, was)

    def add_pair(self, container, keys):
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(self.owner.context)
        row.setOrientation(0)
        for key in keys:
            self.add_field(row, key, weight=1)
        place = Params(-1, -2)
        place.setMargins(_dp(12), _dp(4), _dp(12), _dp(4))
        container.addView(row, place)

    def is_changed(self, key):
        field = self.fields.get(key)
        return field is not None and str(field.getText()).strip() != (self.before.get(key) or "").strip()

    def edited(self, key):
        changed = self.is_changed(key)
        name, revert, was = self.field_marks[key]
        name.setTextColor(self.owner.color("accent" if changed else "textSecondary"))
        revert.setVisibility(0 if changed else 4)
        was.setVisibility(0 if changed and key not in tags.MULTILINE else 8)
        if key in ("title", "artist"):
            self.hero_names()
        self.update_save()

    def revert(self, key):
        field = self.fields[key]
        field.setText(self.before.get(key) or "")
        field.setSelection(field.length())

    def dirty(self):
        return bool(self.cover_url or self.cover_bytes) or any(self.is_changed(key) for key in self.fields)

    def update_save(self):
        """"Save" is at full strength only when there is something to write."""
        if self.save_button is not None and not self.saving:
            self.save_button.setAlpha(1.0 if self.dirty() else 0.5)

    def toggle_lyrics(self):
        self.open_lyrics(self.lyrics_box.getVisibility() != 0)

    def open_lyrics(self, opened):
        self.lyrics_box.setVisibility(0 if opened else 8)
        self.lyrics_arrow.setRotation(180.0 if opened else 0.0)

    def find_lyrics(self):
        """The lyrics extensions first (the module mornye_search), then LRCLIB; the text lands in the field, and is
        written with "Save"."""
        title = str(self.fields["title"].getText()).strip()
        artist = str(self.fields["artist"].getText()).strip()
        album = str(self.fields["album"].getText()).strip()
        duration = int(self.track.get("duration") or 0)
        if not title:
            self.say(tr("Сначала укажи название песни."))
            return
        self.say(tr("Ищу текст…"))

        extensions = self.owner.plugin.extensions

        def task(_):
            found = extensions.find_lyrics(title, artist, album, duration) if extensions is not None else None
            if found:
                return found
            text = lrclib(title, artist, duration)
            return (text, "LRCLIB") if text else None

        def done(found):
            if not found:
                self.say(tr("Текст не нашёлся. Проверь название и исполнителя."))
                return
            self.fields["lyrics"].setText(found[0])
            self.open_lyrics(True)
            self.say(tr("Текст из %s. Проверь и нажми «Сохранить».") % found[1])

        self.run(task, done)

    def toggle_advanced(self):
        shown = self.advanced_box.getVisibility() == 0
        self.advanced_box.setVisibility(8 if shown else 0)
        self.advanced_arrow.setRotation(0.0 if shown else 180.0)
        self.advanced_row.setContentDescription(tr("Ещё теги, %s") % (tr("развернуть") if shown else tr("свернуть")))

    def build_fields(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.section(self.body, tr("Основное"))
        for key in MAIN_KEYS:
            self.add_field(self.body, key)
        for pair in PAIR_KEYS:
            self.add_pair(self.body, pair)
        # the rest of the tags, folded unless the file has some of them: most songs need only the main ones
        filled = [key for key in MORE_KEYS if self.before.get(key)]
        hint = (tr("заполнено: %d из %d") % (len(filled), len(MORE_KEYS))) if filled else tr("ISRC, композитор, лейбл, BPM и другое")
        self.advanced_row, self.advanced_arrow = self.fold_header(self.body, ("menu_tag_edit", "msg_edit"),
                                                                  tr("Ещё теги"), hint, self.toggle_advanced)
        self.advanced_box = jclass("android.widget.LinearLayout")(owner.context)
        self.advanced_box.setOrientation(1)
        self.advanced_box.setVisibility(0 if filled else 8)
        if filled:
            self.advanced_arrow.setRotation(180.0)
        for key in MORE_KEYS:
            self.add_field(self.advanced_box, key)
        self.body.addView(self.advanced_box, Params(-1, -2))
        has_text = bool(self.before.get("lyrics"))
        self.lyrics_row, self.lyrics_arrow = self.fold_header(self.body, ("msg_photo_text2", "msg_edit"), tr("Текст песни"),
                                                              tr("Есть в файле") if has_text else tr("В файле нет текста"), self.toggle_lyrics)
        self.lyrics_box = jclass("android.widget.LinearLayout")(owner.context)
        self.lyrics_box.setOrientation(1)
        self.lyrics_box.setVisibility(8)
        finder = self.pill(tr("Найти текст в интернете"), False, self.find_lyrics)
        place = Params(-2, -2)
        place.setMargins(_dp(20), _dp(12), _dp(20), _dp(4))
        self.lyrics_box.addView(finder, place)
        self.add_field(self.lyrics_box, "lyrics")
        self.body.addView(self.lyrics_box, Params(-1, -2))
        self.note(self.body, tr("Теги записываются прямо в файл, вернуть прежние будет нельзя."), size=12, top=20)
        self.update_save()

    def choose_cover(self):
        """The system picker; the picture it returns is shown as "will be" and is written with "Save"."""
        if not tags.pick_image(self.owner.plugin, self.picked):
            self.say(tr("Не получилось открыть выбор картинки."))

    def picked(self, code, data):
        if not self.alive:
            return
        uri = data.getData() if code == -1 and data is not None else None
        if uri is None:
            _log("tags: no picture chosen, result %s" % code)
            return
        self.say(tr("Читаю картинку…"))

        def failed(text):
            if self.alive:
                self.say(tr("Не получилось прочитать картинку. %s") % text)

        background(lambda: tags.read_image(uri), self.cover_read, failed)

    def cover_read(self, data):
        if not self.alive:
            return
        if not data:
            self.say(tr("Этот файл не картинка или её не удалось прочитать."))
            return
        self.cover_bytes = bytes(data)
        self.cover_url = None
        self.new_facts = picture_facts(self.cover_bytes)
        self.paint_cover()

    # -- leaving

    def request_close(self):
        """The cross or the back key: unsaved changes ask once, on a plate at the top of the page."""
        if self.saving:
            return
        if not self.dirty() or self.warning is not None:
            self.close_window()
            return
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        plate = jclass("android.widget.LinearLayout")(owner.context)
        plate.setOrientation(1)
        plate.setPadding(_dp(16), _dp(12), _dp(16), _dp(12))
        self.back(plate, "tonal", _dp(16))
        text = self.label(15, "onTonal", True)
        text.setText(tr("Изменения не сохранены"))
        plate.addView(text)
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setPadding(0, _dp(10), 0, 0)
        row.addView(self.pill(tr("Сохранить"), True, self.save), Params(-2, -2))
        leave = self.pill(tr("Выйти без сохранения"), False, self.close_window)
        at = Params(-2, -2)
        at.setMarginStart(_dp(8))
        row.addView(leave, at)
        plate.addView(row)
        place = Params(-1, -2)
        place.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
        self.content.addView(plate, 0, place)
        self.warning = plate
        try:
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.content)
        except Exception:
            pass
        fence_scroll_to(self.scroll, 0)

    # -- saving

    def values(self):
        return {key: str(field.getText()).strip() for key, field in self.fields.items()}

    def save(self):
        if self.saving:
            return
        values = self.values()
        changed = {key: value for key, value in values.items() if value != (self.before.get(key) or "")}
        cover_url, cover_bytes = self.cover_url, self.cover_bytes
        if not changed and not cover_url and not cover_bytes:
            self.say(tr("Ничего не изменилось."))
            return
        self.saving = True
        self.save_button.setText(tr("Сохраняю…"))
        self.save_button.setAlpha(1.0)
        path = self.path
        _log("tags: save %s, fields %s, cover %s" % (os.path.basename(path), sorted(changed), "picked" if cover_bytes else bool(cover_url)))

        def task():
            cover = cover_bytes
            if cover is None and cover_url:
                cover = tags.fetch_cover(cover_url)
                if cover is None:
                    raise ValueError(tr("Не получилось скачать обложку. Выбери другую или сохрани без неё."))
            try:
                tags.save(path, changed, cover)
            except PermissionError:
                return "permission"
            return "saved"

        def done(result):
            self.saving = False
            if self.alive:
                self.save_button.setText(tr("Сохранить"))
            if result == "permission":
                if self.access_asked:
                    self.access_asked = False
                    self.say(tr("Android не дал изменить этот файл."))
                elif tags.request_access(path, self.access_answer, self.owner.plugin):
                    self.access_asked = True
                    self.say(tr("Android спрашивает, можно ли изменить этот файл. Разреши, и теги запишутся сами."))
                else:
                    self.say(tr("Android не дал изменить этот файл."))
                return
            self.access_asked = False
            self.saved(path, values, changed)

        def failed(text):
            self.saving = False
            if self.alive:
                self.save_button.setText(tr("Сохранить"))
            self.say(tr("Теги не записаны. %s") % text)

        background(task, done, failed)

    def access_answer(self, code, data):
        if not self.alive:
            return
        if code == -1:
            self.save()
        else:
            self.access_asked = False
            self.say(tr("Доступ не дан, теги не записаны."))

    def saved(self, path, values, changed):
        """The file is written: the lists and the cover cache learn of it, the media scanner is told."""
        owner = self.owner
        self.before = values
        owner.data.covers.forget(path)
        track = owner.data.by_path.get(path)
        if track is not None:
            for key in ("title", "artist", "album"):
                if key in changed:
                    track[key] = changed[key] or {"title": track["title"], "artist": UNKNOWN_ARTIST, "album": ""}[key]
            owner.data.grouped = None
            owner.data_changed()
        self.say(tr("Теги записаны"), "saved_messages")
        owner.data.covers.warm([path], first=True)
        if hasattr(owner.plugin, "song_rewritten"):
            owner.plugin.song_rewritten(path)
        tags.rescan(path, owner.data.scan)
        if self.alive:
            self.close_window()

    def dispose(self):
        tags.drop_pending()
        if self.query_action is not None:
            self.query_action.action = None
            try:
                self.query_field.setOnEditorActionListener(None)
            except Exception:
                pass
        super().dispose()
