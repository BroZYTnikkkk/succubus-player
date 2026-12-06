# LyricFy for Succubus Player: the module's entry. Rewritten from LyricFy 0.27 and its add-ons with the author's leave.

"""What LyricFy gives the player.

lyrics_source(title, artist, duration, cache_only=False): the lyrics for the player's own lyrics screen, before the
    client's search (sculpt/lyrics_more.py calls it on exteraGram's lyrics thread). Its cache (LyricFy 0.27's files),
    the user's lyrics files in Saved Messages, then seven services raced (lyricfy_py/search.py). A better text that
    turns up after a quick one (the late upgrade) goes to the cache and the player shows it again; a total miss is
    tried again in the background, in other forms of the name, for six minutes.
lyrics_pane: the lines drawn by lyricfy.Pane (the module's DEX) over the client's own, every frame in Java.
lyrics_viewer: the same pane full screen ("Свой экран").
settings:lyricfy: the module's own screen in Settings -> Модули (lyricfy_py/settings.py): effects on and off, search,
    text; lyrics_settings: the same page inside the lyrics settings, for players before 0.63.
"""

import json
import threading
import time

from .lyricfy_py import cache as cache_module, model, saved, search, voices
from .lyricfy_py.text import Track

JOIN = 8.0  # seconds a look-up waits for one already running for the same song
SYNCED_TEXT_DP = 22.0  # the client's own size for timed lines; the pane's "text size" multiplies it
PLAIN_TEXT_DP = 18.0
STATE_READY = 3
LYRICS_VIEW = "com.exteragram.messenger.player.ui.LyricsView"

DEFAULTS = {
    "order": ",".join(search.ORDER),
    "race_wait": 1.0,  # LyricFy waited 0; a second lets a text by words beat one by lines more often. Seconds to wait for a service higher in the order once something sure has come
    "server": True,
    "server_url": search.SERVER_URL,
    "saved": True,
    "retry": True,
    "public_copy": False,
    "pane": True,
    "brackets": True,  # MoreVoices: (bracketed) words become the line's backing vocals
    "same_time": False,  # MoreVoices: a line starting with the one before is its backing vocals
    "autosync": False,  # AutoSync: lyrics without timings stretched over the song
    "fx": "",  # the pane's settings, JSON list in lyricfy.Pane's order (empty: its defaults)
}

_state = {}


def app_class(name):
    """A class of the client (java.lang.Class), from the app's own class loader."""
    from java import jclass
    loader = jclass("org.telegram.messenger.ApplicationLoader").applicationContext.getClassLoader()
    return jclass("java.lang.Class").forName(name, True, loader)


def setup(api):
    lyricfy = LyricFy(api)
    _state["lyricfy"] = lyricfy
    api.provide("lyrics_source", lyricfy.find)
    link = _state["link"] = PaneLink(api, lyricfy)
    api.provide("lyrics_pane", link)
    api.provide("lyrics_viewer", lambda: open_viewer(api, lyricfy))
    try:
        from .lyricfy_py import settings
        build = lambda builder: settings.page(api, lyricfy, builder)  # noqa: E731
        api.provide("lyrics_settings", build)  # players before 0.63: inside the lyrics settings
        api.provide("settings:" + api.id, build)  # 0.63 on: the module's own screen (Api.settings)
    except Exception as e:
        api.log("settings: %s" % e)
    lyricfy.configure_pane()
    try:
        lyricfy.pane.method("remove")  # now: teardown runs after the host forgot the module's DEX
    except Exception as e:
        api.log("pane: %s" % e)
    if lyricfy.setting("saved"):
        saved.refresh(api.log)  # the files in Saved Messages listed now, in the background, not at the first song
    from android_utils import run_on_ui_thread
    run_on_ui_thread(link.attach)  # a lyrics screen already open (the module loaded or updated under it)


