# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import time
import base64
import os
import re
import threading
import traceback
from queue import SimpleQueue

from android_utils import copy_to_clipboard, run_on_ui_thread
from java import jarray, jboolean, jclass, jint
from java.lang import Integer as JInteger
from ui.bulletin import BulletinHelper
from .i18n import tr


VERSION = "0.99.1-beta.16"


SHEET = "com.exteragram.messenger.player.MusicPlayerSheet"
LAYOUT = SHEET + "$PlayerLayout"
COVER = "com.exteragram.messenger.player.ui.PlayerCoverView"
CONTROLS = "com.exteragram.messenger.player.ui.PlayerControlsView"
SEGMENT_DRAWABLE = "com.exteragram.messenger.player.ui.ExpressiveStateDrawable"
COLORS = "com.exteragram.messenger.player.PlayerColors"
CONFIG = "com.exteragram.messenger.ExteraConfig"
SETTINGS_SHEET = "com.exteragram.messenger.player.ui.PlayerSettingsSheet"
RHYTHM_TAP = "com.exteragram.messenger.player.rhythm.RhythmTap"
RHYTHM_ANALYZER = "com.exteragram.messenger.player.rhythm.RhythmAnalyzer"

# Names that differ between client versions, newest first. 13.2 (exteraGram 13.2.2) renamed the Canvas background
# when it added Yandex Canvas; 13.1 (AyuGram 13.1.1, the older exteraGram) still has the Spotify-only names.
CANVAS_BACKGROUNDS = ("com.exteragram.messenger.player.ui.CanvasBackground",
                      "com.exteragram.messenger.player.ui.SpotifyCanvasBackground")
CANVAS_FIELDS = ("canvasBackground", "spotifyCanvas")  # MusicPlayerSheet's field holding that background
CANVAS_CHANGED = ("onCanvasChanged", "onSpotifyCanvasChanged")  # PlayerSettingsSheet.Delegate
SLIDER_HELPERS = ("com.exteragram.messenger.utils.ui.material.MaterialSliderUiHelper",
                  "com.exteragram.messenger.utils.ui.MaterialSliderUiHelper")

RADIUS_LABELS = [tr("Нет"), "8 dp", "16 dp", "28 dp"]
RADIUS_VALUES = [0.0, 8.0, 16.0, 28.0]

MARGIN = 24.0  # side gutters of the whole player
BUTTON = 40.0  # every button in the icon row and beside the transport
STEP = 48.0  # distance between buttons of the icon row, narrower when 7 of them do not fit
TIME_WIDTH = 48.0  # time labels beside the seek bar
TITLE_H = 28.0
ARTIST_OFFSET = 28.0
ALBUM_OFFSET = 54.0
ALBUM_H = 22.0
TEXT_BLOCK = ALBUM_OFFSET + ALBUM_H
TRANSPORT_H = 72.0  # PlayerControlsView.getHeightDp()
SEEK_H = 68.0  # WavySeekBar draws its line 52 dp from the top, the rest is room for the drag bubble
SEEK_LINE = 52.0
# The progress line's looks ("seek_style"): -1 the design's own, 0 / 1 exteraGram's wave / flat line, 2 and on
# sculpt.SeekLine's styles (its number is the value less one). Labels are tr() keys.
SEEK_BY_DESIGN = -1
SEEK_COMET = 7
SEEK_STYLES = ("По дизайну", "Волна", "Ровная линия", "Тонкая с точкой", "Капсула", "Бусины", "Штрихи", "Пульс",
               "Комета", "Обложка на ползунке", "Время на ползунке", "Столбики", "Волна One UI")
SEEK_VALUES = tuple(range(-1, len(SEEK_STYLES) - 1))
SEEK_ONE_UI = 11
# The play button's looks ("play_style"): sculpt.PlayLook's numbers, in the order the menu lists them. Labels are tr() keys.
PLAY_BY_DESIGN = 0
PLAY_STYLES = (("По дизайну", 0), ("Круг", 2), ("Мягкий квадрат", 3), ("Кубик", 4), ("Таблетка", 5), ("Морф", 11),
               ("Пульт", 12), ("Цветок", 6), ("Солнце", 13), ("Клевер", 14), ("Орбита", 7), ("Стекло", 8), ("Неон", 9),
               ("Только значок", 10), ("Как в exteraGram", 1))
