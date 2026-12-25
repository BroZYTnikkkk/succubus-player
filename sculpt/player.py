# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import json
import math

from android_utils import OnClickListener, run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger, Long as JLong

from . import m3e, notices
from .i18n import tr
from .icons import drawn as drawn_icon
from .styles import DESIGN_M3E, ReadOnce
from .common import add_own_view, album_repeats, CONFIG, dock_order, main_tab, ALBUM_H, CANVAS_FIELDS, ALBUM_OFFSET, ARTIST_OFFSET, BUTTON, HEADER_H, MARGIN, MEDIA_CONTROLLER, MODE_LYRICS, MODE_PLAYER, MODE_QUEUE, PANEL_ACTIVE, PANEL_H, PANEL_LIBRARY, PANEL_DOWNLOADS, PANEL_MORNYE, PANEL_PLAYLISTS, PANEL_QUEUE, PANEL_SEARCH, PANEL_SETTINGS, PANEL_STACKS, PANEL_TABS, LYRICS_SHIFT, PLAYER_COVERS, SEEK_H, SEEK_LINE, STEP, TEXT_BLOCK, TIME_WIDTH, TITLE_H, TRANSPORT_H, JINTS, _dp, drop_picture, _log, sculpt_method
from .visualizer import Visualizer
from .peeks import Peeks
from .player_taps import Taps
from .cover_swipes import CoverSwipes, call as cover_touch
from .quality import QualityPill
from .lyrics_fx import LyricsEffects
from .ahead import Ahead
from .fold import Fold
from .gestures import TabPager, touch
from .leaving import Leaving
from .music import local_path
from .library_ui import LibraryView, Run, release_on_dismiss
from .queue_ui import QueueScreen
from .mornye_ui import DownloadsView, MornyeView, SearchView
from .playlists_ui import PlaylistsView, ask_name
from .settings_ui import SettingsView
from .mini_player import MiniPlayer
from .selection import Selection

CANVAS_SWIPE_BLUR = 10  # dp: the Canvas video's blur halfway through a swipe to another song
CANVAS_BAND_FADE = 72  # dp: the Canvas video between the header and the tab bar melts into its blurred copy
MAIN_LIFT = 4.5  # dp: the main (search) tab stands this much over the bar under the floor light (tab_marker "floor")
DOCK_SLIDE_MS = 220  # the Queue's tab comes and goes with the choice of songs (choosing_changed)
ACTIVE_LIFT = 3.0  # dp: and the open tab steps this much out of the bar
MAIN_GROW = 1.06  # the main tab, open: it grows instead (and settles a little, clear of the mini player over the
MAIN_SETTLE = 2.0  # bar, dp), and the floor light shines around it, brighter (MAIN_POWER)
MAIN_POWER = 1.8
PAGE_END = 14.0  # dp: without the Player button the player's page ends this much over the system's navigation
SIDE_OVER = 4.0  # dp: how much wider than a bar at a side its tabs are, each way
ICON_OPTICAL = 19.5  # dp: the tab icons' drawings are brought to this optical size, sqrt(width * height) of what is drawn
ICON_OPTICAL_MAIN = 17.0  # dp: the main button's icon, which sits on its pill
ICON_SCALE = (0.85, 1.25)  # how far an icon may be scaled for it
ICON_SCALE_MAIN = 2.0  # the main button's icon may grow more: Home's house (filter_home) is small in its 36 dp picture
_icon_sizes = {}  # resource id -> (drawn width, drawn height) in px of the intrinsic size, measured once a process


CURRENT_SONG = object()  # add_playlist_item: not a song from a list, but the one that plays
MENU_SWAP_MS = 180  # one menu closes before the other opens
M3E_DOCK_GLASS = "m3e_dock"
M3E_GLASS_GAUSS = 2
M3E_LYRICS_TICK_MS = 500
M3E_CAROUSEL_MAX_DP = 312.0
M3E_CAROUSEL_GAP_DP = 12.0
M3E_CAROUSEL_SCALE = 0.86
M3E_DRAG_TAG = "succubus_drag"

_player_refs = {}


def _m3e_run(fn):
    cls = _player_refs.get("m3e_run")
    if cls is None:
        class _M3eRun(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, action):
                super().__init__()
                self.fn = action

            def run(self):
                action = self.fn
                if action is not None:
                    action()
        cls = _player_refs["m3e_run"] = _M3eRun
    return cls(fn)


def _m3e_peek_touch(player, direction):
    cls = _player_refs.get("m3e_peek_touch")
    if cls is None:
        class _M3ePeekTouch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
            def __init__(self, owner, side):
                super().__init__()
                self.player = owner
                self.side = side
                self.start_x = 0.0
                self.start_y = 0.0
                self.slop = 24.0
                self.tracking = False

            def onTouch(self, view, event):
                try:
                    p = self.player
                    if p is None or not p._sides():
                        return False
                    action = event.getActionMasked()
                    if action == 0:  # ACTION_DOWN
                        if float(view.getAlpha()) < 0.1 or (p.coverView is not None and abs(float(p.coverView.getPageOffset())) > 2.0):
                            return False
                        self.start_x = float(event.getRawX())
                        self.start_y = float(event.getRawY())
                        self.slop = float(jclass("android.view.ViewConfiguration").get(view.getContext()).getScaledTouchSlop())
                        self.tracking = True
                        view.setAlpha(0.78)
                        return True
                    if not self.tracking:
                        return False
                    if action == 2:  # ACTION_MOVE
                        return True
                    self.tracking = False
                    view.setAlpha(0.52)
                    if action == 1:  # ACTION_UP
                        dx = float(event.getRawX()) - self.start_x
                        dy = float(event.getRawY()) - self.start_y
                        if abs(dx) <= self.slop and abs(dy) <= self.slop:
                            p._m3e_skip_track(self.side)
                        elif abs(dx) > self.slop and abs(dx) > abs(dy) * 1.2:
                            p._m3e_skip_track(1 if dx < 0 else -1)
                    return True
                except Exception:
                    return False
        cls = _player_refs["m3e_peek_touch"] = _M3ePeekTouch
    return cls(player, direction)


def _src_in():
    mode = _player_refs.get("src_in")
    if mode is None:
        mode = _player_refs["src_in"] = jclass("android.graphics.PorterDuff$Mode").SRC_IN
    return mode


def _color_utils():
    cu = _player_refs.get("cu")
    if cu is None:
        cu = _player_refs["cu"] = jclass("androidx.core.graphics.ColorUtils")
    return cu


def _media_inst():
    inst = _player_refs.get("media")
    if inst is None:
        inst = _player_refs["media"] = jclass(MEDIA_CONTROLLER).getInstance()
    return inst