def teardown():
    lyricfy = _state.pop("lyricfy", None)
    if lyricfy is not None:
        lyricfy.closed = True
    link = _state.pop("link", None)
    if link is not None:
        link.detach()
    viewer = _state.pop("viewer", None)
    if viewer is not None:
        from android_utils import run_on_ui_thread
        run_on_ui_thread(viewer["dialog"].dismiss)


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
    }

    def __init__(self, api):
        self.api = api
        self.methods = {}

    def method(self, name):
        found = self.methods.get(name)
        if found is None:
            from java.lang import Float, Integer
            types = []
            for type_name in self.SIGNATURES[name]:
                if type_name == "float":
                    types.append(Float.TYPE)
                elif type_name == "int":
                    types.append(Integer.TYPE)
                elif type_name == "float[]":
                    types.append(app_class("[F"))
                else:
                    types.append(app_class(type_name))
            found = self.methods[name] = self.api.java_class("lyricfy.Pane").getMethod(name, *types)
        return found

    def __getattr__(self, name):
        if name not in self.SIGNATURES:
            raise AttributeError(name)
        from java.lang import Float, Integer

        def call(*args):
            boxed = []
            for type_name, value in zip(self.SIGNATURES[name], args):
                boxed.append(Float(float(value)) if type_name == "float" else
                             Integer(int(value)) if type_name == "int" else value)
            return self.method(name).invoke(None, *boxed)

        return call


class LyricFy:
    def __init__(self, api):
        self.api = api
        self.cache = cache_module.Cache(public_copy=lambda: bool(self.setting("public_copy")))
        self.running = {}  # cache key -> Event of a look-up in progress
        self.lock = threading.Lock()
        self.retry_epoch = 0
        self.closed = False
        self.pane = Pane(api)

    def setting(self, key):
        return self.api.get(key, DEFAULTS[key])

    def order(self):
        names = [n.strip() for n in str(self.setting("order") or "").split(",") if n.strip() in search.SERVICES]
        return list(dict.fromkeys(names + [n for n in search.ORDER if n not in names]))

    # -- the look-up

    def find(self, title, artist, duration, cache_only=False):
        """{"ttml", "plain", "source", "words", "synced"} or None. Blocks: call off the UI thread."""
        if not title or self.closed:
            return None
        track = Track(title, artist or "", duration)
        song = self.cache.get(track.cache_key)
        if song is None and not cache_only:
            song = self.look(track)
        if song is None or song.rank() == 0:
            return None
        try:
            song = voices.apply(song, bool(self.setting("brackets")), bool(self.setting("same_time")),
                                bool(self.setting("autosync")), track.duration)
        except Exception as e:
            self.api.log("voices: %s" % e)
        song.title = song.title or track.title
        song.artist = song.artist or track.display_artist
        return {"ttml": model.to_ttml(song), "plain": song.plain(), "source": "LyricFy · %s" % (song.source or "?"),
                "words": bool(song.words), "synced": bool(song.synced)}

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

    def _look(self, track):
        started = time.time()
        if self.setting("saved"):
            try:
                song = saved.find(track, self.api.log)
                if song is not None:
                    self.keep(track, song)
                    return song
            except Exception as e:
                self.api.log("saved messages: %s" % e)
        race = search.Race(track, self.order(), float(self.setting("race_wait") or 0),
                           str(self.setting("server_url") or ""), bool(self.setting("server")))
        found = race.run()
        if found is None:
            self.api.log("%s: nothing in %.1f s" % (track, time.time() - started))
            if self.setting("retry"):
                self.retry(track)
            return None
        name, song = found
        self.api.log("%s: %s, rank %d in %.1f s" % (track, song.source, song.rank(), time.time() - started))
        self.keep(track, song)
        if race.pending():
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
        """A better text from a service that was still looking when the first one was shown."""
        try:
            found = race.upgrade()
        except Exception as e:
            self.api.log("late upgrade: %s" % e)
            return
        if found is None or self.closed:
            return
        name, song = found
        self.api.log("%s: late upgrade to %s (rank %d)" % (track, song.source, song.rank()))
        self.keep(track, song)
        self.show_again(track)

    def show_again(self, track):
        upgrade = getattr(self.api.plugin, "lyrics_upgrade", None)
        if upgrade is not None:
            upgrade.refresh(track.title, track.display_artist)

    def retry(self, track):
        """After a total miss: the name in other forms, 5 s to 3 min apart. A new miss starts over."""
        self.retry_epoch += 1
        epoch = self.retry_epoch

        def run():
            variants = search.retry_variants(track)
            for attempt, delay in enumerate(search.RETRY_DELAYS):
                until = time.time() + delay
                while time.time() < until:
                    if epoch != self.retry_epoch or self.closed:
                        return
                    time.sleep(0.5)
                variant = variants[attempt % len(variants)]
                try:
                    found = search.Race(variant, self.order(), 0.0, str(self.setting("server_url") or ""),
                                        bool(self.setting("server"))).run()
                except Exception as e:
                    self.api.log("retry: %s" % e)
                    continue
                if found is not None:
                    self.api.log("%s: found on retry %d as %s" % (track, attempt + 1, variant))
                    self.keep(track, found[1])
                    self.show_again(track)
                    return

        threading.Thread(target=run, name="lyricfy-retry", daemon=True).start()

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
            values = self.fx()
            self.pane.configure(jarray(jfloat)(values))  # a short or empty array keeps the defaults
        except Exception as e:
            self.api.log("pane settings: %s" % e)


