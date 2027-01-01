# LyricFy for Succubus Player: the module's entry. Rewritten from LyricFy 0.27 and its add-ons with the author's leave.

"""What LyricFy gives the player.

lyrics_source(title, artist, duration, cache_only=False): the lyrics for the player's own lyrics screen, before the
    client's search (sculpt/lyrics_more.py calls it on exteraGram's lyrics thread). Its cache (LyricFy 0.27's files),
    the user's lyrics files in Saved Messages, then seven services raced (lyricfy_py/search.py). A better text that
    turns up after a quick one (the late upgrade) goes to the cache and the player shows it again; a total miss is
    tried again in the background, in other forms of the name, for six minutes.
lyrics_chosen(title, artist, duration): True when the listener used the buttons under the lines for this song
    (another text, keep, wrong text): the player then shows LyricFy's text over the one written in the file's tags.
lyrics_better(title, artist, duration, tier): asked about a text in the tags that a service gave and nobody edited; True
    when LyricFy has a better one than this tier (2 words, 1 lines, 0 plain).
lyrics_pane: the lines drawn by lyricfy.Pane (the module's DEX) over the client's own, every frame in Java.
lyrics_viewer: the same pane full screen ("Свой экран").
settings:lyricfy: the module's own screen in Settings -> Модули (lyricfy_py/settings.py): effects on and off, search,
    text; lyrics_settings: the same page inside the lyrics settings, for players before 0.63.
"""

import collections
import html
import json
import os
import threading
import time

from .lyricfy_py import cache as cache_module, model, saved, search, tokens, voices, words
from .lyricfy_py.filetags import isrc_in
from .lyricfy_py.choices import Choices, fingerprint, parse_shift, shift_label, shift_steps, shift_value
from .lyricfy_py.text import Track
from .lyricfy_py.words import tr

JOIN = 8.0  # seconds a look-up waits for one already running for the same song
UPGRADE_COOLDOWN = 86400.0  # seconds between background cache-upgrade checks for the same song (24 h)
UPGRADE_MAX_KEYS = 500
SYNCED_TEXT_DP = 22.0  # the client's own size for timed lines; the pane's "text size" multiplies it
PLAIN_TEXT_DP = 18.0
STATE_READY = 3
SOURCE_FILE = 0  # Lyrics.source: the text came from the song's own file
LYRICS_VIEW = "com.exteragram.messenger.player.ui.LyricsView"

DEFAULTS = {
    "order": ",".join(search.ORDER),
    "race_wait": 1.0,  # LyricFy waited 0; a second lets a text by words beat one by lines more often. Seconds to wait for a service higher in the order once something sure has come
    "parallel_search": True,  # True: race all providers in parallel; False: query sequentially in priority order
    "server": True,
    "server_url": search.SERVER_URL,
    "remote_tokenizer": False,  # optional VPS /tokenize batch pass (off by default, falls back to local syllables.py)
    "saved": True,
    "beside": True,  # a .lrc file with the song's name beside its file on the phone
    "offset": 0.0,  # seconds every LyricFy text is moved by (positive: the lines come later); a song's own adds to it
    "retry": True,
    "cache_upgrade": True,  # background check for word/synced upgrade of line/plain cached lyrics (24 h cooldown)
    "public_copy": False,
    "cleared": 0,  # times the cache was emptied: the client's copies of the texts go with it (stamp)
    "pane": True,
    "advanced_fx": False,  # reveal fine-grained effect tuning in settings
    "brackets": True,  # MoreVoices: (bracketed) words become the line's backing vocals
    "same_time": False,  # MoreVoices: a line starting with the one before is its backing vocals
    "autosync": False,  # AutoSync: lyrics without timings stretched over the song
    "fx": "",  # the pane's settings, JSON list in lyricfy.Pane's order (empty: its defaults)
}

_state = {}
_PROXY_CLASSES = {}


def _same_java(a, b):
    """Compares two Java objects safely across Chaquopy wrappers (PIT-30)."""
    if a is b:
        return True
    if a is None or b is None:
        return False
    try:
        return bool(a.equals(b))
    except Exception:
        return _identity_of(a) == _identity_of(b)