class Player:
    # what sculpt.Frame draws from, sent to it the moment it changes (frame.py)
    @property
    def player_shift(self):
        """px a finger paging between tabs has moved the player's own views (sculpt.Touch)."""
        return float(touch("shift") or 0.0)

    @property
    def canvas_swipe(self):
        link = getattr(self.plugin, "frame", None)
        return link.swipe_now() if link is not None and link.on else self._canvas_swipe_now

    @canvas_swipe.setter
    def canvas_swipe(self, value):
        self._canvas_swipe_now = value
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.swipe(value)

    @property
    def landing(self):
        return self._landing

    @landing.setter
    def landing(self, value):
        self._landing = value
        cover_touch("landing", JBoolean(bool(value)))
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.soon()

    @property
    def _lyrics_at_zero(self):
        return self._lyrics_zero

    @_lyrics_at_zero.setter
    def _lyrics_at_zero(self, value):
        """Reset from outside the mode change: sculpt.Frame lets its Python part run again."""
        self._lyrics_zero = value
        link = getattr(self.plugin, "frame", None)
        if not value and link is not None:
            link.transitions_dirty()

    @property
    def viewer_open(self):
        """LyricFy's full-screen viewer stands over the player (the module sets it)."""
        return getattr(self, "_viewer_open", False)

    @viewer_open.setter
    def viewer_open(self, value):
        self._viewer_open = value
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.push()  # at once: the viewer opens over a player that must stop drawing now

    @property
    def panel_hidden(self):
        return self._panel_hidden

    @panel_hidden.setter
    def panel_hidden(self, value):
        self._panel_hidden = value
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.soon()

    """One open MusicPlayerSheet: its views and the ones this plugin adds to it."""

    NAMES = ("titleView", "artistView", "seekBar", "timeView", "durationView", "controlsView", "profileButton",
             "lyricsView", "lyricsButton", "queueButton", "moreButton", "speedButton", "repeatButton", "shuffleButton",
             "collapseButton", "headerTitle", "headerSubtitle", "coverView")

    def __init__(self, plugin, sheet):
        self.plugin = plugin
        self.sheet = sheet
        self.layout = plugin.sheet_fields.get(sheet, "playerLayout")
        self.layout_id = self.layout.hashCode()
        # the client's own views, there before build(): on unload everything else in the layout is ours (detach)
        self.client_views = {self.layout.getChildAt(i).hashCode() for i in range(self.layout.getChildCount())}
        for name in self.NAMES:
            setattr(self, name, plugin.sheet_fields.get(sheet, name))
        self.cover_id = self.coverView.hashCode() if self.coverView is not None else 0
        self.album = None
        self.volume = None
        self.equalizer = None
        self.queue_tool = None  # the Queue from the player: in some designs, and in all with no Player button
        self.listeners = []
        self.speed_long_listener = None
        self.icon_ids = {}  # tab button hashCode -> its icon resource (even_icons)
        self.icon_buttons = []  # (button, its icon names): drawn again when the design changes (refresh_icons)
        self.client_icons = {}  # the client's own icons of its buttons the design redraws, to give back
        self.visualizer = None
        self.peeks = None
        self.taps = None
        self.landing = 0  # 1, -1: the covers of a swipe forward or back still fly, the song changes after that (SwipeHook)
        self.effects = None
        self.gestures = None
        self.immersive = None
        self._canvas_blur = None  # {name: CanvasFx.blur or blurBehind}, found when first needed
        self.canvas_swipe = None  # (how far a Canvas video shows, its focus) while a swipe between songs draws it
        self.canvas_swipe_broken = False
        self._no_animator = False  # a client without the sheet's colorAnimator: every step is taken for the last
        self._canvas_swipe = None  # CanvasFx.swipe, found when first needed
        self.canvas_band = False  # the Canvas video stands between the header and the tab bar (sync_canvas_band)
        self._canvas_band_sent = None
        self._canvas_grain = None  # CanvasFx.grain, False when missing or broken
        self._canvas_draw_frame = None
        self._canvas_sq_moved = None
        self._canvas_dock = None
        self._f0 = JFloat(0.0)
        self._f1 = JFloat(1.0)
        self._fneg1 = JFloat(-1.0)
        self._lyrics_at_zero = False
        self._album_alpha = None
        self._like_alpha = None
        self.parting = None  # what a closed player has not let go of yet (let_go)
        self.album_checked = 0.0
        self.tabs = []  # by tab (PANEL_*), shown or not
        self.own_known = (None, [])  # own_views()
        self.dock_turn = 0  # the last change of the panel's tabs while songs are chosen (choosing_changed)
        self.dock_leaves = False  # the Queue's tab is on its way out
        self.dock_falls = False  # the whole bar is, off the Queue (free_queue)
        self.dock = list(range(len(PANEL_TABS)))  # the tabs the panel shows, left to right (setting dock_tabs)
        self.landscape = False
        self.land = None  # landscape.player_geometry() numbers while horizontal, None in portrait
        self.ime_method = None
        self.cramped = False  # lying down with the keyboard open: the dock and the floating cards step out of the screen
        self.panel_h = _dp(PANEL_H)
        self.dock_side = "bottom"  # or "left", "right": a lying player's bar (landscape.dock_side)
        self.dock_up = False  # at a side: the first tab is the lowest one
        self.dock_strip = (0, 0)  # at a side: (left, width) of the tabs' column, px
        self.dock_bar = (0, 0)  # at a side: (left, right) of the whole bar, out to the screen's edge
        self.dock_top = 0  # at a side: where the slots begin, under the status bar
        self.panel_top = 0
        self.float_stood = None  # float_key() at the last layout
        self.page_floor = 0  # where the player's own page ends: at the tab bar, or lower with no bar under it (fold.py)
        self.divider = None
        self.indicator = None
        self.badges = {}  # tab -> the count on its icon
        self.notice_counts = (0, 0)  # updates not looked at: (modules, the player) (notices.py)
        self.notice_listener = None
        self.badge_listener = None
        self.panel_hidden = False
        self.keyboard_hid = False  # hidden for the keyboard, not for the player open whole (hide_panel)
        self.fold = Fold(self)
        self.ahead = Ahead(self)
        self.leaving = Leaving(self)
        self._tints = {}
        self._tab_label_colors = {}
        self._tab_bg_owner = None
        self._tab_pill_pair = None
        self._tab_pill_color = None
        self._floor_attached = False
        self._floor_style = None
        self._pill_size = None
        self._search_accent = None
        self._divider_colors = None
        self._album_color = None
        self._add_ring_color = None
        self._halo_last = None
        self._halo_attach = None
        self._play_beat_cached = None
        self._like_res = None
        self._like_fav = None
        self.context = None
        self.active_tab = PANEL_ACTIVE
        self.bind_dirty = False
        self.library = None
        self.search_tab = None
        self.search_shape = None
        self.mornye = None
        self.downloads_tab = None
        self.playlists = None
        self.settings = None
        self.like = None
        self.stock_menu_next = False
        self.add = None
        self.add_ring = None
        self.queue_screen = None
        self.menu_runs = []
        self.open_menu = None  # the menu shown last (show_menu): a turned phone closes it
        self.backdrop = None
        self.mini = None  # the strip over the tab bar while another tab is open (mini_player.py)
        self.selection = Selection(self)  # songs chosen together, and their panel (selection.py)
        from .styles import make_style
        self.style = make_style(self)  # the design: where the page's views go (styles.py)
        self.labels_slot = None  # the place the tabs' names were last fitted to (squeeze)
        self.labels = []  # names under the tab bar's icons, for the designs that show them
        # Material 3 Expressive runtime controllers and views
        self.m3e_lyrics = None
        self.m3e_dock_bg = None
        self.m3e_dock_shape = None
        self.m3e_scrim = None
        self.m3e_dock_glass_holder = None
        self._m3e_dock_glass_on = False
        self._m3e_dock_pill_attached = False
        self._m3e_dock_style_cache = None
        self._m3e_dock_bg_cache = None
        self._m3e_scrim_color = None
        self._m3e_dock_rect = None
        self._m3e_immersive_hidden = False
        self._m3e_lyrics_hid = []
        self._m3e_over_lyrics = False
        self._m3e_lyrics_handler = None
        self._m3e_lyrics_tick = None
        self._m3e_lyrics_tick_on = False
        self._m3e_song_key = None
        self.m3e_carousel_box = None
        self.m3e_peek_prev = None
        self.m3e_peek_next = None
        self.m3e_peek_prev_img = None
        self.m3e_peek_next_img = None
        self._m3e_carousel_key = None
        self._m3e_carousel_radius = None
        self._m3e_peek_listeners = []
        from .library_ui import set_shape
        set_shape(self.style.shape_scale, self.style.look)

    # the tabs made of a stack of screens: panel index, attribute, class
    STACK_KINDS = ((PANEL_LIBRARY, "library", LibraryView), (PANEL_SEARCH, "search_tab", SearchView),
                   (PANEL_PLAYLISTS, "playlists", PlaylistsView), (PANEL_MORNYE, "mornye", MornyeView),
                   (PANEL_SETTINGS, "settings", SettingsView), (PANEL_DOWNLOADS, "downloads_tab", DownloadsView))

    def stacks(self):
        """The tabs made of a stack of screens, with their panel indexes: library, search, Mornye, settings."""
        return tuple((index, getattr(self, name)) for index, name, _ in self.STACK_KINDS)

    def ensure_stack(self, index, colors):
        for panel, name, kind in self.STACK_KINDS:
            if panel == index:
                stack = getattr(self, name)
                if stack is None:
                    stack = kind(self, self.context)
                    stack.set_colors(colors)
                    setattr(self, name, stack)
                    self.layout.requestLayout()
                return stack
        return None

    def visible_stack(self):
        for _, stack in self.stacks():
            if stack is not None and stack.visible:
                return stack
        return None

    def library_visible(self):
        """Whether the library or the Mornye tab is over the player."""
        return self.visible_stack() is not None

    def build(self, context):
        self.context = context
        TextView = jclass("android.widget.TextView")
        Gravity = jclass("android.view.Gravity")
        self.titleView.setIsCenter()
        self.artistView.setIsCenter()

        self.album = TextView(context)
        self.album.setSingleLine(True)
        self.album.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        self.album.setGravity(Gravity.CENTER)
        add_own_view(self.layout, self.album)
        from .backdrop import Backdrop
        self.backdrop = Backdrop(self.plugin, self)

        self.volume = self._button(context, ("msg_call_speaker", "filled_sound_on"), tr("Громкость"), self.plugin.show_volume)
        self.equalizer = self._button(context, ("msg_photo_settings", "msg_settings"), tr("Звук"), self.open_sound_sheet)
        self.queue_tool = self._button(context, ("player_new_queue", "msg_list"), tr("Очередь"), lambda: self.tab_pressed(PANEL_QUEUE))

        self.remote_button = self._button(context, ("msg2_devices", "menu_devices"), tr("Пульт компьютера"), self.open_link_remote)
        self.update_remote_button()
        self.like = self._button(context, ("media_like",), tr("В любимые"), self.like_pressed)
        self.add = self._button(context, ("su_add", "msg_add"), tr("Добавить"), self.add_pressed)
        self.add_ring = jclass("android.graphics.drawable.GradientDrawable")()
        self.add_ring.setShape(1)  # oval
        self.add.setBackground(jclass("android.graphics.drawable.InsetDrawable")(self.add_ring, _dp((BUTTON - 28.0) / 2.0)))

        # The seek bar is 68 dp tall and reaches over the icon row: this one was added before it.
        self.moreButton.bringToFront()

        self.apply_wave()
        self.apply_play()
        from .load_meter import player_opened
        player_opened(self.plugin)
        from . import telemetry
        telemetry.player_opened(self.plugin)
        self.setup_time_left()
        self.setup_repeat()
        self.setup_speed()
        self.build_panel(context)
        self.style.apply()
        self.update_remote_button()
        try:
            self.refresh_icons()  # the client's lyrics and ⋯ buttons, in a design with its own icons
        except Exception as e:
            self.plugin.report("refresh_icons", e)
        # the player may reopen in the queue it was left in
        if self.mode() == MODE_QUEUE:
            # the player's own queue mode is the Queue tab's job now
            self.set_mode(MODE_PLAYER)
        self.visualizer = Visualizer(self.plugin, self)
        self.peeks = Peeks(self.plugin, self)
        self.taps = Taps(self.plugin, self)
        self.taps.attach()
        self.swipes = CoverSwipes(self.plugin, self)
        self.swipes.build(self.layout)  # added after the cover view, so its hint is drawn over the cover
        self.quality = QualityPill(self.plugin, self)
        self.quality.build(self.layout)
        self.quality.update()
        self.swipes.listen()
        self.effects = LyricsEffects(self.plugin, self)
        run_on_ui_thread(lambda: self.mode_changed(self.mode()) if self.effects is not None else None, 300)
        self.effects.align()
        self.gestures = TabPager(self)
        from .immersive import Immersive
        self.immersive = Immersive(self)
        if self.borrows():
            self._ensure_m3e_attached()
        # the covers a first swipe shows are read now too: after Telegram restarts, no song starts to do it
        run_on_ui_thread(lambda: self.plugin.warm_neighbors(), 600)
        self.update_like()
        self.apply_colors(self.plugin.sheet_fields.get(self.sheet, "colors"))
        self.update_album(animate=False)
        self.update_badge()

    def build_panel(self, context):
        try:
            from .icons import PLAYER_TAB, use_player_icon
            use_player_icon(self.plugin.get_setting(PLAYER_TAB, 0))
        except Exception as e:
            self.plugin.report("player tab icon", e)
        View = jclass("android.view.View")
        self.divider = View(context)
        add_own_view(self.layout, self.divider)
        # the floor light under the open tab (sculpt.TabLight) lives here, under the tabs' icons
        self.light_holder = jclass("android.widget.FrameLayout")(context)
        self.light_holder.setVisibility(8)
        add_own_view(self.layout, self.light_holder)
        for index, (title, icons) in enumerate(PANEL_TABS):
            tab = self._button(context, icons, title, lambda i=index: self.tab_pressed(i))
            tab.setTooltipText(title)
            self.tabs.append(tab)
        # names under the icons, shown by the designs with a labelled tab bar (Spotify, YouTube Music, M3 ...)
        TextView = jclass("android.widget.TextView")
        for title, _ in PANEL_TABS:
            label = TextView(context)
            label.setText(title)
            label.setGravity(17)
            label.setSingleLine(True)
            label.setTextSize(1, 10.0)  # squeeze() makes a long name smaller
            label.setImportantForAccessibility(2)  # the tab's own description says it
            label.setVisibility(8)
            add_own_view(self.layout, label)
            size = label.getLayoutParams()
            size.width = size.height = 1  # not "wrap": measure() gives its size, and reface() needs no layout then
            self.labels.append(label)
        # the search tab stands out: its icon sits on a pill of the accent color
        Drawable = jclass("android.graphics.drawable.Drawable")
        self.search_shape = jclass("android.graphics.drawable.GradientDrawable")()
        self.search_shape.setCornerRadius(float(_dp(18)))
        pill = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([self.search_shape]))
        pill.setLayerSize(0, _dp(52), _dp(36))
        pill.setLayerGravity(0, 17)  # Gravity.CENTER
        self.search_pill = pill
        self.fold.read()
        self.ahead.soon()
        self.main_tab = None
        self.set_main(main_tab(self.plugin))
        try:
            self.even_icons()  # after the main button is known: its icon has a size of its own
        except Exception as e:
            self.plugin.report("even_icons", e)
        self.indicator = View(context)
        add_own_view(self.layout, self.indicator)
        self.dock = dock_order(self.plugin)
        # counts on tab icons: songs downloading now (Downloads, else Modules), module updates (Modules), a newer
        # player (Settings) (BroNik 2026-12-11)
        self.badges = {}
        for index in (PANEL_DOWNLOADS, PANEL_MORNYE, PANEL_SETTINGS):
            badge = jclass("android.widget.TextView")(context)
            badge.setTextSize(1, 10.0)
            badge.setGravity(17)
            badge.setSingleLine(True)
            badge.setPadding(_dp(4), 0, _dp(4), 0)
            badge.setVisibility(8)
            badge.setImportantForAccessibility(2)  # the tab's own description says it (update_badge)
            add_own_view(self.layout, badge)
            self.badges[index] = badge
        self.badge_listener = lambda: self.update_badge()
        self.notice_listener = lambda: self.count_notices()
        notices.listeners(self.plugin).append(self.notice_listener)
        self.count_notices(draw=False)
        self.watch_downloads()
        self.has_search_module = self.search_module()
        modules = getattr(self.plugin, "modules", None)
        if modules is not None:  # a module put in or taken out: the remote button and the Mornye tabs follow
            self.modules_listener = lambda: self.modules_changed()
            modules.listeners.append(self.modules_listener)
        self.moreButton.bringToFront()
        try:
            self.mini = MiniPlayer(self)
            self.mini.build(context)
        except Exception as e:
            # the player works on without it
            self.plugin.report("mini player", e)
            if self.mini is not None and self.mini.root is not None:
                try:
                    self.layout.removeView(self.mini.root)
                except Exception:
                    pass
            self.mini = None
        try:
            self.selection.build(context)
        except Exception as e:
            self.plugin.report("selection panel", e)
        if self.backdrop is not None:
            self.backdrop.attach_glass()  # live glass under the tabs, used by the glass kinds of "Фон"
        self.hide_panel()

    def dock_pos(self, index):
        """The tab's place in the panel, -1 when it is hidden from it."""
        return self.dock.index(index) if index in self.dock else -1

    def dock_neighbor(self, index, side):
        """The tab next to this one in the panel (side 1: on the right), None at an edge or off the panel."""
        pos = self.dock_pos(index)
        if pos < 0 or not 0 <= pos + side < len(self.dock):
            return None
        return self.dock[pos + side]

    def set_main(self, index):
        """The main button (common.main_tab) on the accent pill; the tab that had it goes back to a plain one."""
        old = self.main_tab
        if old == index:
            return
        if old is not None:
            tab = self.tabs[old]
            tab.setBackground(None)
            tab.setOutlineProvider(jclass("android.view.ViewOutlineProvider").BACKGROUND)
            tab.setTranslationZ(0.0)
            tab.animate().cancel()
            tab.setScaleX(1.0)
            tab.setScaleY(1.0)
        self.main_tab = index
        tab = self.tabs[index] if index is not None else None
        if tab is not None and not self.takes("bar"):
            tab.setBackground(self.search_pill)
            # it stands out over the bar's edge (MAIN_LIFT): drawn over the mini player sitting on that edge, no shadow
            tab.setOutlineProvider(None)
            tab.setTranslationZ(float(_dp(2)))
        if self.indicator is not None:  # the panel is built
            self._search_accent = None  # the icons get their colors again: the main one's reads on its pill
            self._tints.clear()
            # the icons are sized again: the main one sits on its pill at a size of its own
            for each in [view for view in (self.tabs[old] if old is not None else None, tab) if view is not None]:
                resource = self.icon_ids.get(each.hashCode())
                if isinstance(resource, str):
                    each.setImageDrawable(drawn_icon(resource))
                elif resource:
                    each.setImageResource(resource)
            try:
                self.even_icons()
            except Exception as e:
                self.plugin.report("even_icons", e)
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
            if colors is not None:
                self.paint_tabs(colors)

    def exits_changed(self):
        """The way out to Telegram is another one (leaving.py): the sheet's side, the arrows in the tabs' headers."""
        self.leaving.read()
        for _, stack in self.stacks():
            for screen in stack.stack if stack is not None else ():
                show = getattr(screen, "show_exit", None)
                if show is not None:
                    show()

    def dock_changed(self):
        """Settings → the bottom panel: other tabs or another order. An open tab taken off goes to the player."""
        self.fold.read()
        self.set_main(main_tab(self.plugin))
        self.dock = self.dock_now()
        self.ahead.soon()
        self.exits_changed()
        self.hide_panel()
        try:
            self.style.show_tool_names()  # the mode without the Player button has a Queue button in the player
        except Exception as e:
            self.plugin.report("show_tool_names", e)
        self._lyrics_at_zero = False
        self.layout.requestLayout()
        if self.mini is not None:
            self.mini.tab_changed(self.active_tab)  # the mode without the Player button keeps it on
        if self.dock_pos(self.active_tab) < 0 and self.active_tab not in (PANEL_QUEUE, PANEL_ACTIVE):
            self.show_tab(self.fold.home() if self.fold.on else PANEL_ACTIVE)
        else:
            self.place_indicator()

    # -- the Queue's tab while songs are chosen

    def dock_now(self):
        """The panel's tabs; while songs are chosen the Queue is among them, first, even if the panel has no place for it
        otherwise: songs are chosen there too (BroNik 2026-12-22)."""
        order = dock_order(self.plugin)
        return order if PANEL_QUEUE in order or not self.selection.active() else [PANEL_QUEUE] + order

    def choosing_changed(self):
        """Selection: songs are chosen, or no longer. The Queue's tab comes to the panel from the left and goes there
        again; over the Queue open whole (fold.py) the panel itself comes up from below."""
        dock = self.dock_now()
        if self.panel_top <= 0 or dock == self.dock and not self.dock_leaves:
            return
        self.dock_turn += 1
        turn = self.dock_turn
        returns, self.dock_leaves = self.dock_leaves and dock == self.dock, False
        if self.dock_falls:
            self.free_queue(False)
        if returns or len(dock) > len(self.dock):
            old = self.dock
            up = self.fold.on and self.active_tab == PANEL_QUEUE
            if not returns:
                self.set_dock(dock)
                if self.dock_slides():
                    for view, x, y in self.dock_ways(old, dock, up):
                        view.setTranslationX(float(x))
                        view.setTranslationY(view.getTranslationY() + float(y))
            if self.dock_slides():
                self.slide_dock([(view, 0, 0) for view, _, _ in self.dock_ways(dock, dock, up)], turn, None)
                if up:
                    if not returns and self.queue_under():  # else the bare video would show under the shade
                        self.sink_plate(self.panel_h, 0)
                    self.sink_plate(0, DOCK_SLIDE_MS)
                    self.fade_plate(1.0)
                elif returns:
                    self.mark_among(dock)
            return
        if not self.dock_slides():
            self.set_dock(dock)
            return
        self.dock_leaves = True
        down = self.fold.on and self.active_tab == PANEL_QUEUE
        self.slide_dock(self.dock_ways(dock, self.dock, down), turn, self.choosing_over)
        if down:
            self.free_queue(True)
            self.sink_plate(self.panel_h, DOCK_SLIDE_MS)
            self.fade_plate(0.0)
        else:
            self.mark_among(dock)

    def free_queue(self, on):
        """The Queue's rows go down to the screen's end before the bar slides off them."""
        self.dock_falls = on
        self.layout.requestLayout()
        if self.mini is not None:
            self.mini.pad_screens()

    def choosing_over(self):
        self.dock_leaves = self.dock_falls = False
        self.set_dock(self.dock_now())
        for view in self.dock_plates():
            view.setTransitionAlpha(1.0)
        turn = self.dock_turn

        def rise():  # once the frame knows the bar is hidden, or the plate flashes in its place
            if turn == self.dock_turn and self.plugin.player is self:
                self.sink_plate(0, 0)

        run_on_ui_thread(rise, 80)

    def dock_plates(self):
        """What the tab bar has under its tabs: its glass, its edge, the light."""
        return [view for view in (getattr(getattr(self, "backdrop", None), "holder", None), self.divider,
                                  getattr(self, "light_holder", None), getattr(self, "m3e_dock_bg", None),
                                  getattr(self, "m3e_dock_glass_holder", None)) if view is not None]

    def sink_plate(self, to, ms):
        """The plate, and the shade over a video, are drawn by the player's frame, not by a view: they go down there."""
        frame = getattr(self.plugin, "frame", None)
        method = frame.method("sinkPlate") if frame is not None and frame.on else None
        if method is not None:
            method.invoke(None, JFloat(float(to)), JLong(int(ms)))

    def fade_plate(self, seen):
        animator = jclass("android.animation.ObjectAnimator")
        for view in self.dock_plates():
            animator.ofFloat(view, "transitionAlpha", jarray(jfloat)([1.0 - seen, seen])).setDuration(DOCK_SLIDE_MS).start()

    def mark_among(self, dock):
        """The light or the pill under the open tab sets off together with the tabs, to its place among these."""
        kept, self.dock = self.dock, dock
        try:
            pos = self.dock_pos(self.active_tab)
            if self.takes("bar"):
                self._sync_m3e_dock_pill(jump=False)
            elif pos >= 0 and self.style.tab_marker == "floor":
                self.floor_light("go", JFloat(float(self.light_at(pos))), JBoolean(False))
        finally:
            self.dock = kept

    def set_dock(self, dock):
        self.dock = dock
        self.fold.tell()
        self.hide_panel()
        self.layout.requestLayout()
        if self.mini is not None:
            self.mini.pad_screens()

    def dock_slides(self):
        """The panel is on the screen, upright, and motion is wanted: else its tabs just change places."""
        return (self.dock_side == "bottom" and not self.fold.whole()
                and bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled()))

    def dock_ways(self, other, dock, upright):
        """(view, x, y) for each tab in dock, its name, its count and the line under the open one: how far from its place
        it stands with the tabs of the other panel. upright: all of them stand below the screen's edge instead."""
        def middle(tabs, index):
            margin = _dp(self._m3e_dock_metrics()["margin_h_dp"]) if self.takes("bar") else 0
            slot = (self.content_span()[1] - 2 * margin) / float(max(1, len(tabs)))
            return margin + (tabs.index(index) + 0.5 if index in tabs else -0.5) * slot

        ways = []
        for index in dock:
            x, y = (0, self.panel_h) if upright else (middle(other, index) - middle(dock, index), 0)
            views = [self.tabs[index], self.labels[index] if index < len(self.labels) else None, self.badges.get(index),
                     self.indicator if index == self.active_tab else None]
            ways += [(view, x, y) for view in views if view is not None]
        return ways

    def slide_dock(self, ways, turn, done):
        """Each view goes so far from its place; an end (done) that another choice overtook does nothing."""
        ease = jclass("android.view.animation.DecelerateInterpolator")(1.6)
        rests = {}
        for view, x, y in ways:
            rest = self.dock_rest(view)
            rests[view.hashCode()] = (view, rest)
            view.animate().translationX(float(x)).translationY(rest + float(y)).setDuration(DOCK_SLIDE_MS).setInterpolator(ease).start()

        def end():
            if turn != self.dock_turn or self.plugin.player is not self:
                return
            for view, rest in rests.values():
                view.animate().cancel()
                view.setTranslationX(0.0)
                view.setTranslationY(rest)
            if done is not None:
                done()

        run_on_ui_thread(lambda: self.guarded_menu(end), DOCK_SLIDE_MS + 20)

    def dock_rest(self, view):
        """How far up a tab and its name stand while it is open (paint_tabs)."""
        if self.takes("bar") or self.style.tab_marker != "floor" or not 0 <= self.active_tab < len(self.tabs):
            return 0.0
        index = self.active_tab
        own = [self.tabs[index]] + ([self.labels[index]] if index < len(self.labels) else [])
        if index == self.main_tab:
            return float(-_dp(MAIN_LIFT - MAIN_SETTLE)) if view.hashCode() == own[0].hashCode() else 0.0
        if self.main_tab is not None and view.hashCode() == self.tabs[self.main_tab].hashCode():
            return float(-_dp(MAIN_LIFT))
        return float(-_dp(ACTIVE_LIFT)) if view.hashCode() in [each.hashCode() for each in own] else 0.0

    def panel_views(self):
        """The tab bar's own views: they stay when a tab covers the player."""
        views = self.tabs + getattr(self, "labels", []) + [self.divider, self.indicator]
        if getattr(self, "light_holder", None) is not None:
            views = views + [self.light_holder]
        for extra in (getattr(self, "m3e_scrim", None), getattr(self, "m3e_dock_bg", None),
                      getattr(self, "m3e_dock_glass_holder", None), notices.snackbar_view(self)):
            if extra is not None:
                views = views + [extra]
        views = views + list(getattr(self, "badges", {}).values())
        for mini in (getattr(getattr(self, "mini", None), "_m3e_glass_holder", None),
                     getattr(getattr(self, "mini", None), "root", None)):
            if mini is not None:
                views = views + [mini]
        chosen = self.selection.root() if getattr(self, "selection", None) is not None else None
        if chosen is not None:
            views = views + [chosen]
        holder = getattr(getattr(self, "backdrop", None), "holder", None)
        return views + [holder] if holder is not None else views  # the glass under the tabs stays with them

    def count_notices(self, draw=True):
        """Updates not looked at yet, counted again (reads the modules' files: not on every download's step)."""
        try:
            self.notice_counts = (notices.module_count(self.plugin), notices.player_count(self.plugin))
        except Exception as e:
            self.plugin.report("update counts", e)
            self.notice_counts = (0, 0)
        if draw:
            self.update_badge()

    def update_badge(self):
        badges = getattr(self, "badges", None)
        if not badges:
            return
        extensions = getattr(self.plugin, "extensions", None)
        counts = dict.fromkeys(badges, 0)
        counts[self.badge_tab()] += extensions.active_count() if extensions is not None else 0
        counts[self.modules_tab()] += self.notice_counts[0]
        counts[PANEL_SETTINGS] += self.notice_counts[1]
        checks = getattr(self.plugin, "checks", None)
        waits = self.badge_tab() if checks is not None and checks.needed() else None  # "!": a service asks for its check
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        for index, badge in badges.items():
            count = counts[index]
            title = PANEL_TABS[index][0]
            said = tr("нужна проверка") if index == waits else str(count) if count > 0 else ""
            self.tabs[index].setContentDescription("%s, %s" % (title, said) if said else title)
            if not said:
                badge.setVisibility(8)
                continue
            if colors is not None:
                if self.takes("bar"):
                    pal = m3e.tonal_palette(colors)
                    badge.setBackground(self.rounded_plate(int(pal["primary"]), _dp(8)))
                    badge.setTextColor(int(pal["on_primary"]))
                else:
                    from . import theme_colors
                    own = theme_colors.source(colors, self.plugin, "tabs")
                    badge.setBackground(self.rounded_plate(own.accent, _dp(8)))
                    badge.setTextColor(own.onAccent)
            badge.setText("!" if index == waits else str(count) if count < 100 else "99+")
            badge.setTypeface(jclass("android.graphics.Typeface").DEFAULT_BOLD if index == waits else None)
            badge.setTextSize(1, 12.0 if index == waits else 10.0)
            badge.setVisibility(0)
        self.layout.requestLayout()

    def badge_tab(self):
        """The count of downloads sits on Downloads when it is in the panel, on Modules otherwise."""
        return PANEL_DOWNLOADS if self.dock_pos(PANEL_DOWNLOADS) >= 0 else self.modules_tab()

    def modules_tab(self):
        """Where the modules' menus are: their own tab, or Settings when Downloads stands in its place (fold.py)."""
        return PANEL_SETTINGS if self.fold.on and self.dock_pos(PANEL_MORNYE) < 0 else PANEL_MORNYE

    @staticmethod
    def rounded_plate(color, radius):
        drawable = jclass("android.graphics.drawable.GradientDrawable")()
        drawable.setColor(color)
        drawable.setCornerRadius(float(radius))
        return drawable

    def tab_pressed(self, index):
        if index == PANEL_QUEUE and index != self.active_tab:
            self.fold.queue_pressed()
        if index == self.active_tab:
            self.tab_again(index)
        elif index == PANEL_QUEUE and self.fold.on:
            self.fold.raise_queue()
        else:
            self.show_tab(index)

    def tab_again(self, index):
        """A press on the tab that is open: back to its first screen, the way apps' bottom bars do it."""
        for panel, stack in self.stacks():
            if panel == index and stack is not None:
                stack.to_root()
                return
        if index == PANEL_ACTIVE and self.mode() != MODE_PLAYER:
            self.set_mode(MODE_PLAYER)
        elif index == PANEL_QUEUE and self.queue_visible() and self.queue_screen.query:
            self.queue_screen.search.setText("")

    @m3e.steady
    def show_tab(self, index, swiped=False, fresh=False):
        """swiped: the tab is on the screen already, brought in by a finger: it does not fade in again.
        fresh: the player just opened on it, or folded over it (fold.py): Back does not return to the player from it."""
        self.fold.stop()
        if index == self.active_tab:
            return
        was, self.active_tab = self.active_tab, index
        self.fold.moved(was, index, fresh)
        if index == PANEL_MORNYE and self.notice_counts[0]:
            notices.modules_seen(self.plugin)  # the tab opened: its updates are looked at, the count goes
        # a newer player stays counted over Settings until Settings -> Updates is opened (SettingsView.open_updates):
        # the Updates row and a button down to it show where it is
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        for panel, stack in self.stacks():
            if index != panel and stack is not None and stack.visible:
                stack.hide()
                self.layout.postInvalidateOnAnimation()
        if index != PANEL_QUEUE and self.queue_visible():
            self.queue_screen.hide()
            self.layout.postInvalidateOnAnimation()
        stack = self.ensure_stack(index, colors)
        if stack is not None:
            stack.show()
        elif index == PANEL_QUEUE:
            if self.queue_screen is None:
                self.queue_screen = QueueScreen(self, self.context)
                self.layout.requestLayout()
            if not (swiped and self.queue_screen.visible):  # a finger brought it in: it is filled already
                self.queue_screen.show()
        if self.mode() == MODE_QUEUE:
            self.set_mode(MODE_PLAYER)
        if swiped:
            for root in self.tab_views(index) if index != PANEL_ACTIVE else ():
                root.animate().cancel()
                root.setAlpha(1.0)
        from . import words
        words.finish()  # its last step would show the words again, over the tab
        self.cover_player(index in PANEL_STACKS or index == PANEL_QUEUE)
        if index == PANEL_ACTIVE:
            self.flush_bind()
        if self.takes("screen"):
            if index != PANEL_ACTIVE and self._m3e_over_lyrics:
                self._m3e_over_lyrics = False
                if self.mini is not None:
                    self.mini.set_over_lyrics(False)
                if self.m3e_lyrics is not None:
                    self.m3e_lyrics.wake_chrome()
            elif index == PANEL_ACTIVE and self.mode() == MODE_LYRICS and self.mini is not None:
                self._m3e_over_lyrics = True
                self.mini.set_over_lyrics(True, on_tap=self._on_m3e_close_lyrics)
        self.plugin.morph.soon(self)  # the player's picture, or where its mini player stands
        self.plugin.last_tab = index  # the next opening comes back here
        self.hide_panel()
        if self.fold.on and self.dock_side != "bottom" and self.fold.alone(was) != self.fold.alone(index):
            self.layout.requestLayout()  # the player and the Queue alone take the side bar's place too
        if self.mini is not None:
            self.mini.tab_changed(index)
            self.mini.raise_up()
        self.selection.tab_changed(index)
        self.selection.raise_up()
        if self.fold.on and self.float_stood != self.float_key() and (
                self.selection.active() or self.mini is not None and self.mini.shown):
            self.layout.requestLayout()  # over the Queue they stand at the screen's bottom, over a tab on its bar
        self.paint_tabs(colors)
        self.place_indicator()
        if self.takes("bar"):
            self._sync_m3e_scrim(colors)
            notices.reposition_snackbar(self)
        if getattr(self, "backdrop", None) is not None:
            self.backdrop.refresh_glass()
        if self.fold.expanded():
            self.fold.landed() if swiped else self.fold.rise()
        self.ahead.soon()

    def leave_tab(self):
        """Back on a tab's first screen: to the player's tab; without the Player button, out to Telegram, unless the tab
        was opened from the player."""
        if self.fold.returns():
            self.fold.back()
        elif self.fold.on:
            self.sheet.dismiss()
        else:
            self.show_tab(PANEL_ACTIVE)

    # -- paging between tabs with a finger (gestures.TabPager)

    def own_views(self):
        """The player's own views: everything in its layout but the panel and the tabs' screens. The same list while the
        layout has the same views (Morph.parts counts on it)."""
        panel = self.panel_views()
        known = (touch("children", self.layout), [id(view) for view in panel])
        if known[0] is not None and known == self.own_known[0]:
            return self.own_known[1]
        self.own_known = (known, self.find_own_views(panel))
        return self.own_known[1]

    def find_own_views(self, panel):
        keep = {view.hashCode() for view in panel}
        for screen in [stack for _, stack in self.stacks()] + [self.queue_screen]:
            if screen is not None:
                keep.add(screen.root.hashCode())
        children = (self.layout.getChildAt(i) for i in range(self.layout.getChildCount()))
        return [child for child in children if child.hashCode() not in keep]

    def tab_views(self, index):
        if index == PANEL_ACTIVE:
            return self.own_views()
        if index == PANEL_QUEUE:
            return [self.queue_screen.root] if self.queue_screen is not None else []
        for panel, stack in self.stacks():
            if panel == index:
                return [stack.root] if stack is not None else []
        return []

    def peek(self, index):
        """The tab beside the open one, drawn under a finger that pages to it; it is not the open tab yet."""
        if index == PANEL_ACTIVE:
            self.flush_bind()
            for view in self.own_views():
                view.setTransitionAlpha(1.0)
            return
        if index == PANEL_QUEUE:
            if self.queue_screen is None:
                self.queue_screen = QueueScreen(self, self.context)
                self.layout.requestLayout()
            screen = self.queue_screen
        else:
            screen = self.ensure_stack(index, self.plugin.sheet_fields.get(self.sheet, "colors"))
        if screen is None:
            return
        if not screen.visible:
            screen.appear() if index != PANEL_QUEUE else screen.show()
        screen.root.animate().cancel()
        screen.root.setAlpha(1.0)

    def ready_queue(self):
        """The Queue's screen made and filled ahead of being opened (fold.py)."""
        if self.queue_screen is None:
            self.queue_screen = QueueScreen(self, self.context)
            self.queue_screen.set_colors(self.plugin.sheet_fields.get(self.sheet, "colors"))
            self.queue_screen.root.setVisibility(4)  # in the same layout as its coming in, not under the finger that opens it
            self.layout.requestLayout()
        self.queue_screen.prepare()

    def ready_tab(self, index, seconds=None, done=None):
        """The tab a fold leads to, or another of the panel's, made ahead of its opening (fold.py, ahead.py)."""
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        stack = self.ensure_stack(index, colors)
        if stack is None:
            return
        for panel in self.dock:  # empty, all of them now: each coming in lays the whole player out
            other = self.ensure_stack(panel, colors)
            if other is not None and other.root.getVisibility() == 8:
                other.root.setVisibility(4)
        stack.prepare(seconds, done)
        self.lift_over_tabs()

    def lift_over_tabs(self):
        """A tab added on top: what lies over the tabs goes back there in the same layout, not in another one."""
        if self.mini is not None and self.mini.root is not None:
            self.mini.to_front()
        self.selection.raise_up()
        if self.takes("bar"):
            self._raise_m3e_dock_chrome()

    def ready_lyrics(self):
        """What LyricFy lays over the lyrics, made ahead of them (its PaneLink.ready, LyricFy 1.9.5 on)."""
        if self.plugin.player is not self:
            return
        pane = self.plugin.modules.get("lyrics_pane") if self.plugin.modules is not None else None
        ready = getattr(pane, "ready", None)
        if ready is not None:
            ready()

    def end_peek(self, index):
        """The finger went back: the tab it brought in goes away again."""
        if index == self.active_tab:
            return
        if index == PANEL_ACTIVE:
            for view in self.own_views():
                view.setTransitionAlpha(0.0)
        elif index == PANEL_QUEUE:
            if self.queue_screen is not None and self.queue_screen.visible:
                self.queue_screen.hide()
        else:
            for panel, stack in self.stacks():
                if panel == index and stack is not None and stack.visible:
                    stack.hide()
        self.layout.postInvalidateOnAnimation()

    def sync_landscape(self):
        """Read the client's landscape flag fresh from PlayerLayout. Returns True when orientation flipped."""
        land = bool(self.plugin.layout_fields.bool(self.layout, "landscape"))
        changed = land != self.landscape
        self.landscape = land
        return changed

    def content_span(self):
        """(left, width) between safe insets: full screen width across both panes in landscape."""
        f = self.plugin.layout_fields
        lay = self.layout
        width = f.int(lay, "contentWidth")
        if width > 0:
            return f.int(lay, "contentLeft"), width
        return f.int(lay, "paneLeft"), f.int(lay, "paneWidth")

    def keyboard_open(self):
        """The keyboard is up, as the player's layout sees it (its own isImeVisible)."""
        try:
            if self.ime_method is None:
                self.ime_method = self.plugin.layout_fields.cls.getDeclaredMethod("isImeVisible")
                self.ime_method.setAccessible(True)
            return bool(self.ime_method.invoke(self.layout))
        except Exception as e:
            self.plugin.report("isImeVisible", e)
            return False

    def nav_bottom(self):
        """px the system keeps at the screen's bottom for its navigation (the gestures' strip)."""
        try:
            insets = self.layout.getRootWindowInsets()
            if insets is not None and jclass("android.os.Build$VERSION").SDK_INT < 30:
                return int(insets.getStableInsetBottom())
            if insets is not None:
                return int(insets.getInsetsIgnoringVisibility(jclass("android.view.WindowInsets$Type").navigationBars()).bottom)
        except Exception as e:
            if not getattr(self, "nav_failed", False):
                self.nav_failed = True
                self.plugin.report("nav_bottom", e)
        return 0

    def float_floor(self, m3e_mini=False):
        """What the mini player and the panel of chosen songs stand on: the tab bar, or the screen's bottom over the Queue
        open whole (fold.py). m3e_mini: Material 3 Expressive's card counts its own place from the tab bar's top."""
        fold = self.fold
        index = self.active_tab if fold.target is None else fold.target
        if m3e_mini or index != PANEL_QUEUE or not fold.alone(index) or self.dock_side != "bottom":
            return self.panel_top
        return self.panel_top + self.panel_h

    def float_key(self):
        return self.float_floor(), self.fold.over_tab()

    def runs_under(self):
        """The tabs' lists go on under the tab bar: it is glass, or Material 3's floating one."""
        return self.under_bar() or self.takes("bar") and not self.landscape and bool(self._m3e_dock_metrics()["floating"])

    def queue_under(self):
        """The Queue runs down to the screen's end: open whole, and as a tab where the other tabs do."""
        return (self.fold.alone(PANEL_QUEUE) or self.dock_falls
                or self.fold.on and not self.landscape and self.runs_under())

    def queue_room(self, room=0):
        """px free under the Queue's last song. room: what the tabs' lists get, over their tab bar. Open whole the list
        runs on to the screen's edge, so the system's strip counts too."""
        if not self.fold.alone(PANEL_QUEUE):
            return room + (max(0, self.layout.getMeasuredHeight() - self.panel_top) if self.queue_under() else 0)
        from .mini_player import M3E_EDGE_BOTTOM
        card = 0
        if self.mini is not None and self.mini.shown and self.mini.over_queue(PANEL_QUEUE):
            gap = M3E_EDGE_BOTTOM if self.takes("bar") else self.mini.gap_dp()
            card = _dp(self.mini.card_height_dp() + gap) + self.mini.extra()
        return self.nav_bottom() + _dp(8) + max(card, self.selection.room())

    def place_dock(self, height):
        """Which side the tab bar of a lying player stands at; at the left or the right, the player's layout gets the
        rest of the width (its own fields, counted anew on every measure). True when the side changed."""
        from . import landscape
        old = (self.dock_side, self.dock_up)
        if not self.landscape:
            self.dock_side, self.dock_up = "bottom", False
            return old != (self.dock_side, self.dock_up)
        display = self.layout.getDisplay()
        rotation = int(display.getRotation()) if display is not None else 1
        self.dock_side, self.dock_up = landscape.dock_side(int(self.plugin.get_setting("land_dock", landscape.AS_UPRIGHT)), rotation)
        if self.dock_side != "bottom":
            f = self.plugin.layout_fields
            lay = self.layout
            alone = self.fold.alone(self.active_tab)  # no bar beside it: the page keeps its width
            left, width = f.int(lay, "contentLeft"), f.int(lay, "contentWidth")
            layout_w = left + width + int(self.sheet.getRightInset())
            if self.takes("bar"):
                dock_w = _dp(80)
                margin_outer = _dp(24)
                inner_gap = _dp(8)
                right = left + width
                if self.dock_side == "right":
                    dock_right = max(dock_w, layout_w - max(int(self.sheet.getRightInset()), margin_outer))
                    dock_left = dock_right - dock_w
                    new_left = left
                    new_width = max(0, dock_left - inner_gap - left)
                else:
                    dock_left = max(left, margin_outer)
                    dock_right = dock_left + dock_w
                    new_left = dock_right + inner_gap
                    new_width = max(0, right - new_left)
                pane_w = f.int(lay, "paneWidth")
                share = (width - pane_w) / float(max(1, width))
                stage = int(round(new_width * share))
                if not alone:
                    for name, value in (("contentLeft", new_left), ("contentWidth", new_width),
                                        ("stageLeft", new_left), ("paneLeft", new_left + stage),
                                        ("paneWidth", new_width - stage),
                                        ("stageWidth", new_width if f.bool(lay, "keyboardLayout") else stage)):
                        f.set_int(lay, name, value)
                self.dock_strip = (dock_left, dock_w)
                self.dock_bar = (dock_left, dock_right)
                self.dock_top = f.int(lay, "contentTop")
                return old != (self.dock_side, self.dock_up)
            box = landscape.side_dock(
                self.dock_side, left, width, f.int(lay, "paneWidth"),
                layout_w, self.nav_bottom(), dp=_dp)
            for name, value in (("contentLeft", box["content_left"]), ("contentWidth", box["content_width"]),
                                ("stageLeft", box["content_left"]), ("paneLeft", box["pane_left"]), ("paneWidth", box["pane_width"]),
                                ("stageWidth", box["content_width"] if f.bool(lay, "keyboardLayout") else box["stage_width"])):
                if not alone:
                    f.set_int(lay, name, value)
            self.dock_strip, self.dock_bar = box["strip"], box["bar"]
            self.dock_top = f.int(lay, "contentTop")
        return old != (self.dock_side, self.dock_up)

    def aside(self):
        """px the side bar steps off the screen while the keyboard is up."""
        if not self.cramped:
            return 0
        away = self.dock_bar[1] - self.dock_bar[0] + _dp(MAIN_LIFT + 8)
        return away if self.dock_side == "right" else -away

    def strip(self):
        """(left, width) of the tabs' column of a bar at a side."""
        return self.dock_strip[0] + self.aside(), self.dock_strip[1]

    def dock_box(self):
        """(left, top, right, bottom) of the tab bar out to the screen's edge."""
        lay = self.layout
        if self.dock_side == "bottom":
            return 0, self.panel_top, lay.getWidth(), lay.getHeight()
        away = self.aside()
        return self.dock_bar[0] + away, 0, self.dock_bar[1] + away, lay.getHeight()

    def slot_size(self):
        """px along the bar for one tab."""
        count = max(1, len(self.dock))
        if self.takes("bar"):
            m = self._m3e_dock_metrics()
            if self.dock_side == "bottom":
                inner = max(1, self.content_span()[1] - 2 * _dp(m["margin_h_dp"]))
                return max(1, inner // count)
            top, bottom = self._m3e_side_span()
            return max(1, (bottom - top) // count)
        if self.dock_side == "bottom":
            return self.content_span()[1] // count
        return max(1, self.layout.getMeasuredHeight() - self.dock_top) // count

    def slot_top(self, pos):
        """Where the tab's slot begins down a bar at a side."""
        if self.takes("bar") and self.dock_side != "bottom":
            top, bottom = self._m3e_side_span()
            count = max(1, len(self.dock))
            slot = max(1, (bottom - top) // count)
            pad = (bottom - top - slot * count) // 2
            return top + pad + (count - 1 - pos if self.dock_up else pos) * slot
        return self.dock_top + (len(self.dock) - 1 - pos if self.dock_up else pos) * self.slot_size()

    def light_at(self, pos):
        """A tab's center along the light's holder: from its left, or from the end its left is turned to at a side."""
        slot = self.slot_size()
        if self.dock_side == "bottom":
            return self.light_shift() + (pos + 0.5) * slot
        # between two tabs too (pos is a fraction while a finger pages them)
        along = (len(self.dock) - 1 - pos if self.dock_up else pos) * slot + self.dock_top + slot / 2.0
        return self.layout.getMeasuredHeight() - along if self.dock_side == "right" else along

    def tab_frame(self):
        """(left, width, left inset, right inset) of the tabs' screens. Lying down they cover the strip by the camera's
        cutout too, with their content kept clear of it: their shade would otherwise end in a hard edge beside it. A
        tab bar at a side covers a part of them when it is glass, else they end at it."""
        left, width = self.content_span()
        if not self.landscape:
            return left, width, 0, 0
        full = self.layout.getMeasuredWidth()
        if self.dock_side == "bottom" or self.under_bar() or (self.takes("bar") and self.dock_side != "bottom"):
            return 0, full, left, max(0, full - left - width)
        if self.dock_side == "right":
            return 0, self.dock_bar[0], left, max(0, self.dock_bar[0] - left - width)
        start = self.dock_bar[1]
        return start, full - start, left - start, max(0, full - left - width)

    def under_bar(self):
        """The tab bar is glass: the tabs' screens run on under it."""
        return getattr(self, "backdrop", None) is not None and self.backdrop.glass and self.backdrop.plate_shown()

    def room_under_bar(self, room):
        """The tabs' lists end over a tab bar they run on under; 0: the screens stop at the bar (another design)."""
        underlay = sculpt_method("sculpt.Glass", "underlay")
        if underlay is None:
            return
        for _, stack in self.stacks():
            if stack is not None:
                underlay.invoke(None, stack.root, JInteger(int(room)))

    def fit_tab(self, root, inset_left, top, inset_right, bottom=0):
        """Keep a tab screen's paddings on the insets: the cutout goes from the top to a side as the phone turns."""
        wanted = (inset_left, top, inset_right, bottom)
        if (root.getPaddingLeft(), root.getPaddingTop(), root.getPaddingRight(), root.getPaddingBottom()) != wanted:
            root.setPadding(*wanted)

    def squeeze(self, label, width):
        """A tab's name: 10 dp, down to 8 in a narrow place, then narrower letters too, so it is never cut (seven tabs
        on a 360 dp screen). The client's auto size looks only at the height of a single line."""
        label.setTextScaleX(1.0)
        label.setTextSize(1, 10.0)
        fits = width / (float(label.getPaint().measureText(str(label.getText()))) + _dp(1))
        if fits < 1.0:
            size = max(8.0, 10.0 * fits)
            label.setTextSize(1, size)
            label.setTextScaleX(max(0.7, min(1.0, 10.0 * fits / size)))

    def dock_labels_shown(self):
        """Labels under tab icons: hidden in the compact 48 dp landscape dock."""
        if self.takes("bar"):
            return bool(self._m3e_dock_metrics()["labels"])
        return bool(self.style.tab_labels) and not self.landscape

    def marker(self):
        """What slides under the open tab while a finger pages (sculpt.Touch.page): the line, M3E's pill's holder, and by
        how much for one tab to the right: the line's x and y, the pill's place and step, the light's place and step."""
        marks = [0.0] * 6
        pos = self.dock_pos(self.active_tab)
        if self.takes("bar"):
            pill = self.m3e_dock_bg if pos >= 0 and self._m3e_dock_pill_attached else None
            if pill is not None:
                marks[2] = self._m3e_dock_pill_center(pos)
                marks[3] = self._m3e_dock_pill_center(pos + 1) - marks[2]
            return None, pill, marks
        if self.indicator is not None:
            slot = float(self.slot_size())
            if self.dock_side == "bottom":
                marks[0] = slot
            else:
                marks[1] = -slot if self.dock_up else slot
            if self.style.tab_marker == "floor" and pos >= 0:
                marks[4] = float(self.light_at(pos))
                marks[5] = float(self.light_at(pos + 1)) - marks[4]
        return self.indicator, None, marks

    def light_shift(self):
        """From the light's own left edge to the first tab: lying down it runs on under the cutout, like the dock."""
        return self.content_span()[0] - self.tab_frame()[0]

    def floor_light(self, name, *args):
        """A call to sculpt.TabLight, the light under the open tab of the Succubus design."""
        method = sculpt_method("sculpt.TabLight", name)
        if method is not None:
            try:
                method.invoke(None, *args)
            except Exception as e:
                self.plugin.report("TabLight." + name, e)

    def add_own(self, view):
        """A view a design makes the first time it is picked. It goes under the tab bar and the tabs' screens like the
        player's other views: over them it took their touches even unseen (the names under Succubus's buttons opened
        "Sound" from the tab bar's "Settings", BroNik 2026-12-22)."""
        add_own_view(self.layout, view)
        over = self.panel_views() + [screen.root for _, screen in self.stacks() if screen is not None]
        if self.queue_screen is not None:
            over.append(self.queue_screen.root)
        places = [int(self.layout.indexOfChild(other)) for other in over if other is not None]
        first = min((at for at in places if at >= 0), default=-1)
        if 0 <= first < int(self.layout.indexOfChild(view)):
            params = view.getLayoutParams()
            self.layout.removeView(view)
            self.layout.addView(view, first, params)
        tab = getattr(self, "active_tab", PANEL_ACTIVE)
        if tab in PANEL_STACKS or tab == PANEL_QUEUE:
            view.setTransitionAlpha(0.0)

    def cover_player(self, hidden):
        """A tab over the player: the player's own views step aside, its glow (drawn under all of them) stays.

        Transition alpha multiplies the alpha the player animates on its own, so neither undoes the other. The
        tab's root takes the touches, so nothing hidden can be pressed.
        """
        keep = {view.hashCode() for view in self.panel_views()}
        for screen in [stack for _, stack in self.stacks()] + [self.queue_screen]:
            if screen is not None:
                keep.add(screen.root.hashCode())
        value = 0.0 if hidden else 1.0
        for i in range(self.layout.getChildCount()):
            child = self.layout.getChildAt(i)
            if child.hashCode() not in keep:
                child.setTransitionAlpha(value)
        # the moving background stops under a tab and starts again over the player (RhythmHook)
        try:
            self.plugin.sheet_method("updateRhythm").invoke(self.sheet)
        except Exception as e:
            self.plugin.report("updateRhythm", e)

    def open_group(self, kind, name):
        """From the song info: that author, album or genre, opened in the library."""
        from .music import find_group
        item = find_group(self.plugin.music, kind, name)
        if item is None:
            self.plugin.bulletin(self.sheet, "info", tr("В медиатеке нет «%s».") % name)
            return
        self.show_tab(PANEL_LIBRARY)
        self.library.open_group(kind, item)

    def edit_tags(self, path):
        """The tag editor in a window across the whole screen, over whatever tab is open (tag_ui.TagWindow)."""
        from .tag_ui import TagWindow
        TagWindow(self, path).show()

    def tab_amount(self):
        """How far a tab of the plugin covers the player, 0..1: a whole tab, or the share a finger has paged."""
        try:
            if self.coverView.getTransitionAlpha() < 0.5:
                return 1.0  # the player's views stepped aside for a tab (cover_player)
            width = float(self.layout.getWidth())
            return min(1.0, abs(self.player_shift) / width) if width > 0 else 0.0
        except Exception:
            return 0.0

    def blur_canvas(self, canvas, amount, cover=False):
        """The Spotify Canvas video under a tab: blurred and dimmed in Java (CanvasFx), drawn over the sharp one.
        cover: for the cover's square (its own RenderNode in CanvasFx, as both may be drawn in one frame)."""
        name = "blurBehind" if cover else "blur"
        cache = self._canvas_blur if isinstance(self._canvas_blur, dict) else {}
        self._canvas_blur = cache
        method = cache.get(name)
        if method is None:
            method = cache[name] = sculpt_method("sculpt.CanvasFx", name)
            if method is None:
                cache.pop(name, None)
                return
        try:
            f = self.plugin.sheet_fields
            background = f.get(self.sheet, f.pick(CANVAS_FIELDS))
            mode = min(1.0, max(0.0, f.float(self.sheet, "modeProgress")))
            shown = min(1.0, max(0.0, f.float(self.sheet, "canvasProgress"))) * (1.0 - mode)
            rect = self.plugin.layout_fields.get(self.layout, "backgroundRect")
            colors = f.get(self.sheet, "colors")
            args = [background, canvas, rect, JFloat(float(amount * shown)), JFloat(float(_dp(36))),
                    JInteger(int(colors.background)), JFloat(0.35)]
            if cover:
                args.append(JFloat(float(self.plugin.canvas_cover_alpha())))
            method.invoke(None, *args)
        except Exception as e:
            self._canvas_blur = None
            self.plugin.report("blur_canvas", e)

    def swipe_canvas(self, background, args):
        """The Spotify Canvas videos of the two songs a swipe is between, standing still and out of focus the further
        the covers have gone (CanvasFx.swipe); args: of CanvasBackground.draw, which has just drawn no video."""
        try:
            method = self._canvas_swipe
            if method is None:
                method = self._canvas_swipe = sculpt_method("sculpt.CanvasFx", "swipe")
            offset, page = float(args[5]), float(args[6])
            base = 1.0 if getattr(self.plugin, "canvas_blur_mode", 0) == 2 else self.tab_amount()
            sharp = self.plugin.power.cut_motion  # the swipe's smear; cut_blur sets it too
            shown = -1.0 if method is None else float(method.invoke(
                None, self.sheet, background, args[0], args[1], JFloat(float(args[2])), JFloat(float(args[3])),
                JFloat(offset), JFloat(page), JFloat(0.0 if sharp else float(_dp(CANVAS_SWIPE_BLUR))),
                JFloat(0.0 if sharp else float(base)), JFloat(float(_dp(36))),
                JInteger(int(self.plugin.sheet_fields.get(self.sheet, "colors").background)), JFloat(0.35)))
            if shown < 0.0:
                self.canvas_stuck()
                return
            away = min(1.0, abs(offset) / max(1.0, page))
            self.canvas_swipe = (shown, 1.0 - math.sin(math.pi * away))
        except Exception as e:
            self.canvas_swipe_broken = True
            self.plugin.report("canvas_swipe", e)

    def canvas_stuck(self):
        self.canvas_swipe_broken = True
        why = sculpt_method("sculpt.CanvasFx", "why")
        _log("canvas swipe: the video moves with the cover (%s)" % (why and why.invoke(None)))

    def sync_canvas_band(self):
        """Where the Canvas video stands (setting canvas_size): between the header and the tab bar, its blurred copy past
        them, or over the whole player (CanvasFx.setBand). Only the Java frame draws the band."""
        try:
            from .styles import theme_get
            on = int(theme_get(self.plugin, "canvas_size", 1)) == 1 and not self.landscape
            top = self.plugin.layout_fields.int(self.layout, "headerBottom")
            state = (on, int(top), int(self.panel_top))
            if state == self._canvas_band_sent:
                return
            method = sculpt_method("sculpt.CanvasFx", "setBand")
            if method is None:
                return
            method.invoke(None, JBoolean(on), JFloat(float(top)), JFloat(float(self.panel_top)), JFloat(float(_dp(CANVAS_BAND_FADE))))
            self._canvas_band_sent = state
            self.canvas_band = bool(sculpt_method("sculpt.CanvasFx", "banded").invoke(None))
            self.layout.invalidate()
        except Exception as e:
            self.canvas_band = False
            self.plugin.report("canvas_band", e)

    def canvas_focus(self):
        """1 with the Canvas video in focus, 0 halfway through a swipe to another song."""
        swipe = self.canvas_swipe
        return 1.0 if swipe is None else swipe[1]

    def grain_canvas(self, canvas, amount):
        """Grain over the sharp Spotify Canvas video (CanvasFx.grain), more of it the softer the video."""
        method = self._canvas_grain
        if method is False:
            return
        if method is None:
            method = self._canvas_grain = sculpt_method("sculpt.CanvasFx", "grain") or False
            if method is False:
                return
        try:
            f = self.plugin.sheet_fields
            background = f.get(self.sheet, f.pick(CANVAS_FIELDS))
            mode = min(1.0, max(0.0, f.float(self.sheet, "modeProgress")))
            rect = self.plugin.layout_fields.get(self.layout, "backgroundRect")
            method.invoke(None, background, canvas, rect, JFloat(float(amount * (1.0 - mode))),
                          JFloat(float(_dp(1000)) / 1000.0))
        except Exception as e:
            self._canvas_grain = False
            self.plugin.report("grain_canvas", e)

    def cover_square(self):
        """The big cover's square in the player's terms, (left, top, right, bottom, radius), or None when a blur
        there would not show (a solid cover, or the player's views stepped aside for a tab).

        Worked out the way PlayerCoverView.onDraw does: its cover rect, scaled about its center by the pause spring
        (pauseScale, none in compact mode) and by the swipe (to 0.86 at a page's width), moved by the swipe's offset,
        then moved by where the cover view stands in the player."""
        cover = self.coverView
        if cover.getAlpha() >= 0.995 or cover.getTransitionAlpha() < 0.5:
            return None
        rect = cover.getCoverRect()
        if rect is None or rect.width() <= 0:
            return None
        cf = self.plugin.cover_fields
        compact = min(1.0, max(0.0, cf.float(cover, "compact")))
        pause = cf.float(cover, "pauseScale")
        scale = pause + (1.0 - pause) * compact
        offset = cf.float(cover, "offset")
        page = float(cover.getPageWidth())
        if page > 0:
            swipe = (1.0 - cf.float(cover, "pager")) * min(1.0, abs(offset) / page)
            scale *= 1.0 - 0.14 * swipe
        cx = rect.centerX() + offset + cover.getLeft() + cover.getTranslationX()
        cy = rect.centerY() + cover.getTop() + cover.getTranslationY()
        half_w, half_h = rect.width() * scale / 2.0, rect.height() * scale / 2.0
        return (cx - half_w, cy - half_h, cx + half_w, cy + half_h, float(cover.getCoverRadius()) * scale)

    def blur_canvas_in_cover(self, canvas):
        """The Canvas video blurred only in the cover's square: through the see-through cover the picture is soft,
        around it the video stays sharp.

        Drawn by the player (DrawHook), over its video and under its views, not by the cover view: the cover is
        see-through by its own view alpha, which would thin the blur out too and let the sharp video show through
        it. CoverDrawHook asks the player to draw again when the cover's springs move the square."""
        try:
            square = self.cover_square()
            self._cover_square = square
            if square is None:
                return
            left, top, right, bottom, radius = square
            path = getattr(self, "_cover_clip", None)
            if path is None:
                path = self._cover_clip = jclass("android.graphics.Path")()
            path.reset()
            box = jclass("android.graphics.RectF")(left, top, right, bottom)
            path.addRoundRect(box, radius, radius, jclass("android.graphics.Path$Direction").CW)
            canvas.save()
            canvas.clipPath(path)
            # as strong as the cover is solid (CanvasFx.blurBehind); a swipe blurs the whole video instead
            self.blur_canvas(canvas, self.canvas_focus(), cover=True)
            canvas.restore()
        except Exception as e:
            self.plugin.report("blur_canvas_in_cover", e)

    def draw_canvas_fx(self, canvas):
        """Cover alpha + Canvas grain/blur/panel-shade/cover-blur in one Java call."""
        method = self._canvas_draw_frame
        if method is None:
            method = self._canvas_draw_frame = sculpt_method("sculpt.CanvasFx", "drawFrame") or False
        if method:
            try:
                p = self.plugin
                bd = self.backdrop
                want_shade = bd is not None and not self.panel_hidden and not (bd.glass and bd.plate_shown())
                flags = ((1 if p.video_cut() else 0)
                         | (2 if p.canvas_in_cover else 0)
                         | (4 if p.canvas_grain else 0)
                         | (8 if p.power.cut_blur else 0)
                         | (16 if want_shade else 0))
                shift_j = self._f0 if not self.player_shift else JFloat(float(self.player_shift))
                swipe = self.canvas_swipe
                if swipe is None:
                    shown_j, focus_j = self._fneg1, self._f1
                else:
                    shown_j = JFloat(float(swipe[0]))
                    focus_j = JFloat(float(swipe[1]))
                if method.invoke(None, canvas, self.sheet, self.layout, self.coverView,
                                 shift_j, shown_j, focus_j, JINTS[flags]):
                    return
            except Exception as e:
                self._canvas_draw_frame = False
                self.plugin.report("draw_canvas_fx", e)
        self.apply_cover_alpha()
        if self.plugin.canvas_in_cover and not self.plugin.video_cut() and self.canvas_amount() > 0.01:
            self.coverView.invalidate()
        blur = 1.0 if getattr(self.plugin, "canvas_blur_mode", 0) == 2 else self.tab_amount()
        video = not self.plugin.video_cut() and self.canvas_amount() > 0.01 and not self.plugin.canvas_in_cover
        if video and blur < 1.0 and self.plugin.canvas_grain:
            self.grain_canvas(canvas, self.canvas_amount() * self.canvas_focus())
        if not self.plugin.power.cut_blur:
            if blur > 0.0 and video:
                if self.canvas_swipe is None:
                    self.blur_canvas(canvas, blur)
                if self.backdrop is not None:
                    self.backdrop.shade_panel(canvas, blur * self.canvas_amount())
            if getattr(self.plugin, "canvas_blur_mode", 0) == 1 and video and blur < 1.0:
                self.blur_canvas_in_cover(canvas)

    def cover_square_moved(self):
        """The cover is drawing itself: True when its square is no longer where the player last drew the blur."""
        try:
            method = self._canvas_sq_moved
            if method is None:
                method = self._canvas_sq_moved = sculpt_method("sculpt.CanvasFx", "coverSquareMoved") or False
            if method:
                return bool(method.invoke(None, self.coverView))
            return self.cover_square() != getattr(self, "_cover_square", None)
        except Exception:
            return False

    def canvas_amount(self):
        """How far a Spotify Canvas video has come in behind the player, 0..1 (the sheet's own canvasProgress; the
        cover view itself never goes into its Canvas mode, NoCanvasHook)."""
        if self.plugin.video_cut():
            return 0.0
        swipe = self.canvas_swipe
        if swipe is not None:
            return swipe[0]
        try:
            return max(0.0, min(1.0, self.plugin.sheet_fields.float(self.sheet, "canvasProgress")))
        except Exception:
            return 0.0

    def apply_cover_alpha(self, mode=None):
        """Over a Canvas video the big cover is see-through at the chosen alpha; toward the lyrics CoverRectHook
        dissolves it on its own."""
        try:
            if mode is None:
                mode = self.plugin.sheet_fields.float(self.sheet, "modeProgress")
            if mode > 0.0:
                return
            if self.plugin.canvas_in_cover:
                alpha = 1.0  # the video plays inside the cover, over it (CoverDrawHook)
            else:
                alpha = 1.0 - self.canvas_amount() * (1.0 - self.plugin.canvas_cover_alpha())
            if abs(self.coverView.getAlpha() - alpha) > 0.004:
                self.coverView.setAlpha(float(alpha))
        except Exception:
            pass

    def queue_visible(self):
        return self.queue_screen is not None and self.queue_screen.visible

    def mode(self):
        return self.plugin.sheet_fields.int(self.sheet, "mode")

    def wants_back(self):
        """Whether back has a step to take inside the player before it closes."""
        return self.library_visible() or self.queue_visible() or self.mode() != MODE_PLAYER or self.fold.expanded()

    def go_back(self):
        """One step back: up the library, out of the queue's search, out of the queue or the lyrics."""
        if self.takes("screen") and self.m3e_lyrics is not None and self.m3e_lyrics.menu_open:
            self.m3e_lyrics.toggle_menu(False)
            return
        if self.library_visible():
            self.visible_stack().back()
        elif self.queue_visible():
            if self.queue_screen.query:
                self.queue_screen.search.setText("")
            else:
                self.leave_tab()
        elif self.mode() != MODE_PLAYER:
            self.set_mode(MODE_PLAYER)
        else:
            self.fold.collapse()

    def set_mode(self, mode):
        """MusicPlayerSheet.selectMode: the switch, and the mode the next opening starts in. Not saved, lyrics closed
        by a tab or back came again with the next player (BroNik 2026-12-20)."""
        method = self.plugin.sheet_method("setMode", JInteger.TYPE, JBoolean.TYPE)
        method.invoke(self.sheet, JInteger(mode), JBoolean(True))
        try:
            jclass(CONFIG).setPlayerMode(mode)
        except Exception as e:
            self.plugin.report("save mode", e)

    def mode_changed(self, mode):
        """After MusicPlayerSheet.setMode: the player's own queue mode, if anything opens it, is the Queue tab; the
        lyrics get their corner button and a module's pane (set before this player existed, they had neither)."""
        if mode == MODE_LYRICS and self.effects is not None:
            try:
                view = self.effects.view()
                if view is not None:
                    self.effects.full_button(view)
                    self.effects.state(view)
            except Exception as e:
                self.plugin.report("lyrics button", e)
        if self.borrows():
            self._ensure_m3e_lyrics()
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
            if self.effects is not None:
                try:
                    self.effects.sync_m3e(colors=colors)
                except Exception:
                    pass
            if self.m3e_lyrics is not None:
                is_lyr = (mode == MODE_LYRICS)
                # where the client's animation stands, not where it ends: the screen showed whole over the cover on the
                # first frame, and on the way out it was gone and then came back to fade
                self.m3e_lyrics.set_mode(self.plugin.sheet_fields.float(self.sheet, "modeProgress"), is_lyr)
                if is_lyr:
                    self.m3e_lyrics.on_lyrics_state(self.effects.view() if self.effects is not None else None)
                    self._start_m3e_lyrics_tick()
                else:
                    self._stop_m3e_lyrics_tick()
            if mode != MODE_LYRICS and self._m3e_over_lyrics:
                self._m3e_over_lyrics = False
                if self.mini is not None:
                    self.mini.set_over_lyrics(False)
        if mode != MODE_LYRICS:
            self.lyrics_closed()
        self.plugin.morph.soon(self)  # the player and the lyrics have a picture each
        if self.immersive is not None:
            self.immersive.restart()  # the buttons over the lyrics show, then fade after a while
        if self.indicator is None or mode != MODE_QUEUE:
            return
        self.set_mode(MODE_PLAYER)
        self.show_tab(PANEL_QUEUE)

    def lyrics_closed(self):
        """A lyrics module learns the lyrics are no longer on screen (LyricFy: a text asked for over the pinned one
        goes, BroNik 2026-12-11)."""
        modules = getattr(self.plugin, "modules", None)
        closed = modules.get("lyrics_closed") if modules is not None else None
        if closed is not None:
            try:
                closed()
            except Exception as e:
                self.plugin.report("lyrics closed", e)

    def _tint(self, key, view, color):
        c = int(color)
        if self._tints.get(key) != c:
            self._tints[key] = c
            view.setColorFilter(jint(c), _src_in())

    def tab_pill(self, color):
        """The M3 navigation bar's active indicator: a pill behind the icon (reused across color steps)."""
        c = int(color)
        if self._tab_pill_pair is None:
            Drawable = jclass("android.graphics.drawable.Drawable")
            shape = jclass("android.graphics.drawable.GradientDrawable")()
            shape.setCornerRadius(float(_dp(16)))
            shape.setColor(c)
            pill = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([shape]))
            pill.setLayerSize(0, _dp(56), _dp(32))
            pill.setLayerGravity(0, 17)
            self._tab_pill_pair = (shape, pill)
            self._tab_pill_color = c
        elif self._tab_pill_color != c:
            self._tab_pill_pair[0].setColor(c)
            self._tab_pill_color = c
        return self._tab_pill_pair[1]

    @m3e.steady
    def paint_tabs(self, colors, moving=False):
        if self.takes("bar"):
            self._paint_m3e_tabs(colors, moving)
            return
        marker = self.style.tab_marker
        floor = marker == "floor"
        pill_mode = marker == "pill"
        old_bg = self._tab_bg_owner
        if old_bg is not None and (not pill_mode or old_bg != self.active_tab):
            if 0 <= old_bg < len(self.tabs):
                self.tabs[old_bg].setBackground(None)
            self._tab_bg_owner = None
        if not moving:
            overshoot = _player_refs.get("overshoot")
            if overshoot is None:
                overshoot = _player_refs["overshoot"] = jclass("android.view.animation.OvershootInterpolator")(1.6)
        from . import theme_colors
        colors = theme_colors.source(colors, self.plugin, "tabs")
        tg_tabs = theme_colors.palette(colors, plugin=self.plugin, area="tabs")
        tab_accent = int(tg_tabs["accent"]) if tg_tabs is not None else int(colors.accent)
        tab_tonal = int(tg_tabs["tonal"]) if tg_tabs is not None else int(colors.tonal)
        tab_on_tonal = int(tg_tabs["onTonal"]) if tg_tabs is not None else int(colors.onTonal)
        for index, tab in enumerate(self.tabs):
            active = index == self.active_tab
            main = index == self.main_tab
            grow = MAIN_GROW if floor and main and active else 1.0
            lift = (MAIN_LIFT - (MAIN_SETTLE if grow != 1.0 else 0.0)) if main else ACTIVE_LIFT if active else 0.0
            label = self.labels[index] if index < len(self.labels) else None
            for view in () if moving else (tab, label):
                # the main tab's pill stands out, its name stays in line with the others'; open, it does not step up
                # (the pill settles then, and a name going the other way looked like a jump)
                up = ACTIVE_LIFT if active and not main else 0.0
                rise = float(-_dp(lift if view is tab or not main else up)) if floor else 0.0
                # a bar at a side: out of it, toward the player, as they step up out of the upright one
                across = 0.0 if self.dock_side == "bottom" else rise if self.dock_side == "right" else -rise
                rise = rise if self.dock_side == "bottom" else 0.0
                if view is not None and (view.getTranslationY() != rise or view.getTranslationX() != across
                                         or (view is tab and tab.getScaleX() != grow)):
                    motion = view.animate().translationY(rise).translationX(across).setDuration(240).setInterpolator(overshoot)
                    if view is tab:
                        motion.scaleX(grow).scaleY(grow)
                    motion.start()
            if index < len(self.labels):
                lcolor = int(tab_accent if active and marker == "line" else
                             colors.text if active else colors.textSecondary)
                if self._tab_label_colors.get(index) != lcolor:
                    self._tab_label_colors[index] = lcolor
                    self.labels[index].setTextColor(lcolor)
            if main:
                continue
            if pill_mode:
                color = tab_on_tonal if active else colors.icon
            elif marker in ("none", "floor"):
                color = colors.text if active else colors.textSecondary  # the open tab is just the brighter one
            else:
                color = tab_accent if active else colors.icon
            self._tint(("tab", index), tab, color)
            if pill_mode and active:
                bg = self.tab_pill(tab_tonal)
                if self._tab_bg_owner != index:
                    self._tab_bg_owner = index
                    tab.setBackground(bg)
        if self.indicator is not None and not moving:
            vis = 0 if marker == "line" else 4
            if self.indicator.getVisibility() != vis:
                self.indicator.setVisibility(vis)
        holder = getattr(self, "light_holder", None)
        if holder is not None and moving:
            if floor:
                self.light_color = tab_accent
                slot = float(getattr(self, "light_slot", None) or self.slot_size())
                if self._floor_style != (self.light_color, slot):
                    self._floor_style = (self.light_color, slot)
                    self.floor_light("style", JInteger(self.light_color), JFloat(slot))
        elif holder is not None:
            want_vis = 0 if floor else 8
            if holder.getVisibility() != want_vis:
                holder.setVisibility(want_vis)
            if floor:
                if not self._floor_attached:
                    self._floor_attached = True
                    self.floor_light("attach", holder)
                slot = float(self.slot_size())
                self.light_color = tab_accent
                self.light_slot = slot
                if self._floor_style != (self.light_color, slot):
                    self._floor_style = (self.light_color, slot)
                    self.floor_light("style", JInteger(self.light_color), JFloat(slot))
                self.floor_light("shown", JBoolean(True))  # around the main tab too: it shows it is open
        pill = getattr(self, "search_pill", None)
        if pill is not None and not moving and self._pill_size != floor:  # under the floor light the main tab is a size larger
            self._pill_size = floor
            pill.setLayerSize(0, _dp(58 if floor else 52), _dp(40 if floor else 36))
            self.search_shape.setCornerRadius(float(_dp(20 if floor else 18)))
        if self.search_shape is not None and self.main_tab is not None:
            accent = tab_accent
            if self._search_accent != accent:
                self._search_accent = accent
                self.search_shape.setColor(accent)
                on_accent = -16777216 if _color_utils().calculateLuminance(accent) > 0.5 else -1  # black or white
                self._tint(("tab", self.main_tab), self.tabs[self.main_tab], on_accent)

    def place_indicator(self):
        if self.takes("bar"):
            if self.indicator is not None:
                self.indicator.layout(0, 0, 0, 0)
            self._sync_m3e_dock_pill(jump=False)
            return
        slot = self.slot_size()
        side = self.dock_side != "bottom"
        pos = self.dock_pos(self.active_tab)
        if pos < 0:
            self.indicator.layout(0, 0, 0, 0)  # a tab opened another way (the queue button) has no place to mark
            return
        left = self.content_span()[0] + pos * slot
        if self.style.tab_marker == "floor":
            self.indicator.layout(0, 0, 0, 0)
            # the tab's width is known only after a layout: the light gets it again here
            color = getattr(self, "light_color", None)
            if color is not None and slot > 0 and getattr(self, "light_slot", None) != slot:
                self.light_slot = slot
                self.floor_light("style", JInteger(color), JFloat(float(slot)))
            label = self.labels[self.active_tab] if self.active_tab < len(self.labels) else None
            main = self.active_tab == self.main_tab
            self.floor_light("power", JFloat(MAIN_POWER if main else 1.0))
            if side:  # from the icon's middle, counted from the bar's inner edge (the holder's top, turned)
                middle = self.dock_strip[1] / 2.0
                gap = self.dock_strip[0] - self.dock_bar[0] if self.dock_side == "right" else (
                    self.dock_bar[1] - self.dock_strip[0] - self.dock_strip[1])
                self.floor_light("source", JFloat(float(gap + middle - (_dp(MAIN_LIFT - MAIN_SETTLE) if main else 0))))
            elif main:  # the main tab's light shines around its pill
                tab = self.tabs[self.main_tab]
                lift = _dp(MAIN_LIFT - MAIN_SETTLE)
                self.floor_light("source", JFloat(float(tab.getTop() + tab.getHeight() / 2.0 - lift - self.panel_top)))
            elif self.dock_labels_shown() and label is not None and label.getHeight() > 0:  # the light comes from the tab's name
                self.floor_light("source", JFloat(float(label.getTop() + label.getHeight() / 2.0 - self.panel_top)))
            elif self.active_tab < len(self.tabs):  # compact landscape dock (icons only): light from the icon
                tab = self.tabs[self.active_tab]
                self.floor_light("source", JFloat(float(tab.getTop() + tab.getHeight() / 2.0 - self.panel_top)))
            self.floor_light("go", JFloat(float(self.light_at(pos))), JBoolean(False))
            return
        if side:
            # along the bar's inner edge; inside a floating capsule a short line near its outer one
            thin = self.indicator.getMeasuredWidth()
            floating = getattr(self, "backdrop", None) is not None and self.backdrop.floating()
            start, width = self.strip()
            far = _dp(6) + _dp(7) if floating else width
            x = start + width - far if self.dock_side == "right" else start + far - thin
            length = slot // 3 if floating else slot
            y = self.slot_top(pos) + (slot - length) // 2
            self.indicator.layout(x, y, x + thin, y + length)
            return
        backdrop = getattr(self, "backdrop", None)
        if backdrop is not None and backdrop.floating():
            # inside the floating glass capsule: a short line near its bottom edge instead of one along its top
            width = slot // 3
            x = left + (slot - width) // 2
            y = self.panel_top + self.panel_h - _dp(6) - _dp(7)
            self.indicator.layout(x, y, x + width, y + self.indicator.getMeasuredHeight())
            return
        self.indicator.layout(left, self.panel_top, left + self.indicator.getMeasuredWidth(), self.panel_top + self.indicator.getMeasuredHeight())

    def playing(self):
        return _media_inst().getPlayingMessageObject()

    def like_pressed(self):
        path = local_path(self.playing())
        if path is None:
            notices.show_notice(self.plugin, tr("В любимые можно добавить только песню с телефона."))
            return
        added = self.plugin.music.toggle_favorite(path)
        notices.show_notice(
            self.plugin,
            tr("Добавлено в любимые") if added else tr("Убрано из любимых"),
            animation="saved_messages" if added else "ic_delete",
        )
        self.update_like()
        if self.library is not None:
            self.library.data_changed()

    def update_like(self):
        if self.like is None:
            return
        if self._like_res is None:
            res = self.context.getResources()
            package = self.context.getPackageName()
            self._like_res = (res.getIdentifier("media_like_active", "drawable", package),
                              res.getIdentifier("media_like", "drawable", package))
        path = local_path(self.playing())
        favorite = path is not None and self.plugin.music.is_favorite(path)
        if self._like_fav != favorite:
            self._like_fav = favorite
            self.like.setImageResource(self._like_res[0] if favorite else self._like_res[1])
            self.like.setContentDescription(tr("Убрать из любимых") if favorite else tr("В любимые"))
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        if colors is not None or self._is_m3e():
            self.tint_like(colors, path, favorite)
        if self.watches_song():
            self._check_m3e_song_changed()

    def watches_song(self):
        """Whether the covers beside this one or Material 3's lyrics have to be told of another song."""
        return self._sides() or self.takes("screen")

    def color_plates(self, colors=None):
        """The buttons colored with the plates under them, and the button in the corner: Material 3's, or a theme's."""
        style = self.style
        try:
            if style.plated():
                style.m3e_apply_tray(colors)
            if style.m3e_top_right_action() >= 0:
                style.m3e_update_top_right(colors)
        except Exception:
            pass

    def tint_like(self, colors, path, favorite):
        self.color_plates(colors)
        if self._is_m3e() or self.style.plated() and "like" in self.style.row_words():
            return
        # A song from a chat cannot be marked: the heart stays visible, dimmed, and says why when pressed.
        from . import theme_colors
        colors = theme_colors.source(colors, self.plugin, "controls")
        color = colors.accent if favorite else colors.icon
        if path is None:
            color = _color_utils().setAlphaComponent(colors.icon, 90)
        self._tint("like", self.like, color)

    def add_pressed(self, anchor=None):
        """anchor: the view the menu opens from (Mornye opens it from the ⋯, its add button is not on the page)."""
        message = self.playing()
        if message is None:
            return
        res = self.context.getResources()
        package = self.context.getPackageName()

        def icon(name):
            return res.getIdentifier(name, "drawable", package)

        menu = self.plugin.sheet_menu(self.sheet, anchor if anchor is not None else self.add, True)
        self.start_menu()
        if local_path(message) is not None:
            # Telegram can only keep what it has on its servers, and this file is only on the phone.
            menu.add(icon("left_status_profile"), tr("Добавить в профиль"), self.run_later(lambda: self.plugin.bulletin(self.sheet, "info", tr("В профиль можно добавить только песню из Telegram."))))
            last = menu.getLast()
            if last is not None:
                last.setAlpha(0.5)
        else:
            inside = self.plugin.sheet_actions(self.sheet).isInProfile(message)

            def toggle():
                menu.dismiss()
                self.plugin.toggle_profile(self.sheet)

            menu.add(icon("left_status_profile"), tr("Убрать из профиля") if inside else tr("Добавить в профиль"), self.run_later(toggle))
        self.add_playlist_item(menu)
        self.show_menu(menu)

    def start_menu(self):
        """A fresh list for the Runnables of the menu about to open; returns the way to make one."""
        self.menu_runs = []
        return self.run_later

    def show_menu(self, menu):
        release_on_dismiss(menu, self.menu_runs)
        self.menu_runs = []
        self.open_menu = menu
        menu.show()

    def close_menu(self):
        """The phone turned: an open menu would stay where the old layout had it, with the old header (B13)."""
        menu, self.open_menu = self.open_menu, None
        if menu is None:
            return
        try:
            menu.dismiss()
        except Exception as e:
            self.plugin.report("menu on rotation", e)

    def detach(self):
        """The plugin unloads with the sheet still open: its views leave the layout, the client's own come back.

        Once the hooks are gone nothing places the added views, so they would pile up in the top left corner.
        """
        layout = self.layout
        try:
            own = self.plugin.layout_fields.get(layout, "ownViews")
        except Exception:
            own = None
        for i in reversed(range(layout.getChildCount())):
            child = layout.getChildAt(i)
            if child.hashCode() in self.client_views:
                child.setTransitionAlpha(1.0)  # a tab may have covered the player (cover_player, peek)
                child.setTranslationX(0.0)  # a finger paging between tabs
                continue
            child.animate().cancel()
            layout.removeViewAt(i)
            if own is not None:
                own.remove(child)
        layout.requestLayout()
        layout.invalidate()

    def dispose(self):
        """All that is left at once: another player comes, or the plugin goes."""
        while self.let_go():
            pass

    def let_go(self):
        """The sheet is gone: one more part of the player lets go of its listeners. False: nothing is left.

        Each listener's closure holds this player, and a cycle through Java and Python is never collected: without this
        every opening of the player would stay in memory with all of its views. In parts (plugin.close_player), because
        Android tells of the closing before it takes the window away: all of it done there kept the window, by then unseen,
        over the chat, taking its touches."""
        if self.parting is None:
            self.parting = [self._let_go_now, self._let_go_buttons, self._let_go_queue]
            self.parting += [lambda name=name: self._let_go_stack(name) for _, name, _ in self.STACK_KINDS]
            self.parting += [self._let_go_views, self._let_go_rest]
        if not self.parting:
            return False
        part = self.parting.pop(0)
        try:
            part()
        except Exception as e:
            self.plugin.report("closed player", e)
        return bool(self.parting)

    def _let_go_now(self):
        """What the rest of the app would notice: the chat behind draws again, notices and a waiting song go elsewhere."""
        window = getattr(self, "tag_window", None)
        if window is not None:
            window.close()  # the tag editor's window would outlive the sheet it writes for
        editor = getattr(self, "theme_editor", None)
        if editor is not None:
            editor.dismiss()
        from .load_meter import player_closed
        player_closed(self.plugin)
        from . import telemetry
        telemetry.player_closed(self.plugin)
        if getattr(self.plugin, "frame", None) is not None:
            self.plugin.frame.detach(self)
        self.lyrics_closed()
        self.unwatch_downloads()
        self.badge_listener = None
        if self.notice_listener in notices.listeners(self.plugin):
            notices.listeners(self.plugin).remove(self.notice_listener)
        self.notice_listener = None
        modules = getattr(self.plugin, "modules", None)
        if getattr(self, "modules_listener", None) is not None and modules is not None and self.modules_listener in modules.listeners:
            modules.listeners.remove(self.modules_listener)
        self.modules_listener = None
        swipe = getattr(self.plugin, "swipe_hook", None)
        if swipe is not None and swipe.waiting is not None and swipe.waiting[1] is self:
            swipe.waiting = None
        self.landing = 0
        release = sculpt_method("sculpt.Behind", "release")
        if release is not None:
            release.invoke(None)

    def _let_go_buttons(self):
        self._cleanup_m3e(disposing=True)
        notices.dispose_snackbar(self)
        from . import words
        words.release()
        for button in self.listeners:
            try:
                button.setOnClickListener(None)
            except Exception:
                pass
        self.listeners = []
        self.repeat_listener = None
        self.time_listener = None
        # what the styles keep beside their views: taken off its view, a listener held here still holds the player
        self.text_tab_listeners = self.m3e_top_right_listener = self._m3e_tray_touch = None
        if getattr(self, "repeat_long_listener", None) is not None:
            self.repeat_long_listener.action = None
            try:
                self.repeatButton.setOnLongClickListener(None)
            except Exception:
                pass
            self.repeat_long_listener = None
        if getattr(self, "shuffle_long_listener", None) is not None:
            self.shuffle_long_listener.action = None
            try:
                self.shuffleButton.setOnLongClickListener(None)
            except Exception:
                pass
            self.shuffle_long_listener = None
        if self.speed_long_listener is not None:
            self.speed_long_listener.action = None
            try:
                if self.speedButton is not None:
                    self.speedButton.setOnLongClickListener(None)
            except Exception:
                pass
            self.speed_long_listener = None

    def _let_go_queue(self):
        if self.queue_screen is not None:
            self.queue_screen.dispose()
            self.queue_screen = None

    def _let_go_stack(self, name):
        stack = getattr(self, name)
        if stack is not None:
            stack.dispose()
            setattr(self, name, None)

    def _let_go_views(self):
        if self.visualizer is not None:
            self.visualizer.reset()
        self.visualizer = None
        if self.peeks is not None:
            self.peeks.dispose()
            self.peeks = None
        if self.taps is not None:
            self.taps.detach()
            self.taps = None
        if getattr(self, "swipes", None) is not None:
            self.swipes.dispose()
            self.swipes = None
        if getattr(self, "quality", None) is not None:
            self.quality.dispose()
            self.quality = None
        if self.effects is not None:
            self.effects.dispose()
        self.effects = None
        if getattr(self, "immersive", None) is not None:
            self.immersive.dispose()
        self.immersive = None

    def _let_go_rest(self):
        self.fold.dispose()
        if getattr(self, "gestures", None) is not None:
            self.gestures.dispose()
        self.gestures = None
        self.menu_runs = []
        if getattr(self, "mini", None) is not None:
            self.mini.dispose()
            self.mini = None
        if getattr(self, "selection", None) is not None:
            self.selection.dispose()
        if getattr(self, "backdrop", None) is not None:
            self.backdrop.dispose()
            self.backdrop = None
        from .hooks import clear_full_cover
        clear_full_cover()
        for cls_name, method_name in (
            ("sculpt.CanvasFx", "release"),
            ("sculpt.Flashes", "release"),
            ("sculpt.Leave", "forget"),
            ("sculpt.TabLight", "release"),
            ("sculpt.Bars", "reset"),
        ):
            method = sculpt_method(cls_name, method_name)
            if method is not None:
                try:
                    method.invoke(None)
                except Exception:
                    pass

    def run_later(self, action):
        run = Run(lambda: self.guarded_menu(action))
        self.menu_runs.append(run)
        return run

    def guarded_menu(self, action):
        try:
            action()
        except Exception as e:
            self.plugin.report("menu", e)

    def add_playlist_item(self, menu, path=CURRENT_SONG, message=None):
        """"To a playlist" with its list of playlists. path: the song's file; for a song from a chat None and its message."""
        if path is CURRENT_SONG:
            message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
            path = local_path(message) if message is not None else None
        store = self.plugin.playlists
        res = self.context.getResources()
        package = self.context.getPackageName()

        def icon(name):
            return res.getIdentifier(name, "drawable", package)

        submenu = menu.makeSwipeback()
        submenu.add(icon("ic_ab_back"), tr("Назад"), self.run_later(menu.closeSwipeback))

        def say(text):
            notices.show_notice(self.plugin, text)

        def to_telegram():
            menu.dismiss()
            if message is None:
                say(tr("Сначала включи песню."))
            elif store.add_telegram(message):
                say(tr("Добавлено в медиатеку."))
            else:
                say(tr("Эта песня уже есть в медиатеке."))

        def added_to(item):
            say(tr("Добавлено в «%s».") % item["name"])

        def create():
            menu.dismiss()
            ask_name(self, tr("Новый плейлист"), "", lambda name: added_to(store.create(name, [path])), tr("Создать"))

        def add_to(item):
            menu.dismiss()
            if store.add(item["id"], [path]):
                added_to(item)
            else:
                say(tr("Эта песня уже есть в «%s».") % item["name"])

        if path is None:
            # a song from a chat goes into the library's songs from Telegram (P-129), not into a playlist
            menu.add(icon("msg_fave") or icon("msg_add"), tr("В медиатеку"), self.run_later(to_telegram))
            return
        submenu.addGap()
        submenu.add(icon("msg_add"), tr("Создать плейлист"), self.run_later(create))
        for item in store.items:
            submenu.add(0, item["name"], self.run_later(lambda chosen=item: add_to(chosen)))
        menu.add(icon("msg_addfolder"), tr("В плейлист"), self.run_later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(icon("msg_arrowright"))

    def hide_panel(self, keyboard=None):
        """Search in the queue opens the keyboard: the panel gives way, like the rest of the controls. Without the Player
        button it is not there under the player open whole either (fold.py). keyboard: None, as it was."""
        if self.divider is None:
            return
        typed = self.keyboard_hid
        if keyboard is not None:
            self.keyboard_hid = bool(keyboard)
        alone = self.fold.whole()
        hidden = self.keyboard_hid or alone
        if hidden == self.panel_hidden and typed == self.keyboard_hid:
            return
        was, self.panel_hidden = self.panel_hidden, hidden
        self._lyrics_at_zero = False
        if self.backdrop is not None:
            self.backdrop.invalidate_box()
        extra = [self.mini.root] if self.mini is not None and self.mini.root is not None else []
        if self.selection.root() is not None:
            extra.append(self.selection.root())
        for view in extra if typed != self.keyboard_hid else ():  # over the player open whole they are not shown anyway
            view.setAlpha(0.0 if self.keyboard_hid else 1.0)
            view.setEnabled(not self.keyboard_hid)
        if hidden == was:
            return
        for view in self.tabs + self.labels + [self.divider, self.indicator]:
            view.animate().cancel()
            view.setAlpha(0.0 if hidden else 1.0)
            view.setEnabled(not hidden)
        for view in [self.light_holder] + list(self.badges.values()):
            view.setAlpha(0.0 if alone else 1.0)
        if self.takes("bar"):
            m3e_hide = hidden or self._m3e_immersive_hidden
            for view in (self.m3e_dock_bg, self.m3e_scrim):
                if view is not None:
                    view.animate().cancel()
                    view.setAlpha(0.0 if m3e_hide else 1.0)
                    view.setEnabled(not m3e_hide)
                    if m3e_hide:
                        view.setVisibility(4)
                    elif view is self.m3e_dock_bg:
                        view.setVisibility(0)
            if m3e_hide:
                self._hide_m3e_dock_glass()
                self._m3e_dock_pill_visible(False)
            else:
                self._sync_m3e_scrim()
                self._m3e_dock_pill_visible(self.dock_pos(self.active_tab) >= 0)
            notices.reposition_snackbar(self)
        for index, tab in enumerate(self.tabs):
            # an unseen button would still take the touches of the player's own ones under it
            tab.setVisibility(0 if self.dock_pos(index) >= 0 and not alone else 4)
            if self.fold.on and not hidden and self.fold.target is None and not self.fold.rising:
                tab.setAlpha(0.0)
                tab.animate().alpha(1.0).setDuration(160).start()

    def apply_play(self, colors=None):
        """The play button's look chosen in the settings (sculpt.PlayLook), with the player's colors of the moment."""
        from .common import PLAY_BY_DESIGN
        if colors is None:
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        from .common import PLAY_BEATS, PLAY_GLOW, PLAY_MOTION
        from .styles import theme_get
        look = int(theme_get(self.plugin, "play_style", PLAY_BY_DESIGN))
        if self.style.transport == "material":
            if look == PLAY_BY_DESIGN:
                try:
                    self.style.m3e_decorate_transport(colors)
                except Exception as e:
                    self.plugin.report("m3e play", e)
            else:
                set_tr = sculpt_method("sculpt.M3eControls", "setTransportConfig")
                if set_tr is not None:
                    try:
                        set_tr.invoke(None, JBoolean(False), JInteger(0), JInteger(0), JInteger(0), JInteger(0), JInteger(0))
                    except Exception:
                        pass
                res_tr = sculpt_method("sculpt.M3eControls", "resetTransport")
                if res_tr is not None:
                    try:
                        res_tr.invoke(None)
                    except Exception:
                        pass
                self.style._m3e_transport_state = None
        power = self.plugin.power
        options = 0
        if look >= 2 and theme_get(self.plugin, "play_glow", False) and not power.cut_glow:
            options |= PLAY_GLOW  # our looks glow in their own shape (PlayLook); the design's play keeps PlayHalo
        if theme_get(self.plugin, "play_motion", True) and not power.cut_play:
            options |= PLAY_MOTION
            if theme_get(self.plugin, "play_beat", True) and not power.cut_vis and not power.cut_beats:
                options |= PLAY_BEATS
        if colors is not None:
            from . import theme_colors
            tg_ctl = theme_colors.palette(colors, plugin=self.plugin, area="controls")
            play_accent = int(tg_ctl["accent"]) if tg_ctl is not None else int(colors.accent)
            play_on_accent = int(tg_ctl["onAccent"]) if tg_ctl is not None else int(colors.onAccent)
            state = (look, play_accent, play_on_accent, int(colors.text), options)
        else:
            state = (look, -1, -1, -1, options)
        self.apply_halo(colors)
        if getattr(self, "_play_look", None) == state:
            return
        old_look = (getattr(self, "_play_look", None) or (None,))[0]
        self._play_look = state
        method = getattr(self, "_play_set", None)
        if method is None:
            method = self._play_set = sculpt_method("sculpt.PlayLook", "set") or False
        if not method:
            return
        try:
            method.invoke(None, *[JInteger(v) for v in state])
            if old_look is not None and old_look != look and colors is not None:
                # the client's colors again through ControlsColorsHook: exteraGram's own pill needs its accent back
                # plain ints: a called method (not a reflected one) takes no Integer for an int
                self.controlsView.setColors(int(colors.tonal), int(colors.onTonal), int(colors.accent), int(colors.onAccent))
            self.controlsView.invalidate()
        except Exception as e:
            self.plugin.report("play look", e)

    def apply_halo(self, colors=None, moving=False):
        """The glow around the play button (sculpt.PlayHalo): the design's own under its own play; with "Свечение
        кнопки" on, around any look in the accent (BroNik 2026-12-16: a separate option, not one of the looks)."""
        if colors is None:
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        if colors is None:
            return
        if self._halo_attach is None:
            self._halo_attach = sculpt_method("sculpt.PlayHalo", "attach")
        halo = self._halo_attach
        if halo is None:
            return
        try:
            from .common import PLAY_BY_DESIGN
            from .styles import theme_get
            power = self.plugin.power
            if not moving or self._play_beat_cached is None:
                self._play_beat_cached = (bool(theme_get(self.plugin, "play_beat", True)),
                                          bool(theme_get(self.plugin, "play_glow", False)),
                                          int(theme_get(self.plugin, "play_style", PLAY_BY_DESIGN)))
            beat, glow, look = self._play_beat_cached
            from . import theme_colors
            own = int(self.style.halo_color(colors)) if look == PLAY_BY_DESIGN else 0
            # a look of ours glows in its own shape (PlayLook, PLAY_GLOW): the round halo only under the design's play
            halo_accent = int(theme_colors.accent(colors, plugin=self.plugin, area="controls"))
            halo_color = 0 if power.cut_glow or look >= 2 else own or (halo_accent if glow else 0)
            halo_beat = beat and not power.cut_vis and not power.cut_glow and not power.cut_beats
            # Material 3 Expressive's play is a wide rounded shape: it glows in that shape, a round halo is not its own
            m3e_glow = 0
            if self.style.transport == "material" and look < 2:
                halo_color, m3e_glow = 0, halo_color
            halo_state = (halo_color, halo_beat, m3e_glow)
            if self._halo_last != halo_state:
                self._halo_last = halo_state
                shaped = sculpt_method("sculpt.M3eControls", "setTransportGlow")
                if shaped is not None:
                    shaped.invoke(None, JInteger(m3e_glow), JBoolean(halo_beat))
                halo.invoke(None, self.controlsView, JInteger(halo_color), JBoolean(halo_beat))
        except Exception as e:
            self.plugin.report("play halo", e)

    def apply_wave(self):
        """The progress line: exteraGram's own (a wave or flat) or one of sculpt.SeekLine's drawn over it."""
        from .common import ONE_UI_LATEST, SEEK_BY_DESIGN, SEEK_OLD_ONE_UI, SEEK_ONE_UI
        from .styles import theme_get, theme_set
        chosen = int(theme_get(self.plugin, "seek_style", SEEK_BY_DESIGN))
        if chosen in SEEK_OLD_ONE_UI:
            theme_set(self.plugin, "oneui_wave", SEEK_OLD_ONE_UI[chosen])
            theme_set(self.plugin, "seek_style", SEEK_ONE_UI)
            chosen = SEEK_ONE_UI
        if chosen == SEEK_BY_DESIGN:
            chosen = self.style.seek
        drawn = False
        beats = sculpt_method("sculpt.SeekLine", "beats")
        if beats is not None:
            beats.invoke(None, JBoolean(bool(theme_get(self.plugin, "seek_beat", True)) and not self.plugin.power.cut_vis
                                        and not self.plugin.power.cut_beats))
        one_ui = sculpt_method("sculpt.SeekLine", "oneUi")
        if one_ui is not None:
            one_ui.invoke(None, JInteger(int(theme_get(self.plugin, "oneui_wave", ONE_UI_LATEST))))
        attach = sculpt_method("sculpt.SeekLine", "attach")
        if attach is not None:
            try:
                drawn = bool(attach.invoke(None, self.seekBar, JInteger(chosen - 1 if chosen is not None and chosen >= 2 else 0)))
            except Exception as e:
                self.plugin.report("seek line", e)
        if drawn:
            # the bar keeps its touch, bubble and collapse; its own line and handle are drawn with no width
            self.seekBar.setWaveStyle(0.001, 0.0, 40.0, 24.0, 0.0, 0.0)
            return
        if chosen in (0, 1):
            wave = chosen == 0
        else:
            wave = self.style.wave
            if wave is None:
                wave = not theme_get(self.plugin, "flat_seek", True)
        amplitude = 3.0 if wave else 0.0
        self.seekBar.setWaveStyle(4.0, amplitude, 40.0, 24.0, 4.0, 18.0)

    def setup_repeat(self):
        """The repeat button gets one more state, the endless playlist (endless.py)."""
        endless = self.plugin.endless
        if endless is not None:
            def pressed(view):
                try:
                    endless.repeat_pressed(self.sheet)
                except Exception as e:
                    self.plugin.report("repeat", e)

            self.repeat_listener = OnClickListener(pressed)
            self.repeatButton.setOnClickListener(self.repeat_listener)
            self.listeners.append(self.repeatButton)
            self.setup_repeat_hold()
            try:
                self.sheet.updateOrderButtons(False)
            except Exception as e:
                self.plugin.report("orderButtons", e)

    def setup_repeat_hold(self):
        """Long presses on the order buttons (P-124): repeat opens the client's repeat items and the endless
        playlist with its modes; shuffle opens off / plain / smart and the smart one's strength. The client's
        reversed order stays in the queue's sort menu. A client without the menus keeps its own long press."""
        try:
            self.plugin.sheet_method("makeMenu", jclass("java.lang.Class").forName("android.view.View"),
                                     jclass("java.lang.Boolean").TYPE, jclass("java.lang.Boolean").TYPE)
        except Exception:
            return
        from .library_ui import LongClick

        def held(kind):
            def run(view):
                try:
                    if kind == "repeat":
                        self.repeat_menu(view)
                    else:
                        self.shuffle_menu(view)
                except Exception as e:
                    self.plugin.report(kind + "Long", e)
            return run

        self.repeat_long_listener = LongClick(held("repeat"))
        self.repeatButton.setOnLongClickListener(self.repeat_long_listener)
        if self.shuffleButton is not None:
            self.shuffle_long_listener = LongClick(held("shuffle"))
            self.shuffleButton.setOnLongClickListener(self.shuffle_long_listener)

    def order_menu(self, anchor, swipeback):
        """A menu made, placed and dimmed like the client's own order menu."""
        View = jclass("java.lang.Class").forName("android.view.View")
        menu = self.plugin.sheet_menu(self.sheet, anchor, swipeback)
        try:
            align = self.plugin.sheet_method("alignMenu", jclass("java.lang.Class").forName(
                "org.telegram.ui.Components.ItemOptions"), View)
            align.invoke(self.sheet, menu, anchor)
            scrim = self.plugin.sheet_method("createScrimBackground", View).invoke(self.sheet, anchor)
            menu.setScrimViewBackground(scrim)
            menu.setDismissOnMoveOutside(True)
        except Exception as e:
            _log("order menu place: %s" % type(e).__name__)  # the menu then opens where the client puts it
        return menu

    def checked(self, menu, mine, icon, text, run):
        """A menu row with the client's check mark; a client without addChecked gets a mark on the right."""
        try:
            menu.addChecked(bool(mine), icon, text, run)
        except Exception:
            menu.add(icon, text, run)
            last = menu.getLast()
            if last is not None and mine:
                last.setRightIcon(self.icon_id("msg_text_check") or self.icon_id("msg_check"))

    def own_icon(self, menu, drawable):
        """The last menu row shows a drawable of the player's own (the infinity) instead of a client icon."""
        last = menu.getLast()
        if last is None or drawable is None:
            return
        try:
            last.getImageView().setImageDrawable(drawable)
        except Exception as e:
            _log("menu icon: %s" % type(e).__name__)  # the row keeps the client's icon

    def icon_id(self, name):
        return self.context.getResources().getIdentifier(name, "drawable", self.context.getPackageName())

    def update_order(self):
        try:
            self.sheet.updateOrderButtons(True)
        except Exception as e:
            self.plugin.report("orderButtons", e)
        self.color_plates()
        if self.queue_screen is not None and self.queue_visible():
            self.queue_screen.refresh_soon()

    def repeat_menu(self, anchor):
        from . import vibes
        config = jclass("org.telegram.messenger.SharedConfig")
        endless = self.plugin.endless
        menu = self.order_menu(anchor, True)
        later = self.start_menu()

        def repeat(mode):
            menu.dismiss()
            if endless is not None:
                endless.set_on(False)
            config.setRepeatMode(0 if config.repeatMode == mode else mode)
            self.update_order()

        self.checked(menu, config.repeatMode == 2, self.icon_id("player_new_repeatone") or self.icon_id("msg_repeat1"),
                     tr("Повтор трека"), later(lambda: repeat(2)))
        self.checked(menu, config.repeatMode == 1, self.icon_id("player_new_repeatall") or self.icon_id("msg_repeat"),
                     tr("Повтор списка"), later(lambda: repeat(1)))
        if endless is not None:
            menu.addGap()
            submenu = menu.makeSwipeback()
            submenu.add(self.icon_id("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
            submenu.addGap()
            names, current = vibes.endless_names(), vibes.endless_mode(self.plugin)

            def choose(mode):
                menu.dismiss()
                vibes.set_endless_mode(self.plugin, mode)
                if not endless.on() or config.repeatMode != 0:
                    config.setRepeatMode(0)
                    endless.set_on(True)
                    endless.extended_for = None
                    endless.song_started()
                self.update_order()

            for mode in vibes.ENDLESS_ORDER:
                self.checked(submenu, endless.on() and mode == current, 0, names[mode], later(lambda m=mode: choose(m)))
            on = endless.on() and config.repeatMode == 0

            def toggle():
                menu.dismiss()
                config.setRepeatMode(0)
                endless.set_on(not on)
                if not on:
                    endless.extended_for = None
                    endless.song_started()
                self.update_order()

            repeat_icon = self.icon_id("player_new_repeatall") or self.icon_id("msg_repeat")
            self.checked(menu, on, repeat_icon, tr("Бесконечный плейлист"), later(toggle))
            self.own_icon(menu, endless._icon())
            menu.add(self.icon_id("msg_settings") or self.icon_id("msg_settings_old"), tr("Режим: %s") % names[current],
                     later(lambda: menu.openSwipeback(submenu)))
            last = menu.getLast()
            if last is not None:
                last.setRightIcon(self.icon_id("msg_arrowright"))
        self.show_menu(menu)

    def shuffle_menu(self, anchor):
        from . import smart_shuffle
        config = jclass("org.telegram.messenger.SharedConfig")
        menu = self.order_menu(anchor, True)
        later = self.start_menu()
        shuffled = bool(config.shuffleMusic)
        smart = shuffled and smart_shuffle.on(self.plugin)

        def choose(kind):
            menu.dismiss()
            self.plugin.set_setting(smart_shuffle.SMART_KEY, kind == "smart")
            want = kind != "off"
            if want != bool(config.shuffleMusic):
                jclass(MEDIA_CONTROLLER).getInstance().setPlaybackOrderType(2 if want else 0)
            self.update_order()
            if kind == "smart":
                if self.plugin.smart is not None:
                    self.plugin.smart.arrange()
                notices.show_notice(self.plugin, tr("Умное перемешивание: очередь подстраивается под то, что "
                                                    "ты слушаешь. Следующая песня не меняется."))

        self.checked(menu, not shuffled, self.icon_id("player_new_order") or self.icon_id("msg_sort"), tr("Выключено"),
                     later(lambda: choose("off")))
        self.checked(menu, shuffled and not smart, self.icon_id("player_new_shuffle") or self.icon_id("msg_shuffle"),
                     tr("Обычное"), later(lambda: choose("plain")))
        self.checked(menu, smart, self.icon_id("player_new_shuffle") or self.icon_id("msg_shuffle"),
                     tr("Умное"), later(lambda: choose("smart")))
        menu.addGap()
        submenu = menu.makeSwipeback()
        submenu.add(self.icon_id("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
        submenu.addGap()
        names, current = smart_shuffle.strength_names(), smart_shuffle.strength(self.plugin)

        def strength(level):
            self.plugin.set_setting(smart_shuffle.STRENGTH_KEY, level)
            choose("smart")

        for level in smart_shuffle.STRENGTHS:
            self.checked(submenu, level == current, 0, names[level], later(lambda v=level: strength(v)))
        menu.add(self.icon_id("msg_settings") or self.icon_id("msg_settings_old"), tr("Сила: %s") % names[current],
                 later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(self.icon_id("msg_arrowright"))
        self.mixing_row(menu, later)
        try:
            menu.addGap()
            menu.addText(tr("Умное подстраивается под то, что ты слушаешь."), jint(13))
        except Exception:
            pass  # a client without text rows in menus: the bulletin says it when smart is chosen
        self.show_menu(menu)

    def mixing_row(self, menu, later):
        """"Mix in" (Enhance), the same switch as in Library -> Channels and chats (P-131): only while a source is
        there to mix in."""
        sources = getattr(self.plugin, "sources", None)
        if sources is None:
            return
        from .tg_sources import MIX
        if not any(sources.role(item) == MIX and sources.active(item) for item in sources.items):
            return

        def flip():
            menu.dismiss()
            on = not sources.mixing()
            sources.set_mixing(on)
            notices.show_notice(self.plugin, tr("Подмешивание включено: песни каналов иногда попадут в "
                                                "бесконечный плейлист и миксы.") if on else
                                tr("Подмешивание выключено."))

        menu.addGap()
        self.checked(menu, sources.mixing(), self.icon_id("msg_retry") or self.icon_id("msg_channel"),
                     tr("Подмешивание"), later(flip))

    def open_sound_sheet(self):
        """The Sound button: transitions and AutoMix in a menu, the phone's equalizer the last row (sound_sheet.py)."""
        try:
            from . import sound_sheet
            sound_sheet.open_menu(self, self.equalizer)
        except Exception as e:
            self.plugin.report("soundSheet", e)
            self.plugin.show_equalizer()

    def open_speed_sheet(self):
        from . import speed
        return speed.open_sheet(self)

    def setup_speed(self):
        """Fallback tap/long-press on speedButton for 13.1 builds without cycleSpeed / showSpeedMenu, plus first paint."""
        if self.speedButton is None:
            return
        if not getattr(self.plugin, "speed_click_hooked", False):
            def tapped(_):
                try:
                    self.open_speed_sheet()
                except Exception as e:
                    self.plugin.report("speedTap", e)

            self.speedButton.setOnClickListener(OnClickListener(tapped))
            self.listeners.append(self.speedButton)
        if not getattr(self.plugin, "speed_long_hooked", False):
            from .library_ui import LongClick

            def held(_):
                try:
                    self.open_speed_sheet()
                except Exception as e:
                    self.plugin.report("speedLong", e)

            self.speed_long_listener = LongClick(held)
            self.speedButton.setOnLongClickListener(self.speed_long_listener)
        if self.plugin.speed is not None:
            self.plugin.speed.update_button(self.sheet, False)

    def setup_time_left(self):
        """A tap on the song's length shows the time left instead, in every design, and the choice is kept:
        exteraGram's own tap forgets it with the sheet. A client without it (13.1) keeps its view as it was."""
        try:
            self.plugin.sheet_fields.field("showRemaining")
        except Exception:
            return
        self.time_listener = OnClickListener(lambda view: self.toggle_time_left())
        self.durationView.setOnClickListener(self.time_listener)
        self.listeners.append(self.durationView)
        self.apply_time_left()

    def time_left_on(self):
        """Until it is chosen for this design, the design says (Mornye shows the time left)."""
        from .styles import theme_get
        return bool(theme_get(self.plugin, "time_left", bool(getattr(self.style, "time_left", False))))

    def toggle_time_left(self):
        from .styles import theme_set
        theme_set(self.plugin, "time_left", not self.time_left_on())
        self.apply_time_left()

    def apply_time_left(self):
        if getattr(self, "time_listener", None) is None:
            return  # 13.1: no showRemaining
        fields = self.plugin.sheet_fields
        try:
            on = self.time_left_on()
            if fields.bool(self.sheet, "showRemaining") == on:
                return
            fields.field("showRemaining").setBoolean(self.sheet, on)
            fields.set_int(self.sheet, "lastTime", -1)  # the sheet writes the times again on its next update
            message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
            if message is not None:
                from .common import MESSAGE_OBJECT, _java_class
                self.plugin.sheet_method("updateProgress", _java_class(MESSAGE_OBJECT)).invoke(self.sheet, message)
        except Exception as e:
            self.plugin.report("time left", e)

    def even_icons(self):
        """The client's icons all have a 24 dp box, but what is drawn in it differs: a full circle or a folder
        fills 22 dp, the queue's lines 20 x 15, the list 18 x 14, the magnifier 14. Each tab's drawing is scaled
        to one optical size (its square root of width times height), so the panel reads even."""
        Drawable = jclass("android.graphics.drawable.Drawable")
        density = float(self.context.getResources().getDisplayMetrics().density)
        for index, tab in enumerate(self.tabs):
            drawable = tab.getDrawable()
            if drawable is None:
                continue
            width, height = drawable.getIntrinsicWidth(), drawable.getIntrinsicHeight()
            if width <= 0 or height <= 0:
                continue
            key = (self.icon_ids.get(tab.hashCode()), width, height)
            if key[0] is None:
                continue
            drawn = _icon_sizes.get(key)
            if drawn is None:
                drawn = _icon_sizes[key] = self.drawn_size(drawable, width, height)
            if not drawn[0] or not drawn[1]:
                continue
            optical = (drawn[0] * drawn[1]) ** 0.5 / density
            main = index == self.main_tab
            wanted = ICON_OPTICAL_MAIN if main else ICON_OPTICAL
            scale = max(ICON_SCALE[0], min(ICON_SCALE_MAIN if main else ICON_SCALE[1], wanted / optical))
            layer = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([drawable]))
            layer.setLayerSize(0, int(round(width * scale)), int(round(height * scale)))
            layer.setLayerGravity(0, 17)  # center
            tab.setImageDrawable(layer)

    @staticmethod
    def drawn_size(drawable, width, height):
        """The box of what a drawable really paints, in px of its intrinsic size. In Java: going through the pixels in
        Python held the first opening of the player for 0.1 s."""
        box = sculpt_method("sculpt.Glyph", "drawnBox")
        return tuple(box.invoke(None, drawable, JInteger(width), JInteger(height))) if box is not None else (0, 0)

    def _button(self, context, icons, description, action):
        button = jclass("android.widget.ImageView")(context)
        self.icon_buttons.append((button, icons))
        res = context.getResources()
        for icon in icons:
            own = drawn_icon(icon)
            if own is not None:
                button.setImageDrawable(own)
                self.icon_ids[button.hashCode()] = icon
                break
            resource = res.getIdentifier(icon, "drawable", context.getPackageName())
            if resource:
                button.setImageResource(resource)
                self.icon_ids[button.hashCode()] = resource
                break
        button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        button.setContentDescription(description)
        listener = OnClickListener(lambda view: action())
        self.listeners.append(button)
        button.setOnClickListener(listener)
        add_own_view(self.layout, button)
        return button

    # the client's buttons the Succubus design draws its own icon on: field -> the design's icon name
    OWN_CLIENT_ICONS = (("lyricsButton", "su_lyrics"), ("moreButton", "su_more"))

    def refresh_icons(self):
        """Every icon the player drew by name, drawn again for the design now in use (its own thin set in Succubus,
        icons.SUCCUBUS); the client's lyrics and ⋯ buttons get the design's too, or their own back."""
        res = self.context.getResources()
        package = self.context.getPackageName()
        for button, icons in self.icon_buttons:
            for icon in icons:
                own = drawn_icon(icon)
                if own is not None:
                    button.setImageDrawable(own)
                    self.icon_ids[button.hashCode()] = icon
                    break
                resource = res.getIdentifier(icon, "drawable", package)
                if resource:
                    button.setImageResource(resource)
                    self.icon_ids[button.hashCode()] = resource
                    break
        for field, icon in self.OWN_CLIENT_ICONS:
            view = getattr(self, field, None)
            if view is None:
                continue
            own = drawn_icon(icon)
            if own is not None:
                if field not in self.client_icons:
                    self.client_icons[field] = view.getDrawable()
                view.setImageDrawable(own)
            elif field in self.client_icons:
                view.setImageDrawable(self.client_icons.pop(field))
        if self.tabs:
            try:
                self.even_icons()
            except Exception as e:
                self.plugin.report("even_icons", e)

    def hold_behind(self, ms=1500):
        """The chats' window, whole behind the player, does not draw while covers move and a song starts (sculpt.Behind)."""
        method = sculpt_method("sculpt.Behind", "hold")
        if method is None:
            return
        try:
            activity = jclass("org.telegram.ui.LaunchActivity").instance
            if activity is not None:
                method.invoke(None, activity.getWindow().getDecorView(), self.layout, JInteger(ms))
        except Exception as e:
            _log("behind: %s" % type(e).__name__)

    def colors_moving(self):
        """Whether the client is on its way from one song's colors to another's; its last step says False."""
        if self._no_animator:
            return False
        try:
            return self.plugin.sheet_fields.get(self.sheet, "colorAnimator") is not None
        except Exception as e:
            self._no_animator = True
            _log("color animator: %s" % type(e).__name__)
            return False

    def flush_bind(self):
        """Big-player updates deferred from BindHook while another tab covered it."""
        if not self.bind_dirty:
            return
        self.bind_dirty = False
        from .hooks import BindHook, want_neighbor_covers
        self.update_album(animate=False)
        self.update_like()
        BindHook.empty_cover(self)
        want_neighbor_covers(self.plugin, self)
        if getattr(self, "quality", None) is not None:
            self.quality.update()
        if self.watches_song():
            self._check_m3e_song_changed(force=True)
        if self._is_m3e():
            try:
                self.style.m3e_style_quality_pill()
            except Exception:
                pass
        self.color_plates()
        from . import words
        words.finish()  # the player is only coming into view: its words are the new song's at once

    def paint_backdrop_color(self, colors):
        """The sheet's own background: the client has just painted it with the cover's color; the backdrop's area may
        want the theme's (theme_colors.source)."""
        from . import theme_colors
        own = theme_colors.source(colors, self.plugin, "backdrop")
        if own is colors:
            return
        try:
            self.sheet.setBackgroundColor(int(own.background))
        except Exception as e:
            self.plugin.report("backdrop color", e)

    def apply_colors(self, colors, moving=False):
        """moving: a step on the way to the new colors, with more to come: only what shows, and cheaply (the Python
        hook alone, when the Java frame is off; with it on, sculpt.Tint leads everything to its last color)."""
        with ReadOnce():
            for step in self.color_steps(colors, moving):
                step()

    def color_steps(self, colors, moving=False):
        """apply_colors in parts, what shows first: a new song's colors come one part a frame (frame.Colors)."""
        if self.album is None or colors is None:
            return []
        covered = self.active_tab != PANEL_ACTIVE
        over = [lambda: self._color_dock(colors, moving)]
        roles = {}
        over += [lambda s=stack: s.set_colors(colors, roles) for _, stack in self.stacks()
                 if stack is not None and (not moving or stack.visible)]
        big = [lambda: self._color_tools(colors), lambda: self._color_design(colors),
               lambda: self._color_play(colors, moving)]
        if self.borrows() and not moving:
            big.append(lambda: self._color_m3e(colors))
            if self.m3e_lyrics is not None:
                (over if self.mode() == MODE_PLAYER else big).append(lambda: self._color_m3e_lyrics(colors))
        elif self._sides() and not moving:
            big.append(lambda: self._paint_m3e_carousel(colors))
        if covered and moving:
            return over  # the big player is under a tab: its views get the final colors when the fade ends
        return over + big if covered else big + over

    def _color_dock(self, colors, moving):
        from . import theme_colors
        self.paint_tabs(colors, moving)
        if self.mini is not None:
            self.mini.colors(colors, moving)
        if not moving or self.selection.active():
            self.selection.colors(colors)
        if self.queue_visible():
            self.queue_screen.set_colors(colors)
        if self.takes("bar") and not moving:
            notices.recolor_snackbar(self, colors)
        if self.divider is not None and not moving:
            tg_tabs = theme_colors.palette(colors, plugin=self.plugin, area="tabs")
            div_accent = int(tg_tabs["accent"]) if tg_tabs is not None else int(colors.accent)
            div_key = (int(theme_colors.source(colors, self.plugin, "tabs").text), div_accent)
            if self._divider_colors != div_key:
                self._divider_colors = div_key
                self.divider.setBackgroundColor(_color_utils().setAlphaComponent(div_key[0], 30))
                self.indicator.setBackgroundColor(div_key[1])

    def _color_tools(self, colors):
        """The background, the lines under the title and the buttons that are the plugin's own."""
        from . import theme_colors
        self.paint_backdrop_color(colors)
        if getattr(self, "quality", None) is not None:
            self.quality.colors(colors)
        tg = theme_colors.palette(colors, plugin=self.plugin, area="controls")
        sec = int(tg["textSecondary"]) if tg is not None else int(colors.textSecondary)
        if self._album_color != sec:
            self._album_color = sec
            self.album.setTextColor(sec)
        icon_c = int(theme_colors.source(colors, self.plugin, "controls").icon)
        if not self.style.containers:
            self._tint("volume", self.volume, icon_c)
            self._tint("equalizer", self.equalizer, icon_c)
            self._tint("queue_tool", self.queue_tool, icon_c)
        if getattr(self, "remote_button", None) is not None:  # Mornye Link's remote: was left in the icon's own black
            self._tint("remote", self.remote_button, icon_c)
        if self.like is not None:
            if not self._is_m3e():  # there its tray does it, after the rest (decorate)
                path = local_path(self.playing())
                self.tint_like(colors, path, path is not None and self.plugin.music.is_favorite(path))
            if not self.style.containers:
                self._tint("add", self.add, icon_c)
            if self._add_ring_color != icon_c:
                self._add_ring_color = icon_c
                self.add_ring.setStroke(_dp(1.5), icon_c)
        if self.visualizer is not None:
            self.visualizer.set_colors(colors)

    def _color_design(self, colors):
        self.style.decorate(colors)
        self.style.color_extras(colors)
        self._enforce_m3e_glow_cut()

    def _color_play(self, colors, moving):
        self.apply_play(colors)
        self.apply_halo(colors, moving)
        try:
            if not moving or self.mode() != MODE_PLAYER:  # the button's halo shows with the lyrics open only
                self.style.lyrics_background(colors)
        except Exception as e:
            self.plugin.report("lyrics_background", e)

    def _color_m3e(self, colors):
        self._check_m3e_song_changed()
        self._paint_m3e_carousel(colors)
        if self.effects is not None:
            try:
                self.effects.sync_m3e(colors=colors)
            except Exception:
                pass

    def _color_m3e_lyrics(self, colors):
        if self.m3e_lyrics is not None:
            self.m3e_lyrics.on_colors(colors)

    def album_text(self):
        album = title = None
        try:
            controller = jclass("org.telegram.messenger.MediaController").getInstance()
            # a song from the phone: the library's album, read with its odd letters intact (Telegram's own tag
            # reader turns letters outside the basic plane into "?")
            message = controller.getPlayingMessageObject()
            track = self.plugin.music.by_path.get(local_path(message))
            if track is not None:
                album, title = track.get("album") or None, track.get("title")
            else:
                title = message.getMusicTitle() if message is not None else None
                info = controller.getAudioInfo()
                album = info.getAlbum() if info is not None else None
        except Exception:
            pass
        text = str(album) if album else ""
        if "??" in text or text.count("?") >= 3:
            text = ""  # question marks for letters say nothing: no album line rather than that
        if album_repeats(title, text):
            text = ""  # a single's album is the song's own name again (BroNik 2026-12-24)
        return text

    def update_album(self, animate=True):
        if self.album is None:
            return
        text = self.album_text()
        old = str(self.album.getText() or "")
        if old != text:
            from . import words
            if not animate or not words.animate_album_late(self.plugin, self, old, text):
                words.set_text(self.album, text)
            self.recenter()
        elif not animate:
            self.recenter()

    def set_style(self):
        """The design picked in "Вид плеера": made when the player is built, and again when the choice changes."""
        from . import words
        words.finish()
        from .styles import make_style
        from .library_ui import set_shape
        self.plugin.invalidate_visual_cache()
        self._tints.clear()
        self._tab_label_colors.clear()
        if self._tab_bg_owner is not None and 0 <= self._tab_bg_owner < len(self.tabs):
            self.tabs[self._tab_bg_owner].setBackground(None)
        self._tab_bg_owner = None
        self._floor_attached = False
        self._floor_style = None
        self._pill_size = None
        self._search_accent = None
        self._add_ring_color = None
        self._halo_last = None
        self._play_beat_cached = None
        framed = getattr(getattr(self, "style", None), "containers", None)
        old = getattr(self, "style", None)
        if old is not None and (old.borrows() or self.m3e_lyrics is not None or self.m3e_dock_bg is not None):
            self._cleanup_m3e(disposing=False)
        # what the old style hid under open lyrics is known only to it: a setting changed there left the tray's
        # "more" button gone for good
        for view in getattr(getattr(self, "style", None), "_lyrics_hid", None) or ():
            if view.getVisibility() == 4:
                view.setVisibility(0)
        self.style = make_style(self)
        self.style.apply()
        self.update_remote_button()
        self.apply_time_left()  # the design's own default, until it is chosen
        self.plugin.sync_canvas_fx()
        self._lyrics_at_zero = False
        self._album_alpha = None
        self._like_alpha = None
        set_shape(self.style.shape_scale, self.style.look)
        try:
            self.refresh_icons()
        except Exception as e:
            self.plugin.report("refresh_icons", e)
        if self.backdrop is not None:
            self.backdrop.settings_changed()
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        self._ensure_m3e_attached()
        if not self.takes("lists"):
            seg_fn = sculpt_method("sculpt.QueueList", "setSegmented")
            if seg_fn is not None:
                try:
                    seg_fn.invoke(None, JBoolean(False), JBoolean(False), JInteger(0), JInteger(0),
                                  JInteger(0), JInteger(0), JInteger(0))
                except Exception:
                    pass
        self.apply_wave()
        self.apply_play(colors)
        if framed is not None and framed != self.style.containers and colors is not None:
            try:  # the client draws the speed button's outline with its colors, and SpeedColorsHook takes it away
                self.plugin.frame.push()  # the hook's part in Java has to know the new design by then
                self.plugin.sheet_method("applySpeedColors", jclass("com.exteragram.messenger.player.PlayerColors")).invoke(self.sheet, colors)
            except Exception as e:
                self.plugin.report("speed outline", e)
        if self.queue_screen is not None and colors is not None:
            self.queue_screen.set_colors(colors)
        if self.tabs and colors is not None:
            self.paint_tabs(colors)
        if colors is not None and getattr(self, "selection", None) is not None:
            self.selection.colors(colors)  # the choice's panel has buttons or bare icons by the design

    def lyrics_layout(self, progress):
        self.style.lyrics_layout(progress)
        self._fade_m3e_carousel(max(0.0, min(1.0, float(progress))))
        if self.takes("screen"):
            self._sync_m3e_lyrics_chrome(progress)

    def more_spot(self):
        return self.style.more_spot()

    def recenter(self, progress=None):
        self.style.recenter(progress)

    def on_orientation_changed(self):
        """Called once when PlayerLayout flips between portrait and landscape."""
        from . import words
        words.finish()
        self.light_slot = None
        self.plugin.invalidate_visual_cache()
        self.plugin.sync_canvas_fx()
        self._lyrics_at_zero = False
        self._album_alpha = None
        self._like_alpha = None
        if self.borrows():
            self._m3e_dock_style_cache = None
            self._m3e_dock_rect = None
            if self.m3e_lyrics is not None:
                self.m3e_lyrics.toggle_menu(False)
        if getattr(self, "visualizer", None) is not None:
            self.visualizer.built_key = None
        if self.backdrop is not None:
            self.backdrop.invalidate_box()
            self.backdrop.refresh_glass()
        # Reset portrait-only lyrics transition offsets/visibility so controls settle cleanly in the new orientation.
        for view in (self.titleView, self.artistView, self.album, self.moreButton, self.seekBar, self.timeView,
                     self.durationView, self.shuffleButton, self.repeatButton, self.controlsView,
                     self.like, self.add, self.speedButton, self.volume, self.equalizer, self.queue_tool,
                     self.lyricsButton):
            if view is not None:
                view.setTranslationY(0.0)
                view.setAlpha(1.0)
        for view in (self.like, self.add, self.speedButton, self.volume, self.equalizer, self.moreButton,
                     self.queue_tool if self.style.queue_shown() else None):
            if view is not None:
                view.setEnabled(True)
                view.setVisibility(0)
        for label in (getattr(self, "tool_labels", None) or {}).values():
            label.setTranslationY(0.0)
            label.setAlpha(1.0)
        if self.album is not None:
            self.album.setVisibility(0 if self.style.shows_album else 8)
        if self.mini is not None and self.mini.shown:
            run_on_ui_thread(self.mini.step_aside, 80)
        run_on_ui_thread(self._notify_width_changed)
        self.plugin.canvas_pause_sync()  # no video behind the lying player (video_cut); back upright it goes on

    def _notify_width_changed(self):
        """Reflow width-dependent subviews on already-open tab screens once after an orientation flip."""
        for _, stack in self.stacks():
            if stack is None:
                continue
            for screen in getattr(stack, "stack", ()):
                cb = getattr(screen, "on_width_changed", None)
                if cb is not None:
                    try:
                        cb()
                    except Exception as e:
                        self.plugin.report("width changed", e)

    @m3e.steady
    def geometry(self, height):
        """All the numbers PlayerLayout.onLayout and applyTransitions read: the tab bar here, the rest by the style."""
        changed = self.sync_landscape()
        self.cramped = False
        shrink = 1.0  # the gallery's cover against the design's full one
        turned = self.place_dock(height)
        if self.landscape:
            self.style.landscape_geometry(height)
            self.page_floor = self.panel_top
            if self.takes("bar"):
                if self.dock_side == "bottom":
                    m = self._m3e_dock_metrics()
                    self.panel_h = _dp(m["footprint_dp"])
                    self.panel_top = height - self.panel_h
                    self.page_floor = height - _dp(PAGE_END) if self.fold.on else self.panel_top
            elif self.fold.on and self.dock_side == "bottom":  # the page goes on where the tabs have their bar
                from .landscape import DOCK_H
                self.panel_h = _dp(DOCK_H)
                self.panel_top = height - self.panel_h
            if self._sides():
                shrink = self._apply_m3e_carousel_geometry() or 1.0
            self.cramped = self.keyboard_open()
            if self.cramped:
                self.panel_top = height + _dp(MAIN_LIFT)  # under the keyboard, with the raised main tab
        else:
            self.land = None
            if self.takes("bar"):
                m = self._m3e_dock_metrics()
                self.panel_h = _dp(m["footprint_dp"])
            else:
                self.panel_h = _dp(PANEL_H)
            self.panel_top = height - self.panel_h
            self.page_floor = height - _dp(PAGE_END) if self.fold.on else self.panel_top
            self.style.geometry(height)
            if self._sides():
                shrink = self._apply_m3e_carousel_geometry() or 1.0
        shrink = min(1.0, shrink)
        if abs(shrink - getattr(self, "cover_shrink", 1.0)) > 0.005:
            self.cover_shrink = shrink
            if getattr(self, "visualizer", None) is not None:
                self.visualizer.settings = None  # the bars' height follows the cover
        if getattr(self, "visualizer", None) is not None:
            self.visualizer.set_layout(self.landscape, self.page_floor, self.land)
        if changed:
            self.on_orientation_changed()
        elif turned:  # the phone turned over to its other side, or the setting did
            self.light_slot = None
            run_on_ui_thread(self._notify_width_changed)
        if changed or turned:
            run_on_ui_thread(self.settle_dock)
            run_on_ui_thread(self.close_menu)

    def settle_dock(self):
        """The bar went to another side: the raised tabs step out of it the right way."""
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        if colors is not None and self.tabs:
            self.paint_tabs(colors)
            if self.takes("bar"):
                self._sync_m3e_dock_pill(colors, jump=True)
            else:
                self.place_indicator()

    @m3e.steady
    def measure(self):
        lay = self.layout
        _, content_width = self.content_span()
        spec = jclass("android.view.View$MeasureSpec")
        exact = spec.EXACTLY

        def measure(view, width, height):
            view.measure(spec.makeMeasureSpec(max(0, int(width)), exact), spec.makeMeasureSpec(max(0, int(height)), exact))

        self.style.measure_page(measure)
        self.style.measure_extras(measure)
        if self._sides():
            self._measure_m3e_carousel(measure)
        is_m3e = self.takes("bar")
        if self.takes("screen"):
            self._measure_m3e_lyrics_view(measure)
        else:
            floor = self.lyrics_floor()
            if floor is not None and floor - self.lyricsView.getTop() > self.lyricsView.getMeasuredHeight():
                # the lyrics (and their soft bottom edge) reach down to the visualizer's base over the title
                measure(self.lyricsView, self.lyricsView.getMeasuredWidth(), floor - self.lyricsView.getTop())
        slot = self.slot_size()
        side = self.dock_side != "bottom"
        show_labels = self.dock_labels_shown()
        if is_m3e:
            self._ensure_m3e_dock_views()
            m = self._m3e_dock_metrics()
            if side:
                dock_top, dock_bottom = self._m3e_side_span()
                dock_h = max(1, dock_bottom - dock_top)
                tab_w = _dp(m["w_dp"])
                for index, tab in enumerate(self.tabs):
                    measure(tab, tab_w if index in self.dock else 0, slot)
                if self.m3e_dock_bg is not None:
                    measure(self.m3e_dock_bg, tab_w, dock_h)
                if self.m3e_scrim is not None:
                    measure(self.m3e_scrim, 0, 0)
            else:
                tab_h = _dp(m["h_dp"])
                dock_w = max(1, content_width - 2 * _dp(m["margin_h_dp"]))
                dock_bg_h = max(tab_h, lay.getMeasuredHeight() - self.panel_top) if m["attached"] else tab_h
                for index, tab in enumerate(self.tabs):
                    measure(tab, slot if index in self.dock else 0, tab_h)
                if self.m3e_dock_bg is not None:
                    measure(self.m3e_dock_bg, dock_w, dock_bg_h)
                if self.m3e_scrim is not None:
                    measure(self.m3e_scrim, content_width, _dp(96) + self.nav_bottom())
        else:
            for index, tab in enumerate(self.tabs):
                if side:  # a little wider than the bar: the main tab's pill is not cut
                    measure(tab, self.dock_strip[1] + 2 * _dp(SIDE_OVER) if index in self.dock else 0, slot)
                else:
                    measure(tab, slot if index in self.dock else 0, self.panel_h)
        if show_labels and self.labels_slot != slot:
            self.labels_slot = slot
            for label in self.labels:
                self.squeeze(label, slot - _dp(2))
        for index, label in enumerate(self.labels):
            measure(label, slot - _dp(2) if (index in self.dock and show_labels) else 0, _dp(14))
        thin = max(1, _dp(1) // 2)
        if side:
            measure(self.divider, thin, lay.getMeasuredHeight())
        else:
            measure(self.divider, lay.getMeasuredWidth() if self.landscape else content_width, thin)
        if getattr(self, "light_holder", None) is not None and side:
            measure(self.light_holder, lay.getMeasuredHeight(), self.dock_bar[1] - self.dock_bar[0])  # turned in place()
        elif getattr(self, "light_holder", None) is not None:
            # down to the screen's bottom: the light rises from under the navigation bar, as the glass reaches there
            measure(self.light_holder, self.tab_frame()[1], max(self.panel_h, lay.getMeasuredHeight() - self.panel_top))
        measure(self.indicator, _dp(2) if side else slot, slot if side else _dp(2))
        if getattr(self, "swipes", None) is not None:
            self.swipes.measure(measure)
        if getattr(self, "quality", None) is not None:
            self.quality.measure(measure)
        under = self.runs_under()
        if self.mini is not None:
            self.mini.measure(measure, content_width)
        self.selection.measure(measure, content_width)
        content_top = self.plugin.layout_fields.int(lay, "contentTop")
        _, tab_width, inset_left, inset_right = self.tab_frame()
        # beside a bar at a side the screens run down to the screen's edge, what is in them stops at the gestures' strip
        strip = max(0, lay.getMeasuredHeight() - self.panel_top) if side and not self.cramped else 0
        for _, stack in self.stacks():
            if stack is not None:
                root = stack.root
                self.fit_tab(root, inset_left, content_top, inset_right, 0 if under else strip)
                # over glass the tab's screen runs on under the tab bar, so its list scrolls behind the glass
                # (down to the very bottom: the navigation bar's strip shows the screen too, not the bare player);
                # otherwise it stops at the tab bar. The mini player floats over either: it can be dragged away.
                measure(root, tab_width, max(self.panel_top + self.panel_h, lay.getMeasuredHeight()) if under and not self.cramped
                        else min(self.panel_top + strip, lay.getMeasuredHeight()))
        if self.queue_screen is not None:
            self.queue_screen.make_room(self.cramped)
            root = self.queue_screen.root
            if self.queue_under():  # under the system's strip too, its list keeps the room (queue_room)
                span_left, span = self.content_span()
                full = lay.getMeasuredWidth() if self.landscape else tab_width
                self.fit_tab(root, span_left if self.landscape else inset_left, content_top,
                             max(0, full - span_left - span) if self.landscape else inset_right, 0)
                measure(root, full, lay.getMeasuredHeight())
            else:
                self.fit_tab(root, inset_left, content_top, inset_right, strip)
                measure(root, tab_width, min(self.panel_top + strip, lay.getMeasuredHeight()))

    def open_song_menu(self):
        """True when the song's menu opened in place of the player's own."""
        from .song_menu import PlayerSongMenu
        if self.stock_menu_next:
            self.stock_menu_next = False
            return False
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if message is None:
            return False
        PlayerSongMenu(self, message).show()
        return True

    def open_stock_menu(self):
        """The player's own ⋯ menu, once the song's menu has closed; ShowMenuHook lets this one through."""
        def show():
            self.stock_menu_next = True
            self.plugin.sheet_method("showMenu").invoke(self.sheet)

        run_on_ui_thread(show, MENU_SWAP_MS)

    def link_remote(self):
        """The module mornye_link's remote screen and the computer it steers, or None."""
        modules = getattr(self.plugin, "modules", None)
        opener = modules.get("link_remote_screen") if modules is not None else None
        if opener is None:
            return None
        try:  # the module's setting link_server (modules/mornye_link/link_stream.py: saved_server)
            saved = json.loads(self.plugin.get_setting("link_server", "") or "null")
        except ValueError:
            return None
        return (opener, saved) if isinstance(saved, dict) and saved.get("apiKey") else None

    def search_module(self):
        """Whether the module mornye_search is there: the Search tab's services and the Downloads tab."""
        modules = getattr(self.plugin, "modules", None)
        return modules is not None and modules.get("search_screen") is not None

    def watch_downloads(self):
        """The Downloads badge follows the download queue of the module mornye_search (plugin.extensions)."""
        extensions = getattr(self.plugin, "extensions", None)
        self.badge_source = extensions
        if extensions is not None and getattr(self, "badge_listener", None) is not None:
            extensions.listeners.append(self.badge_listener)

    def unwatch_downloads(self):
        source = getattr(self, "badge_source", None)
        if source is not None and getattr(self, "badge_listener", None) in source.listeners:
            source.listeners.remove(self.badge_listener)
        self.badge_source = None

    def modules_changed(self):
        """A module put in or taken out. mornye_search came or went: the Search tab's first screen and the Downloads
        tab are made again from what is there now (the open Search tab stays as it is until the player closes)."""
        self.update_remote_button()
        self.count_notices()  # an updated module has no update left
        if getattr(self.plugin, "extensions", None) is not getattr(self, "badge_source", None):
            self.unwatch_downloads()
            self.watch_downloads()
            self.update_badge()
        has = self.search_module()
        if has == getattr(self, "has_search_module", has):
            return
        self.has_search_module = has
        self.dock_changed()  # Downloads open and gone from the panel: the player comes back first
        self.update_badge()
        for name in ("search_tab", "mornye", "downloads_tab"):
            stack = getattr(self, name, None)
            if stack is not None and not stack.visible:
                setattr(self, name, None)
                try:
                    stack.dispose()
                except Exception as e:
                    self.plugin.report("mornye tabs", e)

    def update_remote_button(self):
        """Shown with a paired computer, or always when the active design includes it (Mornye)."""
        if getattr(self, "remote_button", None) is not None:
            style = getattr(self, "style", None)
            show = self.link_remote() is not None or bool(getattr(style, "always_remote", False))
            if show and style is not None and "remote_button" in style.ROW and style.tools_gone():
                self.remote_button.setVisibility(4)  # its row is hidden by a theme
                return
            self.remote_button.setVisibility(0 if show else 8)

    def open_link_remote(self):
        found = self.link_remote()
        if found is not None:
            opener, saved = found
            index = self.modules_tab()
            self.show_tab(index)
            dict(self.stacks())[index].open_link_remote(opener, saved)
            return
        modules = getattr(self.plugin, "modules", None)
        opener = modules.get("link_screen") if modules is not None else None
        if opener is not None:
            index = self.modules_tab()
            self.show_tab(index)
            stack = dict(self.stacks())[index]
            stack.to_root()
            stack.push(opener(stack))
        else:
            self.plugin.open_setting_link("module.mornye_link")

    def step(self):
        return self.style.step()

    def bars_under_lyrics(self):
        """The visualizer's bars stand at the bottom of the lyrics screen (Settings -> Lyrics), not at its top."""
        from .styles import theme_get
        design = getattr(getattr(self, "style", None), "key", None)
        return getattr(self, "visualizer", None) is not None and int(theme_get(self.plugin, "lyrics_vis", 0, design=design)) == 0

    def lyrics_floor(self):
        """Where the visualizer's bars stand on the lyrics screen when they are over the title (Settings -> Lyrics ->
        Визуализатор при тексте: Над названием), in the layout's coordinates: their base line, as Visualizer.frame
        puts the strip. None with the bars at the top or without a visualizer."""
        if self.takes("screen") or self.landscape or not self.bars_under_lyrics():
            return None
        title_top = self.plugin.layout_fields.int(self.layout, "titleTop")
        if title_top <= 0:
            return None
        style = self.style
        floor = title_top + _dp(getattr(style, "strip_shift", LYRICS_SHIFT)) - _dp(6)
        if getattr(style, "STRIP_ROOM", 0):
            floor -= _dp(48 + 6)  # the bars stand on the title there: these lyrics end over them, not under them
        return floor

    def place_mode_buttons(self):
        self.style.place_mode_buttons()
        frame = getattr(self.plugin, "frame", None)
        if frame is not None:
            frame.mode_slot(self)  # the frames of a press keep them there in Java

    @m3e.steady
    def place(self):
        f = self.plugin.layout_fields
        lay = self.layout

        def put(view, x, y):
            view.layout(x, y, x + view.getMeasuredWidth(), y + view.getMeasuredHeight())

        if self.landscape and self.land is not None:
            # PlayerLayout.onLayout centers the header inside 56 dp; re-center it in the compact 44 dp landscape header
            content_top = f.int(lay, "contentTop")
            header_h = self.land["header_h"]
            if self.collapseButton is not None:
                put(self.collapseButton, self.collapseButton.getLeft(), content_top + (header_h - self.collapseButton.getMeasuredHeight()) // 2)
            if self.headerTitle is not None:
                text_left = self.headerTitle.getLeft()
                if self.headerSubtitle is None or self.headerSubtitle.getVisibility() == 8:
                    put(self.headerTitle, text_left, content_top + (header_h - self.headerTitle.getMeasuredHeight()) // 2)
                else:
                    block = self.headerTitle.getMeasuredHeight() + self.headerSubtitle.getMeasuredHeight()
                    text_top = content_top + (header_h - block) // 2
                    put(self.headerTitle, text_left, text_top)
                    put(self.headerSubtitle, text_left, text_top + self.headerTitle.getMeasuredHeight())

        self.style.place_page(put)
        self.style.place_extras(put)
        is_m3e = self.takes("bar")
        content_left, content_width = self.content_span()
        slot = self.slot_size()
        side = self.dock_side != "bottom"
        bar = self.dock_box()
        dock_fn = self._canvas_dock
        if dock_fn is None:
            dock_fn = self._canvas_dock = sculpt_method("sculpt.CanvasFx", "setDockBox") or False
        if dock_fn:
            dock_fn.invoke(None, JInteger(int(bar[0])), JInteger(int(bar[1])), JInteger(int(bar[2])), JInteger(int(bar[3])))
        self.sync_canvas_band()
        self._lyrics_at_zero = False
        self._album_alpha = None
        self._like_alpha = None
        if self.backdrop is not None:
            self.backdrop.invalidate_box()
        if self.takes("screen"):
            self._place_m3e_lyrics_view()
        else:
            self.lyricsView.layout(self.lyricsView.getLeft(), self.lyricsView.getTop(), self.lyricsView.getRight(),
                                   self.lyricsView.getTop() + self.lyricsView.getMeasuredHeight())
        if is_m3e:
            self._place_m3e_dock(put, content_left, content_width)
        else:
            strip_left, strip_width = self.strip()
            holder = getattr(self, "light_holder", None)
            if side:
                put(self.divider, bar[0] if self.dock_side == "right" else bar[2] - self.divider.getMeasuredWidth(), 0)
                if holder is not None:
                    # the light rises from the holder's bottom: turned, from the screen's edge
                    put(holder, (bar[0] + bar[2] - holder.getMeasuredWidth()) // 2, (bar[1] + bar[3] - holder.getMeasuredHeight()) // 2)
            else:
                put(self.divider, 0 if self.landscape else content_left, self.panel_top)
                if holder is not None:
                    put(holder, self.tab_frame()[0], self.panel_top)
            if holder is not None:
                holder.setRotation(0.0 if not side else -90.0 if self.dock_side == "right" else 90.0)
            # on glass the tab bar has an edge of its own
            self.divider.setVisibility(4 if self.backdrop is not None and self.backdrop.plate_shown() else 0)
            show_labels = self.dock_labels_shown()
            lift = _dp(8) if show_labels else 0  # the icons make room for their names under them
            for index, tab in enumerate(self.tabs):
                pos = self.dock_pos(index)
                # a view of no size still draws its icon, unclipped: a corner of it stood at the screen's top left
                tab.setVisibility(0 if pos >= 0 and not self.fold.whole() else 4)
                if pos < 0:
                    tab.layout(0, 0, 0, 0)  # off the panel (Settings → the bottom panel)
                    continue
                if side:
                    put(tab, strip_left - _dp(SIDE_OVER), self.slot_top(pos))
                else:
                    put(tab, content_left + pos * slot, self.panel_top - lift)
            for index, label in enumerate(self.labels):
                label.setVisibility(0 if show_labels else 8)
                pos = self.dock_pos(index)
                if pos < 0 or not show_labels:
                    label.layout(0, 0, 0, 0)
                    continue
                put(label, content_left + pos * slot + _dp(1), self.panel_top + self.panel_h - _dp(17))
            for index, badge in getattr(self, "badges", {}).items():
                badge_pos = self.dock_pos(index)
                if badge_pos < 0:
                    badge.layout(0, 0, 0, 0)
                elif badge.getVisibility() == 0:
                    spec = jclass("android.view.View$MeasureSpec")
                    badge.measure(spec.makeMeasureSpec(_dp(40), spec.AT_MOST), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    width = max(_dp(16), badge.getMeasuredWidth())
                    badge.measure(spec.makeMeasureSpec(width, spec.EXACTLY), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    if side:
                        put(badge, strip_left + strip_width // 2 + _dp(4), self.slot_top(badge_pos) + slot // 2 - _dp(18))
                    else:
                        center = content_left + badge_pos * slot + slot // 2
                        put(badge, center + _dp(4), self.panel_top + self.panel_h // 2 - _dp(18) - lift)
            self.place_indicator()
        if getattr(self, "swipes", None) is not None:
            self.swipes.place(put, f.float(lay, "coverLeft"), f.float(lay, "coverTop"), f.float(lay, "coverSize"))
        self._place_m3e_carousel(put)
        if (not self._is_m3e() or self.quality is not None and self.quality.cornered()) and getattr(self, "quality", None) is not None:
            if self.style.pill_in_times():
                self.style.place_inline_quality_pill(put)
            else:
                over = None
                if self.landscape:
                    start, end, _ = self.style.edges()
                    over = (start if self.style.centered else self.style.text_start(), end, self.style.centered)
                self.quality.place(put, f.float(lay, "coverLeft"), f.float(lay, "coverTop"), f.float(lay, "coverSize"),
                                   self.style.page_top, over=over)
                pill = self.quality.view
                if not self.landscape and not self.style.centered and pill is not None and self.quality.where() != 2:
                    put(pill, self.style.text_start(), pill.getTop())  # over a title at the start, the pill starts there too
                    self.quality.pin(0, self.style.text_start())  # Words.ANCHOR_START
        tab_left = self.tab_frame()[0]
        for _, stack in self.stacks():
            if stack is not None:
                put(stack.root, tab_left, 0)
        floor = self.panel_top + (_dp(1000) if self.cramped else 0)  # out of reach, dragged up or not
        rise = floor - self.panel_top
        self.float_stood = self.float_key()
        if self.mini is not None:
            self.mini.place(put, content_left, self.float_floor(is_m3e) + rise)
        self.selection.place(put, content_left, self.float_floor() + rise)
        if self.queue_screen is not None:
            put(self.queue_screen.root, 0 if self.fold.alone(PANEL_QUEUE) and self.landscape else tab_left, 0)
        if self.m3e_lyrics is not None:
            self.m3e_lyrics.layout_bounds(lay.getWidth(), lay.getHeight(), self.landscape, self.fold.on)
        if is_m3e:
            floating = not self.landscape and self._m3e_dock_metrics()["floating"]
            self.room_under_bar(max(self.panel_h, lay.getHeight() - self.panel_top) if floating else 0)
            self._raise_m3e_dock_chrome()
            notices.reposition_snackbar(self)
        elif self.backdrop is not None:
            if not self.under_bar():
                self.room_under_bar(0)
            self.backdrop.under_glass([stack.root for _, stack in self.stacks() if stack is not None],
                                      [self.divider, getattr(self, "light_holder", None)] + self.tabs + self.labels + [self.indicator] + list(getattr(self, "badges", {}).values()) + [
                                       getattr(self.mini, "root", None), self.selection.root()])
        unplaced = sculpt_method("sculpt.Unplaced", "hide")
        if unplaced is not None:
            unplaced.invoke(None, lay)
        # A layout pass with the lyrics open (a new title, the keyboard, a tab) puts the lyrics button back on its slot
        # in the icon row, near the middle, and kept the old offset: it stayed there until the next mode change.
        # The offset to the corner is counted again from the slot just set.
        try:
            progress = self.plugin.sheet_fields.float(self.sheet, "modeProgress")
            if progress > 0.0:
                self.style.lyrics_button(max(0.0, min(1.0, progress)))
        except Exception as e:
            self.plugin.report("lyrics_button", e)

    # =========================================================================
    # Material 3 Expressive: Dock, Carousel, Lyrics/Auto-Immersive & Live Sync
    # =========================================================================

    def _is_m3e(self):
        """Whether the page is Material 3's own. Its tab bar, lyrics, lists and transport go by takes(): a theme of any
        design may have them, and one of Material 3 may do without (P-243)."""
        return getattr(self.style, "key", None) == DESIGN_M3E

    def takes(self, part):
        """Whether this part is Material 3's: "bar", "screen", "lines" or "lists" (style_parts.Parts.takes)."""
        style = getattr(self, "style", None)
        return style is not None and style.takes(part)

    def borrows(self):
        """Whether anything of Material 3's is in the player."""
        style = getattr(self, "style", None)
        return style is not None and (style.material or style.transport == "material" or style.plated() or style.m3e_cover_glow()
                                      or any(style.takes(part) for part in ("bar", "screen", "lines", "lists")))

    def _m3e_dock_metrics(self):
        """Returns Material 3 Expressive dock dimensions, margins, pill size, and options."""
        c = m3e.cfg(self.plugin)
        style_attached = (c["m3e_dock_style"] == m3e.DOCK_ATTACHED)
        compact = bool(c["m3e_dock_compact"]) and not style_attached and not self.landscape
        labels = bool(c["m3e_dock_labels"]) and not compact and not self.landscape
        glass = bool(c["m3e_dock_glass"]) and not bool(self.plugin.power.cut_blur)
        if self.landscape:
            if self.dock_side != "bottom":
                return {
                    "vertical": True, "floating": True, "attached": False, "compact": False,
                    "labels": False, "glass": glass, "w_dp": 80.0, "h_dp": 0.0,
                    "margin_h_dp": 24.0, "margin_v_dp": 24.0, "margin_b_dp": 24.0,
                    "radius_dp": 40.0, "pill_w_dp": 56, "pill_h_dp": 32, "top_offset_dp": -1,
                    "footprint_dp": 0.0,
                }
            return {
                "vertical": False, "floating": not style_attached, "attached": style_attached,
                "compact": True, "labels": False, "glass": glass, "w_dp": 0.0,
                "h_dp": 52.0 if not style_attached else 56.0,
                "margin_h_dp": 44.0 if not style_attached else 0.0,
                "margin_v_dp": 0.0, "margin_b_dp": 12.0 if not style_attached else 0.0,
                "radius_dp": 26.0 if not style_attached else 0.0,
                "pill_w_dp": 52, "pill_h_dp": 34, "top_offset_dp": 12 if style_attached else -1,
                "footprint_dp": 64.0 if not style_attached else 56.0,
            }
        if style_attached:
            return {
                "vertical": False, "floating": False, "attached": True, "compact": False,
                "labels": labels, "glass": glass, "w_dp": 0.0, "h_dp": 68.0,
                "margin_h_dp": 0.0, "margin_v_dp": 0.0, "margin_b_dp": 0.0,
                "radius_dp": 0.0, "pill_w_dp": 64, "pill_h_dp": 32,
                "top_offset_dp": 10 if labels else 18, "footprint_dp": 68.0,
            }
        if compact:
            return {
                "vertical": False, "floating": True, "attached": False, "compact": True,
                "labels": False, "glass": glass, "w_dp": 0.0, "h_dp": 52.0,
                "margin_h_dp": 44.0, "margin_v_dp": 0.0, "margin_b_dp": 14.0,
                "radius_dp": 26.0, "pill_w_dp": 52, "pill_h_dp": 34,
                "top_offset_dp": -1, "footprint_dp": 66.0,
            }
        return {
            "vertical": False, "floating": True, "attached": False, "compact": False,
            "labels": labels, "glass": glass, "w_dp": 0.0, "h_dp": 64.0,
            "margin_h_dp": 16.0, "margin_v_dp": 0.0, "margin_b_dp": 16.0,
            "radius_dp": 32.0, "pill_w_dp": 64, "pill_h_dp": 32,
            "top_offset_dp": 8 if labels else -1, "footprint_dp": 80.0,
        }

    def _m3e_side_span(self):
        """(top, bottom) px of the landscape vertical floating M3E dock (24dp margins, clamped on short screens)."""
        lay_h = int(self.layout.getMeasuredHeight() or self.layout.getHeight() or 0)
        avail = max(1, lay_h - self.dock_top)
        margin = _dp(24) if avail >= _dp(280) else _dp(12)
        top = self.dock_top + margin
        bottom = max(top + _dp(120), lay_h - margin)
        return top, bottom

    def _ensure_m3e_dock_views(self):
        if self.context is None or self.layout is None:
            return
        if self.m3e_scrim is None:
            View = jclass("android.view.View")
            FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
            scrim = View(self.context)
            scrim.setClickable(False)
            scrim.setFocusable(False)
            # a view's first background asks for a layout of the whole player: here, not as the first tab opens
            scrim.setBackground(jclass("android.graphics.drawable.GradientDrawable")())
            scrim.setVisibility(4)
            add_own_view(self.layout, scrim)
            scrim.setLayoutParams(FrameParams(-1, _dp(96)))
            self.m3e_scrim = scrim
        if self.m3e_dock_bg is None:
            FrameLayout = jclass("android.widget.FrameLayout")
            FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            shape = GradientDrawable()
            shape.setShape(0)
            shape.setStroke(0, 0)
            bg = FrameLayout(self.context)
            bg.setBackground(shape)
            bg.setClipChildren(True)
            bg.setClipToPadding(True)
            bg.setClickable(False)
            bg.setFocusable(False)
            bg.setVisibility(4)
            add_own_view(self.layout, bg)
            bg.setLayoutParams(FrameParams(-1, _dp(64)))
            self.m3e_dock_shape = shape
            self.m3e_dock_bg = bg
        if self.tabs:
            try:
                first_tab_idx = self.layout.indexOfChild(self.tabs[0])
                if first_tab_idx >= 0:
                    for v in (self.m3e_scrim, self.m3e_dock_bg):
                        cur = self.layout.indexOfChild(v)
                        if cur > first_tab_idx:
                            lp = v.getLayoutParams()
                            self.layout.removeView(v)
                            self.layout.addView(v, first_tab_idx, lp)
                            first_tab_idx += 1
            except Exception:
                pass

    def _m3e_dock_chrome_views(self):
        views = [self.m3e_dock_bg, self.m3e_scrim] + list(self.tabs) + list(self.labels) + list(self.badges.values())
        return [v for v in views if v is not None]

    def _m3e_dock_pill_visible(self, visible):
        if self.m3e_dock_bg is None or not self._m3e_dock_pill_attached:
            return
        fn = sculpt_method("sculpt.M3eDock", "setPillVisible")
        if fn is not None:
            try:
                fn.invoke(None, self.m3e_dock_bg, JBoolean(bool(visible)))
            except Exception:
                pass

    def _hide_m3e_dock_glass(self):
        if not self._m3e_dock_glass_on:
            return
        self._m3e_dock_glass_on = False
        hide = sculpt_method("sculpt.Glass", "hide")
        if hide is not None:
            try:
                hide.invoke(None, M3E_DOCK_GLASS)
            except Exception:
                pass

    def _remove_m3e_dock_glass(self):
        if self.m3e_dock_glass_holder is None and not self._m3e_dock_glass_on:
            return
        self._m3e_dock_glass_on = False
        self.m3e_dock_glass_holder = None
        remove = sculpt_method("sculpt.Glass", "remove")
        if remove is not None:
            try:
                remove.invoke(None, M3E_DOCK_GLASS)
            except Exception:
                pass

    def _sync_m3e_dock_glass(self, rect, radius_px, pal, colors):
        m = self._m3e_dock_metrics()
        want = (
            self.takes("bar")
            and m["glass"]
            and not self.panel_hidden
            and not self.fold.whole()
            and not self.cramped
            and not self._m3e_immersive_hidden
            and rect is not None
        )
        if not want:
            self._hide_m3e_dock_glass()
            if self.m3e_dock_shape is not None and pal is not None:
                self.m3e_dock_shape.setStroke(0, 0)
                self.m3e_dock_shape.setColor(int(pal["surface_high"]))
                self.m3e_dock_shape.setCornerRadius(float(radius_px))
            return
        left, top, right, bottom = rect
        if right <= left or bottom <= top:
            self._hide_m3e_dock_glass()
            return
        try:
            if self.m3e_dock_glass_holder is None and self.m3e_dock_bg is not None:
                attach = sculpt_method("sculpt.Glass", "attach")
                if attach is None:
                    raise RuntimeError("no Glass.attach")
                idx = max(0, int(self.layout.indexOfChild(self.m3e_dock_bg)))
                self.m3e_dock_glass_holder = attach.invoke(None, self.layout, M3E_DOCK_GLASS, JInteger(idx))
                if self.m3e_dock_glass_holder is None:
                    raise RuntimeError("Glass.attach returned None")
            place_fn = sculpt_method("sculpt.Glass", "place")
            if place_fn is None:
                raise RuntimeError("no Glass.place")
            dark = m3e.is_dark(colors)
            place_fn.invoke(
                None, M3E_DOCK_GLASS,
                JInteger(int(left)), JInteger(int(top)),
                JInteger(int(right)), JInteger(int(bottom)),
                JFloat(float(radius_px)), JInteger(M3E_GLASS_GAUSS),
                JInteger(int(pal["surface_high"])), JInteger(int(pal["on_surface"])),
                JBoolean(bool(dark)), JFloat(0.5), JFloat(1.0),
            )
            front = sculpt_method("sculpt.Glass", "front")
            if front is not None:
                View = jclass("android.view.View")
                over = [self.m3e_dock_bg] + list(self.tabs) + list(self.labels) + list(self.badges.values())
                for extra in (getattr(self.mini, "root", None), self.selection.root(), notices.snackbar_view(self)):
                    if extra is not None:
                        over.append(extra)
                front.invoke(None, M3E_DOCK_GLASS, jarray(View)([v for v in over if v is not None]))
            if self.m3e_dock_shape is not None:
                self.m3e_dock_shape.setStroke(0, 0)
                self.m3e_dock_shape.setColor(0)
                self.m3e_dock_shape.setCornerRadius(float(radius_px))
            self._m3e_dock_glass_on = True
        except Exception:
            self._hide_m3e_dock_glass()
            if self.m3e_dock_shape is not None and pal is not None:
                self.m3e_dock_shape.setStroke(0, 0)
                self.m3e_dock_shape.setColor(int(pal["surface_high"]))
                self.m3e_dock_shape.setCornerRadius(float(radius_px))

    def _m3e_dock_pill_center(self, pos_frac):
        count = max(1, len(self.dock))
        slot = self.slot_size()
        if self.dock_side != "bottom":
            top, bottom = self._m3e_side_span()
            pad = (bottom - top - slot * count) / 2.0
            slot_pos = (count - 1 - pos_frac) if self.dock_up else pos_frac
            return float(pad + (slot_pos + 0.5) * slot)
        m = self._m3e_dock_metrics()
        inner = max(1, self.content_span()[1] - 2 * _dp(m["margin_h_dp"]))
        pad = (inner - slot * count) / 2.0
        return float(pad + (pos_frac + 0.5) * slot)

    def _sync_m3e_dock_pill(self, colors=None, jump=False):
        if not self.takes("bar") or self.m3e_dock_bg is None:
            return
        if colors is None:
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        pal = m3e.tonal_palette(colors)
        m = self._m3e_dock_metrics()
        vertical = bool(m["vertical"])
        pill_w = int(m["pill_w_dp"])
        pill_h = int(m["pill_h_dp"])
        if not vertical:
            density = max(1.0, float(self.plugin.density()))
            slot_dp = self.slot_size() / density
            pill_w = min(pill_w, max(36, int(slot_dp) - 4))
        top_off = int(m["top_offset_dp"])
        pill_col = int(pal["secondary_container"])
        if not self._m3e_dock_pill_attached:
            attach = sculpt_method("sculpt.M3eDock", "attachPill")
            if attach is not None:
                try:
                    attach.invoke(None, self.m3e_dock_bg, JInteger(pill_col), JBoolean(vertical),
                                  JInteger(pill_w), JInteger(pill_h))
                    self._m3e_dock_pill_attached = True
                    self._m3e_dock_style_cache = None
                except Exception as e:
                    self.plugin.report("m3e dock pill", e)
                    return
        style_key = (pill_col, vertical, pill_w, pill_h, top_off)
        if self._m3e_dock_pill_attached and self._m3e_dock_style_cache != style_key:
            setter = sculpt_method("sculpt.M3eDock", "setPillStyle")
            if setter is not None:
                try:
                    setter.invoke(None, self.m3e_dock_bg, JInteger(pill_col), JBoolean(vertical),
                                  JInteger(pill_w), JInteger(pill_h), JInteger(top_off))
                    self._m3e_dock_style_cache = style_key
                except Exception as e:
                    self.plugin.report("m3e dock style", e)
        pos = self.dock_pos(self.active_tab)
        visible = (pos >= 0 and not self.panel_hidden and not self.fold.whole() and not self._m3e_immersive_hidden)
        self._m3e_dock_pill_visible(visible)
        if pos >= 0 and self._m3e_dock_pill_attached:
            move = sculpt_method("sculpt.M3eDock", "movePill")
            if move is not None:
                try:
                    center = self._m3e_dock_pill_center(float(pos))
                    move.invoke(None, self.m3e_dock_bg, JFloat(center), JBoolean(bool(jump)))
                except Exception:
                    pass

    def _sync_m3e_scrim(self, colors=None):
        if self.m3e_scrim is None:
            return
        show = (
            self.takes("bar")
            and not self.landscape
            and not self.panel_hidden
            and not self.fold.whole()
            and not self._m3e_immersive_hidden
            and self.active_tab != PANEL_ACTIVE
        )
        want_vis = 0 if show else 4
        if self.m3e_scrim.getVisibility() != want_vis:
            self.m3e_scrim.setVisibility(want_vis)
        if not show:
            return
        if colors is None:
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        pal = m3e.tonal_palette(colors)
        surf = int(pal["surface"])
        if self._m3e_scrim_color != surf:
            self._m3e_scrim_color = surf
            cu = _color_utils()
            c_bot = int(cu.setAlphaComponent(surf, 240))
            c_mid = int(cu.setAlphaComponent(surf, 155))
            c_top = int(cu.setAlphaComponent(surf, 0))
            gd = jclass("android.graphics.drawable.GradientDrawable")(
                jclass("android.graphics.drawable.GradientDrawable$Orientation").BOTTOM_TOP,
                jarray(jint)([c_bot, c_mid, c_top]),
            )
            self.m3e_scrim.setBackground(gd)

    @staticmethod
    def reface(label, face):
        """A tab's name in another weight. TextView.setTypeface() asks for a new layout of the whole player, 60 to
        120 ms in the fold's last frame (P-214); the name's box stays as it is, so only its text is laid out again."""
        paint = label.getPaint()
        if paint.getTypeface() != face:
            paint.setTypeface(face)
            if label.getWidth() > 0:  # off the bar it has no size, and setText() would ask for a layout after all
                label.setText(label.getText())

    def _paint_m3e_tabs(self, colors, moving=False):
        if colors is None:
            return
        self._ensure_m3e_dock_views()
        pal = m3e.tonal_palette(colors)
        on_sec = int(pal["on_secondary_container"])
        on_surf = int(pal["on_surface"])
        on_surf_var = int(pal["on_surface_var"])
        bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        regular = jclass("android.graphics.Typeface").DEFAULT

        if self._tab_bg_owner is not None and 0 <= self._tab_bg_owner < len(self.tabs):
            self.tabs[self._tab_bg_owner].setBackground(None)
            self._tab_bg_owner = None

        for index, tab in enumerate(self.tabs):
            active = (index == self.active_tab)
            if not moving:
                if tab.getBackground() is not None:
                    tab.setBackground(None)
                if tab.getTranslationZ() != 0.0:
                    tab.setTranslationZ(0.0)
                if tab.getTranslationX() != 0.0 or tab.getTranslationY() != 0.0 or tab.getScaleX() != 1.0:
                    tab.animate().cancel()
                    tab.setTranslationX(0.0)
                    tab.setTranslationY(0.0)
                    tab.setScaleX(1.0)
                    tab.setScaleY(1.0)
            self._tint(("tab", index), tab, on_sec if active else on_surf_var)
            if index < len(self.labels):
                lbl = self.labels[index]
                lcol = on_surf if active else on_surf_var
                if self._tab_label_colors.get(index) != (lcol, active):
                    self._tab_label_colors[index] = (lcol, active)
                    lbl.setTextColor(lcol)
                    self.reface(lbl, bold if active else regular)
                if not moving and (lbl.getTranslationX() != 0.0 or lbl.getTranslationY() != 0.0):
                    lbl.animate().cancel()
                    lbl.setTranslationX(0.0)
                    lbl.setTranslationY(0.0)

        if self.indicator is not None and self.indicator.getVisibility() != 4:
            self.indicator.setVisibility(4)
        if self.divider is not None and self.divider.getVisibility() != 4:
            self.divider.setVisibility(4)
        holder = getattr(self, "light_holder", None)
        if holder is not None and holder.getVisibility() != 8:
            holder.setVisibility(8)

        m = self._m3e_dock_metrics()
        radius_px = float(_dp(m["radius_dp"]))
        if self.m3e_dock_bg is not None:
            self.m3e_dock_bg.setClipToOutline(radius_px > 0.0)
        if not moving:
            self._sync_m3e_dock_glass(self._m3e_dock_rect, radius_px, pal, colors)
            self._sync_m3e_scrim(colors)
        elif self.m3e_dock_shape is not None and not self._m3e_dock_glass_on:
            self.m3e_dock_shape.setStroke(0, 0)
            self.m3e_dock_shape.setColor(int(pal["surface_high"]))
            self.m3e_dock_shape.setCornerRadius(radius_px)
        self._sync_m3e_dock_pill(colors, jump=False)

    def _place_m3e_dock(self, put, content_left, content_width):
        self._ensure_m3e_dock_views()
        lay = self.layout
        lay_h = int(lay.getHeight() or lay.getMeasuredHeight() or 0)
        m = self._m3e_dock_metrics()
        side = self.dock_side != "bottom"
        slot = self.slot_size()
        count = max(1, len(self.dock))
        show_labels = self.dock_labels_shown()
        alone = self.fold.whole()
        dock_hidden = self.panel_hidden or alone or self._m3e_immersive_hidden

        if self.divider is not None:
            self.divider.setVisibility(4)
            self.divider.layout(0, 0, 0, 0)
        if self.indicator is not None:
            self.indicator.setVisibility(4)
            self.indicator.layout(0, 0, 0, 0)
        holder = getattr(self, "light_holder", None)
        if holder is not None:
            holder.setVisibility(8)

        if side:
            dock_left = self.dock_strip[0] + self.aside()
            dock_w = _dp(m["w_dp"])
            dock_top, dock_bottom = self._m3e_side_span()
            dock_rect = (dock_left, dock_top, dock_left + dock_w, dock_bottom)
            if self.m3e_dock_bg is not None:
                self.m3e_dock_bg.setVisibility(4 if dock_hidden else 0)
                self.m3e_dock_bg.layout(*dock_rect)
            if self.m3e_scrim is not None:
                self.m3e_scrim.setVisibility(4)
            for index, tab in enumerate(self.tabs):
                pos = self.dock_pos(index)
                tab.setPadding(0, 0, 0, 0)
                tab.setVisibility(0 if pos >= 0 and not alone else 4)
                if pos < 0:
                    tab.layout(0, 0, 0, 0)
                    continue
                put(tab, dock_left, self.slot_top(pos))
            for label in self.labels:
                label.setVisibility(8)
                label.layout(0, 0, 0, 0)
            for index, badge in getattr(self, "badges", {}).items():
                badge_pos = self.dock_pos(index)
                if badge_pos < 0:
                    badge.layout(0, 0, 0, 0)
                elif badge.getVisibility() == 0:
                    spec = jclass("android.view.View$MeasureSpec")
                    badge.measure(spec.makeMeasureSpec(_dp(40), spec.AT_MOST), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    bw = max(_dp(16), badge.getMeasuredWidth())
                    badge.measure(spec.makeMeasureSpec(bw, spec.EXACTLY), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    put(badge, dock_left + dock_w // 2 + _dp(4), self.slot_top(badge_pos) + slot // 2 - _dp(18))
        else:
            margin_h = _dp(m["margin_h_dp"])
            dock_left = content_left + margin_h
            dock_w = max(1, content_width - 2 * margin_h)
            tab_h = _dp(m["h_dp"])
            dock_top = self.panel_top
            dock_bg_bottom = max(dock_top + tab_h, lay_h) if m["attached"] else (dock_top + tab_h)
            dock_rect = (dock_left, dock_top, dock_left + dock_w, dock_bg_bottom)
            if self.m3e_dock_bg is not None:
                self.m3e_dock_bg.setVisibility(4 if dock_hidden else 0)
                self.m3e_dock_bg.layout(*dock_rect)
            if self.m3e_scrim is not None:
                scrim_h = self.m3e_scrim.getMeasuredHeight() or (_dp(96) + self.nav_bottom())
                self.m3e_scrim.layout(content_left, max(0, lay_h - scrim_h), content_left + content_width, lay_h)
            dock_pad_x = (dock_w - slot * count) // 2
            pad_b = _dp(16) if show_labels else 0
            for index, tab in enumerate(self.tabs):
                pos = self.dock_pos(index)
                if tab.getPaddingBottom() != pad_b:
                    tab.setPadding(0, 0, 0, pad_b)
                tab.setVisibility(0 if pos >= 0 and not alone else 4)
                if pos < 0:
                    tab.layout(0, 0, 0, 0)
                    continue
                put(tab, dock_left + dock_pad_x + pos * slot, dock_top)
            label_y = dock_top + _dp(43 if m["floating"] else 45)
            for index, label in enumerate(self.labels):
                label.setVisibility(0 if show_labels else 8)
                pos = self.dock_pos(index)
                if pos < 0 or not show_labels:
                    label.layout(0, 0, 0, 0)
                    continue
                put(label, dock_left + dock_pad_x + pos * slot + _dp(1), label_y)
            icon_cy = dock_top + (tab_h - pad_b) // 2
            for index, badge in getattr(self, "badges", {}).items():
                badge_pos = self.dock_pos(index)
                if badge_pos < 0:
                    badge.layout(0, 0, 0, 0)
                elif badge.getVisibility() == 0:
                    spec = jclass("android.view.View$MeasureSpec")
                    badge.measure(spec.makeMeasureSpec(_dp(40), spec.AT_MOST), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    bw = max(_dp(16), badge.getMeasuredWidth())
                    badge.measure(spec.makeMeasureSpec(bw, spec.EXACTLY), spec.makeMeasureSpec(_dp(16), spec.EXACTLY))
                    cx = dock_left + dock_pad_x + badge_pos * slot + slot // 2
                    put(badge, cx + _dp(4), icon_cy - _dp(18))

        self._m3e_dock_rect = dock_rect
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        pal = m3e.tonal_palette(colors) if colors is not None else None
        radius_px = float(_dp(m["radius_dp"]))
        if self.m3e_dock_bg is not None:
            self.m3e_dock_bg.setClipToOutline(radius_px > 0.0)
        self._sync_m3e_dock_glass(dock_rect, radius_px, pal, colors)
        self._sync_m3e_scrim(colors)
        self._sync_m3e_dock_pill(colors, jump=False)

    def _raise_m3e_dock_chrome(self):
        """Keeps M3E lyrics overlay strictly above lyricsView, and tab screens, scrim, dock glass,
        dock pill, tabs, mini-player, selection, and snackbar in strict Z-order without redundant
        bringToFront() calls (avoids layout loops)."""
        lay = self.layout
        if lay is None:
            return
        lyrics_root = self.m3e_lyrics.root if (self.m3e_lyrics is not None and self.m3e_lyrics.root is not None) else None
        menu_open = bool(lyrics_root is not None and getattr(self.m3e_lyrics, "menu_open", False))
        if lyrics_root is not None:
            try:
                want_z = float(_dp(24)) if menu_open else 0.0
                if abs(float(lyrics_root.getTranslationZ()) - want_z) > 0.1:
                    lyrics_root.setTranslationZ(want_z)
            except Exception:
                pass
        ordered = []
        if lyrics_root is not None and not menu_open:
            ordered.append(lyrics_root)
        # the screens made ahead (ready_tab, ready_queue) too: they are shown without a layout, with no other chance
        for _, stack in self.stacks():
            if stack is not None and stack.root is not None:
                ordered.append(stack.root)
        if self.queue_screen is not None and self.queue_screen.root is not None:
            ordered.append(self.queue_screen.root)
        if self.m3e_scrim is not None and self.m3e_scrim.getVisibility() == 0:
            ordered.append(self.m3e_scrim)
        if self.m3e_dock_glass_holder is not None and self._m3e_dock_glass_on:
            ordered.append(self.m3e_dock_glass_holder)
        if self.m3e_dock_bg is not None:
            ordered.append(self.m3e_dock_bg)
        for view in list(self.tabs) + list(self.labels) + list(self.badges.values()):
            if view is not None:
                ordered.append(view)
        mini = getattr(self, "mini", None)
        if mini is not None:
            if getattr(mini, "_m3e_glass_holder", None) is not None and getattr(mini, "_m3e_glass_on", False):
                ordered.append(mini._m3e_glass_holder)
            if mini.root is not None:
                ordered.append(mini.root)
        if getattr(self, "selection", None) is not None and self.selection.root() is not None:
            ordered.append(self.selection.root())
        if lyrics_root is not None and menu_open:
            ordered.append(lyrics_root)
        sview = notices.snackbar_view(self)
        if sview is not None and sview.getVisibility() == 0:
            ordered.append(sview)
        indices = []
        present = []
        for view in ordered:
            idx = lay.indexOfChild(view)
            if idx >= 0:
                indices.append(idx)
                present.append(view)
        lyrics_idx = lay.indexOfChild(self.lyricsView) if self.lyricsView is not None else -1
        lyrics_root_idx = lay.indexOfChild(lyrics_root) if lyrics_root is not None else -1
        above_lyrics = (lyrics_idx < 0 or lyrics_root_idx < 0 or lyrics_root_idx > lyrics_idx)
        if above_lyrics and (len(indices) <= 1 or all(indices[i] < indices[i + 1] for i in range(len(indices) - 1))):
            return
        for view in present:
            view.bringToFront()

    def _release_m3e_dock(self):
        if self.m3e_dock_bg is not None:
            rel = sculpt_method("sculpt.M3eDock", "releasePill")
            if rel is not None:
                try:
                    rel.invoke(None, self.m3e_dock_bg)
                except Exception:
                    pass
            self.m3e_dock_bg.setVisibility(4)
        self._m3e_dock_pill_attached = False
        self._m3e_dock_style_cache = None
        self._m3e_dock_bg_cache = None
        self._m3e_dock_rect = None
        self._remove_m3e_dock_glass()
        if self.m3e_scrim is not None:
            self.m3e_scrim.setVisibility(4)
        self._m3e_scrim_color = None
        for tab in self.tabs:
            try:
                tab.setPadding(0, 0, 0, 0)
            except Exception:
                pass
        if self.main_tab is not None and 0 <= self.main_tab < len(self.tabs) and getattr(self, "search_pill", None) is not None:
            tab = self.tabs[self.main_tab]
            tab.setBackground(self.search_pill)
            tab.setOutlineProvider(None)
            tab.setTranslationZ(float(_dp(2)))

    # -- the cover carousel (center ~312dp + neighbor cover peeks + landscape edge fade): Material 3's, and any theme's (P-243)

    def _sides(self):
        """Whether the covers of the songs before and after stand beside this one."""
        style = getattr(self, "style", None)
        return style is not None and bool(style.carousel())

    def _apply_m3e_carousel_geometry(self):
        f = self.plugin.layout_fields
        lay = self.layout
        old_size = float(f.float(lay, "coverSize"))
        if old_size <= 0.0:
            return
        old_top = float(f.float(lay, "coverTop"))
        target = old_size
        if self.landscape:
            stage_left = float(f.int(lay, "stageLeft"))
            stage_w = float(f.int(lay, "stageWidth"))
            target = min(old_size, max(float(_dp(180)), stage_w - float(_dp(72))))
            if target < old_size - 1.0:
                new_left = stage_left + (stage_w - target) / 2.0
                new_top = old_top + (old_size - target) / 2.0
                f.set_float(lay, "coverSize", target)
                f.set_float(lay, "coverLeft", new_left)
                f.set_float(lay, "coverTop", new_top)
        else:
            c_left, c_w = self.content_span()
            max_cap = min(float(_dp(M3E_CAROUSEL_MAX_DP)), max(float(_dp(200)), float(c_w) - float(_dp(68))))
            target = min(old_size, max_cap)
            if target < old_size - 1.0:
                new_left = float(c_left) + (float(c_w) - target) / 2.0
                new_top = old_top + (old_size - target) / 2.0
                f.set_float(lay, "coverSize", target)
                f.set_float(lay, "coverLeft", new_left)
                f.set_float(lay, "coverTop", new_top)
        return target / old_size

    def _m3e_skip_track(self, direction):
        try:
            mc = _media_inst()
            if direction > 0:
                mc.playNextMessage()
            else:
                mc.playPreviousMessage()
        except Exception as e:
            self.plugin.report("m3e carousel skip", e)

    def _ensure_m3e_carousel(self):
        if self.m3e_carousel_box is not None or self.context is None or self.layout is None:
            return
        FrameLayout = jclass("android.widget.FrameLayout")
        FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
        BackupImageView = jclass("org.telegram.ui.Components.BackupImageView")

        box = FrameLayout(self.context)
        box.setClipChildren(True)
        box.setClipToPadding(True)
        box.setVisibility(4)

        def make_peek(side, desc):
            wrap = FrameLayout(self.context)
            wrap.setAlpha(0.52)
            wrap.setTag(M3E_DRAG_TAG)
            wrap.setContentDescription(desc)
            wrap.setVisibility(4)
            img = BackupImageView(self.context)
            wrap.addView(img, FrameParams(-1, -1))
            listener = _m3e_peek_touch(self, side)
            wrap.setOnTouchListener(listener)
            self._m3e_peek_listeners.append((wrap, listener))
            box.addView(wrap, FrameParams(_dp(240), _dp(240)))
            return wrap, img

        self.m3e_peek_prev, self.m3e_peek_prev_img = make_peek(-1, tr("Предыдущий трек"))
        self.m3e_peek_next, self.m3e_peek_next_img = make_peek(1, tr("Следующий трек"))

        self.add_own(box)
        box.setLayoutParams(FrameParams(-1, _dp(320)))
        if self.coverView is not None:
            try:
                cover_idx = self.layout.indexOfChild(self.coverView)
                cur_idx = self.layout.indexOfChild(box)
                if cover_idx >= 0 and cur_idx > cover_idx:
                    lp = box.getLayoutParams()
                    self.layout.removeView(box)
                    self.layout.addView(box, cover_idx, lp)
            except Exception:
                pass
        self.m3e_carousel_box = box
        self._m3e_carousel_frame_box = None
        self._sync_m3e_carousel_frame()

    def _sync_m3e_carousel_frame(self):
        box = getattr(self, "m3e_carousel_box", None)
        if getattr(self, "_m3e_carousel_frame_box", None) is box:
            return
        fn = sculpt_method("sculpt.Frame", "setM3eCarousel")
        if fn is None:
            return
        try:
            fn.invoke(None, box, getattr(self, "m3e_peek_prev", None), getattr(self, "m3e_peek_next", None))
            self._m3e_carousel_frame_box = box
        except Exception:
            pass

    def _paint_m3e_carousel(self, colors=None):
        if self.m3e_carousel_box is None:
            return
        if colors is None:
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        pal = m3e.tonal_palette(colors)
        surf_high = int(pal["surface_high"])
        radius_dp = float(m3e.get(self.plugin, "m3e_cover_radius") if self._is_m3e() else self.plugin.cover_radius()) * M3E_CAROUSEL_SCALE
        radius_px = max(1, int(round(_dp(radius_dp))))
        if self._m3e_carousel_radius != (radius_px, surf_high):
            self._m3e_carousel_radius = (radius_px, surf_high)
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            for img in (self.m3e_peek_prev_img, self.m3e_peek_next_img):
                if img is not None:
                    img.setRoundRadius(radius_px)
                    bg = GradientDrawable()
                    bg.setShape(0)
                    bg.setStroke(0, 0)
                    bg.setColor(surf_high)
                    bg.setCornerRadius(float(radius_px))
                    img.setBackground(bg)

    def _refresh_m3e_carousel_covers(self, force=False):
        if not self._sides():
            if self.m3e_carousel_box is not None and self.m3e_carousel_box.getVisibility() != 4:
                self.m3e_carousel_box.setVisibility(4)
            return
        self._ensure_m3e_carousel()
        if self.m3e_carousel_box is None:
            return
        playing = self.playing()
        p_id = (playing.getDialogId(), playing.getId()) if playing is not None else None
        delegate = None
        try:
            raw_delegate = self.plugin.cover_fields.get(self.coverView, "delegate")
            if raw_delegate is not None:
                from java import cast
                delegate = cast(jclass("com.exteragram.messenger.player.ui.PlayerCoverView$Delegate"), raw_delegate)
        except Exception:
            delegate = None
        prev_msg = delegate.getNeighbor(-1) if delegate is not None and playing is not None else None
        next_msg = delegate.getNeighbor(1) if delegate is not None and playing is not None else None
        prev_id = (prev_msg.getDialogId(), prev_msg.getId()) if prev_msg is not None else None
        next_id = (next_msg.getDialogId(), next_msg.getId()) if next_msg is not None else None
        if prev_id == p_id:
            prev_msg = None
            prev_id = None
        if next_id == p_id:
            next_msg = None
            next_id = None
        key = (p_id, prev_id, next_id)
        if not force and key == self._m3e_carousel_key:
            return
        self._m3e_carousel_key = key

        def bind(wrap, img, msg):
            if wrap is None or img is None:
                return
            if msg is None:
                wrap.setVisibility(4)
                img.getImageReceiver().clearImage()
                return
            wrap.setVisibility(0)
            path = local_path(msg)
            if path is not None:
                known, jpg = self.plugin.music.covers.cached(path)
                if jpg is not None:
                    img.setImage(jpg, "240_240", None)
                    return
                drop_picture(img)
                if not known:
                    self.plugin.music.covers.warm([path], first=True)
                    run_on_ui_thread(lambda: self._refresh_m3e_carousel_covers(force=True) if self._sides() else None, 450)
                return
            try:
                jclass(PLAYER_COVERS).setCover(img.getImageReceiver(), msg, 240, True)
            except Exception:
                drop_picture(img)

        bind(self.m3e_peek_prev, self.m3e_peek_prev_img, prev_msg)
        bind(self.m3e_peek_next, self.m3e_peek_next_img, next_msg)
        self._paint_m3e_carousel()

    def _measure_m3e_carousel(self, measure):
        if self.m3e_carousel_box is None:
            return
        f = self.plugin.layout_fields
        lay = self.layout
        size = int(round(f.float(lay, "coverSize")))
        if size <= 0:
            measure(self.m3e_carousel_box, 0, 0)
            return
        if self.landscape:
            box_w = f.int(lay, "stageWidth")
        else:
            box_w = self.content_span()[1]
        measure(self.m3e_carousel_box, max(0, box_w), max(0, size))

    def _place_m3e_carousel(self, put):
        if not self._sides():
            if self.m3e_carousel_box is not None and self.m3e_carousel_box.getVisibility() != 4:
                self.m3e_carousel_box.setVisibility(4)
            return
        self._ensure_m3e_carousel()
        self._sync_m3e_carousel_frame()
        box = self.m3e_carousel_box
        if box is None:
            return
        f = self.plugin.layout_fields
        lay = self.layout
        cover_size = int(round(f.float(lay, "coverSize")))
        cover_left = int(round(f.float(lay, "coverLeft")))
        cover_top = int(round(f.float(lay, "coverTop")))
        if cover_size <= 0:
            box.setVisibility(4)
            return
        if self.landscape:
            box_left = f.int(lay, "stageLeft")
            box_w = f.int(lay, "stageWidth")
        else:
            box_left, box_w = self.content_span()
        progress = 0.0
        try:
            progress = max(0.0, min(1.0, float(self.plugin.sheet_fields.float(self.sheet, "modeProgress"))))
        except Exception:
            progress = 0.0
        hidden = progress >= 0.5
        box.setVisibility(4 if hidden else 0)
        box.setAlpha(max(0.0, 1.0 - progress * 2.0))
        box.layout(box_left, cover_top, box_left + box_w, cover_top + cover_size)
        # clipChildren does not cut the box's own children to the box: lying down, the next cover went under the buttons
        box.setClipBounds(jclass("android.graphics.Rect")(0, 0, box_w, cover_size) if self.landscape else None)

        peek_size = max(1, int(round(cover_size * M3E_CAROUSEL_SCALE)))
        peek_top = (cover_size - peek_size) // 2
        gap = _dp(M3E_CAROUSEL_GAP_DP)
        rel_left = cover_left - box_left
        spec = jclass("android.view.View$MeasureSpec")
        if self.m3e_peek_prev is not None:
            self.m3e_peek_prev.measure(spec.makeMeasureSpec(peek_size, spec.EXACTLY),
                                       spec.makeMeasureSpec(peek_size, spec.EXACTLY))
            px = rel_left - gap - peek_size
            self.m3e_peek_prev.layout(px, peek_top, px + peek_size, peek_top + peek_size)
        if self.m3e_peek_next is not None:
            self.m3e_peek_next.measure(spec.makeMeasureSpec(peek_size, spec.EXACTLY),
                                       spec.makeMeasureSpec(peek_size, spec.EXACTLY))
            nx = rel_left + cover_size + gap
            self.m3e_peek_next.layout(nx, peek_top, nx + peek_size, peek_top + peek_size)

        soften = sculpt_method("sculpt.Sides", "soften")
        if soften is not None:  # lying down their room ends before the screen does
            soften.invoke(None, box, JInteger(_dp(28) if self.landscape else 0))
        self._refresh_m3e_carousel_covers()

    def _sync_m3e_carousel(self, colors=None):
        if self._sides():
            self._ensure_m3e_carousel()
            self._paint_m3e_carousel(colors)
            self._refresh_m3e_carousel_covers(force=True)
        elif self.m3e_carousel_box is not None:
            self.m3e_carousel_box.setVisibility(4)

    def _release_m3e_carousel(self):
        fn = sculpt_method("sculpt.Frame", "setM3eCarousel")
        if fn is not None:
            try:
                fn.invoke(None, None, None, None)
            except Exception:
                pass
        self._m3e_carousel_frame_box = None
        for wrap, _ in self._m3e_peek_listeners:
            try:
                wrap.setOnTouchListener(None)
            except Exception:
                pass
        self._m3e_peek_listeners = []
        if self.m3e_carousel_box is not None:
            try:
                self.m3e_carousel_box.setVisibility(4)
                parent = self.m3e_carousel_box.getParent()
                if parent is not None:
                    parent.removeView(self.m3e_carousel_box)
            except Exception:
                pass
        self.m3e_carousel_box = None
        self.m3e_peek_prev = None
        self.m3e_peek_next = None
        self.m3e_peek_prev_img = None
        self.m3e_peek_next_img = None
        self._m3e_carousel_key = None
        self._m3e_carousel_radius = None

    # -- M3E Lyrics, Auto-Immersive & Mini-Player Coordination

    def _ensure_m3e_lyrics(self):
        if not self.takes("screen") or self.context is None or self.m3e_lyrics is not None:
            return
        try:
            from .m3e_lyrics import M3eLyricsController
            ctrl = M3eLyricsController()
            ctrl.attach(
                self,
                on_immersive_chrome=self._on_m3e_immersive_chrome,
                on_close_lyrics=self._on_m3e_close_lyrics,
                on_open_info=self._on_m3e_open_info,
            )
            self.m3e_lyrics = ctrl
            self._raise_m3e_dock_chrome()
        except Exception as e:
            self.plugin.report("m3e lyrics attach", e)

    def _on_m3e_close_lyrics(self):
        if self.mode() != MODE_PLAYER:
            self.set_mode(MODE_PLAYER)

    def _on_m3e_open_info(self):
        if self.taps is not None:
            self.taps.song_info()
        else:
            self.open_song_menu()

    def _on_m3e_immersive_chrome(self, hidden):
        hidden = bool(hidden)
        self._m3e_immersive_hidden = hidden
        if self.mini is not None:
            self.mini.set_immersive_hidden(hidden)
        cut = bool(self.plugin.power.cut_motion)
        dock_hidden = hidden or self.panel_hidden or self.fold.whole()
        if dock_hidden:
            self._hide_m3e_dock_glass()
            self._m3e_dock_pill_visible(False)
        for view in self._m3e_dock_chrome_views():
            try:
                view.animate().cancel()
                if view is self.m3e_scrim and (self.landscape or self.active_tab == PANEL_ACTIVE):
                    continue
                target = 0.0 if dock_hidden else 1.0
                if cut:
                    view.setAlpha(target)
                else:
                    view.animate().alpha(target).setDuration(220 if dock_hidden else 160).start()
                view.setEnabled(not dock_hidden)
            except Exception:
                pass
        if not dock_hidden:
            if self.m3e_dock_bg is not None:
                self.m3e_dock_bg.setVisibility(0)
            colors = self.plugin.sheet_fields.get(self.sheet, "colors")
            pal = m3e.tonal_palette(colors) if colors is not None else None
            m = self._m3e_dock_metrics()
            self._sync_m3e_dock_glass(self._m3e_dock_rect, float(_dp(m["radius_dp"])), pal, colors)
            self._sync_m3e_dock_pill(colors, jump=False)
        # Also hide/wake module lyrics buttons (e.g. LyricFy ChoiceBar + save) in M3E auto-immersive mode.
        imm = getattr(self, "immersive", None)
        if imm is not None:
            for extra in imm.views():
                if extra is None:
                    continue
                try:
                    extra.animate().cancel()
                    target = 0.0 if hidden else 1.0
                    if cut:
                        extra.setAlpha(target)
                    else:
                        extra.animate().alpha(target).setDuration(220 if hidden else 160).start()
                    extra.setEnabled(not hidden)
                    extra.setClickable(not hidden)
                    if hasattr(extra, "getChildCount"):
                        for ci in range(extra.getChildCount()):
                            ch = extra.getChildAt(ci)
                            if ch is not None:
                                ch.setEnabled(not hidden)
                                ch.setClickable(not hidden)
                except Exception:
                    pass
        notices.reposition_snackbar(self)

    def _start_m3e_lyrics_tick(self):
        if self._m3e_lyrics_tick_on:
            return
        if self._m3e_lyrics_handler is None:
            self._m3e_lyrics_handler = jclass("android.os.Handler")(jclass("android.os.Looper").getMainLooper())
        if self._m3e_lyrics_tick is None:
            self._m3e_lyrics_tick = _m3e_run(self._on_m3e_lyrics_tick)
        self._m3e_lyrics_tick_on = True
        self._on_m3e_lyrics_tick()

    def _stop_m3e_lyrics_tick(self):
        self._m3e_lyrics_tick_on = False
        if self._m3e_lyrics_handler is not None and self._m3e_lyrics_tick is not None:
            try:
                self._m3e_lyrics_handler.removeCallbacks(self._m3e_lyrics_tick)
            except Exception:
                pass

    def _on_m3e_lyrics_tick(self):
        if not self._m3e_lyrics_tick_on or not self.takes("screen") or self.m3e_lyrics is None:
            self._m3e_lyrics_tick_on = False
            return
        try:
            if self.mode() != MODE_LYRICS:
                self._stop_m3e_lyrics_tick()
                return
            self._check_m3e_song_changed()
            mc = _media_inst()
            msg = mc.getPlayingMessageObject()
            if msg is not None:
                dur_ms = int(round(float(msg.getDuration() or 0.0) * 1000.0))
                pos_sec = float(getattr(msg, "audioProgressSec", 0.0) or 0.0)
                prog = float(getattr(msg, "audioProgress", 0.0) or 0.0)
                pos_ms = int(round(pos_sec * 1000.0)) if pos_sec > 0.0 else int(round(prog * dur_ms))
                playing = not bool(mc.isMessagePaused())
                self.m3e_lyrics.on_progress(pos_ms, dur_ms, playing)
            if self.effects is not None:
                self.m3e_lyrics.on_lyrics_state(self.effects.view())
        except Exception:
            pass
        if self._m3e_lyrics_tick_on and self._m3e_lyrics_handler is not None and self._m3e_lyrics_tick is not None:
            self._m3e_lyrics_handler.postDelayed(self._m3e_lyrics_tick, M3E_LYRICS_TICK_MS)

    def _m3e_lyrics_body_rect(self):
        lay = self.layout
        w = int(lay.getMeasuredWidth() or lay.getWidth() or 0)
        h = int(lay.getMeasuredHeight() or lay.getHeight() or 0)
        if w <= 0 or h <= 0:
            return None
        content_top = 0
        status_top = 0
        try:
            content_top = max(0, int(self.plugin.layout_fields.int(lay, "contentTop")))
        except Exception:
            content_top = 0
        try:
            status_top = max(0, int(jclass("org.telegram.messenger.AndroidUtilities").statusBarHeight))
        except Exception:
            status_top = 0
        safe_top = max(content_top, status_top)
        top_y = safe_top + _dp(12)
        extra_top = 0
        try:
            from .styles import theme_get
            if (not self.plugin.power.cut_vis
                    and (bool(theme_get(self.plugin, "vis_top", True)) or bool(theme_get(self.plugin, "vis_bottom", True)))
                    and int(theme_get(self.plugin, "lyrics_vis", 0)) == 1):
                extra_top = _dp(38)
        except Exception:
            extra_top = 0
        if self.landscape:
            if self.fold.on:
                left_pad, right_pad = _dp(24), _dp(24)
            elif self.dock_side == "left":
                left_pad, right_pad = _dp(124), _dp(24)
            elif self.dock_side == "bottom":
                left_pad, right_pad = _dp(24), _dp(24)
            else:
                left_pad, right_pad = _dp(24), _dp(124)
            body_top = top_y + _dp(48 + 4 + 18 + 6) + extra_top
            bottom_pad = _dp(24)
        else:
            left_pad, right_pad = _dp(20), _dp(20)
            body_top = top_y + _dp(48 + 4 + 18 + 6) + extra_top
            bottom_pad = _dp(24)
        return left_pad, body_top, max(left_pad + 1, w - right_pad), max(body_top + 1, h - bottom_pad)

    def _measure_m3e_lyrics_view(self, measure):
        if self.lyricsView is None:
            return
        rect = self._m3e_lyrics_body_rect()
        if rect is None:
            return
        measure(self.lyricsView, rect[2] - rect[0], rect[3] - rect[1])

    def _place_m3e_lyrics_view(self):
        if self.lyricsView is None:
            return
        rect = self._m3e_lyrics_body_rect()
        if rect is not None:
            self.lyricsView.layout(rect[0], rect[1], rect[2], rect[3])
        else:
            self.lyricsView.layout(self.lyricsView.getLeft(), self.lyricsView.getTop(), self.lyricsView.getRight(),
                                   self.lyricsView.getTop() + self.lyricsView.getMeasuredHeight())

    def _fade_m3e_carousel(self, p):
        """p: how far the lyrics or the queue have come over the page, 0..1."""
        if self.m3e_carousel_box is not None and self._sides():
            self.m3e_carousel_box.setAlpha(max(0.0, 1.0 - p * 2.0))
            self.m3e_carousel_box.setVisibility(4 if p >= 0.5 else 0)

    def _sync_m3e_lyrics_chrome(self, progress):
        p = max(0.0, min(1.0, float(progress)))
        fading = max(0.0, 1.0 - p * 2.0)
        hidden = p >= 0.5
        targets = self.style.page_views() + (
            self.collapseButton, self.headerTitle, self.headerSubtitle,
            getattr(self, "m3e_top_right_btn", None), getattr(self, "remote_button", None),
            self.titleView, self.artistView, self.seekBar, self.timeView, self.durationView,
            self.controlsView, self.lyricsButton, getattr(self, "m3e_tray", None),
            self.shuffleButton, self.like, self.repeatButton, self.moreButton,
        )
        if p <= 0.005:
            for view in list(self._m3e_lyrics_hid):
                if view is not None:
                    view.setAlpha(1.0)
                    view.setEnabled(True)
                    if view.getVisibility() == 4:
                        view.setVisibility(0)
            self._m3e_lyrics_hid = []
        else:
            for view in targets:
                if view is None:
                    continue
                if view.getVisibility() == 0 or view in self._m3e_lyrics_hid:
                    view.setAlpha(fading)
                    view.setEnabled(not hidden)
                    if hidden and view.getVisibility() == 0:
                        view.setVisibility(4)
                        if view not in self._m3e_lyrics_hid:
                            self._m3e_lyrics_hid.append(view)
                    elif not hidden and view in self._m3e_lyrics_hid:
                        if view.getVisibility() == 4:
                            view.setVisibility(0)
        if self.m3e_lyrics is not None:
            self.m3e_lyrics.set_mode(p, self.mode() == MODE_LYRICS)
        want_over = hidden and self.active_tab == PANEL_ACTIVE
        if want_over != self._m3e_over_lyrics:
            self._m3e_over_lyrics = want_over
            if self.mini is not None:
                self.mini.set_over_lyrics(want_over, on_tap=self._on_m3e_close_lyrics)
            if want_over:
                self._raise_m3e_dock_chrome()

    def _release_m3e_lyrics(self):
        self._stop_m3e_lyrics_tick()
        if self._m3e_lyrics_tick is not None:
            self._m3e_lyrics_tick.fn = None
            self._m3e_lyrics_tick = None
        for view in list(self._m3e_lyrics_hid):
            if view is not None:
                try:
                    view.setAlpha(1.0)
                    view.setEnabled(True)
                    if view.getVisibility() == 4:
                        view.setVisibility(0)
                except Exception:
                    pass
        self._m3e_lyrics_hid = []
        self._m3e_immersive_hidden = False
        if self._m3e_over_lyrics:
            self._m3e_over_lyrics = False
            if self.mini is not None:
                self.mini.set_over_lyrics(False)
        if self.mini is not None:
            self.mini.set_immersive_hidden(False)
        if self.m3e_lyrics is not None:
            try:
                self.m3e_lyrics.release()
            except Exception:
                pass
            self.m3e_lyrics = None

    def _check_m3e_song_changed(self, force=False):
        msg = self.playing()
        key = (msg.getDialogId(), msg.getId()) if msg is not None else None
        if not force and key == self._m3e_song_key:
            return
        self._m3e_song_key = key
        if self.m3e_lyrics is not None:
            try:
                self.m3e_lyrics.on_song()
            except Exception:
                pass
        self._refresh_m3e_carousel_covers(force=True)

    def _enforce_m3e_glow_cut(self):
        if self.style.m3e_cover_glow() and self._is_m3e() and bool(self.plugin.power.cut_glow):
            method = sculpt_method("sculpt.Frame", "setM3eSurface")
            if method is not None:
                try:
                    method.invoke(None, JInteger(1), JInteger(0))  # Frame.M3E_SURFACE_FLAT
                except Exception:
                    pass

    def _ensure_m3e_attached(self):
        """What the design or the theme has of Material 3, on the player; the rest gets its own back."""
        if self.borrows():
            m3e.apply_java(self.plugin, force=True)
        if self.takes("bar"):
            self._ensure_m3e_dock_views()
        self._ensure_m3e_lyrics()
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        if self.mini is not None:
            self.mini.sync_m3e()
        if self.effects is not None:
            try:
                self.effects.sync_m3e(colors=colors, force=True)
            except Exception:
                pass
        self._sync_m3e_carousel(colors)
        self._enforce_m3e_glow_cut()
        if self.mode() == MODE_LYRICS and self.m3e_lyrics is not None and self.takes("screen"):
            self.m3e_lyrics.set_mode(1.0, True)
            self._start_m3e_lyrics_tick()

    def _cleanup_m3e(self, disposing=False):
        self._release_m3e_lyrics()
        self._release_m3e_carousel()
        self._release_m3e_dock()
        cleanup = getattr(self.style, "m3e_cleanup", None)
        if cleanup is not None:
            try:
                cleanup()
            except Exception as e:
                self.plugin.report("m3e cleanup", e)
        reset_tr = sculpt_method("sculpt.M3eControls", "resetTransport")
        if reset_tr is not None:
            try:
                reset_tr.invoke(None)
            except Exception:
                pass
        set_strip = sculpt_method("sculpt.Bars", "setStripTopOffset")
        if set_strip is not None:
            try:
                set_strip.invoke(None, JFloat(0.0))
            except Exception:
                pass
        if not disposing:
            notices.dismiss_snackbar(self, immediate=True)

    def refresh_m3e(self):
        """Applies live Material 3 Expressive setting changes immediately across player, lyrics, dock, and tabs."""
        if self.context is None or self.layout is None:
            return
        colors = self.plugin.sheet_fields.get(self.sheet, "colors")
        m3e.apply_java(self.plugin, force=True)
        self.plugin.invalidate_visual_cache()
        if not self.borrows():
            if self.mini is not None:
                self.mini.sync_m3e()
            if self.effects is not None:
                try:
                    self.effects.sync_m3e(colors=colors, force=True)
                except Exception:
                    pass
            return
        try:
            if self._is_m3e():
                self.style.m3e_sync_config(colors=colors, force=True)
        except Exception as e:
            self.plugin.report("m3e sync_config", e)
        self._enforce_m3e_glow_cut()
        self.apply_wave()
        self.apply_play(colors)
        if self.mini is not None:
            self.mini.sync_m3e()
            if colors is not None:
                self.mini.colors(colors)
        if self.m3e_lyrics is not None:
            self.m3e_lyrics.on_config()
            if colors is not None:
                self.m3e_lyrics.on_colors(colors)
        if self.effects is not None:
            try:
                self.effects.sync_m3e(colors=colors, force=True)
            except Exception:
                pass
        self._sync_m3e_carousel(colors)
        self._tints.clear()
        self._tab_label_colors.clear()
        self.labels_slot = None
        self._m3e_dock_style_cache = None
        self._m3e_dock_bg_cache = None
        if colors is not None:
            self.paint_tabs(colors)
            notices.recolor_snackbar(self, colors)
        if self.queue_screen is not None:
            if colors is not None:
                self.queue_screen.set_colors(colors)
            if self.queue_screen.visible:
                self.queue_screen.refresh_soon()
        for _, stack in self.stacks():
            if stack is None:
                continue
            for screen in list(getattr(stack, "stack", ())):
                fn = getattr(screen, "refresh_m3e", None)
                if fn is not None:
                    try:
                        fn()
                    except Exception as e:
                        self.plugin.report("m3e tab refresh", e)
            if stack.visible and colors is not None:
                stack.apply_colors()
        frame = getattr(self.plugin, "frame", None)
        if frame is not None:
            frame.push()
        self.layout.requestLayout()
        self.layout.invalidate()
        if self.coverView is not None:
            self.coverView.invalidate()
        notices.reposition_snackbar(self)