class PaneLink:
    """What the player calls from its LyricsView hooks (sculpt/lyrics_fx.py)."""

    def __init__(self, api, lyricfy):
        self.api = api
        self.lyricfy = lyricfy
        self.fields = {}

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
        self.pane().show(view, lyrics, credit, utils.bold(), size, int(self.field("textColor").getInt(view)))
        self.field("scrollView").get(view).setVisibility(4)  # INVISIBLE: laid out, not drawn, not touched
        follow_viewer(self.api, self.lyricfy, lyrics)

    def hide(self, view):
        self.pane().hide(view)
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
                self.state(view)
        except Exception as e:
            self.api.log("attach: %s" % e)

    def detach(self):
        """The module goes: its pane leaves the player's lyrics screen, the client's lines come back."""
        try:
            view = self.view()
        except Exception:
            view = None
        if view is None:
            return

        def run():
            try:
                self.pane().remove(view)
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
        elif not self.showing(view) and self.field("lyrics").get(view) is not None:
            self.show(view)

    def showing(self, view):
        return bool(self.pane().showing(view))


VIEWER_TEXT_DP = SYNCED_TEXT_DP * 1.3
WHITE = 0xFFFFFFFF - 0x100000000
BLACK = 0xFF000000 - 0x100000000


def open_viewer(api, lyricfy):
    """"Свой экран": the lyrics of the player's lyrics screen, full screen over the song's blurred cover (LFy
    VisualFeatures' backdrop: the pane darkens it, adds a vignette and grain). It follows the player to the next song."""
    from java import jclass
    player = api.player()
    effects = getattr(player, "effects", None) if player is not None else None
    view = effects.view() if effects is not None else None
    link = PaneLink(api, lyricfy)
    lyrics = link.field("lyrics").get(view) if view is not None else None
    if lyrics is None:
        api.log("viewer: no lyrics on the player's screen")
        return
    context = view.getContext()
    Dialog = jclass("android.app.Dialog")
    dialog = Dialog(context, jclass("android.R$style").Theme_Black_NoTitleBar_Fullscreen)
    root = jclass("android.widget.FrameLayout")(context)
    root.setBackgroundColor(BLACK)
    cover = jclass("android.widget.ImageView")(context)
    cover.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_CROP)
    root.addView(cover, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
    _state["viewer"] = {"root": root, "cover": cover, "dialog": dialog, "bitmap": None}
    _viewer_cover(effects)
    utils = jclass("org.telegram.messenger.AndroidUtilities")
    lyricfy.pane.show(root, lyrics, "", utils.bold(), float(utils.dp(VIEWER_TEXT_DP)), WHITE)
    # the lines keep clear of the camera and the gesture bar; the backdrop covers the whole screen
    lyricfy.pane.inset(root, int(utils.dp(56)), int(utils.dp(40)))
    dialog.setContentView(root)
    dialog.show()


def _viewer_cover(effects):
    viewer = _state.get("viewer")
    if viewer is None or effects is None:
        return
    try:
        effects.refresh_backdrop()
    except Exception:
        pass
    bitmap = getattr(effects, "backdrop", None)
    if bitmap is not None and bitmap is not viewer["bitmap"]:
        viewer["bitmap"] = bitmap
        viewer["cover"].setImageBitmap(bitmap)


def follow_viewer(api, lyricfy, lyrics):
    """New lyrics on the player's screen (the next song): the open viewer takes them, and the new cover a moment later."""
    viewer = _state.get("viewer")
    if viewer is None:
        return
    if not viewer["dialog"].isShowing():
        _state.pop("viewer", None)
        return
    from java import jclass
    utils = jclass("org.telegram.messenger.AndroidUtilities")
    lyricfy.pane.show(viewer["root"], lyrics, "", utils.bold(), float(utils.dp(VIEWER_TEXT_DP)), WHITE)
    player = api.player()
    effects = getattr(player, "effects", None) if player is not None else None
    from android_utils import run_on_ui_thread
    for delay in (300, 1200):
        run_on_ui_thread(lambda: _viewer_cover(effects), delay=delay)