PLAY_TURNING = (6, 13, 14, 7, 8, 9)  # the looks that move by themselves; the rest only bounce on the beats
PLAY_MOTION, PLAY_BEATS, PLAY_GLOW = 1, 2, 4  # sculpt.PlayLook.set's options
# "Волна One UI" is drawn as one of Samsung's versions ("oneui_wave"); 0.76.2-0.76.3 kept two of them as own styles
ONE_UI_WAVES = ("One UI 6", "One UI 7", "One UI 8.5", "One UI 9")
ONE_UI_LATEST = 3
SEEK_OLD_ONE_UI = {12: 2, 13: 3}
# a design's own line, not in the list (12 and 13 are taken by the old One UI values above): sculpt.SeekLine.APPLE
SEEK_APPLE = 12
PANEL_H = 56.0
LYRICS_SHIFT = 62.0  # how far the title drops with the lyrics open, into the place of the icon row
# the bottom panel, left to right; ⋮ is the player's own button and takes the last slot
PANEL_TABS = (
    (tr("Очередь"), ("player_new_queue",)),
    (tr("Плеер"), ("su_player", "msg_played", "tab_music")),
    (tr("Медиатека"), ("msg_folders", "msg2_folder")),
    (tr("Главная"), ("sculpt_house", "filter_home", "msg_search")),  # sculpt_house: icons.py
    (tr("Плейлисты"), ("su_playlists", "msg_list", "files_music")),
    (tr("Модули"), ("msg_plugins", "msg_bots")),
    (tr("Настройки"), ("msg_settings",)),
    (tr("Загрузки"), ("menu_download_round", "msg_download")),  # with the module mornye_search only, beside Settings
)
PANEL_QUEUE = 0  # the player's own queue mode, moved here from the icon row
PANEL_ACTIVE = 1  # the player tab; an opening starts on the tab that was open last (BroNik 2026-12-09)
PANEL_LIBRARY = 2
PANEL_SEARCH = 3  # Home, in the middle of the panel and filled with the accent: the search, the recent songs (home_ui)
PANEL_PLAYLISTS = 4
PANEL_MORNYE = 5  # Modules (P-38): each module's menu (mornye_search: downloads, services); a count of downloads on its icon
PANEL_SETTINGS = 6  # the gear in the panel's last place, where the player's ⋯ was; the ⋯ is beside the title now
PANEL_DOWNLOADS = 7  # the module mornye_search's downloads; it takes the panel slot of Playlists (still in the library)
PANEL_STACKS = (PANEL_LIBRARY, PANEL_SEARCH, PANEL_PLAYLISTS, PANEL_MORNYE, PANEL_SETTINGS, PANEL_DOWNLOADS)  # tabs that are a stack of screens
DEFAULT_ORDER = (PANEL_QUEUE, PANEL_ACTIVE, PANEL_LIBRARY, PANEL_SEARCH, PANEL_PLAYLISTS, PANEL_MORNYE, PANEL_DOWNLOADS,
                 PANEL_SETTINGS)
DOCK_DOWNLOADS = "dock_downloads"  # set once the owner stored an order that knows the Downloads tab
NO_PLAYER_TAB = "no_player_tab"
NO_PLAYER_TAB_DEFAULT = False  # the one place that says what the mode is until the owner chose
FOLD_MODULES = "fold_modules"  # without the Player button: the owner wants Modules in the panel beside Downloads too
PANEL_REQUIRED = (PANEL_ACTIVE, PANEL_SETTINGS)  # the way back to the player and to this very choice stay in the panel


def has_downloads(plugin):
    """Whether the module mornye_search is there with its Downloads screen."""
    modules = getattr(plugin, "modules", None)
    try:
        return modules is not None and modules.get("downloads_root") is not None
    except Exception:
        return False


def tab_available(plugin, index):
    """Downloads only with the module mornye_search; Playlists then leave the panel for it (they stay in the library)."""
    if index == PANEL_DOWNLOADS:
        return has_downloads(plugin)
    if index == PANEL_PLAYLISTS:
        return not has_downloads(plugin)
    if index == PANEL_MORNYE:
        return not modules_give_way(plugin)
    return True


