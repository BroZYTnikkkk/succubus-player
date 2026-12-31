# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The mini player: a card floating over the tabs' screens while a tab other than the player is open. The playing
song's cover, title and artist, pause, the way to the popup player (popup.py), previous / next (setting mini_skips), a thin progress
line, and a visualizer on top of the card or behind its contents (setting mini_viz).

Touches on the card: a tap or a swipe up opens the player; a long press opens the song's short menu
(song_menu.MiniSongMenu); a swipe sideways switches the song, the cover and the title sliding out and in with a motion
blur while the buttons stay. The card always stands over the tab bar. In the mode without the Player button (fold.py)
the player follows the finger up (gestures.TabPager).

The visualizer follows the player's own (Settings -> Visualizer): its bar count, square or rounded style and color
mode, in the colors of the playing song's cover.

Its views are plain Android views, so Python may hold them; the visualizer is sculpt.MiniViz (own DEX), put in a
plain FrameLayout and driven by static calls. It belongs to the tab bar (Player.panel_views): a tab covering the
player leaves it in place. While shown it reads the song and its progress twice a second; hidden, it reads nothing."""

from android_utils import OnClickListener, run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger, Long as JLong

from . import m3e
from .i18n import tr
from .common import add_own_view, FENCE_TAG, MEDIA_CONTROLLER, PANEL_ACTIVE, PANEL_QUEUE, QUEUE_LIST_TAG, _dp, drop_picture, sculpt_method
from .gestures import Asked
from .looks import Look, current as current_look
from .music import local_path
from .spread import run as run_parts

M3E_HEIGHT = 60.0  # dp, M3E full-pill mini-player height
M3E_RADIUS = 30.0  # dp, capsule radius (height / 2)
M3E_SIDE = 16.0  # dp, horizontal margin from screen edges
M3E_COVER = 44.0  # dp, circular album cover diameter
M3E_RING = 46.0  # dp, wavy progress ring container
M3E_PLAY = 32.0  # dp, centered Play/Pause button inside ring
M3E_HINT = 28.0  # dp, circular swipe chevron hint badge
M3E_DOCK_FLOAT_BOTTOM = 88.0  # dp, bottom offset above floating M3E dock
M3E_DOCK_COMPACT_BOTTOM = 76.0  # dp, bottom offset above attached or compact M3E dock
M3E_EDGE_BOTTOM = 16.0  # dp, bottom offset in P-138 on player tab or landscape with side dock
MINI_GLASS = "m3e_mini"  # sculpt.Glass surface key for M3E pill live blur
GLASS_GAUSS = 2  # sculpt.Backdrop.GAUSS: 18dp Gaussian blur, zero stroke/rim
TICK_MS = 500
FADE_MS = 160
TOP_LIMIT = 72.0  # dp from the top of the player that the card may step up to
GROW_DP = 56.0  # a pull this long opens the player once the finger lets go (as in sculpt.MiniTouch)
# what a finger on the card does, by the numbers of sculpt.MiniTouch; "held": the player comes instead (fold.py)
GESTURES = (None, "tap", "lift", "swipe", "grow", "held", "menu")
MOVES, HELD_LONG, TAPPED, GROWN, LIFTED, SWIPED = range(1, 7)  # what it asks
FIELD_TAG = "succubus_field"  # on the tabs' search pills and titles: kept free like the input fields
AVOID_GAP = 8.0  # dp the card keeps from a search field it would stand over
SWIPE_PART = 0.28  # of the card's width: a swipe further than this switches the song
FLING_PX_S = 900.0
BLUR_DP = 22.0  # the motion blur's strongest radius

GLYPH_PLAY, GLYPH_PAUSE, GLYPH_PREVIOUS, GLYPH_NEXT, GLYPH_POPUP = 0, 1, 2, 3, 7  # sculpt.Glyph kinds
VIZ_OFF, VIZ_TOP, VIZ_BACK = 0, 1, 2
VIZ_TOP_DP = (14.0, 22.0, 32.0)  # bars over the card, by mini_viz_height
VIZ_BACK_FILL = (0.45, 0.7, 1.0)  # bars behind the contents, as a part of the card's height
VIZ_LABELS = (tr("Выключен"), tr("Над карточкой"), tr("На фоне карточки"))
VIZ_HEIGHT_LABELS = (tr("Низкая"), tr("Средняя"), tr("Высокая"))
VIZ_COLOR_LABELS = (tr("Классический"), tr("Цвета обложки"))  # setting mini_viz_color
VIZ_CLASSIC = 0
VIZ_COVER = 1  # the default: the bars in the cover's colors, the same as the player's own visualizer


def skips(get):
    """Whether previous and next stand on the card: not for a new person (a swipe does the same, and the title gets
    their room); whoever had the player before that became the default keeps them."""
    shown = get("mini_skips", None)
    return bool(shown) if shown is not None else not get("mini_quiet", False)


def _signed(color):
    """An ARGB int as Java's int."""
    color &= 0xFFFFFFFF
    return color - 0x100000000 if color >= 0x80000000 else color


_chevrons = {}
_semibold = {"face": None}


def _semibold_face():
    """600 weight SemiBold typeface on API 28+, falling back to Telegram's bold face."""
    found = _semibold["face"]
    if found is not None:
        return found
    Typeface = jclass("android.graphics.Typeface")
    try:
        found = Typeface.create(Typeface.DEFAULT, 600, False)
    except Exception:
        found = jclass("org.telegram.messenger.AndroidUtilities").bold()
    _semibold["face"] = found
    return found


def _chevron_bitmap(left):
    """Draws a crisp 16dp Material left/right chevron bitmap once (tinted via ImageView colorFilter)."""
    size = max(1, _dp(16))
    key = (bool(left), size)
    cached = _chevrons.get(key)
    if cached is not None:
        return cached
    Bitmap = jclass("android.graphics.Bitmap")
    bmp = Bitmap.createBitmap(size, size, jclass("android.graphics.Bitmap$Config").ARGB_8888)
    canvas = jclass("android.graphics.Canvas")(bmp)
    paint = jclass("android.graphics.Paint")(1)
    paint.setARGB(255, 255, 255, 255)  # setColor(-1) picks setColor(long) and throws
    paint.setStyle(jclass("android.graphics.Paint$Style").FILL)
    path = jclass("android.graphics.Path")()
    s = float(size) / 24.0
    if left:
        pts = ((15.41, 7.41), (14.0, 6.0), (8.0, 12.0), (14.0, 18.0), (15.41, 16.59), (10.83, 12.0))
    else:
        pts = ((10.0, 6.0), (8.59, 7.41), (13.17, 12.0), (8.59, 16.59), (10.0, 18.0), (16.0, 12.0))
    path.moveTo(float(pts[0][0] * s), float(pts[0][1] * s))
    for px, py in pts[1:]:
        path.lineTo(float(px * s), float(py * s))
    path.close()
    canvas.drawPath(path, paint)
    _chevrons[key] = bmp
    return bmp


class _Done(dynamic_proxy(jclass("java.lang.Runnable"))):
    """The end of a slide run by sculpt.Slide."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        action, self.action = self.action, None
        if action is not None:
            action()


class _Added(dynamic_proxy(jclass("android.view.ViewGroup$OnHierarchyChangeListener"))):
    """A screen pushed into a tab's stack gets the room under its lists at once."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def onChildViewAdded(self, parent, child):
        if self.owner.disposed:
            return
        try:
            self.owner.pad_tree(child, self.owner.room_now)
            if self.owner.shown:
                run_on_ui_thread(self.owner.step_aside, 120)  # a new screen may have a search field where the card is
        except Exception as e:
            self.owner.plugin.report("mini player room", e)

    def onChildViewRemoved(self, parent, child):
        pass


SCROLLERS = ("android.widget.AbsListView", "android.widget.ScrollView", "androidx.core.widget.NestedScrollView",
             "androidx.recyclerview.widget.RecyclerView")


class SongCover:
    """The playing song's cover in a BackupImageView (self.cover): the mini player's and the popup's (popup.py)."""

    cover_dp = Look.mini_cover
    cover_missing = None  # the song's file has no cover; one may still come from the internet

    def no_cover(self):
        """The playing song has no cover."""

    def cover_awaited(self, path):
        """Whether this file's cover, just read or found online, is the one the view stands without."""
        return self.cover is not None and path in (self.cover_wanted, self.cover_missing)

    def bind_song_cover(self, message):
        if message is not None:
            self.bind_cover(message, local_path(message))

    def bind_cover(self, message, path):
        size = "%d_%d" % (int(self.cover_dp), int(self.cover_dp))
        if path is None:
            # a Telegram song already downloaded: the cover from its file, as sharp as a library song's (the
            # message's thumbnail is often 90 px and looked soft, BroNik 2026-12-11)
            from .hooks import audio_file
            path = audio_file(message)
        if path is not None:
            covers = self.plugin.music.covers
            known, jpg = covers.cached(path)
            if jpg is not None:
                self.cover.setImage(jpg, size, None)
                self.cover_wanted = self.cover_missing = None
            elif not known:
                if self.cover_wanted != path:
                    drop_picture(self.cover)
                    covers.warm([path], first=True)
                self.cover_wanted = path  # read on the covers' thread; a later tick picks it up
            else:
                self.cover_wanted = None  # the file has no cover: the plain tile stays
                self.cover_missing = path
                drop_picture(self.cover)
                self.no_cover()
            return
        self.cover_wanted = self.cover_missing = None
        try:
            document = message.getDocument()
            thumbs = document.thumbs if document is not None else None
            if thumbs is None or thumbs.isEmpty():
                drop_picture(self.cover)
                self.no_cover()
                return
            thumb = jclass("org.telegram.messenger.FileLoader").getClosestPhotoSizeWithSize(thumbs, 320)
            location = jclass("org.telegram.messenger.ImageLocation").getForDocument(thumb, document)
            self.cover.setImage(location, size, None, 0, message)  # the (location, filter, Drawable, int, parent) one
        except Exception as e:
            self.plugin.report("mini player cover", e)