def _proxy_long_click(cb):
    """Cached OnLongClickListener dynamic_proxy (PIT-02: method must live in class body for Chaquopy)."""
    cls = _PROXY_CLASSES.get("long_click")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _OnLongClick(dynamic_proxy(jclass("android.view.View$OnLongClickListener"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def onLongClick(self, *args):
                fn = getattr(self, "_fn", None)
                if fn is None:
                    return True
                res = fn(*args)
                return True if res is None else bool(res)

        cls = _PROXY_CLASSES["long_click"] = _OnLongClick
    return cls(cb)


def _proxy_touch(cb):
    cls = _PROXY_CLASSES.get("touch")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _OnTouch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def onTouch(self, *args):
                fn = getattr(self, "_fn", None)
                if fn is None:
                    return False
                res = fn(*args)
                return False if res is None else bool(res)

        cls = _PROXY_CLASSES["touch"] = _OnTouch
    return cls(cb)


def _proxy_runnable(cb):
    cls = _PROXY_CLASSES.get("runnable")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _Runnable(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def run(self, *args):
                fn = getattr(self, "_fn", None)
                if fn is not None:
                    fn(*args)

        cls = _PROXY_CLASSES["runnable"] = _Runnable
    return cls(cb)


def _proxy_dismiss(cb):
    cls = _PROXY_CLASSES.get("dismiss")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _OnDismiss(dynamic_proxy(jclass("android.content.DialogInterface$OnDismissListener"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def onDismiss(self, *args):
                fn = getattr(self, "_fn", None)
                if fn is not None:
                    fn(*args)

        cls = _PROXY_CLASSES["dismiss"] = _OnDismiss
    return cls(cb)


def _proxy_click(cb):
    cls = _PROXY_CLASSES.get("click")
    if cls is None:
        from java import dynamic_proxy, jclass

        class _OnClick(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def onClick(self, *args):
                fn = getattr(self, "_fn", None)
                if fn is not None:
                    fn(*args)

        cls = _PROXY_CLASSES["click"] = _OnClick
    return cls(cb)


def app_class(name):
    """A class of the client (java.lang.Class), from the app's own class loader."""
    from java import jclass
    loader = jclass("org.telegram.messenger.ApplicationLoader").applicationContext.getClassLoader()
    return jclass("java.lang.Class").forName(name, True, loader)


def setup(api):
    words.bind(api.plugin)
    lyricfy = LyricFy(api)
    lyricfy.bar = ChoiceBar(api, lyricfy)
    _state["lyricfy"] = lyricfy
    api.provide("lyrics_source", lyricfy.find)
    api.provide("lyrics_chosen", lyricfy.has_choice)
    api.provide("lyrics_stamp", lyricfy.stamp)  # players 0.99.1 on: texts kept with another shift are asked for again
    api.provide("lyrics_export", lyricfy.export)  # players 0.82 on: "Save the lyrics into the song"
    api.provide("lyrics_better", lyricfy.better_than_saved)  # players 0.99.1-beta.16 on: over a service's text in the tags
    link = _state["link"] = PaneLink(api, lyricfy)
    api.provide("lyrics_pane", link)
    _state["small"] = SmallPane(api, lyricfy)
    api.provide("lyrics_small", _state["small"])  # players 0.99 on: the same lines in the popup player's card
    api.provide("lyrics_viewer", lambda: open_viewer(api, lyricfy))
    api.provide("lyrics_viewer_leave", lambda ms, rise: viewer_leave(lyricfy, ms, rise))  # players 0.93 on
    api.provide("lyrics_past", lambda view, on: lyricfy.pane.past(view, bool(on)))  # the last song's lines only
    api.provide("lyrics_busy", lambda view: bool(lyricfy.pane.busy(view)))
    api.provide("lyrics_viewer_past", lambda on: viewer_past(lyricfy, on))
    api.provide("lyrics_viewer_busy", lambda: viewer_busy(lyricfy))
    api.provide("lyrics_viewer_root", viewer_root)  # players 0.93 on: the endless text follows the full screen too
    api.provide("lyrics_controls", lyricfy.bar.views)  # the player fades them with its immersive lyrics
    api.provide("lyrics_closed", lyricfy.lyrics_closed)  # players 0.91 on: the lyrics screen closed
    try:
        from .lyricfy_py import settings
        build = lambda builder: settings.page(api, lyricfy, builder)  # noqa: E731
        api.provide("lyrics_settings", build)  # players before 0.63: inside the lyrics settings
        api.provide("settings:" + api.id, build)  # 0.63 on: the module's own screen (Api.settings)
        settings.experimental(api, lyricfy)  # Predict and AutoSync: on the developer screen (0.74.5 on)
    except Exception as e:
        api.log("settings: %s" % e)
    lyricfy.configure_pane()
    try:
        lyricfy.pane.method("remove")  # now: teardown runs after the host forgot the module's DEX
    except Exception as e:
        api.log("pane: %s" % e)
    try:
        lyricfy.backdrop.method("remove")
    except Exception as e:
        api.log("backdrop: %s" % e)
    if lyricfy.setting("saved"):
        saved.refresh(api.log)  # the files in Saved Messages listed now, in the background, not at the first song
    from android_utils import run_on_ui_thread
    run_on_ui_thread(link.attach)  # a lyrics screen already open (the module loaded or updated under it)

    def dictionaries():
        """The syllable dictionaries before the first song needs them: read beside its lyrics they held the screen."""
        time.sleep(8)  # the client's own start comes first
        if not lyricfy.closed and any(lyricfy.token_flags()):
            tokens.warm(api.log)

    threading.Thread(target=dictionaries, name="lyricfy-warm", daemon=True).start()


def teardown():
    lyricfy = _state.pop("lyricfy", None)
    viewer = _state.pop("viewer", None)
    link = _state.pop("link", None)
    small = _state.pop("small", None)
    if small is not None:
        small.detach()
    if lyricfy is not None:
        lyricfy.closed = True
        lyricfy.found.clear()
        lyricfy.temporary.clear()
        with lyricfy.lock:
            lyricfy.upgrading.clear()
        bar = getattr(lyricfy, "bar", None)
        if bar is not None:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(bar.remove_all)
    if viewer is not None:
        from android_utils import run_on_ui_thread

        def close_v():
            _close_viewer(lyricfy, viewer)
            try:
                viewer["dialog"].dismiss()
            except Exception:
                pass

        run_on_ui_thread(close_v)
    if link is not None:
        link.saved.clear()
        link.detach()
    search.close()
    saved.close()


class Pane:
    """lyricfy.Pane's static methods. The class is in the module's own DEX, which Chaquopy cannot wrap: its methods
    are called through java.lang.reflect.Method, with boxed arguments."""

    SIGNATURES = {
        "show": ("android.view.ViewGroup", "java.lang.Object", "java.lang.String", "android.graphics.Typeface",
                 "float", "int"),
        "hide": ("android.view.ViewGroup",),
        "remove": ("android.view.ViewGroup",),
        "showing": ("android.view.ViewGroup",),
        "color": ("android.view.ViewGroup", "int"),
        "configure": ("float[]",),
        "inset": ("android.view.ViewGroup", "int", "int"),
        "describe": ("android.view.ViewGroup", "int"),
        "syllables": ("java.lang.String", "int[]"),
        "extras": ("java.lang.Object", "java.lang.String"),
        "credit": ("android.view.ViewGroup", "java.lang.String", "java.lang.String"),
        "texts": ("java.lang.Object",),
        "dividerGone": ("android.view.ViewGroup",),
        "leave": ("android.view.ViewGroup", "int", "float"),
        "quiet": ("android.view.ViewGroup",),
        "past": ("android.view.ViewGroup", "boolean"),
        "goOn": ("android.view.ViewGroup", "java.lang.Object"),
        "busy": ("android.view.ViewGroup",),
        "fonts": ("android.view.ViewGroup", "[Landroid.graphics.Typeface;"),
        "fontMorph": ("android.view.ViewGroup", "[Landroid.graphics.Typeface;", "[Ljava.lang.String;", "int[]"),
    }

    def __init__(self, api):
        self.api = api
        self.methods = {}

    def method(self, name):
        found = self.methods.get(name)
        if found is None:
            from java.lang import Boolean, Float, Integer
            types = []
            for type_name in self.SIGNATURES[name]:
                if type_name == "boolean":
                    types.append(Boolean.TYPE)
                elif type_name == "float":
                    types.append(Float.TYPE)
                elif type_name == "int":
                    types.append(Integer.TYPE)
                elif type_name == "float[]":
                    types.append(app_class("[F"))
                elif type_name == "int[]":
                    types.append(app_class("[I"))
                elif type_name.startswith("[L") and type_name.endswith(";"):
                    types.append(app_class(type_name))
                else:
                    types.append(app_class(type_name))
            found = self.methods[name] = self.api.java_class("lyricfy.Pane").getMethod(name, *types)
        return found

    def __getattr__(self, name):
        """Made once per name and kept: showing() is asked on every frame of the lyrics, and the import here went
        through Python's import machinery, a look at the disk, each time."""
        if name not in self.SIGNATURES:
            raise AttributeError(name)
        from java.lang import Boolean, Float, Integer
        signature = self.SIGNATURES[name]
        method = self.method(name)

        def call(*args):
            boxed = []
            for type_name, value in zip(signature, args):
                boxed.append(Float(float(value)) if type_name == "float" else
                             Integer(int(value)) if type_name == "int" else
                             Boolean(bool(value)) if type_name == "boolean" else value)
            return method.invoke(None, *boxed)

        self.__dict__[name] = call
        return call


class Backdrop:
    """lyricfy.BackdropView's static methods, called via reflection with cached Method handles."""

    SIGNATURES = {
        "attach": ("android.view.ViewGroup",),
        "setCover": ("android.view.ViewGroup", "android.graphics.Bitmap"),
        "configure": ("float[]",),
        "remove": ("android.view.ViewGroup",),
    }

    def __init__(self, api):
        self.api = api
        self.methods = {}

    def method(self, name):
        found = self.methods.get(name)
        if found is None:
            types = []
            for type_name in self.SIGNATURES[name]:
                if type_name == "float[]":
                    types.append(app_class("[F"))
                else:
                    types.append(app_class(type_name))
            found = self.methods[name] = self.api.java_class("lyricfy.BackdropView").getMethod(name, *types)
        return found

    def __getattr__(self, name):
        if name not in self.SIGNATURES:
            raise AttributeError(name)
        method = self.method(name)

        def call(*args):
            return method.invoke(None, *args)

        self.__dict__[name] = call
        return call


class LyricFy:
    def __init__(self, api):
        self.api = api
        self.cache = cache_module.Cache(public_copy=lambda: bool(self.setting("public_copy")))
        # what the listener keeps and turns down (the buttons under the lines): in the app's files, not its cache,
        # which Android empties when the phone is short of space
        from file_utils import get_files_dir
        own = os.path.join(get_files_dir(), "lyricfy")
        self.liked = cache_module.Cache(folder=os.path.join(own, "liked"), ttl_days=None)
        self.choices = Choices(own)
        # BroNik 2026-12-11: a liked text is pinned; another one asked for over it shows only until the lyrics close
        self.temporary = {}  # cache key -> model.Song shown instead of the liked one for now
        self.temporary_of = {}  # the same keys -> Track
        self.found = {}  # cache key -> (time, [(name, song)]): every text the services gave, for the next asks
        self.running = {}  # cache key -> Event of a look-up in progress
        self.upgrading = set()  # cache keys with a background cache-upgrade in flight
        self.upgrade_path = os.path.join(own, "upgrade_tried.json")
        self.upgrade_tried = None  # cache key -> last upgrade check epoch (lazy-loaded under self.lock)
        self._prewarmed_key = None
        self.diag = collections.deque(maxlen=400)  # lock-minimal in-memory ring buffer (zero disk writes, PIT-31)
        self.lock = threading.Lock()
        self.retry_epoch = 0
        self.closed = False
        self.pane = Pane(api)
        self.backdrop = Backdrop(api)

    def record(self, event, detail=""):
        """Appends a lightweight diagnostic event (ms timestamp) without locks or disk I/O."""
        try:
            self.diag.append((int(time.time() * 1000), str(event), str(detail)))
        except Exception:
            pass

    def export_diag(self):
        """Formats the in-memory ring buffer and Pane.describe(view, 5) summary for one-tap clipboard export."""
        need_predict, need_sounds = self.token_flags()
        lines = [
            "=== LyricFy Debug Log ===",
            "pane=%s parallel=%s remote_tok=%s predict=%s sounds=%s" % (
                bool(self.setting("pane")),
                bool(self.setting("parallel_search")),
                bool(self.setting("remote_tokenizer")),
                need_predict,
                need_sounds,
            ),
            "order=%s" % ",".join(self.order()),
        ]
        pane_info = "no pane"
        try:
            link = _state.get("link")
            view = link.view() if link is not None else None
            if view is not None:
                pane_info = str(self.pane.describe(view, 5))
        except Exception as e:
            pane_info = "describe error: %s" % e
        lines.append("--- Pane ---")
        lines.append(pane_info)
        entries = list(self.diag)
        lines.append("--- Events (%d) ---" % len(entries))
        for ts_ms, event, detail in entries:
            sec, ms = divmod(int(ts_ms), 1000)
            stamp = time.strftime("%H:%M:%S", time.localtime(sec)) + (".%03d" % ms)
            lines.append("%s [%s] %s" % (stamp, event, detail) if detail else "%s [%s]" % (stamp, event))
        return "\n".join(lines)

    def setting(self, key):
        return self.api.get(key, DEFAULTS[key])

    def order(self):
        names = [n.strip() for n in str(self.setting("order") or "").split(",") if n.strip() in search.SERVICES]
        return list(dict.fromkeys(names + [n for n in search.ORDER if n not in names]))

    # -- the look-up

    def token_flags(self):
        """(need_predict, need_sounds) from the pane's current FX settings."""
        try:
            from .lyricfy_py.settings import FX_DEFAULTS, P_PREDICT, P_SOUNDS
            values = self.fx()
            pred = values[P_PREDICT] if len(values) > P_PREDICT else FX_DEFAULTS[P_PREDICT]
            sounds = values[P_SOUNDS] if len(values) > P_SOUNDS else FX_DEFAULTS[P_SOUNDS]
            return bool(pred), bool(sounds)
        except Exception:
            return False, False

    def give_tokens(self, song):
        need_predict, need_sounds = self.token_flags()
        if not need_predict and not need_sounds:
            return
        try:
            tokens.give(
                song, self.pane, self.api.log,
                need_predict=need_predict, need_sounds=need_sounds,
                remote=bool(self.setting("remote_tokenizer")),
                server_url=str(self.setting("server_url") or ""),
            )
        except Exception as e:
            self.record("error", "syllables: %s" % e)
            self.api.log("syllables: %s" % e)

    def find(self, title, artist, duration, cache_only=False):
        """{"ttml", "plain", "source", "words", "synced"} or None. Blocks: call off the UI thread."""
        song = self.song(title, artist, duration, cache_only)
        if song is None:
            return None
        self.give_tokens(song)
        return {"ttml": model.to_ttml(song), "plain": song.plain(), "source": " · ".join(filter(None, ("LyricFy", tr(song.source or "?"), song.credit))),
                "words": bool(song.words), "synced": bool(song.synced)}

    def _prepare_song(self, song, track, key):
        if song is None or song.rank() == 0:
            return None
        try:
            song = voices.apply(song, bool(self.setting("brackets")), bool(self.setting("same_time")),
                                bool(self.setting("autosync")), track.duration)
        except Exception as e:
            self.api.log("voices: %s" % e)
        shift = self.offset(key)
        if shift:
            song = model.shifted(song, shift)
        song.title = song.title or track.title
        song.artist = song.artist or track.display_artist
        return song

    def credit(self, title, artist, duration):
        """Unison's credit for the song as HTML with links to its page and to who sent it in (their terms; apps have
        until 2027-02-07). (HTML, True when it is whole). Blocks: a text kept before 1.9.6 has no links, they are asked
        of Unison again."""
        track = Track(title, artist or "", duration)
        song = self.song(title, artist, duration, cache_only=True)
        if song is None or song.source != "Unison" or not song.credit_url:
            found = search.unison(track)
            if found is not None:
                kept = self.cache.get(track.cache_key)
                if kept is not None and kept.source == "Unison":
                    kept.source_url, kept.credit, kept.credit_url = found.source_url, found.credit, found.credit_url
                    self.keep(track, kept)
                song = found
            elif song is not None and song.source != "Unison":
                song = None

        def link(url, text):
            return '<a href="%s">%s</a>' % (html.escape(url, quote=True), html.escape(text))

        text = link((song.source_url if song is not None else "") or search.UNISON, tr("Текст из Unison"))
        if song is None or not song.credit:
            return text, False
        author = tr("прислано: %s") % song.credit
        return text + " · " + (link(song.credit_url, author) if song.credit_url else html.escape(author)), True

    def song_ram(self, title, artist, duration):
        """Pure-RAM song lookup (zero disk I/O): safe on the UI thread for AyuGram extras fast path."""
        if not title or self.closed:
            return None
        track = Track(title, artist or "", duration)
        key = track.cache_key
        song = self.temporary.get(key) or self.liked.peek_ram(key) or self.cache.peek_ram(key)
        if song is None:
            return None
        if fingerprint(song) in self.choices.blocked(key):
            return None
        return self._prepare_song(song, track, key)

    def export(self, title, artist, duration):
        """The song's lyrics as text to keep in its file: {"plain", "lrc" (None unsynced), "words" (Enhanced LRC, None
        without word timings), "source"}; None without lyrics. As the player shows them: the song's shift is in the
        times. Blocks: call off the UI thread."""
        song = self.song(title, artist, duration)
        if song is None:
            return None
        return {"plain": song.plain(), "lrc": model.to_lrc(song) if song.synced else None,
                "words": model.to_lrc(song, words=True) if song.words else None, "source": song.source or "",
                "service": _service(song.source)}

    def song(self, title, artist, duration, cache_only=False):
        """The lyrics as the player shows them (voices, the shift in time), a model.Song; None without any."""
        if not title or self.closed:
            return None
        track = Track(title, artist or "", duration)
        key = track.cache_key
        if self.temporary and key not in self.temporary:
            playing = _playing_query()  # the next song's text is asked for while this one still plays
            if playing is None or Track(*playing).cache_key not in self.temporary:
                self.drop_temporary()  # another song: the next time this one plays, its pinned text is back
        song = self.temporary.get(key) or self.liked.get(key)
        from_cache = False
        if song is None:
            song = self.file_text(track, key)
            if song is not None and song.service and self.setting("cache_upgrade"):
                # saved from a service and not edited since: a better one may stand in for it
                kept, tier = self.cache.get(key), search.tier_for(track, song)
                if kept is not None and search.tier_for(track, kept) > tier and \
                        fingerprint(kept) not in self.choices.blocked(key):
                    song, from_cache = kept, True
                elif tier < 2 and not cache_only:
                    self.maybe_upgrade_cache(track, tier)
        if song is None:
            song = self.cache.get(key)
            from_cache = song is not None
        if song is not None and fingerprint(song) in self.choices.blocked(key):
            self.cache.delete(key)  # turned down after it was kept
            song = None
            from_cache = False
        if song is None and not cache_only:
            song = self.look(track)
        elif from_cache:
            tier = search.tier_for(track, song)
            self.record("cache_hit", "%s source=%s tier=%s" % (track, song.source or "?", tier))
            if not cache_only and self.setting("cache_upgrade") and not self.choices.chosen(key) and tier < 2:
                self.maybe_upgrade_cache(track, tier)
        return self._prepare_song(song, track, key)

    def better_than_saved(self, title, artist, duration, tier):
        """The song's tags hold a text a service gave and nobody edited, of this tier (the player asks, UI thread).
        True: LyricFy has a better one and shows it. Else one is looked for behind, once a day, and shown when found."""
        if tier >= 2 or self.closed or not title or not self.setting("cache_upgrade"):
            return False
        track = Track(title, artist or "", duration)
        kept = self.cache.level(track.cache_key)
        if kept is not None and kept[0] > tier and search.fits(track, kept[1]):
            return True
        threading.Thread(target=self.maybe_upgrade_cache, args=(track, tier), name="lyricfy-saved", daemon=True).start()
        return False

    def file_text(self, track, key):
        """The .lrc beside the playing song, unless the listener turned it down or took another text over it."""
        song = self.beside(track) if self.setting("beside") else None
        if song is None:
            return None
        mark, picked = fingerprint(song), self.choices.entry(key).get("picked")
        return None if mark in self.choices.blocked(key) or picked and picked != mark else song

    def beside(self, track):
        """The lyrics in a .lrc file named as the playing song's file, beside it (a bilingual one: the second line of
        a pair under the first); None for another song, a song from a chat not yet downloaded, no such file."""
        try:
            path = _playing_file(track)
            if path is None:
                return None
            stem = os.path.splitext(path)[0]
            for name in (stem + ".lrc", stem + ".LRC", stem + ".Lrc"):
                if not os.path.isfile(name):
                    continue
                with open(name, "rb") as f:
                    data = f.read(1048576)
                text = saved._decode(data, "lrc")
                song = model.pair_translations(model.parse_any(text, "", title=track.title, artist=track.artist))
                if song is None or song.rank() == 0:
                    return None
                song.source, song.title, song.artist = "Файл .lrc", track.title, track.display_artist
                saver = _state["link"].saver() if _state.get("link") is not None else None
                if hasattr(saver, "source_of"):  # players 0.99.1-beta.16 on
                    song.service = (saver.source_of(text) or ("",))[0]
                return song
        except Exception as e:
            self.api.log("lrc beside the song: %s" % e)
        return None

    def offset(self, key):
        """Seconds the song's text is moved by: the one for every song plus the song's own."""
        try:
            return float(self.setting("offset") or 0) + float(self.choices.entry(key).get("offset") or 0)
        except (TypeError, ValueError):
            return 0.0

    def stamp(self):
        """What _prepare_song makes of every text, as the player remembers it beside the texts it keeps: the shift and
        the switches that are not at their default; "" for all at default."""
        seconds = round(float(self.setting("offset") or 0), 2)
        parts = ["%g" % seconds] if seconds else []
        parts += ["%s=%d" % (key, bool(self.setting(key))) for key in ("brackets", "same_time", "autosync", "beside")
                  if bool(self.setting(key)) != DEFAULTS[key]]
        if int(self.setting("cleared") or 0):
            parts.append("cleared=%d" % int(self.setting("cleared")))
        return " ".join(parts)

    def set_offset(self, seconds):
        """Another shift for every text; the playing song's moves at once."""
        self.set_for_texts("offset", round(float(seconds), 2))

    def set_search(self, key, value):
        """A setting of the search: what the services gave with the old one is not offered by "another text" again."""
        self.api.set(key, value)
        self.found.clear()

    def set_pane(self, on):
        """The effects on or off, in the open player and popup too."""
        self.api.set("pane", bool(on))
        from android_utils import run_on_ui_thread

        def run():
            try:
                link = _state.get("link")
                view = link.view() if link is not None else None
                if view is not None:
                    link.show(view)  # hides the pane when it is off
                popup = getattr(self.api.plugin, "popup", None)
                from java import jclass
                playing = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
                if popup is not None and playing is not None:
                    popup.lyrics_changed(jclass("com.exteragram.messenger.player.TrackQuery").forMessage(playing))
            except Exception as e:
                self.api.log("pane: %s" % e)

        run_on_ui_thread(run)

    def clear(self):
        """The kept texts go, the client's copies of them too; how many there were. Off the UI thread."""
        count = self.cache.clear()
        self.found.clear()
        with self.lock:
            self.upgrade_tried = {}
        self._save_upgrade_tried({})
        self.set_for_texts("cleared", int(self.setting("cleared") or 0) + 1)
        return count

    def set_for_texts(self, key, value):
        """A setting every text is made with (stamp): the playing song's is shown again with it."""
        self.api.set(key, value)
        upgrade = getattr(self.api.plugin, "lyrics_upgrade", None)
        if hasattr(upgrade, "restamp"):
            upgrade.restamp()
            return
        query = _playing_query()
        if upgrade is not None and query is not None:  # players before 0.99.1
            upgrade.refresh(query[0], query[1])

    def song_offset(self, title, artist, duration=0):
        return float(self.choices.entry(Track(title, artist or "", duration).cache_key).get("offset") or 0)

    def set_song_offset(self, title, artist, duration, seconds):
        track = Track(title, artist or "", duration)

        def change(entry):
            if seconds:
                entry["offset"] = round(float(seconds), 2)
            else:
                entry.pop("offset", None)

        self.choices.update(track.cache_key, change)
        self.show_again(track)

    def look(self, track):
        key = track.cache_key
        with self.lock:
            event = self.running.get(key)
            mine = event is None
            if mine:
                event = self.running[key] = threading.Event()
        if not mine:
            event.wait(JOIN)
            return self.cache.get(key)
        try:
            return self._look(track)
        finally:
            with self.lock:
                self.running.pop(key, None)
            event.set()

    def with_isrc(self, track):
        """track, with the ISRC from the song's own tags when its file is on the phone. Reads the disk."""
        if not track.isrc:
            try:
                path = _file_of(self.api.plugin, track)
                track.isrc = isrc_in(path) if path else ""
            except Exception as e:
                self.api.log("isrc: %s" % e)
        return track

    def _look(self, track):
        started = time.time()
        blocked = self.choices.blocked(track.cache_key)
        if self.setting("saved"):
            try:
                song = model.pair_translations(saved.find(track, self.api.log))
                if song is not None and fingerprint(song) not in blocked:
                    self.keep(track, song)
                    return song
            except Exception as e:
                self.api.log("saved messages: %s" % e)
        self.with_isrc(track)
        parallel = bool(self.setting("parallel_search"))
        race = search.Race(track, self.order(), float(self.setting("race_wait") or 0),
                           str(self.setting("server_url") or ""), bool(self.setting("server")),
                           skip=blocked, parallel=parallel)
        found = race.run()
        if found is None and blocked:
            # every text the services have is turned down: the bans start over, so the song is not left without
            # one (BroNik 2026-12-11: they do not pile up)
            race = search.Race(track, self.order(), float(self.setting("race_wait") or 0),
                               str(self.setting("server_url") or ""), bool(self.setting("server")),
                               parallel=parallel)
            found = race.run()
            if found is not None:
                self.choices.update(track.cache_key, lambda entry: entry.pop("blocked", None))
                self.api.log("%s: every text was turned down, the bans start over" % track)
        if found is None:
            elapsed = time.time() - started
            self.record("search_miss", "%s in %.1fs (parallel=%s)" % (track, elapsed, parallel))
            self.api.log("%s: nothing in %.1f s" % (track, elapsed))
            if self.setting("retry"):
                self.retry(track)
            return None
        name, song = found
        elapsed = time.time() - started
        self.record("search_win", "%s -> %s rank=%d in %.1fs (parallel=%s)" % (track, song.source, song.rank(), elapsed, parallel))
        self.api.log("%s: %s, rank %d in %.1f s" % (track, song.source, song.rank(), elapsed))
        self.keep(track, song)
        if (race.parallel and race.pending()) or race.note.get("more"):
            threading.Thread(target=self.late, args=(race, track), name="lyricfy-late", daemon=True).start()
        return song

    def keep(self, track, song):
        song.title = song.title or track.title
        song.artist = song.artist or track.display_artist
        try:
            self.cache.put(track.cache_key, song)
        except Exception as e:
            self.api.log("cache: %s" % e)

    def late(self, race, track):
        """A better text from a service that was still looking when the first one was shown, then from LyricFy's
        server, which goes on looking after it has answered."""
        tier = search.tier_for(track, race.delivered[1])
        for ask in (race.upgrade, lambda: race.ask_again(tier, lambda: self.closed)):
            try:
                found = ask()
            except Exception as e:
                self.api.log("late upgrade: %s" % e)
                return
            if self.closed or self.choices.chosen(track.cache_key):
                return  # the listener picked or kept a text for this song: it stays
            if found is None:
                continue
            name, song = found
            tier = search.tier_for(track, song)
            self.record("cache_upgrade", "late %s -> %s rank=%d" % (track, song.source, song.rank()))
            self.api.log("%s: late upgrade to %s (rank %d)" % (track, song.source, song.rank()))
            self.keep(track, song)
            self.show_again(track)

    def show_again(self, track):
        upgrade = getattr(self.api.plugin, "lyrics_upgrade", None)
        if upgrade is not None:
            upgrade.refresh(track.title, track.display_artist)

    def _load_upgrade_tried(self):
        if self.upgrade_tried is not None:
            return self.upgrade_tried
        loaded = {}
        try:
            if os.path.isfile(self.upgrade_path):
                with open(self.upgrade_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    loaded = {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float))}
        except Exception:
            loaded = {}
        self.upgrade_tried = loaded
        return loaded

    def _save_upgrade_tried(self, snapshot):
        if len(snapshot) > UPGRADE_MAX_KEYS:
            kept = sorted(snapshot.items(), key=lambda kv: kv[1])[-UPGRADE_MAX_KEYS:]
            snapshot = dict(kept)
        tmp = self.upgrade_path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.upgrade_path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.upgrade_path)
        except Exception as e:
            self.api.log("upgrade_tried save: %s" % e)
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass

    def maybe_upgrade_cache(self, track, cached_tier):
        """Background check for a higher-tier text (word/syllable over line, or synced over plain). 24 h cooldown."""
        key = track.cache_key
        now = time.time()
        with self.lock:
            if self.closed or key in self.upgrading or key in self.running:
                return
            tried = self._load_upgrade_tried()
            if now - tried.get(key, 0.0) < UPGRADE_COOLDOWN:
                return
            order = self.order()
            if cached_tier == 1:
                services = [n for n in order if n not in ("lrclib", "genius")]
            else:
                services = [n for n in order if n != "genius"]
            if not services:
                return
            self.upgrading.add(key)
            tried[key] = now
            if len(tried) > UPGRADE_MAX_KEYS:
                oldest = sorted(tried.items(), key=lambda kv: kv[1])[:-UPGRADE_MAX_KEYS]
                for k, _ in oldest:
                    tried.pop(k, None)
            snapshot = dict(tried)

        def work():
            try:
                self._save_upgrade_tried(snapshot)
                if self.closed or self.choices.chosen(key):
                    return
                blocked = self.choices.blocked(key)
                self.with_isrc(track)
                race = search.Race(track, services, float(self.setting("race_wait") or 0),
                                   str(self.setting("server_url") or ""), bool(self.setting("server")),
                                   skip=blocked, parallel=bool(self.setting("parallel_search")))
                found = race.run()
                delivered_tier = cached_tier
                best = None
                if found is not None:
                    is_sure, tier, _ = search.judge(track, found[1])
                    if is_sure and tier > delivered_tier:
                        best = found
                        delivered_tier = tier
                if best is not None and not self.closed and not self.choices.chosen(key):
                    if fingerprint(best[1]) not in self.choices.blocked(key):
                        self.record("cache_upgrade", "%s -> %s tier %s->%s" % (track, best[1].source, cached_tier, delivered_tier))
                        self.api.log("%s: cache upgrade to %s (tier %d -> %d)" % (track, best[1].source, cached_tier, delivered_tier))
                        self.keep(track, best[1])
                        self.show_again(track)
                if race.pending() and delivered_tier < 3 and not self.closed and not self.choices.chosen(key):
                    later = None
                    if found is not None:
                        cand = race.upgrade()
                        if cand is not None:
                            is_sure, tier, _ = search.judge(track, cand[1])
                            if is_sure and tier > delivered_tier:
                                later = (cand, tier)
                    else:
                        for cand in race.everything(deadline=search.LATE_UPGRADE):
                            is_sure, tier, _ = search.judge(track, cand[1])
                            if is_sure and tier > delivered_tier:
                                later = (cand, tier)
                                break
                    if later is not None and not self.closed and not self.choices.chosen(key):
                        cand, tier = later
                        if fingerprint(cand[1]) not in self.choices.blocked(key):
                            self.api.log("%s: late cache upgrade to %s (tier %d -> %d)" % (track, cand[1].source, delivered_tier, tier))
                            delivered_tier = tier
                            self.keep(track, cand[1])
                            self.show_again(track)
                again = race.ask_again(delivered_tier, lambda: self.closed)
                if again is not None and not self.closed and not self.choices.chosen(key):
                    self.api.log("%s: cache upgrade to %s, asked again" % (track, again[1].source))
                    self.keep(track, again[1])
                    self.show_again(track)
            except Exception as e:
                self.api.log("cache upgrade: %s" % e)
            finally:
                with self.lock:
                    self.upgrading.discard(key)

        threading.Thread(target=work, name="lyricfy-upgrade", daemon=True).start()

    def prewarm_next(self):
        """Zero-network disk -> RAM prewarm of the next track in queue so track switch hits song_ram() in 0 ms."""
        if self.closed:
            return
        try:
            import importlib
            from java import jclass
            controller = jclass("org.telegram.messenger.MediaController").getInstance()
            playing = controller.getPlayingMessageObject() if controller is not None else None
            if playing is None or not playing.isMusic():
                return
            root = type(self.api.plugin).__module__.rpartition(".")[0]
            transitions = importlib.import_module(root + ".transitions")
            following = transitions.next_song(self.api.plugin, controller, playing)
            if following is None or not following.isMusic():
                return
            q = jclass("com.exteragram.messenger.player.TrackQuery").forMessage(following)
            if q is None:
                return
            title, artist = str(q.title() or ""), str(q.artist() or "")
            if not title:
                return
            duration = float(following.getDuration() or 0)
            track = Track(title, artist, duration)
            key = track.cache_key
            if key == self._prewarmed_key:
                return
            if self.liked.peek_ram(key) is not None or self.cache.peek_ram(key) is not None:
                self._prewarmed_key = key
                return
            self._prewarmed_key = key

            def warm():
                try:
                    if self.closed:
                        return
                    loaded = self.liked.get(key) or self.cache.get(key)
                    if loaded is not None:
                        prepared = self._prepare_song(loaded, track, key)
                        if prepared is not None:
                            self.give_tokens(prepared)
                except Exception as e:
                    self.api.log("prewarm: %s" % e)

            from android_utils import run_on_ui_thread
            # later: this song's own lyrics are being put on the screen now, and Python runs one thread at a time
            run_on_ui_thread(threading.Thread(target=warm, name="lyricfy-prewarm", daemon=True).start, 2000)
        except Exception:
            pass

    def retry(self, track):
        """After a total miss: the name in other forms, 5 s to 3 min apart. A new miss starts over."""
        self.retry_epoch += 1
        epoch = self.retry_epoch

        def run():
            variants = search.retry_variants(self.with_isrc(track))
            for attempt, delay in enumerate(search.RETRY_DELAYS):
                until = time.time() + delay
                while time.time() < until:
                    if epoch != self.retry_epoch or self.closed:
                        return
                    time.sleep(0.5)
                variant = variants[attempt % len(variants)]
                try:
                    found = search.Race(variant, self.order(), 0.0, str(self.setting("server_url") or ""),
                                        bool(self.setting("server")),
                                        parallel=bool(self.setting("parallel_search"))).run()
                except Exception as e:
                    self.record("error", "retry: %s" % e)
                    self.api.log("retry: %s" % e)
                    continue
                if found is not None:
                    self.api.log("%s: found on retry %d as %s" % (track, attempt + 1, variant))
                    self.keep(track, found[1])
                    self.show_again(track)
                    return

        threading.Thread(target=run, name="lyricfy-retry", daemon=True).start()

    # -- the buttons under the lines: another text, keep it, wrong text (lyricfy_py/choices.py)

    def lyrics_closed(self):
        """The lyrics screen closed (or the player): a text asked for over a liked one goes, the liked one shows
        again next time."""
        if not self.temporary:
            return
        self.drop_temporary()

    def drop_temporary(self):
        """The texts shown over pinned ones go from the client's memory too: the pinned ones are shown again."""
        self.temporary.clear()
        tracks, self.temporary_of = self.temporary_of, {}
        for track in tracks.values():
            self.show_again(track)

    def texts(self, track):
        """Every text found for the song, (name, song): searched once, kept 15 minutes for the next asks."""
        key = track.cache_key
        kept = self.found.get(key)
        if kept is not None and time.time() - kept[0] < 900:
            return kept[1]
        candidates = []
        mine = self.beside(track) if self.setting("beside") else None
        if mine is not None:
            candidates.append(("file", mine))
        if self.setting("saved"):
            try:
                song = saved.find(track, self.api.log)
                if song is not None:
                    candidates.append(("saved", song))
            except Exception as e:
                self.api.log("saved messages: %s" % e)
        race = search.Race(self.with_isrc(track), self.order(), 0.0, str(self.setting("server_url") or ""),
                           bool(self.setting("server")), parallel=bool(self.setting("parallel_search")))
        candidates += race.everything()
        now = time.time()
        fresh = sorted(((k, v) for k, v in self.found.items() if now - v[0] < 900), key=lambda kv: kv[1][0])[-19:]
        self.found = dict(fresh)
        self.found[key] = (now, candidates)
        return candidates

    def choose(self, action, title, artist, duration):
        """action: "next", "block", "like" or "unlike". Blocks (a whole search for "next" and "block", the first
        time): off the UI thread. A line for the listener.

        A liked text is pinned (BroNik 2026-12-11): "next" over it shows another one only until the lyrics close
        or the song plays again; liking another makes that one the pinned. "block" turns a text down for good; when
        every text is turned down, the bans start over and all of them show again."""
        track = Track(title, artist or "", duration)
        key = track.cache_key
        liked = self.liked.get(key)
        current = self.temporary.get(key) or liked or self.file_text(track, key) or self.cache.get(key)
        mark = fingerprint(current)
        if action == "like":
            if current is None:
                return tr("Нечего сохранять: этот текст нашёл не LyricFy")
            self.liked.put(key, current)
            self.temporary.pop(key, None)
            self.choices.update(key, lambda entry: entry.__setitem__("liked", mark))
            return tr("Текст закреплён: он будет показываться для этой песни")
        if action == "unlike":
            self.liked.delete(key)
            self.temporary.pop(key, None)
            self.choices.update(key, lambda entry: entry.pop("liked", None))
            return tr("Текст больше не закреплён")

        def turn_down(entry):
            if mark:
                if action == "block" and mark not in (entry.get("blocked") or []):
                    entry["blocked"] = (entry.get("blocked") or []) + [mark]
                entry["seen"] = ([m for m in entry.get("seen") or [] if m != mark] + [mark])[-30:]
            if action == "block" and entry.get("liked") == mark:
                entry.pop("liked", None)

        self.choices.update(key, turn_down)
        if action == "block" and liked is not None and fingerprint(liked) == mark:
            self.liked.delete(key)
            liked = None
        entry = self.choices.entry(key)
        blocked = set(entry.get("blocked") or ())
        seen = list(entry.get("seen") or ())
        unique, marks = [], set()
        for name, song in self.texts(track):
            found = fingerprint(song)
            if found not in marks:
                marks.add(found)
                unique.append((found, name, song))
        allowed = [c for c in unique if c[0] not in blocked]
        again = False
        if not allowed and unique and blocked:
            self.choices.update(key, lambda entry: entry.pop("blocked", None))
            allowed, again = unique, True
        choice = next((c for c in allowed if c[0] not in seen and c[0] != mark), None)
        if choice is None:
            # every text was shown once: round again, from the one shown longest ago
            others = [c for c in allowed if c[0] != mark]
            choice = min(others, key=lambda c: seen.index(c[0]) if c[0] in seen else -1) if others else None
        if choice is None:
            if again and current is not None:  # the only text there is: the bans start over, it stays
                self.temporary.pop(key, None)
                self.keep(track, current)
                return tr("Другого текста не нашлось, остаётся этот")
            if action == "block" and mark:
                self.temporary.pop(key, None)
                self.cache.delete(key)
                return tr("Другого текста не нашлось, этот убран")
            return tr("Другого текста не нашлось")
        found, name, song = choice
        label = song.source or search.NAMES.get(name, name)
        self.api.log("%s: the listener asked for another text (%s): %s" % (track, action, label))
        label = tr(label)
        prefix = tr("Все тексты были запрещены, показываю снова. ") if again else ""
        if liked is not None:
            if found == fingerprint(liked):
                self.temporary.pop(key, None)
                return prefix + tr("Снова закреплённый текст: %s") % label
            self.temporary[key] = song
            self.temporary_of[key] = track
            return prefix + tr("Текст: %s. Закреплённый вернётся, когда закроешь текст") % label
        self.temporary.pop(key, None)
        self.choices.update(key, lambda entry: entry.__setitem__("picked", found))
        self.keep(track, song)
        return prefix + tr("Текст: %s") % label

    def has_choice(self, title, artist, duration=0):
        entry = self.choices.entry(Track(title, artist or "", duration).cache_key)
        return any(entry.get(name) for name in ("picked", "liked", "blocked", "offset"))

    def is_liked(self, title, artist, duration):
        """Whether the text shown now is the pinned one (a text asked for over it is not)."""
        key = Track(title, artist or "", duration).cache_key
        liked = self.choices.liked(key)
        temporary = self.temporary.get(key)
        return bool(liked) and (temporary is None or fingerprint(temporary) == liked)

    # -- the pane's settings

    def fx(self):
        try:
            values = json.loads(self.setting("fx") or "[]")
            return [float(v) for v in values] if isinstance(values, list) else []
        except (ValueError, TypeError):
            return []

    def configure_pane(self):
        from java import jarray, jfloat
        try:
            from .lyricfy_py.settings import FX_DEFAULTS, P_ALIGN
            values = list(self.fx())
            # the alignment is the player's own ("������������ ������" in its lyrics settings), one setting for both
            values += FX_DEFAULTS[len(values):]
            try:
                values[P_ALIGN] = float(int(self.api.plugin.get_setting("lyrics_align", 0)))
            except Exception:
                pass
            arr = jarray(jfloat)(values)
            self.pane.configure(arr)  # a short or empty array keeps the defaults
            try:
                self.backdrop.configure(arr)
            except Exception:
                pass
        except Exception as e:
            self.api.log("pane settings: %s" % e)
        self.apply_fonts()

    def apply_fonts(self, host=None):
        try:
            from .lyricfy_py import fonts
            arr = fonts.build_typeface_array(self.api)
        except Exception as e:
            self.api.log("fonts: %s" % e)
            arr = None
        morph_args = (None, None, None)
        try:
            from .lyricfy_py import fonts as _fonts_mod
            morph_args = _fonts_mod.build_font_morph_args(self.api)
        except Exception as e:
            self.api.log("fontMorph args: %s" % e)
        inactive_arr, active_paths_arr, weights_arr = morph_args
        if host is None:
            # Always update Pane.defaultCustomFonts + all currently attached LIVE panes,
            # even when the lyrics screen is closed while editing settings.
            try:
                self.pane.fonts(None, arr)
            except Exception as e:
                self.api.log("apply_fonts(global): %s" % e)
            try:
                self.pane.fontMorph(None, inactive_arr, active_paths_arr, weights_arr)
            except Exception as e:
                self.api.log("apply_fonts.fontMorph(global): %s" % e)
        hosts = []
        if host is not None:
            hosts.append(host)
        else:
            try:
                link = _state.get("link")
                view = link.view() if link is not None else None
                if view is not None:
                    hosts.append(view)
            except Exception:
                pass
            try:
                small = _state.get("small")
                if small is not None and small.host is not None:
                    hosts.append(small.host)
            except Exception:
                pass
            try:
                root = viewer_root()
                if root is not None:
                    hosts.append(root)
            except Exception:
                pass
        for h in hosts:
            try:
                self.pane.fonts(h, arr)
            except Exception as e:
                self.api.log("apply_fonts: %s" % e)
            try:
                self.pane.fontMorph(h, inactive_arr, active_paths_arr, weights_arr)
            except Exception as e:
                self.api.log("apply_fonts.fontMorph: %s" % e)


class PaneLink:
    """What the player calls from its LyricsView hooks (sculpt/lyrics_fx.py)."""

    def __init__(self, api, lyricfy):
        self.api = api
        self.lyricfy = lyricfy
        self.fields = {}
        self.save_at = 0.0
        self.extras = None  # 13.1: the words and backing lines given to the pane for them
        self.song_kept = None  # ((the playing song, the client's own text object), LyricFy's copy as a model.Song)
        self.lyrics = None  # the playing song's own text, what the save button writes
        self.shown = None  # the client's Lyrics on the screen now (the player's endless text holds more songs)
        self.saved = set()  # marks of the texts saved since the start: the line is not shown for them
        self.save_module = None  # the player's lyrics_save
        self.credits = {}  # (title, artist, duration) -> Unison's credit as HTML
        self.credited = (None, None, None)  # the playing song's query, its credit, the last song's credit
        self.extras_seq = 0  # monotonic counter cancelling stale async extras workers on AyuGram 13.1

    def settings_changed(self):
        """The player's settings changed (sculpt/plugin.py): its lyrics alignment is the pane's too."""
        self.lyricfy.configure_pane()

    def field(self, name):
        found = self.fields.get(name)
        if found is None:
            found = app_class(LYRICS_VIEW).getDeclaredField(name)
            found.setAccessible(True)
            self.fields[name] = found
        return found

    def pane(self):
        return self.lyricfy.pane

    def show(self, view):
        """After LyricsView.setLyrics: the pane takes the new lyrics, the client's lines go under it."""
        if not self.lyricfy.setting("pane"):
            self.hide(view)
            return
        lyrics = self.field("lyrics").get(view)
        if lyrics is None:
            self.hide(view)
            return
        credit_view = self.field("creditView").get(view)
        credit = str(credit_view.getText()) if credit_view is not None else ""
        from java import jclass
        utils = jclass("org.telegram.messenger.AndroidUtilities")
        # a Field, not lyrics.synced: Lyrics also has a static synced(...), which Chaquopy would find instead
        synced = bool(app_class("com.exteragram.messenger.player.lyrics.Lyrics").getField("synced").getBoolean(lyrics))
        size = float(utils.dp(SYNCED_TEXT_DP if synced else PLAIN_TEXT_DP))
        color = int(self.field("textColor").getInt(view))
        self.shown = lyrics
        if synced:
            self.send_extras(lyrics)
        self.offer_save(self.own_text(lyrics))
        self.pane().show(view, lyrics, credit, utils.bold(), size, color)
        self.lyricfy.apply_fonts(view)
        self.field("scrollView").get(view).setVisibility(4)  # INVISIBLE: laid out, not drawn, not touched
        self.lyricfy.bar.put(view, color, 6 + 36)  # a button higher: the player's visualizer lies over the lowest dp (BroNik 2026-12-13)
        follow_viewer(self.api, self.lyricfy, lyrics)
        self.send_credit(lyrics)
        self.lyricfy.prewarm_next()

    def prepare(self, lyrics, own):
        """Before go_on, off the UI thread: the playing song's words for the text it is about to get, as send_extras
        gives them. What go_on is to be given; None: it looks for them by itself."""
        kept = self.song_kept
        if kept is None or kept[0] != (_playing_query(), _identity_of(own)):
            return None
        song, matched = kept[1], None
        rich_mode = not legacy_lines()
        if song is not None and (not rich_mode or any(line.group or (line.voice or 0) >= 2 for line in song.lines)):
            client = self.client_lines(lyrics)
            matched = extras_for(song, client, own_part([text for _, text in client]), **({"meta_only": True} if rich_mode else {}))
            if matched is not None:
                self.pane().extras(lyrics, json.dumps(matched, ensure_ascii=False, separators=(",", ":")))
        return (None if rich_mode else matched,)

    def go_on(self, view, lyrics, ready=None):
        """The player's endless text got the next song's lines at its end or let the last song's go: only the pane takes
        it, here and on the full screen. False: it has to be shown as a new text is (P-256)."""
        if not self.lyricfy.setting("pane"):
            return False
        was, self.shown = self.shown, lyrics
        if ready is not None:
            self.extras_seq += 1  # a look at the disk for the text before is not for this one
            self.extras = ready[0]
        elif bool(app_class("com.exteragram.messenger.player.lyrics.Lyrics").getField("synced").getBoolean(lyrics)):
            self.send_extras(lyrics)
        if not bool(self.pane().goOn(view, lyrics)):
            self.shown = was
            return False
        viewer = _state.get("viewer")
        if viewer is not None and not viewer.get("closed") and not bool(self.pane().goOn(viewer["root"], lyrics)):
            follow_viewer(self.api, self.lyricfy, lyrics)
        return True

    def put_credit(self, credit):
        """The credit under the playing song's text, here and on the full screen; None: the client's own line."""
        query, _, past = self.credited
        self.credited = (query, credit, past)
        view, viewer = self.view(), _state.get("viewer")
        if view is not None:
            self.pane().credit(view, credit, past)
        if viewer is not None and not viewer.get("closed"):
            self.pane().credit(viewer["root"], credit, past)

    @staticmethod
    def source_line(own):
        """"Source: Musixmatch" under a song's text, in an endless one before the next song's name (BroNik 2026-12-22)."""
        name = tr("файл песни") if int(own.source) == SOURCE_FILE else str(own.provider or "").replace("LyricFy · ", "")
        return html.escape(tr("Источник текста: %s") % name) if name else None

    def send_credit(self, lyrics):
        """Where the playing song's text came from; Unison and who sent the text in there are links."""
        try:
            own, query = self.own_text(lyrics), _playing_query()
            if query != self.credited[0]:
                self.credited = (query, None, self.credited[1])
            if own is None or query is None:
                self.put_credit(None)
                return
            unison = "Unison" in str(own.provider or "")
            known = self.credits.get(query) if unison else None
            self.put_credit(known or self.source_line(own))
            if known is not None or not unison:
                return
            from android_utils import run_on_ui_thread

            def work():
                try:
                    text, whole = self.lyricfy.credit(*query)
                except Exception as e:
                    self.api.log("credit: %s" % e)
                    return

                def commit():
                    if self.lyricfy.closed:
                        return
                    if whole:
                        if len(self.credits) >= 128:
                            self.credits.clear()
                        self.credits[query] = text
                    if _same_java(self.shown, lyrics):
                        self.put_credit(text)

                run_on_ui_thread(commit)

            threading.Thread(target=work, name="lyricfy-credit", daemon=True).start()
        except Exception as e:
            self.api.log("credit: %s" % e)

    def client_lines(self, lyrics):
        """[(start ms, text)] of the client's lines, read in one call."""
        return [(int(at), text) for at, text in json.loads(str(self.pane().texts(lyrics)))]

    def ready(self):
        """The player stands open and still (sculpt/fold.py): the buttons over the lyrics are made ahead, hidden. Made
        with the first lyrics they were a good part of its hitch (P-195)."""
        view = self.view()
        if view is not None and self.lyricfy.setting("pane"):
            self.lyricfy.bar.ready(view, 6 + 36)
            self.saver()

    def own_text(self, lyrics):
        """The playing song's own text inside what the screen shows: the player's endless text holds the last and the
        next song too (players 0.93 on: lyrics_next.own_text); None when the song has no text of its own."""
        endless = getattr(self.api.plugin, "lyrics_next", None)
        own = getattr(endless, "own_text", None)
        try:
            return own(lyrics) if own is not None else lyrics
        except Exception as e:
            self.api.log("own text: %s" % e)
            return lyrics

    def offer_save(self, lyrics):
        """The save button over \u21bb \u2661 \u2296 (BroNik 2026-12-13; under the last line before): a tap asks for the
        form and the place first, as it did before (BroNik 2026-12-17), a long press writes the playing song's text as
        it is on the screen. For a song on the phone whose text did not come from its own file, with a player that can
        write them."""
        try:
            self.lyrics = lyrics
            offered = False
            saver = self.saver()
            query = _playing_query()
            path = _playing_file(Track(*query)) if saver is not None and query is not None and lyrics is not None else None
            if path and int(lyrics.source) != SOURCE_FILE and self.mark(path, lyrics) not in self.saved:
                offered = True
            self.lyricfy.bar.offer_save(offered, lambda: self.save(True), lambda: self.save(False))
        except Exception as e:
            self.api.log("save button: %s" % e)

    def divider_gone(self, view):
        """Whether the line between songs is out of sight above (the player's endless text asks)."""
        return bool(self.pane().dividerGone(view))

    @staticmethod
    def mark(path, lyrics):
        """A text of a song, to know it was saved already: its file, its length and its first lines."""
        lines = lyrics.lines
        count = int(lines.size())
        return path, count, tuple(str(lines.get(i).text or "") for i in range(min(count, 4)))

    def saver(self):
        try:
            module = self.save_module
            if module is None:  # kept: looking for it took 15 ms with every lyrics
                import importlib
                root = type(self.api.plugin).__module__.rpartition(".")[0]
                module = self.save_module = importlib.import_module(root + ".lyrics_save")
            return module if module.exporter(self.api.plugin) is not None else None
        except Exception:
            return None

    def save(self, ask):
        """The line under the lyrics: the text on the screen is written as it is (ask: the sheet with the form and the
        place first). Nothing is searched for: another text of the same song would be saved otherwise."""
        try:
            now = time.monotonic()
            if now - self.save_at < 1.5:
                return  # a second tap while the first is being written
            self.save_at = now
            saver = self.saver()
            player = self.api.player()
            query = _playing_query()
            lyrics = self.lyrics
            if saver is None or player is None or query is None or lyrics is None:
                return
            path = _playing_file(Track(*query))
            if path is None:
                return
            viewer = _state.get("viewer")
            if viewer is not None:
                viewer["dialog"].dismiss()  # the answer (and the sheet) show over the player, under the full screen
            if not hasattr(saver, "save_shown"):  # a player before 0.92: its own way, through LyricFy's copy
                from java import jclass
                message = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
                saver.open_save(player, message, path)
                return
            from android_utils import run_on_ui_thread
            mark = self.mark(path, lyrics)
            extras = self.extras if self.shown is not None and lyrics.equals(self.shown) else None
            over_liked = Track(*query).cache_key in self.lyricfy.temporary

            def saved():
                if len(self.saved) >= 256:
                    self.saved.clear()
                self.saved.add(mark)
                if over_liked:  # a text asked for over the pinned one: saved, it is the pinned one from now on
                    self.lyricfy.choose("like", *query)
                    self.lyricfy.bar.update_heart()
                self.offer_save(self.lyrics)

            def open_it(result):
                try:
                    if result is None:
                        self.api.log("save lyrics: no text on the screen")
                        return
                    (saver.choose_shown if ask else saver.save_shown)(player, path, result, query[:2], saved)
                except Exception as e:
                    self.api.log("save lyrics: %s" % e)

            def read():
                try:
                    result = saver.shown_text(lyrics, extras)
                    if result is not None:
                        provider = str(lyrics.provider or "")
                        result["source"] = provider.replace("LyricFy · ", "")
                        mine = provider.startswith("LyricFy")
                        result["service"] = _service(result["source"]) if mine else provider
                except Exception as e:
                    self.api.log("save lyrics: %s" % e)
                    return
                run_on_ui_thread(lambda: open_it(result))

            threading.Thread(target=read, name="lyricfy-save", daemon=True).start()
        except Exception as e:
            self.api.log("save lyrics: %s" % e)

    def send_extras(self, lyrics):
        """exteraGram 13.1 (AyuGram) keeps only a line's text and start: the words' timings, the second voice and the
        backing lines are taken from LyricFy's own copy of the song, matched line by line.
        On exteraGram 13.2 (rich lines), sends lightweight voice/group/end metadata only when the song actually uses
        ensemble/3rd+ voices (zero overhead on normal songs; leaves self.extras None so lyrics_save reads native lines).
        Uses pure-RAM fast path on the UI thread; disk reads and TTML parsing run off the UI thread (PERF-01)."""
        self.extras = None
        rich_mode = not legacy_lines()
        try:
            query = _playing_query()
            own = self.own_text(lyrics)
            stamp = (query, _identity_of(own))
            if rich_mode:
                song = self.song_kept[1] if (self.song_kept is not None and self.song_kept[0] == stamp) else (
                    self.lyricfy.song_ram(*query) if query is not None else None)
                if song is None or not any(line.group or (line.voice or 0) >= 2 for line in song.lines):
                    return
                client = self.client_lines(lyrics)
                part = own_part([text for _, text in client])
                matched = extras_for(song, client, part, meta_only=True)
                if matched is not None:
                    self.lyricfy.record("extras_match", "rich meta %d/%d" % (sum(1 for x in matched if x), len(matched)))
                    self.pane().extras(lyrics, json.dumps(matched, ensure_ascii=False, separators=(",", ":")))
                return
            client = self.client_lines(lyrics)
            part = own_part([text for _, text in client])
            hit = False
            song = None
            if self.song_kept is not None and self.song_kept[0] == stamp:
                song = self.song_kept[1]
                hit = True
            elif query is None:
                hit = True
            else:
                song = self.lyricfy.song_ram(*query)
                if song is not None:
                    hit = True
            self.extras_seq += 1
            seq = self.extras_seq
            if hit:
                self.song_kept = (stamp, song)
                json_text = None
                if song is not None:
                    matched = extras_for(song, client, part)
                    if matched is not None:
                        json_text = json.dumps(matched, ensure_ascii=False, separators=(",", ":"))
                        self.extras = matched
                        self.lyricfy.record("extras_match", "ram %d/%d" % (sum(1 for x in matched if x), len(matched)))
                self.pane().extras(lyrics, json_text)
                return
            self.pane().extras(lyrics, None)
            from android_utils import run_on_ui_thread

            def work():
                try:
                    loaded = self.lyricfy.song(*query, cache_only=True)
                    if loaded is not None:
                        self.lyricfy.give_tokens(loaded)
                    matched = extras_for(loaded, client, part) if loaded is not None else None
                    json_text = json.dumps(matched, ensure_ascii=False, separators=(",", ":")) if matched is not None else None
                except Exception as e:
                    self.api.log("extras async: %s" % e)
                    return

                def commit():
                    if self.lyricfy.closed or seq != self.extras_seq or not _same_java(self.shown, lyrics):
                        return
                    self.song_kept = (stamp, loaded)
                    self.extras = matched
                    if json_text is not None:
                        self.lyricfy.record("extras_match", "async %d/%d" % (sum(1 for x in matched if x), len(matched)))
                        self.pane().extras(lyrics, json_text)

                run_on_ui_thread(commit)

            # after the frame that shows the lyrics: beside it this thread held the UI thread for a third of a second
            run_on_ui_thread(threading.Thread(target=work, name="lyricfy-extras", daemon=True).start)
        except Exception as e:
            self.lyricfy.record("error", "extras: %s" % e)
            self.api.log("extras: %s" % e)

    def hide(self, view):
        self.pane().hide(view)
        self.lyricfy.bar.hide(view)
        scroll = self.field("scrollView").get(view)
        if int(self.field("state").getInt(view)) == STATE_READY:
            scroll.setVisibility(0)

    def view(self):
        player = self.api.player()
        effects = getattr(player, "effects", None) if player is not None else None
        return effects.view() if effects is not None else None

    def attach(self):
        try:
            view = self.view()
            if view is not None:
                self.lyricfy.record("pane_attach", "view=%d" % _identity_of(view))
                self.state(view)
        except Exception as e:
            self.lyricfy.record("error", "attach: %s" % e)
            self.api.log("attach: %s" % e)

    def detach(self):
        """The module goes: its pane leaves the player's lyrics screen, the client's lines come back."""
        try:
            view = self.view()
        except Exception:
            view = None
        if view is None:
            return
        self.lyricfy.record("pane_detach", "view=%d" % _identity_of(view))

        def run():
            try:
                self.pane().remove(view)
                self.lyricfy.bar.remove(view)
                if int(self.field("state").getInt(view)) == STATE_READY:
                    self.field("scrollView").get(view).setVisibility(0)
            except Exception as e:
                self.api.log("detach: %s" % e)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(run)

    def state(self, view):
        """After LyricsView.setState: loading, not found and the rest are the client's; ready lyrics the pane has not
        taken (the sheet opened on a song whose lyrics were already loaded) it takes now."""
        if int(self.field("state").getInt(view)) != STATE_READY:
            self.pane().hide(view)
            viewer_state(self, view)
        elif not self.showing(view) and self.field("lyrics").get(view) is not None:
            self.show(view)

    def showing(self, view):
        return bool(self.pane().showing(view))


class SmallPane(PaneLink):
    """The pane in the popup player's card (sculpt/popup.py): the same settings, words, voices and touches. The card
    gives the size of the letters (lyricfy.Pane.fit), the host is a FrameLayout of its own."""

    host = None

    def show(self, host, lyrics):
        """True when the pane shows the client's Lyrics on host; False: the card draws its own simple lines."""
        if not self.lyricfy.setting("pane"):
            self.hide(host)
            return False
        from java import jclass
        utils = jclass("org.telegram.messenger.AndroidUtilities")
        self.host, self.shown = host, lyrics
        if bool(app_class("com.exteragram.messenger.player.lyrics.Lyrics").getField("synced").getBoolean(lyrics)):
            self.send_extras(lyrics)
        self.pane().show(host, lyrics, "", utils.bold(), float(utils.dp(SYNCED_TEXT_DP)), WHITE)
        self.lyricfy.apply_fonts(host)
        return True

    def hide(self, host):
        self.shown = None
        self.pane().hide(host)

    def detach(self, delay=0):
        host, self.host, self.shown = self.host, None, None
        if host is None:
            return

        def run():
            try:
                self.pane().remove(host)
            except Exception as e:
                self.api.log("popup pane: %s" % e)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(run, delay)


BAN_WAIT = 4.0  # seconds the second press on ⊖ is waited for
GLYPH_NEXT, GLYPH_LIKE, GLYPH_LIKED, GLYPH_BLOCK, GLYPH_SHIFT = "\u21bb", "\u2661", "\u2665", "\u2296", "\u00b1"  # ↻ ♡ ♥ ⊖ ±
# The client's own outlined icons, one stroke weight (the heart is the player's like button): the glyphs above came
# from three different fonts and are only the fallback when an icon is missing.
ICON_NEXT, ICON_LIKE, ICON_LIKED, ICON_BLOCK = "msg_retry", "media_like", "media_like_active", "msg_block"
ICON_SHIFT = "msg_recent"
ICON_SAVE, GLYPH_SAVE = "msg_download", "\u2913"  # ⤓


def _playing_file(track):
    """The playing song's file on the phone when it is the song asked about (by its title), else None."""
    from java import jclass
    playing = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
    if playing is None or not playing.isMusic():
        return None
    try:
        query = jclass("com.exteragram.messenger.player.TrackQuery").forMessage(playing)
        title = str(query.title() or "") if query is not None else ""
    except Exception:
        title = ""
    title = title or str(playing.getMusicTitle() or "")
    if " ".join(title.lower().split()) != " ".join((track.title or "").lower().split()):
        return None
    owner = playing.messageOwner
    attach = str(owner.attachPath or "") if owner is not None else ""
    if attach and os.path.isfile(attach):
        return attach
    found = jclass("org.telegram.messenger.FileLoader").getInstance(playing.currentAccount).getPathToMessage(owner)
    return str(found.getAbsolutePath()) if found is not None and found.exists() else None


def _service(source):
    """The source when it is an online service; "" for the listener's own texts (a .lrc file, Saved Messages)."""
    return source if source in search.NAMES.values() else ""


def _file_of(plugin, track):
    """The song's file on the phone: the playing one, else the library's song with this very name, artist and length
    (the next song's text is looked for ahead); None without one."""
    path = _playing_file(track)
    if path is not None:
        return path
    name, artist = track.title.lower(), track.display_artist.lower()
    for one in list(getattr(getattr(plugin, "music", None), "tracks", None) or ()):
        if str(one.get("title") or "").strip().lower() == name and str(one.get("artist") or "").strip().lower() == artist \
                and abs(float(one.get("duration") or 0) - track.duration) <= 2 and os.path.isfile(one["path"]):
            return one["path"]
    return None


_legacy = []


def legacy_lines():
    """Whether the client's lyric lines have no words (exteraGram 13.1, AyuGram)."""
    if not _legacy:
        try:
            app_class("com.exteragram.messenger.player.lyrics.Lyrics$Line").getField("words")
            _legacy.append(False)
        except Exception:
            _legacy.append(True)
    return _legacy[0]


def _norm(text):
    """Letters and digits only: the client may put the punctuation of another copy into the lines (punctuate)."""
    return "".join(ch for ch in (text or "").casefold() if ch.isalnum())


def _place_words(song_text, words, target, end):
    """LyricFy's words of song_text as [start ms, end ms, from, to] in target; None when they cannot be found."""
    if not words:
        return []
    same = song_text == target
    placed = []
    cursor = 0
    for index, (start, stop, a, b) in enumerate(words):
        if start is None:
            continue
        if stop is None:
            stop = next((w[0] for w in words[index + 1:] if w[0] is not None), end)
        if same:
            at, to = a, b
        else:
            piece = song_text[a:b].strip()
            if not piece:
                continue
            at = target.find(piece, cursor)
            if at < 0:
                return None
            to = at + len(piece)
            cursor = to
        placed.append([int(round(start * 1000)), int(round(max(start, stop or start) * 1000)), int(at), int(to)])
    return placed


def _identity_of(obj):
    """A Java object's identity (a Python proxy is new on each read), 0 for None."""
    if obj is None:
        return 0
    from java import jclass
    return int(jclass("java.lang.System").identityHashCode(obj))


ENDLESS_DIVIDER = "⁣"  # the player's endless text (sculpt/lyrics_next.py): the line with the next song's name
ENDLESS_PAST = "⁢"  # a line of the song that went


def own_part(texts):
    """Indexes of the playing song's own lines among the client's: in the player's endless text they lie after the
    last song's lines and the line with this song's name, up to the next song's name; in a plain text, all."""
    start = 0
    if any(text.startswith(ENDLESS_PAST) for text in texts):
        start = next((i + 1 for i, text in enumerate(texts) if text.startswith(ENDLESS_DIVIDER)), len(texts))
    end = next((i for i in range(start, len(texts)) if texts[i].startswith(ENDLESS_DIVIDER)), len(texts))
    return range(start, end)


def extras_for(song, client, part=None, meta_only=False):
    """Per client line (start ms, text): [voice, words, backing text, backing words, end ms, group] or None; None when
    the client's lines are not this song's. part: the indexes of the song's own lines (own_part), the rest get None: in
    the player's endless text the other songs' lines outnumbered its own after a change and no line got its words.
    meta_only=True emits only voice/end/group (for exteraGram 13.2 rich lines that already carry words and backing)."""
    part = range(len(client)) if part is None else part
    mains = {}
    backing = {}
    last = None
    for line in song.lines:
        if line.time is None:
            continue
        if line.bg:
            if last is not None and id(last) not in backing:
                backing[id(last)] = line
            continue
        mains.setdefault(int(round(line.time * 100)), []).append(line)
        last = line
    result = []
    hits = 0
    for index, (start_ms, text) in enumerate(client):
        if index not in part:
            result.append(None)
            continue
        candidates = mains.get(int(round(start_ms / 10.0)), [])
        line = next((c for c in candidates if _norm(c.text) == _norm(text)), None)
        if line is None:
            result.append(None)
            continue
        hits += 1
        end = line.end if line.end is not None else line.time + 5.0
        end_ms = int(round(line.end * 1000)) if line.end is not None else None
        group_flag = 1 if line.group else 0
        if meta_only:
            result.append([int(line.voice or 0), [], None, [], end_ms, group_flag])
            continue
        words = _place_words(line.text, line.words, text, end) or []
        entry = [int(line.voice or 0), words, None, [], end_ms, group_flag]
        bg = backing.get(id(line))
        if bg is not None and bg.text.strip():
            bg_end = bg.end if bg.end is not None else end
            if bg.end is not None and (end_ms is None or int(round(bg.end * 1000)) > end_ms):
                entry[4] = int(round(bg.end * 1000))
            entry[2] = bg.text
            entry[3] = _place_words(bg.text, bg.words, bg.text, bg_end) or []
        result.append(entry)
    return result if hits >= max(1, len(part) // 2) else None


_icons = {}  # name -> resource id: the look-up by name is slow, and the heart asks for it with every lyrics


def _icon(context, name):
    if name not in _icons:
        try:
            _icons[name] = int(context.getResources().getIdentifier(name, "drawable", context.getPackageName()))
        except Exception:
            return 0
    return _icons[name]


def _playing_query():
    """(title, artist, seconds) of the playing song, as the player's lyrics search sees it; None without one."""
    from java import jclass
    playing = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
    if playing is None:
        return None
    query = jclass("com.exteragram.messenger.player.TrackQuery").forMessage(playing)
    if query is None:
        return None
    return str(query.title() or ""), str(query.artist() or ""), int(query.duration())


class ChoiceBar:
    """↻ ♡ ⊖ ± in the lyrics' bottom corner, over LyricFy's lines (the player's lyrics screen and the full-screen
    viewer): another text, keep this one, wrong text (LyricFy.choose), the song's own shift in time."""

    def __init__(self, api, lyricfy):
        self.api = api
        self.lyricfy = lyricfy
        self.bars = {}  # host's hashCode -> (host, bar, (heart, is icon), plate, [(button, is icon)])
        self.saves = {}  # host's hashCode -> (host, save button, its plate, is icon): just over the bar
        self.save_on = False
        self.save_tap = None
        self.save_hold = None
        self.busy = False
        self.armed = None  # (query, time) of a first press on ⊖: the second one within BAN_WAIT turns the text down

    def put(self, host, color, bottom_dp):
        try:
            key = _identity_of(host)
            entry = self.bars.get(key)
            if entry is None or not _same_java(entry[0], host):
                if entry is not None:
                    try:
                        entry[0].removeView(entry[1])
                    except Exception:
                        pass
                entry = self.bars[key] = self._make(host, bottom_dp)
            _, bar, heart, plate, buttons, _ = entry
            from java import jclass
            ColorUtils = jclass("androidx.core.graphics.ColorUtils")
            soft = ColorUtils.setAlphaComponent(int(color), 0xB4)
            self.bars[key] = (entry[0], bar, heart, plate, buttons, soft)
            mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
            for button, icon in buttons:
                if icon:
                    button.setColorFilter(soft, mode)
                else:
                    button.setTextColor(soft)
            plate.setColor(ColorUtils.setAlphaComponent(int(color), 0x1A))
            bar.setVisibility(0)
            bar.bringToFront()
            save = self.saves.get(key)
            if save is None or not _same_java(save[0], host):
                if save is not None:
                    try:
                        save[0].removeView(save[1])
                    except Exception:
                        pass
                save = self.saves[key] = self._make_save(host, bottom_dp)
            _, button, save_plate, icon = save
            if icon:
                button.setColorFilter(soft, mode)
            else:
                button.setTextColor(soft)
            save_plate.setColor(ColorUtils.setAlphaComponent(int(color), 0x1A))
            button.setVisibility(0 if self.save_on else 8)
            button.bringToFront()
            self.update_heart()
        except Exception as e:
            self.api.log("choice bar: %s" % e)

    def ready(self, host, bottom_dp):
        """The buttons made for host and left hidden until put()."""
        key = _identity_of(host)
        for entries, make in ((self.bars, self._make), (self.saves, self._make_save)):
            if key not in entries:
                entry = entries[key] = make(host, bottom_dp)
                entry[1].setVisibility(8)

    def _make(self, host, bottom_dp):
        from java import jclass
        from android_utils import OnClickListener
        context = host.getContext()
        utils = jclass("org.telegram.messenger.AndroidUtilities")
        bar = jclass("android.widget.LinearLayout")(context)
        bar.setOrientation(0)
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        plate.setCornerRadius(float(utils.dp(18)))
        bar.setBackground(plate)
        heart = None
        buttons = []
        for glyph, name, action, description in ((GLYPH_NEXT, ICON_NEXT, "next", "Другой текст"),
                                                 (GLYPH_LIKE, ICON_LIKE, "like", "Закрепить текст"),
                                                 (GLYPH_BLOCK, ICON_BLOCK, "block", "Не тот текст"),
                                                 (GLYPH_SHIFT, ICON_SHIFT, "shift", "Сдвиг текста")):
            icon = _icon(context, name)
            if icon:
                button = jclass("android.widget.ImageView")(context)
                button.setImageResource(icon)
                button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            else:
                button = jclass("android.widget.TextView")(context)
                button.setText(glyph)
                button.setTextSize(19.0)
                button.setGravity(17)
            buttons.append((button, bool(icon)))
            button.setContentDescription(tr(description))
            button.setOnClickListener(OnClickListener(lambda v, action=action: self.act(action, v)))
            ripple = jclass("org.telegram.ui.ActionBar.Theme").createSelectorDrawable(0x22FFFFFF, 1)
            button.setBackground(ripple)
            bar.addView(button, jclass("android.widget.LinearLayout$LayoutParams")(int(utils.dp(40)), int(utils.dp(36))))
            if action == "like":
                heart = (button, bool(icon))
        params = jclass("android.widget.FrameLayout$LayoutParams")(-2, -2)
        params.gravity = 0x50 | 0x800005  # BOTTOM | END
        params.bottomMargin = int(utils.dp(bottom_dp))
        params.setMarginEnd(int(utils.dp(10)))
        host.addView(bar, params)
        return host, bar, heart, plate, buttons, None

    def _make_save(self, host, bottom_dp):
        from java import jclass
        from android_utils import OnClickListener
        context = host.getContext()
        utils = jclass("org.telegram.messenger.AndroidUtilities")
        icon = _icon(context, ICON_SAVE)
        if icon:
            button = jclass("android.widget.ImageView")(context)
            button.setImageResource(icon)
            button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        else:
            button = jclass("android.widget.TextView")(context)
            button.setText(GLYPH_SAVE)
            button.setTextSize(19.0)
            button.setGravity(17)
        button.setContentDescription(tr("Сохранить этот текст в песню"))
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        plate.setCornerRadius(float(utils.dp(18)))
        ripple = jclass("org.telegram.ui.ActionBar.Theme").createSelectorDrawable(0x22FFFFFF, 1)
        button.setBackground(plate)
        button.setForeground(ripple)
        button.setOnClickListener(OnClickListener(lambda v: self.save_tap and self.save_tap()))
        button.setOnLongClickListener(_proxy_long_click(lambda *a: (self.save_hold() if self.save_hold is not None else None, True)[1]))
        params = jclass("android.widget.FrameLayout$LayoutParams")(int(utils.dp(40)), int(utils.dp(36)))
        params.gravity = 0x50 | 0x800005  # BOTTOM | END, right over the bar's last button
        params.bottomMargin = int(utils.dp(bottom_dp + 36 + 6))
        params.setMarginEnd(int(utils.dp(10)))
        button.setVisibility(8)
        host.addView(button, params)
        return host, button, plate, bool(icon)

    def offer_save(self, on, tap, hold):
        """The save button shows while the playing song's text can be written into it (PaneLink.offer_save)."""
        self.save_on, self.save_tap, self.save_hold = bool(on), tap, hold
        for host, button, _, _ in list(self.saves.values()):
            bar = self.bars.get(_identity_of(host))
            shown = bar is not None and bar[1].getVisibility() == 0
            button.setVisibility(0 if on and shown else 8)

    def views(self):
        """The bars shown now, for the player to fade while the lyrics are read."""
        shown = [entry[1] for entry in list(self.bars.values()) if entry[1].getVisibility() == 0]
        return shown + [entry[1] for entry in list(self.saves.values()) if entry[1].getVisibility() == 0]

    def update_heart(self):
        query = _playing_query()
        liked = bool(query) and self.lyricfy.is_liked(*query)
        mode = None
        for _, _, (heart, icon), _, _, soft in list(self.bars.values()):
            if icon:
                context = heart.getContext()
                heart.setImageResource((_icon(context, ICON_LIKED) if liked else 0) or _icon(context, ICON_LIKE))
                if soft is not None:  # PIT-24: re-apply color filter after swapping drawable resource
                    if mode is None:
                        from java import jclass
                        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
                    heart.setColorFilter(soft, mode)
            else:
                heart.setText(GLYPH_LIKED if liked else GLYPH_LIKE)
            heart.setContentDescription(tr("Текст закреплён") if liked else tr("Закрепить текст"))

    def act(self, action, view=None):
        query = _playing_query()
        if query is None:
            return
        if action == "shift":
            self.pick_shift(view, query)
            return
        if action == "like" and self.lyricfy.is_liked(*query):
            action = "unlike"
        if action == "block":
            # a small warning first (BroNik 2026-12-11): turned down, the text never shows for this song again
            if self.armed is None or self.armed[0] != query or time.time() - self.armed[1] > BAN_WAIT:
                self.armed = (query, time.time())
                self.toast(tr("Нажми \u2296 ещё раз: этот текст больше не будет показываться для песни"))
                return
            self.armed = None
        searching = action in ("next", "block")
        if searching:
            if self.busy:
                self.toast(tr("Уже ищу другой текст…"))
                return
            self.busy = True
            self.toast(tr("Ищу другой текст…"))
        from android_utils import run_on_ui_thread

        def work():
            try:
                text = self.lyricfy.choose(action, *query)
            except Exception as e:
                self.api.log("choose %s: %s" % (action, e))
                text = tr("Не вышло: %s") % e
            run_on_ui_thread(lambda: self.done(action, query, text))

        threading.Thread(target=work, name="lyricfy-choice", daemon=True).start()

    def pick_shift(self, view, query):
        """The song's own shift, in the player's sheet (players 0.70 on)."""
        try:
            import importlib
            root = type(self.api.plugin).__module__.rpartition(".")[0]
            sheets = importlib.import_module(root + ".sheets")
            current = self.lyricfy.song_offset(*query)
            common = float(self.lyricfy.setting("offset") or 0)
            note = tr("Секунды, только для этой песни: плюс — строки позже, минус — раньше. Кнопки двигают на шаг, "
                      "своё число — в поле. 0 — без сдвига. Сдвиг для всех песен — в настройках LyricFy")
            note += (tr(" (сейчас %s).") % shift_label(common)) if common else "."

            def done(typed):
                seconds = parse_shift(typed)
                if seconds is None:
                    self.toast(tr("Нужно число секунд, например -0,4 или 1,25"))
                    return
                threading.Thread(target=lambda: self.lyricfy.set_song_offset(query[0], query[1], query[2], seconds),
                                 name="lyricfy-shift", daemon=True).start()
                self.toast(tr("Сдвиг текста: %s") % shift_label(seconds).lower())

            extra = {}
            if "steps" in getattr(sheets.ask_text, "__code__", None).co_varnames:  # players before 0.76.9: the field alone
                extra["steps"] = shift_steps()
            sheets.ask_text(view.getContext(), tr("Сдвиг текста"), shift_value(current) or "0", tr("Готово"), done,
                            owner=getattr(self.api.plugin, "player", None), hint=tr("например -0,4 или 1,25"), text=note,
                            **extra)
        except Exception as e:
            self.api.log("shift: %s" % e)
            self.toast(tr("Не вышло: %s") % e)

    def done(self, action, query, text):
        if action in ("next", "block"):
            self.busy = False
            upgrade = getattr(self.api.plugin, "lyrics_upgrade", None)
            if upgrade is not None:
                upgrade.refresh(query[0], query[1])  # the player loads the song's lyrics again, LyricFy first
        self.update_heart()
        self.toast(text)

    def toast(self, text):
        try:
            from java import jclass
            from org.telegram.messenger import ApplicationLoader
            jclass("android.widget.Toast").makeText(ApplicationLoader.applicationContext, text, 0).show()
        except Exception as e:
            self.api.log("toast: %s" % e)

    def hide(self, host):
        key = _identity_of(host)
        for entries in (self.bars, self.saves):
            entry = entries.get(key)
            if entry is not None and _same_java(entry[0], host):
                entry[1].setVisibility(8)

    def remove(self, host):
        key = _identity_of(host)
        for entries in (self.bars, self.saves):
            entry = entries.pop(key, None)
            if entry is not None:
                try:
                    entry[0].removeView(entry[1])
                except Exception:
                    pass

    def remove_all(self):
        for entries in (self.bars, self.saves):
            for entry in list(entries.values()):
                try:
                    entry[0].removeView(entry[1])
                except Exception:
                    pass
        self.bars = {}
        self.saves = {}


VIEWER_TEXT_DP = SYNCED_TEXT_DP * 1.3
WHITE = 0xFFFFFFFF - 0x100000000
BLACK = 0xFF000000 - 0x100000000


def _close_viewer(lyricfy, viewer=None):
    """Idempotently releases every view, callback, bitmap reference and bar held by the full-screen viewer (LEAK-01)."""
    if viewer is None:
        viewer = _state.get("viewer")
    if viewer is None or viewer.get("closed"):
        return
    viewer["closed"] = True
    if lyricfy is not None:
        lyricfy.record("viewer_close")
    if _state.get("viewer") is viewer:
        _state.pop("viewer", None)
    fade = viewer.get("fade")
    if fade is not None:
        try:
            fade.stop()
        except Exception:
            pass
    note = viewer.get("note")
    if note is not None:
        try:
            note.animate().cancel()
        except Exception:
            pass
    close_btn = viewer.get("close")
    if close_btn is not None:
        try:
            close_btn.setOnClickListener(None)
        except Exception:
            pass
    cover = viewer.get("cover")
    if cover is not None:
        try:
            cover.setImageBitmap(None)  # PIT-20: detach only, never recycle()
        except Exception:
            pass
    viewer["bitmap"] = None
    root = viewer.get("root")
    if root is not None and lyricfy is not None:
        try:
            lyricfy.backdrop.remove(root)
        except Exception:
            pass
        try:
            lyricfy.pane.remove(root)
        except Exception:
            pass
        try:
            lyricfy.bar.remove(root)
        except Exception:
            pass


def _apply_immersive(dialog):
    """Hides status and navigation bars cleanly across API 26-35 with display cutout edge-to-edge."""
    try:
        from java import jclass
        window = dialog.getWindow()
        if window is None:
            return
        sdk = int(jclass("android.os.Build$VERSION").SDK_INT)
        if sdk >= 28:
            try:
                lp = window.getAttributes()
                lp.layoutInDisplayCutoutMode = 1  # LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                window.setAttributes(lp)
            except Exception:
                pass
        if sdk >= 30:
            try:
                window.setDecorFitsSystemWindows(False)
            except Exception:
                pass
            ctrl = window.getInsetsController()
            if ctrl is not None:
                ctrl.hide(int(jclass("android.view.WindowInsets$Type").systemBars()))
                ctrl.setSystemBarsBehavior(2)  # BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                return
        decor = window.getDecorView()
        if decor is not None:
            flags = 0x100 | 0x200 | 0x400 | 0x2 | 0x4 | 0x1000  # LAYOUT_* | HIDE_NAV | FULLSCREEN | IMMERSIVE_STICKY
            decor.setSystemUiVisibility(int(flags))
    except Exception:
        pass


def open_viewer(api, lyricfy):
    """"Свой экран": the lyrics of the player's lyrics screen, full screen over the song's cover (BackdropView
    handles 400 ms crossfade, 106% edge zoom, dim, vignette, and grain). It follows the player to the next song."""
    from java import jclass
    player = api.player()
    effects = getattr(player, "effects", None) if player is not None else None
    view = effects.view() if effects is not None else None
    link = _state.get("link") or PaneLink(api, lyricfy)
    lyrics = link.field("lyrics").get(view) if view is not None else None
    if lyrics is None:
        api.log("viewer: no lyrics on the player's screen")
        return
    old = _state.get("viewer")
    if old is not None:
        _close_viewer(lyricfy, old)
        try:
            old["dialog"].dismiss()
        except Exception:
            pass
    context = view.getContext()
    Dialog = jclass("android.app.Dialog")
    dialog = Dialog(context, jclass("android.R$style").Theme_Black_NoTitleBar_Fullscreen)
    root = jclass("android.widget.FrameLayout")(context)
    root.setBackgroundColor(BLACK)
    try:
        lyricfy.backdrop.attach(root)
    except Exception as e:
        api.log("backdrop attach: %s" % e)
    viewer = {"root": root, "dialog": dialog, "bitmap": None, "closed": False}
    _state["viewer"] = viewer
    _viewer_cover(effects, viewer, lyricfy=lyricfy)
    utils = jclass("org.telegram.messenger.AndroidUtilities")
    lyricfy.pane.show(root, lyrics, "", utils.bold(), float(utils.dp(VIEWER_TEXT_DP)), WHITE)
    lyricfy.apply_fonts(root)
    # the lines keep clear of the camera and the gesture bar; the backdrop covers the whole screen
    lyricfy.pane.inset(root, int(utils.dp(56)), int(utils.dp(40)))
    if _state.get("link") is not None:
        _state["link"].send_credit(lyrics)
    viewer["close"] = _close_button(root, dialog, utils)
    lyricfy.bar.put(root, WHITE, 44)
    fade = viewer["fade"] = ViewerFade(api, lyricfy, root, dialog)
    fade.front()
    dialog.setContentView(root)
    _sleep_player(player, view, dialog, lyricfy, viewer)
    dialog.show()
    _apply_immersive(dialog)
    fade.restart()
    lyricfy.record("viewer_open")


class ViewerFade:
    """The viewer's "×", save button and ↻ ♡ ⊖ fade after the player's immersive_delay (Settings -> Lyrics -> "Прятать
    кнопки над текстом"). A clear view on top of everything takes the first touch while they are hidden: it only brings
    them back, the line under the finger is not played. While they show, it lets every touch through."""

    FADE_MS = 260

    def __init__(self, api, lyricfy, root, dialog):
        from java import jclass
        self.api = api
        self.lyricfy = lyricfy
        self.root = root
        self.dialog = dialog
        self.hidden = False
        self.stopped = False

        def on_touch(*args):
            if self.stopped or len(args) < 2:
                return False
            try:
                return self.touch(args[1])
            except Exception as e:
                self.api.log("viewer fade: %s" % e)
                return False

        def on_hide(*args):
            if self.stopped:
                return
            try:
                self.hide()
            except Exception as e:
                self.api.log("viewer fade: %s" % e)

        self.timer = _proxy_runnable(on_hide)
        self.catcher = jclass("android.view.View")(root.getContext())
        self.listener = _proxy_touch(on_touch)
        self.catcher.setOnTouchListener(self.listener)
        root.addView(self.catcher, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))

    def stop(self):
        self.stopped = True
        try:
            self.root.removeCallbacks(self.timer)
        except Exception:
            pass
        try:
            self.catcher.setOnTouchListener(None)
        except Exception:
            pass
        for view in self.views():
            try:
                view.animate().cancel()
            except Exception:
                pass

    def delay(self):
        try:
            return int(self.api.plugin.get_setting("immersive_delay", 5))
        except Exception:
            return 5

    def views(self):
        viewer = _state.get("viewer") or {}
        found = [viewer.get("close")]
        key = _identity_of(self.root)
        for entries in (self.lyricfy.bar.bars, self.lyricfy.bar.saves):
            entry = entries.get(key)
            if entry is not None and _same_java(entry[0], self.root):
                found.append(entry[1])
        return [v for v in found if v is not None]

    def front(self):
        """Above the pane and the buttons, which are put in again with the next song."""
        if not self.stopped:
            self.catcher.bringToFront()

    def restart(self):
        if self.stopped:
            return
        self.root.removeCallbacks(self.timer)
        if self.hidden:
            self.show()
        if self.delay() > 0:
            self.root.postDelayed(self.timer, int(self.delay() * 1000))

    def hide(self):
        if self.stopped or not self.dialog.isShowing() or self.delay() <= 0:
            return
        self.hidden = True
        for view in self.views():
            view.animate().cancel()
            view.animate().alpha(0.0).setDuration(int(self.FADE_MS)).start()

    def show(self):
        if self.stopped:
            return
        self.hidden = False
        for view in self.views():
            view.animate().cancel()
            view.animate().alpha(1.0).setDuration(int(self.FADE_MS // 2)).start()

    def touch(self, event):
        if self.stopped:
            return False
        if not self.hidden:
            self.restart()  # a touch keeps the buttons up a while longer
            return False  # and goes on to the lines and the buttons
        if event.getActionMasked() == 0:
            self.restart()  # brings them back
        return True  # the whole touch only woke the buttons


def _sleep_player(player, view, dialog, lyricfy, viewer):
    """The player under the viewer stops drawing: its lyrics screen and its layer (the bars, the backdrop, every
    plugin's draw hook) went on at the screen's full rate behind the viewer, which covers all of it. They wake when
    the viewer closes."""
    was = int(view.getVisibility())
    view.setVisibility(4)  # INVISIBLE: the pane under it is not drawn, and its frames stop asking for more
    player.viewer_open = True

    def on_dismiss(*args):
        try:
            _close_viewer(lyricfy, viewer)
        except Exception:
            pass
        try:
            player.viewer_open = False
            if int(view.getVisibility()) == 4:
                view.setVisibility(was)
            player.layout.invalidate()
        except Exception:
            pass

    dialog.setOnDismissListener(_proxy_dismiss(on_dismiss))


def _close_button(root, dialog, utils):
    """A round "×" in the top corner: the viewer had only the back gesture to leave by."""
    from java import jclass
    context = root.getContext()
    resources = context.getResources()
    icon = 0
    for name in ("ic_close_white", "msg_close", "ic_ab_back"):
        icon = resources.getIdentifier(name, "drawable", context.getPackageName())
        if icon:
            break

    def on_close(*args):
        try:
            dialog.dismiss()
        except Exception:
            pass

    button = jclass("android.widget.ImageView")(context)
    if icon:
        button.setImageResource(icon)
    button.setColorFilter(WHITE)
    side = int(utils.dp(44))
    pad = int(utils.dp(10))
    button.setPadding(pad, pad, pad, pad)
    circle = jclass("android.graphics.drawable.GradientDrawable")()
    circle.setShape(1)  # OVAL
    circle.setColor(0x55000000)
    button.setBackground(circle)
    button.setContentDescription(tr("Закрыть"))
    button.setOnClickListener(_proxy_click(on_close))
    params = jclass("android.widget.FrameLayout$LayoutParams")(side, side)
    params.gravity = 0x30 | 0x800005  # TOP | END
    params.topMargin = int(utils.dp(10))
    params.setMarginEnd(int(utils.dp(12)))
    root.addView(button, params)
    return button


def viewer_root():
    """The open viewer's view, which shows the lyrics instead of the player's screen under it, or None."""
    viewer = _state.get("viewer")
    if viewer is None or not viewer["dialog"].isShowing():
        return None
    return viewer["root"]


def viewer_past(lyricfy, on):
    """The open viewer shows only the last song's lines (the playing song has no text of its own): a finger holds them,
    let go they go back to their place."""
    viewer = _state.get("viewer")
    if viewer is None or not viewer["dialog"].isShowing():
        return
    lyricfy.pane.past(viewer["root"], bool(on))


def viewer_busy(lyricfy):
    """A finger is on the open viewer's lines, or they go back to their place after it."""
    viewer = _state.get("viewer")
    if viewer is None or not viewer["dialog"].isShowing():
        return False
    return bool(lyricfy.pane.busy(viewer["root"]))


def viewer_leave(lyricfy, ms, rise):
    """The player's endless text lets the last song's lines drift away (the next song has no text): the open viewer's
    lines go the same way."""
    viewer = _state.get("viewer")
    if viewer is None or not viewer["dialog"].isShowing():
        return
    lyricfy.pane.leave(viewer["root"], int(ms), float(rise))


VIEWER_NOTE_MS = 600  # as the player's lyrics screen shows its state after the leaving lines


def viewer_state(link, view):
    """The player's lyrics screen shows the client's state instead of a text ("not found", loading): the open viewer
    drops the old lines too and says the same, softly; a spinner's wait shows nothing."""
    viewer = _state.get("viewer")
    if viewer is None or not viewer["dialog"].isShowing():
        return
    from java import jclass
    lines = []
    for name in ("emptyTitleView", "emptySubtitleView"):
        try:
            label = link.field(name).get(view)
        except Exception:
            label = None
        if label is not None and label.isShown() and str(label.getText() or "").strip():
            lines.append(str(label.getText()))
    root = viewer["root"]
    link.lyricfy.pane.quiet(root)  # the lines go, the backdrop the pane draws stays
    link.lyricfy.bar.hide(root)
    note = viewer.get("note")
    if note is None:
        utils = jclass("org.telegram.messenger.AndroidUtilities")
        note = jclass("android.widget.TextView")(root.getContext())
        note.setTextColor(WHITE)
        note.setTypeface(utils.bold())
        note.setTextSize(1, 20.0)
        note.setGravity(17)
        pad = int(utils.dp(32))
        note.setPadding(pad, 0, pad, 0)
        root.addView(note, jclass("android.widget.FrameLayout$LayoutParams")(-1, -2, 17))
        viewer["note"] = note
    note.animate().cancel()
    if not lines:
        note.setVisibility(8)
        return
    note.setText("\n".join(lines))
    note.setVisibility(0)
    note.bringToFront()  # over the pane, which a text brought to the front
    note.setAlpha(0.0)
    note.animate().alpha(1.0).setDuration(VIEWER_NOTE_MS).start()
    if viewer.get("close") is not None:
        viewer["close"].bringToFront()
    if viewer.get("fade") is not None:
        viewer["fade"].front()


def _viewer_cover(effects, expected=None, require_showing=False, lyricfy=None):
    viewer = _state.get("viewer")
    if viewer is None or viewer.get("closed") or effects is None:
        return
    if expected is not None and viewer is not expected:
        return
    if require_showing and not viewer["dialog"].isShowing():
        return
    try:
        effects.refresh_backdrop(force=True)
    except TypeError:
        effects.refresh_backdrop()  # a player from before the throttle
    except Exception:
        pass
    bitmap = getattr(effects, "backdrop", None)
    if not _same_java(bitmap, viewer["bitmap"]):
        viewer["bitmap"] = bitmap  # PIT-20: never call Bitmap.recycle(); drop/replace reference cleanly
        lf = lyricfy or _state.get("lyricfy")
        if lf is not None:
            try:
                lf.backdrop.setCover(viewer["root"], bitmap)
                return
            except Exception:
                pass
        cover = viewer.get("cover")
        if cover is not None:
            cover.setImageBitmap(bitmap)


def follow_viewer(api, lyricfy, lyrics):
    """New lyrics on the player's screen (the next song): the open viewer takes them, and the new cover a moment later."""
    viewer = _state.get("viewer")
    if viewer is None:
        return
    if viewer.get("closed") or not viewer["dialog"].isShowing():
        _close_viewer(lyricfy, viewer)
        return
    from java import jclass
    utils = jclass("org.telegram.messenger.AndroidUtilities")
    lyricfy.pane.show(viewer["root"], lyrics, "", utils.bold(), float(utils.dp(VIEWER_TEXT_DP)), WHITE)
    lyricfy.apply_fonts(viewer["root"])
    note = viewer.get("note")
    if note is not None:
        note.animate().cancel()
        note.setVisibility(8)
    if viewer.get("close") is not None:
        viewer["close"].bringToFront()  # above a pane put in again
    lyricfy.bar.put(viewer["root"], WHITE, 44)
    if viewer.get("fade") is not None:
        viewer["fade"].front()  # the touch catcher stays above everything
        viewer["fade"].restart()
    player = api.player()
    effects = getattr(player, "effects", None) if player is not None else None
    from android_utils import run_on_ui_thread
    for delay in (300, 1200):
        run_on_ui_thread(lambda v=viewer: _viewer_cover(effects, v, require_showing=True, lyricfy=lyricfy), delay=delay)