def modules_give_way(plugin):
    """Without the Player button Downloads, while it is in the panel, stands for Modules (BroNik 2026-12-18): five tabs,
    Home in the middle; the modules' menus are in Settings -> Modules then."""
    return (no_player_tab(plugin) and has_downloads(plugin) and PANEL_DOWNLOADS in saved_order(plugin)
            and not plugin.get_setting(FOLD_MODULES, False))


def no_player_tab(plugin):
    """The mode without the Player button (fold.py, P-138)."""
    return bool(plugin.get_setting(NO_PLAYER_TAB, NO_PLAYER_TAB_DEFAULT))


def main_tab(plugin):
    """The main button: the tab on the accent pill in the middle of the panel (setting dock_main), Home unless the
    owner picked another; Settings is never it. None in the mode without the Player button: no tab stands out."""
    if no_player_tab(plugin):
        return None
    try:
        index = int(plugin.get_setting("dock_main", PANEL_SEARCH))
    except (TypeError, ValueError):
        index = PANEL_SEARCH
    if not 0 <= index < len(PANEL_TABS) or index == PANEL_SETTINGS or not tab_available(plugin, index):
        return PANEL_SEARCH
    return index


def dock_order(plugin, saved=False):
    """The tabs the bottom panel shows, left to right (setting dock_tabs: "1,0,2"); hidden ones are left out, and
    without the Player button the player and the Queue too: they open across the whole screen (fold.py).
    The required ones come back if a saved order lost them, at their usual place; the main button (main_tab) is
    always shown and always in the middle, the others keep their order around it.
    saved: the order as stored, with the tabs of modules that are not there now (written back by the settings)."""
    order = saved_order(plugin)
    main = main_tab(plugin)
    if main is not None and main not in order:
        order.append(main)
    if saved:
        return order
    rest = [index for index in order if tab_available(plugin, index) and index != main]
    if main is None:
        return [index for index in rest if index not in (PANEL_ACTIVE, PANEL_QUEUE)]
    rest.insert((len(rest) + 1) // 2, main)
    return rest


def saved_order(plugin):
    raw = plugin.get_setting("dock_tabs", None)
    order = []
    if raw:
        for part in str(raw).split(","):
            try:
                index = int(part)
            except ValueError:
                continue
            if 0 <= index < len(PANEL_TABS) and index not in order:
                order.append(index)
    if not order:
        return list(DEFAULT_ORDER)
    if PANEL_DOWNLOADS not in order and not plugin.get_setting(DOCK_DOWNLOADS, False):
        # an order stored before the Downloads tab: it comes right before Settings
        at = order.index(PANEL_SETTINGS) if PANEL_SETTINGS in order else len(order)
        order.insert(at, PANEL_DOWNLOADS)
    for index in PANEL_REQUIRED:
        if index not in order:
            order.insert(min(index, len(order)), index)
    return order
SEARCH_HISTORY = 8  # recent download searches kept on the Search tab
ID_OPEN_SETTINGS = 9110  # the link from exteraGram's player settings sheet to this plugin's settings
MODE_PLAYER, MODE_LYRICS, MODE_QUEUE = 0, 1, 2  # MusicPlayerSheet.mode
QUEUES_MAX = 10  # queues kept at once; the oldest goes first
CHAT_QUEUES_MAX = 5  # chats' queues, kept apart: they push out only each other (BroNik 2026-12-15)
# The tabs lie over the player's own animated glow (RhythmBackground): the player's background color at this
# alpha (of 255) under them keeps their text readable and lets the glow and its rhythm show through.
TAB_SCRIM = 150
HEADER_H = 56.0  # the player's own header, same as PlayerLayout's

ID_VIS_TOP, ID_VIS_BOTTOM, ID_FLAT_SEEK = 9101, 9102, 9103
ID_VIS_STYLE, ID_VIS_HEIGHT, ID_VIS_DENSITY, ID_VIS_COLORS, ID_COVER_RADIUS = 9104, 9105, 9106, 9107, 9108
CHECKS = {ID_VIS_TOP: "vis_top", ID_VIS_BOTTOM: "vis_bottom", ID_FLAT_SEEK: "flat_seek"}
VIS_HEIGHTS = [tr("Низкий"), tr("Средний"), tr("Высокий")]
VIS_HEIGHT_DP = [40.0, 64.0, 88.0]
VIS_DENSITIES = [tr("Редкие"), tr("Обычные"), tr("Частые")]
VIS_BARS = [32, 48, 64]
VIS_COLORS = [tr("Три слоя"), tr("Плавный"), tr("Один цвет")]
VIS_MIN_CHROMA = 0.09  # below this a color reads as gray
VIS_MIN_HUE = 0.07  # hues closer than this (25 degrees) read as one color
VIS_DARKER = 0.22  # the back layer of a cover with a single color
VIS_HUE_BINS = 36  # 10 degrees each
VIS_FAR_BINS = 4  # the second color is at least this far in hue from the first
VIS_MIN_SHARE = 0.03  # of the whole cover: less than this is a detail, not a color of the cover
VIS_SAMPLE = 48  # the cover is read at this size
VIS_GRAY = -8355712  # 0xFF808080, what Score returns for a cover with no color
VIS_COVER_CHECK = 0.25  # seconds between checks that the cover on screen changed
VIS_PALE_LIGHT = 0.88  # the front layer goes halfway to this lightness
# Three bars laid over each other, front first. Each has its own length, so the colors keep walking inside a bar:
# bands shifted sideways, rise and fall per second, share of the height, wobble depth, its speed and phase per bar.
VIS_LAYERS = (
    (0.0, 28.0, 12.0, 0.8, 0.0, 0.0, 0.0),
    (2.0, 18.0, 6.0, 1.0, 0.35, 2.6, 0.55),
    (-2.0, 11.0, 4.0, 1.0, 0.35, 3.7, -0.8),
)
VIS_CORNER = 0.3  # corner radius as a share of the bar width: more than this turns narrow bars into capsules
VIS_BUILD_SECONDS = 0.024
BAR_RADIUS = 3.0  # corners of the square style
VIS_STYLES = [tr("Квадратные"), tr("Скруглённые")]
VIS_WIDTHS = [0.62, 0.55]  # share of a bar's slot
BANDS = 24  # RhythmAnalyzer.bandLevel

MEDIA_CONTROLLER = "org.telegram.messenger.MediaController"
MESSAGE_OBJECT = "org.telegram.messenger.MessageObject"
PLAYER_COVERS = "com.exteragram.messenger.player.PlayerCovers"
UNKNOWN_ARTIST = tr("Неизвестный исполнитель")
# Android names a file with no album tag after its folder: these names say nothing about an album
GENERIC_FOLDERS = {"music", "download", "downloads", "audio", "telegram", "telegram audio", "0", "bluetooth", "recordings", "mornye"}
FEAT = re.compile(r"\s*[(\[]\s*(feat\.?|ft\.?|featuring|при уч\.?)\s[^)\]]*[)\]]|\s+(feat\.?|ft\.?|featuring)\s.*$", re.I)
SINGLE = re.compile(r"\s*(?:[-–—]\s*|[(\[]\s*)(?:single|ep|сингл)\s*[)\]]?\s*$", re.I)


def album_repeats(title, album):
    """Whether the album only says the song's name again, as a single's does: "Song - Single", "Song" for "Song (feat. X)"."""
    def bare(text):
        text = SINGLE.sub("", FEAT.sub("", str(text or ""))).casefold()
        return re.sub(r"[\W_]+", "", text) or text.strip()
    return bool(album) and bare(title) == bare(album)


ARTIST_SEP = re.compile(r"\s*(?:,|;|&|\s/\s|\s\+\s|\s(?:feat\.?|ft\.?|featuring|vs\.?|x)\s)\s*", re.I)
NO_TRACK_NUMBER = 1 << 30
COVER_SIZE = 640  # px of a cached cover
BIG_COVER_SIZE = 1080  # px of the player's big cover: as sharp as a Full HD screen shows it, never a 4K decode
FULL_COVER_MAX = 4096  # px: the playing song's cover as the file has it (4K too); a bigger one is halved to stay drawable
BIG_COVERS_KEPT = 40  # big covers kept on disk: the playing song, its neighbors, the last ones played
TILE_SIZE = 112  # dp of a cover in a row that scrolls sideways
TILE_RADIUS = 12
PREVIEW_MAX = 20  # covers in such a row
TILES_AT_ONCE = 4  # new cover tiles made in one frame (a screenful); the rest of a row follows on the next frames
TILES_LATER = 2  # and in each of the later frames
BATCH_WAIT_MS = 350  # the first of those later batches: after the sheet has opened
THUMB_AREA = 28  # dp the slider at the list's edge catches a finger in
THUMB_H = 48
THUMB_MIN_ROWS = 30  # a shorter list has no need for a slider
GROUP_COVER_TRIES = 8  # songs of a group looked at for its picture
HISTORY_MAX = 100
QUEUE_MAX = 5000
# MessageObject's own constructor costs about 2 ms a song: the first ones start the music, the rest follow in parts
QUEUE_HEAD = 30
QUEUE_CHUNK = 200
LISTEN_SECONDS = 30.0
LISTEN_TICK_MS = 5000
COLORS_SECONDS = 0.15
COVERS_DELIVERY_MS = 120
PERMISSION_REQUEST = 4731
PERMISSION_POLLS = 240  # half-second looks at whether the answer came


_hands = {}  # a standing thread's name -> the SimpleQueue its jobs come from
_hands_lock = threading.Lock()


def run_on_work(action, name="sculptWork"):
    """action on a background thread of the plugin's own, in order. exteraGram's shared plugins queue is held up for
    seconds at a time by other plugins: the library, the queues and the saves wait for nobody there.

    The thread stands and takes its jobs from a Python queue, so handing one over calls no Java: a DispatchQueue's
    postRunnable held the UI thread for 26-39 ms next to a busy plugin, a new thread for 16, this for 0.1 (P-246).
    It has no Looper: what makes a Handler there has to name the main one."""
    jobs = _hands.get(name)
    if jobs is None:
        jobs = _hand(name)
        if jobs is None:
            action()  # the offline checks have no threads: the job runs at once, as their fake plugins queue does
            return
    jobs.put(action)


def _hand(name):
    with _hands_lock:
        if name in _hands:
            return _hands[name]
        from java import dynamic_proxy
        jobs = SimpleQueue()

        class Hand(dynamic_proxy(jclass("java.lang.Runnable"))):
            def run(self):
                while True:
                    job = jobs.get()
                    if job is None:
                        return
                    try:
                        job()
                    except Exception as e:
                        _log("%s: %s" % (name, e))
                    job = None  # not kept until the next one comes: it may hold a closed player

        thread = jclass("java.lang.Thread")(Hand(), name)
        if "mock" in type(thread).__module__:
            return None
        thread.start()
        _hands[name] = jobs
        return jobs


def stop_work():
    """After what waits in them (the last saves), the threads end."""
    with _hands_lock:
        for jobs in _hands.values():
            jobs.put(None)
        _hands.clear()


_log_file = {"path": None}
LOG_FILE_MAX = 256 * 1024


def _log(text):
    try:
        jclass("android.util.Log").i("SculptPlayer", str(text))
    except Exception:
        pass
    # also in the app's own files on the shared storage: the phone's logcat is flooded by other apps and forgets
    # these lines within minutes, this file keeps them for a look over adb
    try:
        path = _log_file["path"]
        if path is None:
            folder = _ctx().getExternalFilesDir(None)
            if folder is None:
                return
            path = _log_file["path"] = os.path.join(str(folder.getAbsolutePath()), "sculpt_log.txt")
        if os.path.exists(path) and os.path.getsize(path) > LOG_FILE_MAX:
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%m-%d %H:%M:%S"), text))
    except Exception:
        pass


def _show_error(msg, exc):
    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    _log(msg + "\n" + trace)
    try:
        BulletinHelper.show_with_button(
            msg,
            jclass("org.telegram.messenger.R").raw.error,
            "Copy",
            on_click=lambda: copy_to_clipboard(trace),
        )
    except Exception:
        pass


def _ctx():
    return jclass("org.telegram.messenger.ApplicationLoader").applicationContext


def _java_class(name):
    return jclass("java.lang.Class").forName(name, True, _ctx().getClassLoader())


def profile_order(controller):
    """True while MediaController plays a profile's music in its own order (shuffle off).

    A chat's list is kept oldest first and walked towards index 0 (towards the end with "reversed order"); a profile's
    music (currentSavedMusicList) is kept top to bottom and walked the other way (Telegram's isPlaylistOrderReversed).
    Where the next song is: index + 1 when SharedConfig.playOrderReversed != profile_order(controller)."""
    try:
        if jclass("org.telegram.messenger.SharedConfig").shuffleMusic:
            return False
        return controller.currentSavedMusicList is not None
    except Exception:
        return False


def first_class(names):
    """The first of names (newest client first) that this client has; ClassNotFoundException when none."""
    error = None
    for name in names:
        try:
            return _java_class(name)
        except Exception as e:
            error = e
    raise error


PLUGIN_ID = "succubus_player"
OLD_PLUGIN_ID = "sculpt_player"  # the id before the rename to Succubus Player (0.56)
DEX_ASSET = "sculpt.dex"
_dex = {"loader": None, "failed": False, "methods": {}}


def _asset_paths(name):
    """Where the Elyx asset API says a file is, then the folder the plugin is unpacked to."""
    paths = []
    try:
        from elyx import assets
        for key in (name.rsplit(".", 1)[0], name):
            try:
                asset = assets[key]
            except Exception:
                asset = getattr(assets, key, None)
            if asset is None:
                continue
            for attr in ("path_str", "path", "file"):
                try:
                    value = getattr(asset, attr, None)
                    value = value() if callable(value) else value
                    if value:
                        paths.append(str(value))
                except Exception:
                    pass
    except Exception as e:
        _log("elyx assets: %s" % e)
    try:
        files = str(_ctx().getFilesDir().getAbsolutePath())
        paths.append(os.path.join(files, "plugins", "ElyxPlugins", PLUGIN_ID, "assets", name))
    except Exception:
        pass
    return paths


def _dex_loader():
    for path in _asset_paths(DEX_ASSET):
        if os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read()
            # some asset pipelines keep text only, so the DEX may arrive base64 encoded
            if data[:4] != b"dex\n":
                data = base64.b64decode(data)
            buffer = jclass("java.nio.ByteBuffer").wrap(data)
            return jclass("dalvik.system.InMemoryDexClassLoader")(buffer, _ctx().getClassLoader())
    raise RuntimeError("%s not found" % DEX_ASSET)


def sculpt_method(class_name, name):
    """A static method of this plugin's own Java code in assets/sculpt.dex.

    None when the DEX cannot be loaded: every caller keeps its Python way, so a broken asset slows the
    plugin down instead of breaking it.
    """
    key = (class_name, name)
    method = _dex["methods"].get(key)
    if method is not None or _dex["failed"]:
        return method
    cls = sculpt_class(class_name)
    if cls is None:
        return None
    # its own methods, all kept at once: with the inherited ones a class that is a View has some 350, and going through
    # them for each name cost 5-20 ms. Public static only (1 + 8): Fence also has the inherited scrollTo
    for candidate in cls.getDeclaredMethods():
        if candidate.getModifiers() & 9 == 9:
            _dex["methods"].setdefault((class_name, str(candidate.getName())), candidate)
    method = _dex["methods"].get(key)
    if method is not None:
        return method
    # a name the DEX does not have (a typo, a method that is not public static): only this one is missing, the rest
    # of the DEX keeps working (one such lookup used to switch the whole DEX off until the app restarted)
    _log("sculpt.dex: %s.%s not found" % (class_name, name))
    return None


FENCE_TAG = "succubus_fence"  # a FrameLayout holding a sculpt.Fence (a ScrollView Python cannot hold)
QUEUE_LIST_TAG = "succubus_queue_list"  # a FrameLayout holding a sculpt.QueueList (a RecyclerView Python cannot hold)


def fenced(view):
    """The content of a fence's holder, or None when view is not one."""
    try:
        if str(view.getTag() or "") != FENCE_TAG:
            return None
        method = sculpt_method("sculpt.Fence", "inner")
        return method.invoke(None, view) if method is not None else None
    except Exception:
        return None


def fenced_pages(root):
    """Where the screens of a tab go inside its root (sculpt.Fence.pages); the root itself without the DEX."""
    make = sculpt_method("sculpt.Fence", "pages")
    if make is not None:
        try:
            pages = make.invoke(None, root)
            root.setTag(FENCE_TAG)
            return pages
        except Exception as e:
            _log("pages: %s" % e)
    return root


def soft_edges(view):
    """A list pulled past its end stretches a little and comes back (P-257). Before Android 12 there is only a glow
    in the theme's color, which does not suit the player: none there."""
    view.setOverScrollMode(1 if int(jclass("android.os.Build$VERSION").SDK_INT) >= 31 else 2)


def fenced_scroll(context, content):
    """A vertical scroll around content whose layout stops at it (sculpt.Fence): a tile or row added inside lays out
    the scroll alone, not the whole player (its layout is Python's, 15+ ms). Returns the view to place in the page;
    without the DEX a plain ScrollView. Python never holds the fence itself: scroll it with fence_scroll_to."""
    attach = sculpt_method("sculpt.Fence", "attach")
    if attach is not None:
        try:
            holder = jclass("android.widget.FrameLayout")(context)
            holder.setTag(FENCE_TAG)
            attach.invoke(None, holder, content)
            return holder
        except Exception as e:
            _log("fence: %s" % e)
    scroll = jclass("android.widget.ScrollView")(context)
    scroll.setVerticalScrollBarEnabled(False)
    soft_edges(scroll)
    scroll.addView(content)
    return scroll


def fence_scroll_y(view):
    """How far what fenced_scroll returned is scrolled."""
    if str(view.getTag() or "") == FENCE_TAG:
        inner = sculpt_method("sculpt.Fence", "inner")
        content = inner.invoke(None, view) if inner is not None else None
        if content is None:
            return 0
        at, base = jarray(jint)([0, 0]), jarray(jint)([0, 0])  # told by the content: the fence itself cannot be held
        content.getLocationInWindow(at)
        view.getLocationInWindow(base)
        return max(0, base[1] - at[1])
    return int(view.getScrollY())


def fence_scroll_to(view, y, smooth=False):
    """Scrolls what fenced_scroll returned."""
    if str(view.getTag() or "") == FENCE_TAG:
        method = sculpt_method("sculpt.Fence", "scrollTo")
        if method is not None:
            method.invoke(None, view, jint(int(y)), jboolean(bool(smooth)))
        return
    from java import cast
    scroll = cast(jclass("android.widget.ScrollView"), view)
    if smooth:
        scroll.smoothScrollTo(0, int(y))
    else:
        scroll.scrollTo(0, int(y))


def sculpt_class(class_name):
    """A class of this plugin's own Java code, or None when the DEX cannot be loaded or has no such class."""
    if _dex["failed"]:
        return None
    try:
        if _dex["loader"] is None:
            _dex["loader"] = _dex_loader()
    except Exception as e:
        _dex["failed"] = True  # the asset itself: nothing of the DEX works this run
        _log("sculpt.dex: %s" % e)
        return None
    try:
        return _dex["loader"].loadClass(class_name)
    except Exception as e:
        _log("sculpt.dex: no %s (%s)" % (class_name, e))
        return None


def add_own_view(layout, view):
    """PlayerLayout.addOwnView, which a client build may come without: exteraGram 13.4.3 had it inlined away, and the
    player did not open at all. The same by hand then: the layout leaves the views of its ownViews set to their owner."""
    try:
        add = layout.addOwnView
    except AttributeError:
        add = None
    if add is not None:
        add(view)
        return
    try:
        field = layout.getClass().getDeclaredField("ownViews")
        field.setAccessible(True)
        field.get(layout).add(view)
    except Exception as e:
        _log("own views: %s" % e)
    layout.addView(view)


def swallow_touches(screen):
    """A tab's screen takes the touches its rows leave, so the player under it gets none (sculpt.Fence.swallow).
    Not by being clickable: a pressed screen lit up all its rows that take no tap themselves, the switch rows."""
    method = sculpt_method("sculpt.Fence", "swallow")
    if method is not None:
        method.invoke(None, screen)
    else:
        screen.setClickable(True)


class _JInts(dict):
    """Java ints for calls on the draw path, each made once, when first asked for: all of them at once cost 0.14 s
    of the first opening."""

    def __missing__(self, value):
        made = self[value] = JInteger(value)
        return made


JINTS = _JInts()


_pixels = {}  # dp -> pixels at the density below
_screen = [None, 0.0, 0.0]  # AndroidUtilities, the density, when it was last looked at


def drop_picture(view):
    """Takes the picture off a BackupImageView. The client's clearImage asks for no drawing: the last picture stayed on
    the screen until something else had the view drawn (P-251)."""
    view.getImageReceiver().clearImage()
    view.invalidate()


def _dp(value):
    """The client's own dp(), each size asked for once: every call into Java may wait for another thread's Python, and
    one layout of the player has a hundred of them (P-195). The density is looked at once a second."""
    now = time.monotonic()
    if now - _screen[2] > 1.0:
        if _screen[0] is None:
            _screen[0] = jclass("org.telegram.messenger.AndroidUtilities")
        density = float(_screen[0].density)
        _screen[2] = now
        if density != _screen[1]:
            _pixels.clear()
            _screen[1] = density
    found = _pixels.get(value)
    if found is None:
        found = _pixels[value] = int(_screen[0].dp(float(value)))
    return found


def text_grow():
    """The system's text size (Settings -> Display -> Font size) as a factor, 1.0 or more. Text in the tabs and
    settings is in sp and follows it; a row of a fixed height grows with it so two lines of text still fit."""
    try:
        return max(1.0, min(2.0, float(_ctx().getResources().getConfiguration().fontScale)))
    except Exception:
        return 1.0


def fit_line(view, slot):
    """One line of text, its size just set, stays whole in a box slot px high, whatever the phone's font (P-223). Android
    starts a line under the font's own spare room: a font with much of it put the letters' bottoms past the box's edge.
    Where they fit nothing moves; else that room goes, and what still does not fit gets smaller."""
    try:
        view.setFallbackLineSpacing(False)  # Android 9+: a letter from another font must not push the line down
    except Exception:
        pass
    paint = view.getPaint()
    metrics = paint.getFontMetricsInt()
    room = int(slot) - view.getPaddingBottom()
    fits = metrics.descent - metrics.top <= room
    view.setIncludeFontPadding(fits)
    above = 0
    if not fits:
        size = float(paint.getTextSize())
        while metrics.descent - metrics.ascent > room and size > 2.0:  # twice at most: the numbers are rounded
            size = min(size - 1.0, size * room / (metrics.descent - metrics.ascent))
            view.setTextSize(0, size)
            metrics = paint.getFontMetricsInt()
        above = max(0, room - (metrics.descent - metrics.ascent))  # as low as it was, but whole
    if view.getPaddingTop() != above:
        view.setPadding(view.getPaddingLeft(), above, view.getPaddingRight(), view.getPaddingBottom())


def advanced(plugin):
    """Whether the details of sound and the tools for the curious are shown (Settings → Sound)."""
    return bool(plugin.get_setting("advanced_mode", False))


def tab_scrim(colors):
    """The background of a tab: the player's own color, see-through enough for the glow under it."""
    from . import theme_colors
    bg = theme_colors.background(colors, area="tabs")
    return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(bg, TAB_SCRIM)


def on_ui(action):
    """Runs action now on the UI thread, or posts it there.

    A view changed off the UI thread (the plugin loads and unloads on the dev server's or the loader's thread) marks
    its parents as waiting for a layout, then fails to ask the window for one: every later request stops at those
    parents, and nothing in the window is laid out again (the pill stack stayed empty after a reload, B4)."""
    Looper = jclass("android.os.Looper")
    if Looper.myLooper() == Looper.getMainLooper():
        action()
    else:
        run_on_ui_thread(action)


class Fields:
    """Cached java.lang.reflect.Field access: these hooks run on every layout pass."""

    def __init__(self, name):
        self.cls = _java_class(name)
        self.cache = {}

    def field(self, name):
        f = self.cache.get(name)
        if f is None:
            f = self.cls.getDeclaredField(name)
            f.setAccessible(True)
            self.cache[name] = f
        return f

    def get(self, obj, name):
        return self.field(name).get(obj)

    def pick(self, names):
        """The first of names this class declares (a field renamed between client versions), cached by the tuple."""
        found = self.cache.get(names)
        if found is None:
            for name in names:
                try:
                    self.field(name)
                except Exception:
                    continue
                found = self.cache[names] = name
                break
            else:
                raise ValueError("none of %s in %s" % (", ".join(names), self.cls.getName()))
        return found

    def int(self, obj, name):
        return self.field(name).getInt(obj)

    def float(self, obj, name):
        return self.field(name).getFloat(obj)

    def bool(self, obj, name):
        return self.field(name).getBoolean(obj)

    def set_int(self, obj, name, value):
        self.field(name).setInt(obj, int(value))

    def set_float(self, obj, name, value):
        self.field(name).setFloat(obj, float(value))

    def set(self, obj, name, value):
        self.field(name).set(obj, value)