class MiniPlayer(SongCover):
    def __init__(self, player):
        self.player = player
        self.plugin = player.plugin
        self.root = None  # the whole: the visualizer's room over the card, and the card
        self.card = None
        self.asked = None  # answers sculpt.MiniTouch
        self.row = None  # the card's contents: the lane, then the buttons
        self.lane = None
        self.slider = None  # cover and texts: what slides on a swipe, inside its lane
        self.plate = None
        self.cover_plate = None
        self.cover = None
        self.title = None
        self.artist = None
        self.prev = None
        self.pause = None
        self.next = None
        self.popup = None  # to the popup player over other apps
        self.line = None
        self.line_back = None
        self.viz_top = None  # FrameLayouts sculpt.MiniViz is put into
        self.viz_back = None
        # M3E 60dp Pill Mini-Player views & state (active strictly when m3e.is_m3e(plugin))
        self.m3e_ring_wrap = None
        self.m3e_play_btn = None
        self.m3e_play_bg = None
        self.m3e_play_icon = None
        self.m3e_hint_left = None
        self.m3e_hint_right = None
        self.m3e_hint_left_bg = None
        self.m3e_hint_right_bg = None
        self._m3e_active = False
        self._m3e_ring_attached = False
        self._m3e_pal = None
        self._m3e_glass_holder = None
        self._m3e_glass_on = False
        self._m3e_glass_box = None
        self.over_lyrics = False
        self.immersive_hidden = False
        self.on_lyrics_tap = None
        self.listeners = []
        self.runs = []
        self.animators = []
        self.shown = False
        self.ticking = False
        self.disposed = False
        self.song = None  # (dialog id, message id, path) of the song shown, to know when another one plays
        self._cover_wanted = None  # a file whose cover is being read; the next tick looks again
        self.clock = None  # what sculpt.MiniClock calls
        self.paused = None
        self.progress = -1.0
        self.accent = 0xffffffff
        self.colors_now = None
        self.readied = False  # the card is made ahead (ready)
        self.colors_dirty = False  # new colors came while it was hidden
        self.offset = 0.0  # px above its place over the tab bar, stepped off a tab's search field; how far up it may go
        self.max_offset = 0.0
        self.base_top = 0
        self.corner = 0.0  # the cover's, px: the morph begins with it
        self.plate_color = 0  # the card's, for the morph; 0: it makes its own (M3E)
        self.look, self.lying = player.style.look, bool(player.landscape)  # what apply_look() put on the card
        self.stood = None  # what place() was given last
        self.sliding = False
        self.room_now = 0  # px the tabs' lists keep free at their ends, so their last rows scroll out from under the card
        self.watched = set()  # stack roots told to report new screens (_Added)
        self.scroller_types = None
        self.palette_cover = None  # hashCode of the cover bitmap the bars' colors were read from
        self.parts = None  # the bars' layer colors, front first
        self.fields = []  # (top, bottom) px of the open tab's input fields, read when a tab opens

    def enabled(self):
        # without the Player button it is the only way to the player: always there (fold.py)
        return self.player.fold.on or bool(self.plugin.get_setting("mini_player", True))

    def viz_mode(self):
        if self.plugin.power.cut_vis:
            return VIZ_OFF
        mode = int(self.plugin.get_setting("mini_viz", VIZ_BACK))
        return mode if mode in (VIZ_OFF, VIZ_TOP, VIZ_BACK) else VIZ_BACK

    def viz_height(self):
        value = int(self.plugin.get_setting("mini_viz_height", 1))
        return value if 0 <= value <= 2 else 1

    def extra(self):
        """The visualizer's room over the card, in px."""
        if self._m3e_active:
            return 0
        return _dp(VIZ_TOP_DP[self.viz_height()]) if self.viz_mode() == VIZ_TOP else 0

    def card_height_dp(self):
        return M3E_HEIGHT if self._m3e_active else self.look.mini_h

    def is_bar(self):
        """Edge to edge right on the tab bar (YouTube Music). On a lying phone it is a card like any other."""
        return not self._m3e_active and not self.look.mini_side and not self.lying

    def side_dp(self):
        if self._m3e_active:
            return M3E_SIDE
        return 0 if self.is_bar() else self.look.mini_side or Look.mini_side

    def gap_dp(self):
        return 0 if self.is_bar() else self.look.mini_gap

    def radius(self):
        """The card's corner, px: the morph begins with it."""
        from .library_ui import shaped
        if self._m3e_active:
            return float(_dp(M3E_RADIUS))
        return 0.0 if self.is_bar() else float(shaped(_dp(self.look.mini_radius)))

    def _m3e_bottom_dp(self):
        """Bottom clearance (dp above usable screen bottom) for the M3E 60dp pill mini-player."""
        p138_on_player = bool(self.player.fold.on and not self.player.fold.over_tab())
        if self.player.landscape:
            if self.player.dock_side != "bottom" or p138_on_player:
                return M3E_EDGE_BOTTOM
            return M3E_DOCK_COMPACT_BOTTOM
        if p138_on_player:
            return M3E_EDGE_BOTTOM
        dock_style = m3e.get(self.plugin, "m3e_dock_style")
        dock_compact = m3e.get(self.plugin, "m3e_dock_compact")
        if dock_style == m3e.DOCK_ATTACHED or dock_compact:
            return M3E_DOCK_COMPACT_BOTTOM
        return M3E_DOCK_FLOAT_BOTTOM

    def _m3e_glass_wanted(self):
        return (self._m3e_active
                and bool(m3e.get(self.plugin, "m3e_dock_glass"))
                and not bool(self.plugin.power.cut_blur))

    def _release_m3e_ring(self):
        if self._m3e_ring_attached and self.m3e_ring_wrap is not None:
            try:
                rel = sculpt_method("sculpt.M3eDock", "releaseMiniRing")
                if rel is not None:
                    rel.invoke(None, self.m3e_ring_wrap)
            except Exception as e:
                self.plugin.report("mini player ring", e)
        self._m3e_ring_attached = False

    def _hide_m3e_glass(self):
        if not self._m3e_glass_on:
            return
        self._m3e_glass_on = False
        try:
            hide = sculpt_method("sculpt.Glass", "hide")
            if hide is not None:
                hide.invoke(None, MINI_GLASS)
        except Exception:
            pass

    def _remove_m3e_glass(self):
        if self._m3e_glass_holder is None and not self._m3e_glass_on:
            return
        self._m3e_glass_on = False
        self._m3e_glass_holder = None
        self._m3e_glass_box = None
        try:
            remove = sculpt_method("sculpt.Glass", "remove")
            if remove is not None:
                remove.invoke(None, MINI_GLASS)
        except Exception:
            pass

    def _sync_m3e_glass(self):
        if (not self._m3e_glass_wanted() or not self.shown or self.immersive_hidden
                or self.player.cramped or self.player.keyboard_hid):
            self._hide_m3e_glass()
            return
        box = self._m3e_glass_box
        pal = self._m3e_pal
        if box is None or pal is None or self.root is None:
            return
        left, top, width, height = box
        if width <= 0 or height <= 0:
            self._hide_m3e_glass()
            return
        try:
            if self._m3e_glass_holder is None:
                attach = sculpt_method("sculpt.Glass", "attach")
                if attach is None:
                    return
                layout = self.player.layout
                idx = max(0, int(layout.indexOfChild(self.root)))
                self._m3e_glass_holder = attach.invoke(None, layout, MINI_GLASS, JInteger(idx))
                if self._m3e_glass_holder is None:
                    return
            place_fn = sculpt_method("sculpt.Glass", "place")
            if place_fn is None:
                return
            dark = m3e.is_dark(self.colors_now)
            place_fn.invoke(
                None, MINI_GLASS,
                JInteger(int(left)), JInteger(int(top)),
                JInteger(int(left + width)), JInteger(int(top + height)),
                JFloat(float(_dp(M3E_RADIUS))), JInteger(GLASS_GAUSS),
                JInteger(int(pal["surface_mid"])), JInteger(int(pal["on_surface"])),
                JBoolean(bool(dark)), JFloat(0.5), JFloat(1.0),
            )
            front = sculpt_method("sculpt.Glass", "front")
            if front is not None:
                View = jclass("android.view.View")
                front.invoke(None, MINI_GLASS, jarray(View)([self.root]))
            self._m3e_glass_on = True
        except Exception as e:
            self._hide_m3e_glass()
            self.plugin.report("mini player glass", e)

    def sync_m3e(self):
        """Switches views cleanly between the M3E 60dp Pill layout and the card with the design's numbers (looks.py)."""
        want = m3e.has(self.plugin, "bar")
        if self.root is None:
            return want
        look, lying = self.player.style.look, bool(self.player.landscape)
        if want == self._m3e_active:
            if not want and (look is not self.look or lying != self.lying):
                self.look, self.lying = look, lying
                self.apply_look()
                if self.colors_now is not None:
                    self.colors(self.colors_now)
            return want
        if self._m3e_active:
            m3e.stop_motion(self.root)
            self.root.setVisibility(0 if self.shown else 4)
            self.root.setAlpha(1.0 if self.shown and not self.player.keyboard_hid else 0.0)
            self.root.setTranslationY(-self.offset)
        self._m3e_active = want
        if self.ticking:
            run_on_ui_thread(self.start_clock)  # the line or the ring: whichever is there then
        self.plate_color = 0
        self.look, self.lying = look, lying
        self._last_color_key = None
        Typeface = jclass("android.graphics.Typeface")
        if want:
            m3e.apply_java(self.plugin)
            self.cover_dp = M3E_COVER
            lp = self.card.getLayoutParams()
            if lp is not None and int(lp.height) != _dp(M3E_HEIGHT):
                lp.height = _dp(M3E_HEIGHT)
                self.card.setLayoutParams(lp)
            self.row.setPadding(_dp(8), 0, _dp(10), 0)
            clp = self.cover.getLayoutParams()
            if clp is not None and (int(clp.width) != _dp(M3E_COVER) or int(clp.height) != _dp(M3E_COVER)):
                clp.width = _dp(M3E_COVER)
                clp.height = _dp(M3E_COVER)
                self.cover.setLayoutParams(clp)
            self.title.setTextSize(2, 15.0)
            self.title.setTypeface(_semibold_face())
            self.artist.setTextSize(2, 13.0)
            self.artist.setTypeface(Typeface.DEFAULT)
            for view in (self.viz_top, self.viz_back, self.prev, self.pause, self.next, self.popup,
                         self.line, self.line_back):
                if view is not None:
                    view.setVisibility(8)
            try:
                rel_viz = sculpt_method("sculpt.MiniViz", "release")
                if rel_viz is not None:
                    rel_viz.invoke(None)
            except Exception:
                pass
            if self.m3e_ring_wrap is not None:
                self.m3e_ring_wrap.setVisibility(0)
            for hint in (self.m3e_hint_left, self.m3e_hint_right):
                if hint is not None:
                    hint.setVisibility(0)
                    hint.setAlpha(0.0)
        else:
            self._release_m3e_ring()
            self._remove_m3e_glass()
            self._m3e_pal = None
            self.over_lyrics = False
            self.immersive_hidden = False
            self.root.setScaleX(1.0)
            self.root.setScaleY(1.0)
            self._m3e_hits(True)
            self.card.setContentDescription(tr("Открыть плеер"))
            self.apply_look()
            self.title.setTextSize(2, 14.0)
            self.title.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
            self.artist.setTextSize(2, 12.0)
            self.artist.setTypeface(Typeface.DEFAULT)
            for view in (self.m3e_ring_wrap, self.m3e_hint_left, self.m3e_hint_right):
                if view is not None:
                    view.setVisibility(8)
            for view in (self.pause, self.popup, self.line, self.line_back):
                if view is not None:
                    view.setVisibility(0)
            self.show_skips()
            self.apply_viz()
        if self.colors_now is not None:
            self.colors(self.colors_now)
        if self.shown:
            self.update(force=True, palette=not want)
        return want

    def apply_look(self):
        """The design's sizes on the card: its height, the cover and how far the progress line goes."""
        look, bar = self.look, self.is_bar()
        self._last_color_key = None
        self.cover_dp = look.mini_cover
        params = self.card.getLayoutParams()
        params.height = _dp(look.mini_h)
        self.card.setLayoutParams(params)
        inner = 16 if bar else (look.mini_h - look.mini_cover) / 2.0  # in a bar the cover stands in line with the lists'
        self.row.setPadding(_dp(inner), 0, _dp(8 if bar else 2), 0)
        params = self.cover.getLayoutParams()
        params.width = params.height = _dp(look.mini_cover)
        self.cover.setLayoutParams(params)
        for line in (self.line_back, self.line):
            params = line.getLayoutParams()
            params.leftMargin = params.rightMargin = _dp(look.mini_line_side)
            line.setLayoutParams(params)

    def set_over_lyrics(self, on, on_tap=None):
        """Keeps the M3E mini-player visible over lyrics on the Player tab; tapping invokes on_lyrics_tap."""
        if on_tap is not None:
            self.on_lyrics_tap = on_tap
        on = bool(on)
        changed = on != self.over_lyrics
        self.over_lyrics = on
        self.sync_m3e()
        if not on and self.immersive_hidden:
            self.set_immersive_hidden(False)
        if self.card is not None:
            self.card.setContentDescription(tr("Вернуться к обложке") if (self._m3e_active and on) else tr("Открыть плеер"))
        self.tab_changed(self.player.active_tab)
        if self._m3e_active and on and self.shown and self.root is not None:
            self.root.setTransitionAlpha(1.0)
            self.raise_up()
        if changed and self.root is not None:
            self.player.layout.requestLayout()

    def _m3e_hits(self, active):
        # Disabling the root alone leaves both the touch listener and the ring active.
        for view in (self.card, self.m3e_ring_wrap):
            if view is not None:
                view.setEnabled(active)
                view.setClickable(active)

    def keyboard_changed(self, hidden):
        """A search can interrupt either half of the reveal. Restore only a visible mini player."""
        root = self.root
        root.setEnabled(not hidden)
        if not self._m3e_active:
            root.setAlpha(0.0 if hidden else 1.0)
            return
        m3e.stop_motion(root)
        visible = self.shown and not hidden and not self.immersive_hidden
        self._m3e_hits(visible)
        root.setAlpha(1.0 if visible else 0.0)
        root.setVisibility(0 if visible else (4 if self.shown or self.readied else 8))
        if visible:
            root.setScaleX(1.0)
            root.setScaleY(1.0)
            root.setTranslationY(-self.offset)
            self._sync_m3e_glass()
        else:
            self._hide_m3e_glass()

    def set_immersive_hidden(self, hidden):
        """The mini player can be recalled mid-flight by touching the lyrics."""
        hidden = bool(hidden)
        if not self._m3e_active:
            self.immersive_hidden = False
            return
        if hidden == self.immersive_hidden:
            return
        self.immersive_hidden = hidden
        if self.root is None or not self.shown or self.player.keyboard_hid:
            return
        from .library_ui import Run
        root = self.root
        root.animate().cancel()
        self._m3e_hits(not hidden)
        if hidden:
            self._hide_m3e_glass()
            self.fade_end = Run(lambda: root.setVisibility(4) if self.immersive_hidden and self.shown else None)
            m3e.move(root, -self.offset + _dp(44), 0.96, 0.0, done=self.fade_end)
        else:
            root.setVisibility(0)
            root.setTransitionAlpha(1.0)
            self.fade_end = Run(lambda: self._sync_m3e_glass() if not self.immersive_hidden and self.shown else None)
            m3e.move(root, -self.offset, done=self.fade_end)

    # -- views

    def build(self, context):
        FrameLayout = jclass("android.widget.FrameLayout")
        LinearLayout = jclass("android.widget.LinearLayout")
        TextView = jclass("android.widget.TextView")
        View = jclass("android.view.View")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        Linear = jclass("android.widget.LinearLayout$LayoutParams")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")

        # the root takes no touch: over the card, where the visualizer stands, touches reach the screen under it
        self.root = FrameLayout(context)
        self.root.setClipChildren(False)
        self.root.setVisibility(8)
        self.root.setAlpha(0.0)

        self.viz_top = FrameLayout(context)
        self.viz_top.setPadding(_dp(14), 0, _dp(14), 0)
        self.root.addView(self.viz_top, Params(-1, -1, 48))  # sized in measure(); gravity top

        self.card = FrameLayout(context)
        self.card.setClipToOutline(True)
        self.plate = jclass("android.graphics.drawable.GradientDrawable")()
        self.card.setBackground(self.plate)
        self.card.setContentDescription(tr("Открыть плеер"))
        self.card.setTag("succubus_drag")  # gestures.DRAG_TAG: the player's tab swipes leave it alone
        self.card.setClickable(True)
        self.listeners.append(self.card)
        self.root.addView(self.card, Params(-1, _dp(self.look.mini_h), 80))  # gravity bottom

        self.viz_back = FrameLayout(context)
        self.viz_back.setPadding(_dp(10), _dp(6), _dp(10), 0)
        self.card.addView(self.viz_back, Params(-1, -1))

        self.row = LinearLayout(context)
        self.row.setOrientation(0)
        self.row.setGravity(16)  # center_vertical
        self.card.addView(self.row, Params(-1, -1))

        # the lane clips the slider, so a song slides out under the buttons' edge and the buttons stay
        lane = FrameLayout(context)
        self.lane = lane
        weight = Linear(0, -1)
        weight.weight = 1.0
        self.row.addView(lane, weight)

        # M3E directional swipe chevron hint badges (behind the sliding cover/title lane; GONE outside M3E)
        ImageView = jclass("android.widget.ImageView")
        ScaleType = jclass("android.widget.ImageView$ScaleType")
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        hint_sz = _dp(M3E_HINT)
        self.m3e_hint_left = ImageView(context)
        self.m3e_hint_left.setScaleType(ScaleType.CENTER)
        self.m3e_hint_left.setImageBitmap(_chevron_bitmap(True))
        self.m3e_hint_left_bg = GradientDrawable()
        self.m3e_hint_left_bg.setShape(1)  # oval
        self.m3e_hint_left.setBackground(self.m3e_hint_left_bg)
        self.m3e_hint_left.setAlpha(0.0)
        self.m3e_hint_left.setVisibility(8)
        self.m3e_hint_left.setImportantForAccessibility(2)
        hl_lp = Params(hint_sz, hint_sz, 19)  # LEFT | CENTER_VERTICAL
        hl_lp.leftMargin = _dp(6)
        lane.addView(self.m3e_hint_left, hl_lp)

        self.m3e_hint_right = ImageView(context)
        self.m3e_hint_right.setScaleType(ScaleType.CENTER)
        self.m3e_hint_right.setImageBitmap(_chevron_bitmap(False))
        self.m3e_hint_right_bg = GradientDrawable()
        self.m3e_hint_right_bg.setShape(1)  # oval
        self.m3e_hint_right.setBackground(self.m3e_hint_right_bg)
        self.m3e_hint_right.setAlpha(0.0)
        self.m3e_hint_right.setVisibility(8)
        self.m3e_hint_right.setImportantForAccessibility(2)
        hr_lp = Params(hint_sz, hint_sz, 21)  # RIGHT | CENTER_VERTICAL
        hr_lp.rightMargin = _dp(6)
        lane.addView(self.m3e_hint_right, hr_lp)

        self.slider = LinearLayout(context)
        self.slider.setOrientation(0)
        self.slider.setGravity(16)
        lane.addView(self.slider, Params(-1, -1))

        self.cover = jclass("org.telegram.ui.Components.BackupImageView")(context)
        self.cover_plate = jclass("android.graphics.drawable.GradientDrawable")()
        self.cover.setBackground(self.cover_plate)
        self.slider.addView(self.cover, Linear(_dp(self.look.mini_cover), _dp(self.look.mini_cover)))

        texts = LinearLayout(context)
        texts.setOrientation(1)
        texts.setPadding(_dp(10), 0, _dp(4), 0)
        weight = Linear(0, -2)
        weight.weight = 1.0
        self.slider.addView(texts, weight)
        self.title = TextView(context)
        self.title.setTextSize(2, 14.0)
        self.title.setIncludeFontPadding(False)
        self.title.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        self.artist = TextView(context)
        self.artist.setTextSize(2, 12.0)
        self.artist.setIncludeFontPadding(False)
        for view in (self.title, self.artist):
            view.setSingleLine(True)
            view.setEllipsize(TruncateAt.END)
            texts.addView(view, Linear(-1, -2))

        self.prev = self.button(context, tr("Предыдущая"), lambda: self.switch(1))
        self.glyph(self.prev, GLYPH_PREVIOUS, 20.0)
        self.pause = self.button(context, tr("Пауза"), self.toggle_pause)
        self.next = self.button(context, tr("Следующая"), lambda: self.switch(-1))
        self.glyph(self.next, GLYPH_NEXT, 20.0)
        self.popup = self.button(context, tr("Плеер поверх других приложений"),
                                 lambda: self.plugin.popup.open(self.player.sheet))
        self.glyph(self.popup, GLYPH_POPUP, 20.0)
        self.show_skips()

        # M3E right-side 46dp wavy progress ring + centered 32dp Play/Pause button (GONE outside M3E)
        ring_sz = _dp(M3E_RING)
        play_sz = _dp(M3E_PLAY)
        self.m3e_ring_wrap = FrameLayout(context)
        touch_sz = _dp(48)
        inset = (touch_sz - ring_sz) // 2
        self.m3e_ring_wrap.setPadding(inset, inset, inset, inset)
        self.m3e_ring_wrap.setClipChildren(False)
        self.m3e_ring_wrap.setVisibility(8)
        self.m3e_ring_wrap.setContentDescription(tr("Пауза"))

        def m3e_pause_pressed(v):
            try:
                self.toggle_pause()
            except Exception as e:
                self.plugin.report("mini player", e)

        self.m3e_ring_wrap.setOnClickListener(OnClickListener(m3e_pause_pressed))
        self.listeners.append(self.m3e_ring_wrap)
        self.m3e_play_btn = FrameLayout(context)
        self.m3e_play_btn.setClipChildren(False)
        self.m3e_play_btn.setClickable(False)
        self.m3e_play_btn.setFocusable(False)
        self.m3e_play_bg = View(context)
        self.m3e_play_bg.setClickable(False)
        self.m3e_play_bg.setFocusable(False)
        self.m3e_play_btn.addView(self.m3e_play_bg, Params(play_sz, play_sz, 17))
        self.m3e_play_icon = ImageView(context)
        self.m3e_play_icon.setScaleType(ScaleType.CENTER)
        self.m3e_play_icon.setClickable(False)
        self.m3e_play_icon.setFocusable(False)
        self.m3e_play_btn.addView(self.m3e_play_icon, Params(play_sz, play_sz, 17))
        self.m3e_ring_wrap.addView(self.m3e_play_btn, Params(play_sz, play_sz, 17))
        self.row.addView(self.m3e_ring_wrap, Linear(touch_sz, touch_sz))

        # the progress: a hairline along the card's bottom edge
        self.line_back = View(context)
        self.card.addView(self.line_back, Params(-1, max(1, _dp(2)), 80))
        self.line = View(context)
        self.line.setPivotX(0.0)
        self.line.setScaleX(0.0)
        self.card.addView(self.line, Params(-1, max(1, _dp(2)), 80))

        self.asked = Asked(self.answer, lambda e: self.plugin.report("mini player touch", e))
        self.touch("attach", self.card, self.root, self.slider, self.m3e_hint_left, self.m3e_hint_right, self.asked)
        add_own_view(self.player.layout, self.root)
        self.apply_look()
        self.sync_m3e()
        self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))

    def button(self, context, description, action):
        button = jclass("android.widget.ImageView")(context)
        button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        button.setContentDescription(description)

        def pressed(v):
            try:
                action()
            except Exception as e:
                self.plugin.report("mini player", e)
        self.listeners.append(button)
        button.setOnClickListener(OnClickListener(pressed))
        size = _dp(40)
        self.row.addView(button, jclass("android.widget.LinearLayout$LayoutParams")(size, _dp(44)))
        return button

    def show_skips(self):
        if self._m3e_active:
            for button in (self.prev, self.next):
                button.setVisibility(8)
            return
        seen = 0 if skips(self.plugin.get_setting) else 8
        for button in (self.prev, self.next):
            button.setVisibility(seen)

    @staticmethod
    def glyph(view, kind, size):
        """The plugin's own transport icon (sculpt.Glyph), the same in every client."""
        apply = sculpt_method("sculpt.Glyph", "apply")
        if apply is not None:
            apply.invoke(None, view, JInteger(kind), JFloat(float(size)))
            return True
        return False

    @staticmethod
    def icon(view, names):
        res = view.getContext().getResources()
        package = view.getContext().getPackageName()
        for name in names:
            resource = res.getIdentifier(name, "drawable", package)
            if resource:
                view.setImageResource(resource)
                return

    def _tint_m3e_play(self):
        pal = self._m3e_pal
        if pal is None or self.m3e_play_icon is None:
            return
        mode = getattr(self, "_src_in", None)
        if mode is None:
            mode = self._src_in = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        icon_col = pal["on_primary_container"] if self.paused else pal["on_surface"]
        self.m3e_play_icon.setColorFilter(jint(_signed(icon_col)), mode)

    def _update_m3e_ring(self, progress, playing):
        pal = self._m3e_pal
        if not self._m3e_active or pal is None or self.m3e_ring_wrap is None:
            return
        ring_c = int(pal["primary"])
        track_c = int(pal["surface_highest"])
        play_bg_c = int(pal["primary_container"])
        try:
            if not self._m3e_ring_attached:
                attach = sculpt_method("sculpt.M3eDock", "attachMiniRing")
                if attach is not None:
                    attach.invoke(None, self.m3e_ring_wrap, self.m3e_play_bg,
                                  JInteger(ring_c), JInteger(track_c), JInteger(play_bg_c))
                    self._m3e_ring_attached = True
            upd = sculpt_method("sculpt.M3eDock", "updateMiniRing")
            if upd is not None and self._m3e_ring_attached:
                upd.invoke(None, self.m3e_ring_wrap, JFloat(float(progress)), JBoolean(bool(playing)),
                           JInteger(ring_c), JInteger(track_c), JInteger(play_bg_c))
        except Exception as e:
            self.plugin.report("mini player ring", e)

    def _paint_m3e(self, colors):
        pal = m3e.tonal_palette(colors, area="mini")
        self._m3e_pal = pal
        glass_on = self._m3e_glass_wanted()
        bg_c = pal["glass_bg"] if glass_on else pal["surface_high"]
        key = ("m3e", bg_c, pal["on_surface"], pal["on_surface_var"], pal["primary"],
               pal["primary_container"], pal["on_primary_container"],
               pal["secondary_container"], pal["on_secondary_container"], pal["surface_highest"], glass_on)
        if getattr(self, "_last_color_key", None) != key:
            self._last_color_key = key
            self.plate.setStroke(0, 0)
            self.plate.setColor(_signed(bg_c))
            self.plate.setCornerRadius(float(_dp(M3E_RADIUS)))
            self.title.setTextColor(_signed(pal["on_surface"]))
            self.artist.setTextColor(_signed(pal["on_surface_var"]))
            self.text_color = _signed(pal["on_surface"])
            self.accent = _signed(pal["primary"])
            c_rad = _dp(M3E_COVER / 2.0)
            self.corner = float(c_rad)
            self.cover.setRoundRadius(c_rad)
            if self.cover_plate is not None:
                self.cover_plate.setStroke(0, 0)
                self.cover_plate.setColor(_signed(pal["surface_highest"]))
                self.cover_plate.setCornerRadius(float(c_rad))
            mode = getattr(self, "_src_in", None)
            if mode is None:
                mode = self._src_in = jclass("android.graphics.PorterDuff$Mode").SRC_IN
            for bg, view in ((self.m3e_hint_left_bg, self.m3e_hint_left),
                             (self.m3e_hint_right_bg, self.m3e_hint_right)):
                if bg is not None:
                    bg.setStroke(0, 0)
                    bg.setColor(_signed(pal["secondary_container"]))
                if view is not None:
                    view.setColorFilter(jint(_signed(pal["on_secondary_container"])), mode)
            self._tint_m3e_play()
            ring_c = int(pal["primary"])
            track_c = int(pal["surface_highest"])
            play_bg_c = int(pal["primary_container"])
            try:
                if not self._m3e_ring_attached and self.m3e_ring_wrap is not None:
                    attach = sculpt_method("sculpt.M3eDock", "attachMiniRing")
                    if attach is not None:
                        attach.invoke(None, self.m3e_ring_wrap, self.m3e_play_bg,
                                      JInteger(ring_c), JInteger(track_c), JInteger(play_bg_c))
                        self._m3e_ring_attached = True
                        upd = sculpt_method("sculpt.M3eDock", "updateMiniRing")
                        if upd is not None:
                            message = self.message()  # sculpt.MiniClock moves the ring without this object
                            prog = max(0.0, self.progress if message is None else float(message.audioProgress))
                            playing = self.paused is False
                            upd.invoke(None, self.m3e_ring_wrap, JFloat(float(prog)), JBoolean(bool(playing)),
                                       JInteger(ring_c), JInteger(track_c), JInteger(play_bg_c))
                elif self._m3e_ring_attached and self.m3e_ring_wrap is not None:
                    set_c = sculpt_method("sculpt.M3eDock", "setMiniRingColors")
                    if set_c is not None:
                        set_c.invoke(None, self.m3e_ring_wrap,
                                     JInteger(ring_c), JInteger(track_c), JInteger(play_bg_c))
            except Exception as e:
                self.plugin.report("mini player ring", e)
        self._sync_m3e_glass()

    def colors(self, colors, moving=False, ahead=False):
        if self.root is None or colors is None:
            return
        self.colors_now = colors
        self.sync_m3e()
        self.colors_dirty = not ahead and not self.shown and self.root.getVisibility() != 0
        if self.colors_dirty:
            return  # nobody sees it now: painted when it comes up (a change of colors calls this on every frame)
        if self._m3e_active:
            self._paint_m3e(colors)
            return
        ColorUtils = getattr(self, "_cu", None)
        if ColorUtils is None:
            ColorUtils = self._cu = jclass("androidx.core.graphics.ColorUtils")
        from . import theme_colors
        from .library_ui import GLASS_EDGE, shaped
        colors = theme_colors.source(colors, self.plugin, "mini")
        pal_tg = theme_colors.palette(colors, plugin=self.plugin, area="mini")
        if pal_tg is not None:
            surface = int(pal_tg["surfaceContainer"])
            sec_c = int(pal_tg["textSecondary"])
            accent_c = int(pal_tg["accent"])
        else:
            try:
                surface = int(getattr(colors, self.look.mini_fill))
            except Exception:
                surface = int(ColorUtils.blendARGB(colors.background, colors.tonal, 0.5))
            sec_c = int(colors.textSecondary)
            accent_c = int(colors.accent)
        text_c = int(colors.text)
        icon_c = int(colors.icon)
        if pal_tg is None and self.look.mini_fill == "tonal":
            sec_c = int(ColorUtils.blendARGB(text_c, surface, 0.25))  # the muted words are for the darker container
        radius = int(shaped(_dp(self.look.mini_cover_radius)))
        plate_r = self.radius()
        key = (surface, text_c, sec_c, icon_c, accent_c, radius, plate_r)
        if getattr(self, "_last_color_key", None) != key:
            prev = getattr(self, "_last_color_key", None)
            self._last_color_key = key
            if prev is None or prev[0] != surface:
                self.plate_color = int(ColorUtils.setAlphaComponent(surface, 255))
                self.plate.setColor(self.plate_color)
            if prev is None or prev[6] != plate_r:
                self.plate.setCornerRadius(plate_r)
            if prev is None or prev[4] != accent_c:
                self.plate.setStroke(_dp(1) if self.look.glass else 0,
                                     ColorUtils.setAlphaComponent(accent_c, GLASS_EDGE))
            if prev is None or prev[1] != text_c:
                self.title.setTextColor(text_c)
                self.line_back.setBackgroundColor(ColorUtils.setAlphaComponent(text_c, 28))
                if self.cover_plate is not None:
                    self.cover_plate.setColor(ColorUtils.setAlphaComponent(text_c, 24))
            if prev is None or prev[2] != sec_c:
                self.artist.setTextColor(sec_c)
            self.text_color = text_c
            if prev is None or prev[3] != icon_c:
                mode = getattr(self, "_src_in", None)
                if mode is None:
                    mode = self._src_in = jclass("android.graphics.PorterDuff$Mode").SRC_IN
                for button in (self.prev, self.pause, self.next, self.popup):
                    button.setColorFilter(jint(icon_c), mode)
            if prev is None or prev[4] != accent_c or prev[1] != text_c:
                self.line.setBackgroundColor(text_c if self.look.mini_line == "text" else accent_c)
            self.accent = accent_c
            if prev is None or prev[5] != radius:
                self.corner = float(radius)
                self.cover.setRoundRadius(radius)
                if self.cover_plate is not None:
                    self.cover_plate.setCornerRadius(float(radius))
        if not moving:
            self.apply_viz()

    # -- the visualizer (sculpt.MiniViz)

    def apply_viz(self):
        if self.root is None:
            return
        if self._m3e_active:
            self.viz_top.setVisibility(8)
            self.viz_back.setVisibility(8)
            try:
                release = sculpt_method("sculpt.MiniViz", "release")
                if release is not None:
                    release.invoke(None)
            except Exception:
                pass
            return
        mode = self.viz_mode()
        self.viz_top.setVisibility(0 if mode == VIZ_TOP else 8)
        self.viz_back.setVisibility(0 if mode == VIZ_BACK else 8)
        try:
            if mode == VIZ_OFF:
                release = sculpt_method("sculpt.MiniViz", "release")
                if release is not None:
                    release.invoke(None)
                return
            attach = sculpt_method("sculpt.MiniViz", "attach")
            style = sculpt_method("sculpt.MiniViz", "style")
            if attach is None or style is None:
                return
            from java import jarray, jfloat, jint
            from .common import VIS_BARS, VIS_LAYERS, BAR_RADIUS
            from .styles import theme_get
            get = lambda k, d=None: theme_get(self.plugin, k, d)
            density = int(get("vis_density", 1))
            count = int(get("vis_bars", None) or VIS_BARS[density if 0 <= density < len(VIS_BARS) else 1])
            color_mode = int(get("vis_color_mode", 0))
            classic = int(self.plugin.get_setting("mini_viz_color", VIZ_COVER)) == VIZ_CLASSIC
            from . import theme_colors
            use_cover_mini = theme_colors.use_cover(self.plugin, "mini")
            acc = int(self.accent) if getattr(self, "accent", None) is not None else -1
            parts = (self.parts or self.player_parts()) if use_cover_mini else (acc, acc, acc)
            if not use_cover_mini:
                color_mode = 2
            if classic:
                # one color, the title's, in three depths: quiet beside the cover instead of its bright colors
                text = getattr(self, "text_color", None)
                text = int(text) if text is not None else -1
                rgb = text & 0x00FFFFFF
                parts = tuple(_signed(rgb | (a << 24)) for a in (0xFF, 0xB0, 0x70))
                color_mode = 0
            elif color_mode == 2:
                parts = (self.accent, self.accent, self.accent)
            if mode == VIZ_TOP:
                # the cover's colors were drawn at 235 of 255 and shouted over the card: softer now
                fill, alpha = 1.0, (150 if classic else 180)
            else:
                # behind the cover and the words: softened only a little (BroNik 2026-12-11: at 64 they read as if
                # behind the card itself)
                fill, alpha = VIZ_BACK_FILL[self.viz_height()], (125 if classic else 160)
            params = jarray(jfloat)([float(v) for layer in VIS_LAYERS for v in layer])
            attach.invoke(None, self.viz_top if mode == VIZ_TOP else self.viz_back)
            style.invoke(None, JInteger(count), JFloat(float(fill)), jarray(jint)([int(c) for c in parts]),
                         JInteger(color_mode), JInteger(int(get("vis_style", 0))), JInteger(alpha), JBoolean(False),
                         params, JFloat(float(_dp(BAR_RADIUS))))
        except Exception as e:
            self.plugin.report("mini player visualizer", e)

    def player_parts(self):
        """The player's bars' colors for this song if it has them, else ones from the accent."""
        from .visualizer import vivid_parts
        visualizer = getattr(self.player, "visualizer", None)
        if visualizer is not None and visualizer.parts is not None:
            return tuple(visualizer.parts)
        return tuple(vivid_parts([self.accent]))

    def read_palette(self):
        """The cover on the card changed: the bars take its colors, as the player's do (visualizer.cover_palette)."""
        if self._m3e_active:
            return
        receiver = self.cover.getImageReceiver()
        bitmap = receiver.getBitmap() if receiver is not None else None
        if bitmap is None or bitmap.isRecycled() or self.viz_mode() == VIZ_OFF:
            return
        key = bitmap.hashCode()
        if key == self.palette_cover:
            return
        self.palette_cover = key
        from .visualizer import cover_palette, vivid_parts
        try:
            self.parts = tuple(vivid_parts(cover_palette(bitmap) or [self.accent]))
        except Exception as e:
            self.parts = None
            self.plugin.report("mini player colors", e)
        self.apply_viz()

    def viz_changed(self):
        """Settings changed the visualizer's place or height, or the buttons."""
        self.sync_m3e()
        if self.root is not None:
            self.show_skips()
        self.apply_viz()
        if self._m3e_active and self.colors_now is not None:
            self._last_color_key = None
            self.colors(self.colors_now)
        if self.shown:
            self.pad_screens()
        if self.root is not None:
            self.player.layout.requestLayout()

    @staticmethod
    def wake_viz():
        method = sculpt_method("sculpt.MiniViz", "wake")
        if method is not None:
            method.invoke(None)

    # -- size and place (Player.measure / Player.place)

    def measure(self, measure, pane):
        if self.root is not None:
            self.sync_m3e()
            from . import landscape
            # the bars' room first: set during this measure pass, a later setLayoutParams would wait for a pass
            # that never comes (the layout is already being laid out), and the room kept its old height
            extra = self.extra()
            params = self.viz_top.getLayoutParams()
            if params.height != max(1, extra):
                params.height = max(1, extra)
            _, width = landscape.float_span(0, pane, self.side_dp(), self.player.landscape, dp=_dp)
            measure(self.root, width, _dp(self.card_height_dp()) + extra)

    def place(self, put, pane_left, panel_top):
        if self.root is None:
            return
        self.stood = (pane_left, panel_top)
        self.sync_m3e()
        from . import landscape
        _, content_width = self.player.content_span()
        left, width = landscape.float_span(pane_left, content_width, self.side_dp(), self.player.landscape, dp=_dp)
        if self._m3e_active:
            usable_bottom = panel_top if self.player.cramped else (
                panel_top + (self.player.panel_h if self.player.dock_side == "bottom" else 0)
            )
            self.base_top = usable_bottom - _dp(self._m3e_bottom_dp()) - _dp(M3E_HEIGHT)
        else:
            self.base_top = panel_top - _dp(self.gap_dp()) - _dp(self.look.mini_h) - self.extra()
        top_limit = _dp(TOP_LIMIT)
        if self.player.landscape:
            top_limit = max(_dp(8), self.player.plugin.layout_fields.int(self.player.layout, "contentTop") + _dp(8))
        self.max_offset = float(max(0, self.base_top + self.extra() - top_limit))
        put(self.root, left, self.base_top)
        clamped = max(0.0, min(self.offset, self.max_offset))
        if clamped != self.offset:
            # the room shrank (rotation, a taller tab bar): the card comes down inside it
            self.offset = clamped
            if self.gesture is None and self.shown and not self.immersive_hidden:
                if self._m3e_active:
                    m3e.move(self.root, -clamped)
                else:
                    self.root.setTranslationY(-clamped)
        if self._m3e_active:
            self._m3e_glass_box = (int(left), int(self.base_top - round(self.offset)), int(width), int(_dp(M3E_HEIGHT)))
            self._sync_m3e_glass()

    def stand(self):
        """At its place over the tab that comes now, before the next layout: the player folds into it (Morph.shrink)."""
        if self.root is None or self.stood is None:
            return False

        def sized(view, width, height):
            spec = jclass("android.view.View$MeasureSpec")
            view.measure(spec.makeMeasureSpec(int(width), spec.EXACTLY), spec.makeMeasureSpec(int(height), spec.EXACTLY))

        def put(view, x, y):
            view.layout(int(x), int(y), int(x) + view.getMeasuredWidth(), int(y) + view.getMeasuredHeight())

        self.root.animate().cancel()
        if self._m3e_active:
            m3e.stop_motion(self.root)
            self.root.setScaleX(1.0)
            self.root.setScaleY(1.0)
        self.measure(sized, self.player.content_span()[1])
        self.place(put, self.stood[0], self.player.float_floor(self._m3e_active))  # the tab's, not the Queue's
        self.player.float_stood = self.player.float_key()
        self.root.setAlpha(1.0)
        self.root.setTranslationY(-self.offset)
        return True

    # -- shown with every tab but the player

    def tab_changed(self, index):
        self.sync_m3e()
        # songs chosen (selection.py): their panel stands here instead
        on_lyrics = self._m3e_active and self.over_lyrics and index == PANEL_ACTIVE
        shown = ((index != PANEL_ACTIVE or on_lyrics) and self.over_queue(index) and self.enabled() and self.message() is not None
                 and not self.choosing() and self.plugin.popup.cover is None)  # the popup player stands in for it
        was_shown = self.shown
        self.show(shown)
        if shown:
            if was_shown:
                # switching between tabs may have just built this tab (queue_screen or a new stack)
                try:
                    self.pad_screens(only=index)
                except Exception as e:
                    self.plugin.report("mini player room", e)
            # another tab under the card: once laid out, the card steps off its search field or back home
            run_on_ui_thread(self.step_aside, 80)

    def song_came(self):
        """A song under an open tab. The player may have opened with none (the last one comes back a moment later, after
        a start of the client): the card is hidden then, and nothing else would look again (P-216)."""
        if not self.shown and not self.disposed and self.player.fold.target is None:  # a fold's end looks itself
            self.tab_changed(self.player.active_tab)

    def over_queue(self, index):
        """Not over the Queue open whole without the Player button (fold.py), unless the design keeps it there."""
        return index != PANEL_QUEUE or not self.player.fold.on or bool(getattr(current_look(), "queue_mini", False))

    def choosing(self):
        selection = getattr(self.player, "selection", None)
        return selection is not None and selection.active()

    def step_aside(self):
        if self.disposed or not self.shown or self.gesture is not None or self.root is None or self.immersive_hidden:
            return
        if self.player.fold.target is not None:
            return  # a tab is on its way in or out (fold.py): its fields are not in their places, and it calls here again
        if self._m3e_active and self.over_lyrics and self.player.active_tab == PANEL_ACTIVE:
            target = 0.0
        else:
            try:
                self.fields = self.input_fields()
            except Exception as e:
                self.plugin.report("mini player fields", e)
                return
            target = self.avoid(0.0)
        if abs(target - self.offset) < 1.0:
            return
        self.offset = target
        if self._m3e_active:
            m3e.move(self.root, -target)
        else:
            interpolator = jclass("android.view.animation.DecelerateInterpolator")(1.6)
            self.root.animate().translationY(-target).setInterpolator(interpolator).setDuration(220).start()
        if self._m3e_active and self._m3e_glass_box is not None:
            l, _, w, h = self._m3e_glass_box
            self._m3e_glass_box = (l, int(self.base_top - round(self.offset)), w, h)
            self._sync_m3e_glass()

    def show(self, shown):
        if self.root is None or shown == self.shown:
            return
        self.sync_m3e()
        self.shown = shown
        root = self.root
        root.animate().cancel()
        if shown:
            root.setScaleX(1.0)
            root.setScaleY(1.0)
            root.setTransitionAlpha(1.0)  # fold.py leaves it unseen under the player open whole
            readied, self.readied = self.readied and not self.colors_dirty, False
            if not readied:
                self.fill()
            self.to_front()
            if readied:
                self.update()
            if self._m3e_active and self.over_lyrics and self.player.active_tab == PANEL_ACTIVE:
                self.fields = []
                self.offset = 0.0
            else:
                try:
                    self.fields = self.input_fields()
                    self.offset = self.avoid(0.0)
                except Exception as e:
                    self.plugin.report("mini player fields", e)
            if self._m3e_active and (self.immersive_hidden or self.player.keyboard_hid):
                m3e.stop_motion(root)
                root.setVisibility(4)
                root.setAlpha(0.0)
                root.setTranslationY(float(-self.offset + _dp(44)))
                self._m3e_hits(False)
                self._hide_m3e_glass()
            else:
                was_hidden = root.getVisibility() != 0
                root.setVisibility(0)
                if self._m3e_active:
                    self._m3e_hits(True)
                    if was_hidden:
                        root.setTranslationY(-self.offset + _dp(8))
                    m3e.move(root, -self.offset)
                    self._sync_m3e_glass()
                else:
                    self.card.setClickable(True)
                    root.setTranslationY(-self.offset + _dp(8))
                    root.animate().alpha(1.0).translationY(-self.offset).setDuration(FADE_MS).start()
            if not self._m3e_active:
                self.wake_viz()
            if not self.ticking:
                self.ticking = True
                self.start_clock()
        else:
            self.stop_clock()
            self._hide_m3e_glass()
            from .library_ui import Run
            end = Run(lambda: root.setVisibility(8) if not self.shown else None)
            # held until the fade ends; not in self.runs, which also holds a running swipe's ends: dropping them
            # left the song's cover and words half transparent for good (BroNik 2026-12-11)
            self.fade_end = end
            if self._m3e_active:
                self._m3e_hits(False)
                m3e.move(root, -self.offset, alpha=0.0, done=end)
            else:
                root.animate().alpha(0.0).setDuration(FADE_MS).withEndAction(end).start()
            readied = False
        if readied:
            return  # the room is there already
        try:
            self.pad_screens()
        except Exception as e:
            self.plugin.report("mini player room", e)

    def fill(self):
        run_parts(self.filling())

    def filling(self):
        if self.colors_dirty or (self._m3e_active and self._m3e_pal is None and self.colors_now is not None):
            self.colors(self.colors_now, ahead=True)
            yield
        self.rest_slider()
        self.update(force=True)

    def readying(self):
        """The card and the room under it, made in parts while the player stands over them (Fold.ready_tab)."""
        def wanted():
            return not (self.root is None or self.disposed or self.shown or not self.enabled() or self.message() is None)

        if not wanted():
            return
        self.sync_m3e()
        for _ in self.filling():
            yield
            if not wanted():  # it came meanwhile, by itself
                return
        yield
        if not wanted():
            return
        self.pad_screens(True)
        yield
        if not wanted():
            return
        self.to_front()
        self.root.setVisibility(4)  # not 8: coming from there it would have the whole player laid out under the finger
        self.readied = True

    def to_front(self):
        """bringToFront() lays the whole player out again, on top already or not."""
        layout = self.player.layout
        if layout.indexOfChild(self.root) != layout.getChildCount() - 1:
            self.root.bringToFront()

    # -- the room under the tabs' lists: they run on behind the card, and their ends can scroll out from under it

    def pad_screens(self, ahead=False, only=None):
        """only: the tab that opened; the others have their room, unless it changed."""
        if not self.shown and not ahead:
            room = 0
        elif self._m3e_active:
            if self.player.dock_side != "bottom":
                room = _dp(M3E_HEIGHT + M3E_EDGE_BOTTOM + 8.0)
            else:
                room = max(_dp(M3E_HEIGHT + 16.0),
                           _dp(self._m3e_bottom_dp() + M3E_HEIGHT) - self.player.panel_h + _dp(8))
        else:
            room = _dp(self.look.mini_h) + _dp(self.gap_dp()) + self.extra()
        selection = getattr(self.player, "selection", None)
        if selection is not None:
            room = max(room, selection.room())
        if room != self.room_now:
            only = None
        self.room_now = room
        for panel, stack in self.player.stacks():
            root = stack.pages if stack is not None else None
            if root is None or only is not None and panel != only and root.hashCode() in self.watched:
                continue
            if root.hashCode() not in self.watched:
                listener = _Added(self)
                self.runs.append(listener)
                root.setOnHierarchyChangeListener(listener)
                self.watched.add(root.hashCode())
            self.pad_tree(root, room)
        queue = getattr(self.player, "queue_screen", None)
        if queue is not None and queue.list is not None:
            queue.pad(self.player.queue_room(room))  # the queue tab is not a stack: its list gets the room too

    @staticmethod
    def tag_of(view):
        try:
            return str(view.getTag() or "")
        except Exception:
            return ""

    def pad_tree(self, view, room, depth=0):
        if view is None or depth > 9:
            return
        if self.scroller_types is None:
            types = []
            for name in SCROLLERS:
                try:
                    types.append(jclass(name))
                except Exception:
                    pass
            self.scroller_types = tuple(types)
        if any(isinstance(view, kind) for kind in self.scroller_types):
            card = sculpt_method("sculpt.Glass", "card")  # beside the room under the tab bar (Glass.underlay)
            if card is not None:
                card.invoke(None, view, jint(room))
            return  # a list's own rows are not looked into
        tag = self.tag_of(view)
        if tag == QUEUE_LIST_TAG:
            pad = sculpt_method("sculpt.QueueList", "pad")
            if pad is not None:
                pad.invoke(None, view, jint(room))
            return
        if tag == FENCE_TAG:
            pad = sculpt_method("sculpt.Fence", "pad")
            if pad is not None:
                pad.invoke(None, view, jint(room))
            return
        if isinstance(view, jclass("android.view.ViewGroup")):
            for i in range(view.getChildCount()):
                try:
                    child = view.getChildAt(i)
                except Exception:
                    continue  # a view of the plugin's own Java: Python cannot hold it
                self.pad_tree(child, room, depth + 1)

    def raise_up(self):
        """A tab's screen was just added to the layout, over the card: the card goes back on top."""
        if self.root is not None and self.shown:
            self.to_front()
            if self._m3e_active:
                self._sync_m3e_glass()

    @property
    def cover_wanted(self):
        return self._cover_wanted

    @cover_wanted.setter
    def cover_wanted(self, path):
        changed = (path is None) != (self._cover_wanted is None)
        self._cover_wanted = path
        if changed and self.clock is not None:
            sculpt_method("sculpt.MiniClock", "asks").invoke(None, JBoolean(path is not None))

    def start_clock(self):
        """Java's clock moves the line and wakes Python for what changed; without the DEX Python looks itself."""
        if self.disposed or not self.shown:
            self.ticking = False
            return
        start = sculpt_method("sculpt.MiniClock", "start")
        if start is None:
            if self.clock is None:
                run_on_ui_thread(self.tick, TICK_MS)
            return
        from .library_ui import Run
        if self.clock is None:
            self.clock = Run(self.woken)
        ring = self.m3e_ring_wrap if self._m3e_active else None
        start.invoke(None, self.clock, self.cover.getImageReceiver(), None if self._m3e_active else self.line, ring)
        if self._cover_wanted is not None:
            sculpt_method("sculpt.MiniClock", "asks").invoke(None, JBoolean(True))

    def stop_clock(self):
        clock, self.clock = self.clock, None
        if clock is not None:  # Python's own tick ends by itself
            self.ticking = False
            clock.action = None
            sculpt_method("sculpt.MiniClock", "stop").invoke(None, clock)

    def woken(self):
        if self.disposed or not self.shown:
            self.stop_clock()
            return
        try:
            self.update()
        except Exception as e:
            self.stop_clock()
            self.plugin.report("mini player", e)

    def tick(self):
        if self.disposed or not self.shown:
            self.ticking = False
            return
        if not self.sliding:
            try:
                self.update()
            except Exception as e:
                self.ticking = False
                self.plugin.report("mini player", e)
                return
        run_on_ui_thread(self.tick, TICK_MS)

    # -- touches on the card

    @staticmethod
    def touch(name, *args):
        """A call to sculpt.MiniTouch, which follows the finger."""
        method = sculpt_method("sculpt.MiniTouch", name)
        return method.invoke(None, *args) if method is not None else None

    @property
    def gesture(self):
        """What a finger on the card does now (GESTURES)."""
        return GESTURES[int(self.touch("gesture") or 0)]

    @property
    def sliding(self):
        return self._sliding

    @sliding.setter
    def sliding(self, value):
        """A song slides out or in: the finger does not have its contents then."""
        self._sliding = value
        self.touch("sliding", JBoolean(bool(value)))

    def begin(self, gesture):
        self.touch("go", JInteger(GESTURES.index(gesture)), JFloat(float(self.offset)), JBoolean(self._m3e_active))

    def answer(self, what, arg, event):
        if self.disposed:
            return False
        if what == MOVES:
            self.begin("swipe" if arg == 1 else self.lift_kind())
        elif what == HELD_LONG:
            self.pressed_long()
        elif what == GROWN:
            self.plugin.morph.settle(arg == 1, self.grown)
        elif what == SWIPED:
            dx, speed = self.touch("went")
            self.release_swipe(float(dx), float(speed))
        else:  # TAPPED, LIFTED
            self.open_player()
        return True

    def pressed_long(self):
        """The finger has stood still on the card: the song's menu (BroNik 2026-12-18)."""
        if not self.shown or self.sliding:
            return
        message = self.message()
        if message is None:
            return
        self.begin("menu")
        try:
            self.card.performHapticFeedback(0)  # LONG_PRESS
            from .song_menu import MiniSongMenu
            MiniSongMenu(self.player, message).show()
        except Exception as e:
            self.plugin.report("mini player menu", e)

    def menu_closed(self):
        """The client's menu takes the touches of the view it opened from and does not give them back."""
        if self.disposed or self.card is None:
            return
        self.touch("listen")

    # -- out of the way: the card steps off a search field it would stand over

    def card_span(self, offset):
        """The card's top (with the bars over it) and bottom in the player for a given offset."""
        top = self.base_top - offset
        return top, top + self.extra() + _dp(self.card_height_dp())

    def beside(self, top, bottom):
        """Offsets that put the card (and its bars) just below a field (top, bottom), then just above it."""
        gap = _dp(AVOID_GAP)
        return (float(self.base_top - (bottom + gap)),
                float(self.base_top + self.extra() + _dp(self.card_height_dp()) - (top - gap)))

    def avoid(self, offset):
        """offset, or the nearest offset beside the fields the card would cover there."""
        for _ in range(3):  # stepping off one field may land on the next
            card_top, card_bottom = self.card_span(offset)
            hit = next(((t, b) for t, b in self.fields if card_top < b and card_bottom > t), None)
            if hit is None:
                return offset
            places = [o for o in self.beside(*hit) if 0.0 <= o <= self.max_offset]
            if not places:
                return offset
            offset = min(places, key=lambda o: abs(o - offset))
        return offset

    def input_fields(self):
        """The search fields (and other inputs) on the open tab's screen, (top, bottom) in the player: the card
        stands beside them, not over them."""
        stack = dict(self.player.stacks()).get(self.player.active_tab)
        root = stack.pages if stack is not None else None
        if self.player.queue_visible():
            root = self.player.queue_screen.pages
        if root is None or not root.isShown():
            return []
        EditText = jclass("android.widget.EditText")
        View = jclass("android.view.ViewGroup")
        from java import jarray, jint
        here = jarray(jint)(2)
        self.player.layout.getLocationInWindow(here)
        found = []

        def walk(view, depth):
            if depth > 14 or view.getVisibility() != 0:
                return
            tag = self.tag_of(view)
            if tag in (QUEUE_LIST_TAG, FENCE_TAG):
                return  # holds a view of this plugin's own DEX: Python never walks into it
            tagged = tag == FIELD_TAG
            if tagged or isinstance(view, EditText):
                box = view
                parent = view.getParent()
                # a search plate: the rounded field around the text, if it is not much taller than one
                if not tagged and parent is not None and isinstance(parent, View) and parent.getHeight() <= _dp(72):
                    box = parent
                at = jarray(jint)(2)
                box.getLocationInWindow(at)
                top = at[1] - here[1]
                if box.getHeight() > 0 and box.isShown():
                    found.append((top, top + box.getHeight()))
                return
            if isinstance(view, View):
                for i in range(view.getChildCount()):
                    try:
                        child = view.getChildAt(i)
                    except Exception:
                        continue  # a view of this plugin's own DEX from before a reinstall: Python cannot hold it
                    walk(child, depth + 1)

        try:
            walk(root, 0)
        except Exception as e:
            self.plugin.report("mini player fields", e)
        return found[:8]

    # -- swiping: the contents slide out with a motion blur, the song changes, the new one slides in

    def cancel_slide(self):
        method = sculpt_method("sculpt.Slide", "release" if self.disposed else "cancel")
        if method is not None and (self.disposed or self.slider is not None):
            try:
                if self.disposed:
                    method.invoke(None)
                else:
                    method.invoke(None, self.slider)
            except Exception:
                pass
        for animator in list(self.animators):
            try:
                animator.cancel()
            except Exception:
                pass
        self.animators = []

    def rest_slider(self):
        """The song's cover and words fully seen again, unless a swipe is moving them."""
        if not self.sliding:
            self.cancel_slide()
            self.touch("restSlider")

    def release_swipe(self, dx, speed):
        if self._m3e_active:
            for hint in (self.m3e_hint_left, self.m3e_hint_right):
                if hint is not None and float(hint.getAlpha()) > 0.0:
                    m3e.fade(hint, 0.0)
        width = float(max(1, self.card.getWidth()))
        flung = abs(speed) > FLING_PX_S and (speed > 0) == (dx > 0)
        if abs(dx) > width * SWIPE_PART or flung:
            self.switch(1 if dx > 0 else -1, swipe=True, speed=speed)
        else:
            self.slide(self.slider.getTranslationX(), 0.0, 180, 0.0, None,
                       alpha=(float(self.slider.getAlpha()), 1.0), speed=speed)

    def switch(self, direction, swipe=False, speed=0.0):
        """direction -1: the next song (the contents leave to the left), 1: the previous one (to the right).
        swipe: True from a sideways swipe (always goes to the previous song, like MusicPlayerSheet.onSwipe);
        False from the previous/next buttons (the previous button restarts the current song after 10 s)."""
        if self.sliding:
            return
        width = float(max(1, self.slider.getWidth()))
        self.sliding = True
        self.player.hold_behind()  # keep the chat window behind the sheet from drawing during the transition

        def arrived():
            self.sliding = False
            self.slider.setAlpha(1.0)
            self.read_palette()

        def gone():
            if self.disposed:
                return
            controller = self.controller()
            if direction < 0:
                controller.playNextMessage()
            else:
                if swipe:
                    playing = controller.getPlayingMessageObject()
                    if playing is not None:
                        playing.audioProgressSec = 0
                controller.playPreviousMessage()
            # bind the new song while the row is hidden; palette sampling waits until arrived()
            self.update(force=True, palette=False)
            # start the slide-in 2 frames later so its clock begins after the playMessage/bindMessage block and layout;
            # no blur on the way in so RenderThread is free for the new cover and colors
            self.slide(-direction * width * 0.55, 0.0, 240, 0.0, arrived, alpha=(0.0, 1.0), delay_frames=2)

        try:
            self.slide(self.slider.getTranslationX(), direction * width * 0.7, 130, 1.0, gone,
                       alpha=(float(self.slider.getAlpha()), 0.0), speed=speed)
        except Exception as e:
            self.sliding = False  # or no later swipe or button would do anything
            self.rest_slider()
            self.plugin.report("mini player switch", e)

    def slide(self, start, end, duration, blur, done, alpha=None, delay_frames=0, speed=0.0):
        """The slider from start to end (px); blur 1 smears it sideways by its speed (Android 12+)."""
        if self.plugin.power.cut_motion:
            blur = 0.0
        start_alpha, end_alpha = alpha if alpha is not None else (float(self.slider.getAlpha()), 1.0)
        # the method, not the class: what sculpt_class gives is a java.lang.Class, and its run() was an error on every
        # swipe that left the song's cover and words half way out (BroNik 2026-12-12)
        slide = sculpt_method("sculpt.Slide", "spring" if self._m3e_active else "run")
        if slide is not None:
            # every frame in Java (sculpt.Slide); the Python below is only for a DEX that did not load
            finish = None

            def ended():
                if finish in self.runs:
                    self.runs.remove(finish)
                if done is not None and not self.disposed:
                    try:
                        done()
                    except Exception as e:
                        self.sliding = False
                        self.plugin.report("mini player switch", e)

            if done is not None:
                finish = _Done(ended)
                self.runs.append(finish)
            try:
                slide.invoke(None, self.slider, JFloat(float(start)), JFloat(float(end)),
                             JFloat(float(start_alpha)), JFloat(float(end_alpha)),
                             JFloat(float(speed)) if self._m3e_active else JLong(int(duration)),
                             JFloat(float(_dp(BLUR_DP)) * blur),
                             JInteger(int(delay_frames)), finish)
                return
            except Exception as e:
                if finish is not None and finish in self.runs:
                    finish.action = None
                    self.runs.remove(finish)
                self.plugin.report("mini player slide", e)  # the Python way below still changes the song
        if self._m3e_active:
            self.slider.setScaleX(1.0)
            self.slider.setScaleY(1.0)
            self.slider.setTranslationX(float(end))
            self.slider.setAlpha(float(end_alpha))
            if done is not None:
                done()
            return
        from .gestures import Ends, Updates
        Animator = jclass("android.animation.ValueAnimator")
        from java import jarray, jfloat
        animator = Animator.ofFloat(jarray(jfloat)([0.0, 1.0]))
        animator.setDuration(duration)
        animator.setInterpolator(jclass("android.view.animation.DecelerateInterpolator")(1.6))
        sdk = jclass("android.os.Build$VERSION").SDK_INT
        Effect = jclass("android.graphics.RenderEffect") if sdk >= 31 else None
        tile = jclass("android.graphics.Shader$TileMode").DECAL if sdk >= 31 else None
        row = self.slider
        strongest = float(_dp(BLUR_DP)) * blur
        row.setTranslationX(float(start))
        row.setAlpha(float(start_alpha))

        def step(t):
            row.setTranslationX(start + (end - start) * t)
            row.setAlpha(start_alpha + (end_alpha - start_alpha) * t)
            if Effect is not None and strongest > 0.0:
                # the blur follows the speed: strongest where the move is fastest (the start, as it decelerates)
                radius = strongest * (1.0 - t) * (1.0 - t)
                row.setRenderEffect(Effect.createBlurEffect(radius, 0.01, tile) if radius > 0.6 else None)

        def finished():
            step(1.0)
            if Effect is not None:
                row.setRenderEffect(None)
            if animator in self.animators:
                self.animators.remove(animator)
            if done is not None:
                try:
                    done()
                except Exception as e:
                    self.sliding = False
                    self.plugin.report("mini player switch", e)

        updates, ends = Updates(step), Ends(finished)
        animator.addUpdateListener(updates)
        animator.addListener(ends)
        self.animators.append(animator)
        self.runs.extend([updates, ends])
        if delay_frames > 0:
            run_on_ui_thread(animator.start, int(delay_frames) * 16)
        else:
            animator.start()

    # -- the song

    @staticmethod
    def controller():
        return jclass(MEDIA_CONTROLLER).getInstance()

    def message(self):
        try:
            return self.controller().getPlayingMessageObject()
        except Exception:
            return None

    def cover_ready(self, path):
        """A cover found online for a file that had none: the card's, if that song still plays."""
        if not self.disposed and self.cover_awaited(path):
            message = self.message()
            if message is not None:
                self.bind_song_cover(message)

    def update(self, force=False, palette=True):
        if self.disposed or self.root is None:
            return
        message = self.message()
        if message is None:
            self.show(False)
            return
        path = local_path(message)
        key = (message.getDialogId(), message.getId(), path)
        if force or key != self.song:
            self.song = key
            self.bind_song(message, path)
        elif self.cover_wanted is not None:
            self.bind_cover(message, self.cover_wanted)
        paused = bool(self.controller().isMessagePaused())
        paused_changed = force or paused != self.paused
        if paused_changed:
            if not paused and not self._m3e_active:
                self.wake_viz()  # the bars rest while paused
            self.paused = paused
            desc = tr("Играть") if paused else tr("Пауза")
            if self._m3e_active and self.m3e_play_icon is not None:
                if not self.glyph(self.m3e_play_icon, GLYPH_PLAY if paused else GLYPH_PAUSE, 18.0):
                    self.icon(self.m3e_play_icon,
                              ("pip_play_large", "msg_play") if paused else ("pip_pause_large", "msg_pause"))
                self._tint_m3e_play()
                self.m3e_ring_wrap.setContentDescription(desc)
            else:
                if not self.glyph(self.pause, GLYPH_PLAY if paused else GLYPH_PAUSE, 24.0):
                    self.icon(self.pause, ("pip_play_large", "msg_play") if paused else ("pip_pause_large", "msg_pause"))
                self.pause.setContentDescription(desc)
        if palette and not self._m3e_active:
            self.read_palette()
        progress = max(0.0, min(1.0, float(message.audioProgress)))
        prog_changed = force or abs(progress - self.progress) > 0.001
        if prog_changed:
            self.progress = progress
            if not self._m3e_active:
                self.line.setScaleX(progress)
        if self._m3e_active and (paused_changed or prog_changed):
            self._update_m3e_ring(self.progress, not self.paused)

    def bind_song(self, message, path):
        music = self.plugin.music
        track = music.by_path.get(path) if path is not None and music is not None else None
        title = (track or {}).get("title") or message.getMusicTitle() or ""
        artist = (track or {}).get("artist") or message.getMusicAuthor() or ""
        self.title.setText(str(title))
        self.artist.setText(str(artist))
        self.artist.setVisibility(0 if str(artist) else 8)
        self.cover.getImageReceiver().clearImage()
        self.cover_wanted = None
        self.bind_cover(message, path)

    # -- buttons

    def open_player(self):
        if self._m3e_active and self.over_lyrics and self.player.active_tab == PANEL_ACTIVE:
            callback = getattr(self, "on_lyrics_tap", None)
            if callback is not None:
                callback()
                return
            try:
                if self.player.lyricsButton is not None:
                    self.player.lyricsButton.performClick()
                    return
            except Exception:
                pass
        if self.plugin.morph.grow(self.player, self.card, self.cover, self.flying()):
            self.plugin.morph.settle(True, self.grown)
        else:
            self.player.show_tab(PANEL_ACTIVE)

    def flying(self):
        """The card's buttons that become the player's: M3E has play alone, in its ring, and the others come out of it."""
        if self._m3e_active:
            return [None, self.m3e_ring_wrap, None]
        return [self.prev, self.pause, self.next]

    def lift_kind(self):
        """A finger goes up over the card: it grows into the player, or with less motion is lifted a little ("held":
        the fold brings the player instead)."""
        if self._m3e_active and self.over_lyrics and self.player.active_tab == PANEL_ACTIVE:
            return "lift"
        if self.plugin.morph.grow(self.player, self.card, self.cover, self.flying()):
            return "grow"
        return "held" if self.player.fold.on else "lift"

    def grown(self):
        """The card has become the screen: the player comes under the picture, which then melts away."""
        if self.disposed:
            return
        self.player.show_tab(PANEL_ACTIVE, swiped=True)
        self.plugin.morph.leave()

    def toggle_pause(self):
        message = self.message()
        if message is None:
            return
        controller = self.controller()
        if controller.isMessagePaused():
            controller.playMessage(message)
        else:
            controller.pauseMessage(message)
        self.update()

    def dispose(self):
        self.disposed = True
        self.shown = False
        self.stop_clock()
        try:
            for _, stack in self.player.stacks():
                root = stack.pages if stack is not None else None
                if root is not None and root.hashCode() in self.watched:
                    root.setOnHierarchyChangeListener(None)
        except Exception:
            pass
        self.watched = set()
        self.touch("detach", self.card)
        if self.asked is not None:
            self.asked.let_go()
        self.cancel_slide()
        for view in self.listeners:
            try:
                view.setOnClickListener(None)
                view.setOnTouchListener(None)
            except Exception:
                pass
        self.listeners = []
        self.fade_end = None
        for run in self.runs:
            if hasattr(run, "owner"):
                run.owner = None
        self.runs = []
        self.on_lyrics_tap = None
        self._m3e_pal = None
        self._release_m3e_ring()
        self._remove_m3e_glass()
        try:
            method = sculpt_method("sculpt.MiniViz", "release")
            if method is not None:
                method.invoke(None)
        except Exception:
            pass
