# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Material 3 Expressive Lyrics Screen, Auto-Immersive Mode, Horizontal Track Swipes,
and Instrumental Track View (ROADMAP Stage 2B / Stage 3).

Self-contained overlay controller attached by Player only while the lyrics screen is Material 3's (Parts.screen).
Uses FrameLayout.LayoutParams exclusively inside PlayerLayout, INVISIBLE (4) for hidden
views, zero borders/outlines, tonal colors from m3e.tonal_palette(colors), and Java DEX
springs (sculpt.LyricsFx / sculpt.M3eShapes / sculpt.M3eControls) with zero Python
callbacks per animation frame."""

import time

from android_utils import OnClickListener
from java import cast, dynamic_proxy, jarray, jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from . import m3e
from .common import (
    MEDIA_CONTROLLER,
    MODE_PLAYER,
    PANEL_ACTIVE,
    _dp,
    _log,
    profile_order,
    sculpt_method,
)
from .i18n import tr
from .music import local_path

DELAY_CYCLE = (2, 4, 6, 8, 12)
STATE_LOADING = 2  # LyricsView.STATE_LOADING
STATE_READY = 3  # LyricsView.STATE_READY
WAKE_TAP_MS = 700
SWIPE_RATIO = 1.4  # horizontal lock: abs(dx) > touchSlop and abs(dx) > abs(dy) * 1.4
SWIPE_MIN_DP = 64.0
SWIPE_COMMIT_SHARE = 0.22
SWIPE_FLING_DP_S = 900.0
DRAG_TAG = "succubus_drag"  # tells TabPager / Backdrop.hitScan not to steal horizontal drags

_proxies = {}
_state_constants = {}


def _run_proxy(action):
    cls = _proxies.get("run")
    if cls is None:
        class _Run(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, fn):
                super().__init__()
                self.fn = fn

            def run(self):
                fn = self.fn
                if fn is not None:
                    fn()
        cls = _proxies["run"] = _Run
    return cls(action)


def _touch_proxy(action):
    cls = _proxies.get("touch")
    if cls is None:
        class _Touch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
            def __init__(self, fn):
                super().__init__()
                self.fn = fn

            def onTouch(self, view, event):
                fn = self.fn
                if fn is not None:
                    return bool(fn(view, event))
                return False
        cls = _proxies["touch"] = _Touch
    return cls(action)


def _signed(argb):
    value = int(argb) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def _blend_rgb(bg, fg, ratio):
    t = max(0.0, min(1.0, float(ratio)))
    v0 = int(bg) & 0xFFFFFFFF
    v1 = int(fg) & 0xFFFFFFFF
    r = int(round(((v0 >> 16) & 255) + (((v1 >> 16) & 255) - ((v0 >> 16) & 255)) * t))
    g = int(round(((v0 >> 8) & 255) + (((v1 >> 8) & 255) - ((v0 >> 8) & 255)) * t))
    b = int(round((v0 & 255) + ((v1 & 255) - (v0 & 255)) * t))
    return _signed(0xFF000000 | (r << 16) | (g << 8) | b)


def _format_clock(ms):
    sec = max(0, int(ms) // 1000)
    if sec >= 3600:
        return "%d:%02d:%02d" % (sec // 3600, (sec // 60) % 60, sec % 60)
    return "%d:%02d" % (sec // 60, sec % 60)


def _bold_typeface():
    try:
        return jclass("org.telegram.messenger.AndroidUtilities").bold()
    except Exception:
        return jclass("android.graphics.Typeface").DEFAULT_BOLD


def _solid_drawable(color, radius_dp=0.0):
    drawable = jclass("android.graphics.drawable.GradientDrawable")()
    drawable.setShape(0)
    drawable.setStroke(0, 0)
    drawable.setColor(_signed(color))
    if radius_dp > 0.0:
        drawable.setCornerRadius(float(_dp(radius_dp)))
    return drawable


def _vector_icon(kind, size_dp=20.0):
    """Crisp client-independent vector ShapeDrawable on a 24x24 grid (works identically on 13.1.1 and 13.2.2)."""
    Path = jclass("android.graphics.Path")
    Direction = jclass("android.graphics.Path$Direction")
    Paint = jclass("android.graphics.Paint")
    path = Path()
    filled = False
    stroke = 2.0

    if kind == "chevron_down":
        path.moveTo(6.5, 9.5)
        path.lineTo(12.0, 15.0)
        path.lineTo(17.5, 9.5)
    elif kind == "chevron_left":
        path.moveTo(14.5, 6.5)
        path.lineTo(9.0, 12.0)
        path.lineTo(14.5, 17.5)
    elif kind == "chevron_right":
        path.moveTo(9.5, 6.5)
        path.lineTo(15.0, 12.0)
        path.lineTo(9.5, 17.5)
    elif kind == "more_vert":
        filled = True
        for cy in (6.0, 12.0, 18.0):
            path.addCircle(12.0, cy, 1.85, Direction.CW)
    elif kind == "immersive":
        # Four open corners representing fullscreen immersive mode
        path.moveTo(5.0, 9.5)
        path.lineTo(5.0, 5.0)
        path.lineTo(9.5, 5.0)
        path.moveTo(14.5, 5.0)
        path.lineTo(19.0, 5.0)
        path.lineTo(19.0, 9.5)
        path.moveTo(19.0, 14.5)
        path.lineTo(19.0, 19.0)
        path.lineTo(14.5, 19.0)
        path.moveTo(9.5, 19.0)
        path.lineTo(5.0, 19.0)
        path.lineTo(5.0, 14.5)
    elif kind == "timer":
        path.moveTo(9.5, 3.0)
        path.lineTo(14.5, 3.0)
        path.addCircle(12.0, 13.0, 7.5, Direction.CW)
        path.moveTo(12.0, 13.0)
        path.lineTo(12.0, 8.8)
        path.moveTo(17.4, 7.6)
        path.lineTo(19.2, 5.8)
    elif kind == "align_center":
        path.moveTo(4.0, 6.0)
        path.lineTo(20.0, 6.0)
        path.moveTo(7.0, 10.0)
        path.lineTo(17.0, 10.0)
        path.moveTo(4.0, 14.0)
        path.lineTo(20.0, 14.0)
        path.moveTo(7.0, 18.0)
        path.lineTo(17.0, 18.0)
    elif kind == "blur":
        path.moveTo(2.5, 12.0)
        path.quadTo(12.0, 4.0, 21.5, 12.0)
        path.quadTo(12.0, 20.0, 2.5, 12.0)
        path.addCircle(12.0, 12.0, 2.8, Direction.CW)
    elif kind == "fullscreen":
        # Diagonal expand arrows representing full-screen LyricFy viewer
        path.moveTo(14.0, 5.0)
        path.lineTo(19.0, 5.0)
        path.lineTo(19.0, 10.0)
        path.moveTo(19.0, 5.0)
        path.lineTo(13.5, 10.5)
        path.moveTo(10.0, 19.0)
        path.lineTo(5.0, 19.0)
        path.lineTo(5.0, 14.0)
        path.moveTo(5.0, 19.0)
        path.lineTo(10.5, 13.5)
    elif kind == "info":
        path.addCircle(12.0, 12.0, 8.5, Direction.CW)
        path.moveTo(12.0, 11.2)
        path.lineTo(12.0, 16.2)
        path.moveTo(12.0, 8.0)
        path.lineTo(12.0, 8.2)

    shape = jclass("android.graphics.drawable.ShapeDrawable")(
        jclass("android.graphics.drawable.shapes.PathShape")(path, 24.0, 24.0)
    )
    paint = shape.getPaint()
    paint.setAntiAlias(True)
    paint.setColor(jint(-1))
    if filled:
        paint.setStyle(Paint.Style.FILL)
    else:
        paint.setStyle(Paint.Style.STROKE)
        paint.setStrokeWidth(stroke)
        paint.setStrokeCap(Paint.Cap.ROUND)
        paint.setStrokeJoin(Paint.Join.ROUND)
    px = max(1, _dp(size_dp))
    shape.setIntrinsicWidth(px)
    shape.setIntrinsicHeight(px)
    return shape


def _read_lyrics_state_constants(view):
    """Reflects static STATE_* constants from LyricsView once (safe across 13.1.1 and 13.2.2)."""
    if view is None:
        return {}
    cls_name = str(view.getClass().getName())
    cached = _state_constants.get(cls_name)
    if cached is not None:
        return cached
    found = {}
    try:
        for field in view.getClass().getDeclaredFields():
            name = str(field.getName())
            if name.startswith("STATE_"):
                try:
                    field.setAccessible(True)
                    found[name] = int(field.getInt(None))
                except Exception:
                    pass
    except Exception:
        pass
    _state_constants[cls_name] = found
    return found


class M3eLyricsController:
    """Dedicated Material 3 Expressive lyrics overlay, auto-immersive controller,
    horizontal track swipe switcher, and instrumental track screen."""

    def __init__(self):
        self.player = None
        self.plugin = None
        self.context = None
        self.attached = False
        self.disposed = False

        # External callbacks supplied by player.py
        self.on_immersive_chrome = None
        self.on_close_lyrics = None
        self.on_open_info = None

        # View hierarchy (root is attached to PlayerLayout with FrameLayout.LayoutParams ONLY)
        self.root = None
        self.swipe_guard = None
        self.top_bar = None
        self.close_btn = None
        self.title_view = None
        self.time_view = None
        self.menu_btn = None
        self.progress_wrap = None
        self._progress_java = False
        self._fb_track = None
        self._fb_fill = None
        self.menu_scrim = None
        self.menu_card = None
        self._menu_bg = None
        self._menu_rows = {}  # key -> (row, icon_view, label_view, badge_view, badge_bg)
        self.pill_prev = None
        self.pill_prev_icon = None
        self.pill_prev_text = None
        self.pill_prev_bg = None
        self.pill_next = None
        self.pill_next_icon = None
        self.pill_next_text = None
        self.pill_next_bg = None

        # Instrumental track screen views
        self.inst_box = None
        self.inst_holder = None
        self.inst_title = None
        self.inst_sub = None
        self.inst_passport = None
        self.inst_passport_bg = None
        self.inst_btn = None

        # State
        self.open_now = False
        self.mode_progress = 0.0
        self.menu_open = False
        self._immersive_hidden = False
        self._inst_visible = False
        self._playing = False
        self._last_pos_ms = 0
        self._last_dur_ms = 0
        self._last_clock_key = None
        self._last_colors_key = None
        self._palette = None
        self._cover_glow = False
        self._inst_state_sent = None
        self._bounds = None  # (w, h, landscape, p138)
        self._progress_dragging = False
        self._fallback_frac = 0.0
        self._neighbors_key = None
        self._neighbors = (None, None)  # (prev_title_or_None, next_title_or_None)

        # Horizontal swipe & wake-tap touch tracking
        self.slop = 24
        self.density = 1.0
        self._where = None
        self._waking = None  # (x, y, time_ms)
        self._swipe_start = None  # (x, y, time_ms)
        self._swipe_axis = None  # None, "x", "y"
        self._swipe_active = False
        self._swipe_last = (0.0, 0.0)
        self._swipe_vel = 0.0
        self._swipe_pull = 0.0
        self._last_swipe_target = None
        self._strip_top_sent = None
        self._strip_base_sent = None
        self._empty_hidden = None  # the client's "no lyrics" view, unseen under the instrumental screen
        self.strip_top_px = 0.0
        self._styled_controls = {}
        self._styled_control_state = {}
        self._immersive_changed_at = 0.0
        self._last_m3e_align = None

        # Reusable timer / callbacks (cleared in release())
        self.handler = None
        self._imm_timer = None
        self._live_run = None
        self._done_run = None
        self._menu_closed_run = None
        self._clickable_views = []
        self._src_in = None

    # =========================================================================
    # Public Lifecycle API (for sculpt/player.py)
    # =========================================================================

    def attach(self, player, on_immersive_chrome=None, on_close_lyrics=None, on_open_info=None):
        """Builds and attaches the M3E lyrics overlay to player.layout (FrameLayout.LayoutParams ONLY)."""
        if self.attached:
            self.release()
        self.player = player
        self.plugin = player.plugin
        self.context = player.context
        self.on_immersive_chrome = on_immersive_chrome
        self.on_close_lyrics = on_close_lyrics
        self.on_open_info = on_open_info
        self.disposed = False

        metrics = self.context.getResources().getDisplayMetrics()
        self.density = float(metrics.density)
        self.slop = int(jclass("android.view.ViewConfiguration").get(self.context).getScaledTouchSlop())
        self._where = jarray(jint)(2)
        self._src_in = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        self.handler = jclass("android.os.Handler")(jclass("android.os.Looper").getMainLooper())
        self._imm_timer = _run_proxy(self._on_immersive_timeout)

        self._build_views()
        self.attached = True
        player.m3e_lyrics = self

        if getattr(player, "immersive", None) is not None:
            player.immersive.set_m3e_controller(self)
            player.immersive.suppress_native(self.is_active())

        # Preserve pre-existing user centering preference if m3e_lyrics_align was never explicitly saved
        try:
            from .styles import theme_get
            if m3e.theme() is None and self.plugin.get_setting("m3e_lyrics_align", None) is None:
                if int(theme_get(self.plugin, "lyrics_align", 0)) == 1:
                    self.plugin.set_setting("m3e_lyrics_align", m3e.ALIGN_CENTER)
            self._last_m3e_align = int(m3e.get(self.plugin, "m3e_lyrics_align"))
        except Exception:
            self._last_m3e_align = None

        self.on_config()
        try:
            colors = self.plugin.sheet_fields.get(player.sheet, "colors")
            if colors is not None:
                self.on_colors(colors)
        except Exception:
            pass
        self.on_song()
        if hasattr(player, "_raise_m3e_dock_chrome"):
            try:
                player._raise_m3e_dock_chrome()
            except Exception:
                pass

        w = int(player.layout.getWidth() or 0)
        h = int(player.layout.getHeight() or 0)
        if w > 0 and h > 0:
            self.layout_bounds(w, h, bool(getattr(player, "landscape", False)), self._is_p138())
        return self

    def is_active(self):
        """True when attached, not disposed, and the design or the theme has Material 3's lyrics screen."""
        return self.attached and not self.disposed and m3e.has(self.plugin, "screen")

    def set_mode(self, progress, open_now):
        """Updates overlay visibility, mode transition transform, and auto-immersive lifecycle."""
        if not self.attached or self.disposed or self.root is None:
            return
        p = max(0.0, min(1.0, float(progress)))
        was_open = self.open_now
        self.mode_progress = p

        if not self.is_active():
            self.open_now = False
            self._hide_all_immediate()
            return

        is_open = bool(open_now) and p > 0.01
        self.open_now = is_open

        if p <= 0.005 and not open_now:
            self._hide_all_immediate()
            return

        if self.root.getVisibility() != 0:
            self.root.setVisibility(0)
        self.root.setAlpha(float(p))
        if p >= 0.995:
            self.root.setScaleX(1.0)
            self.root.setScaleY(1.0)
            self.root.setTranslationY(0.0)
        else:
            sc = 0.95 + 0.05 * p
            self.root.setScaleX(float(sc))
            self.root.setScaleY(float(sc))
            self.root.setTranslationY(float(_dp(36.0) * (1.0 - p)))

        if self.swipe_guard is not None:
            want_guard = 0 if (is_open and p >= 0.5) else 4
            if self.swipe_guard.getVisibility() != want_guard:
                self.swipe_guard.setVisibility(want_guard)

        if is_open and not was_open:
            if hasattr(self.player, "_raise_m3e_dock_chrome"):
                try:
                    self.player._raise_m3e_dock_chrome()
                except Exception:
                    pass
            self._sync_align_to_pane(force=True)
            self._sync_fullscreen_menu_row()
            self._refresh_neighbors(force=True)
            self._refresh_instrumental(pop=True)
            self._sync_progress_from_controller()
            effects = getattr(self.player, "effects", None)
            if effects is not None:
                effects.sync_m3e(force=True)
                effects.align()
                if getattr(effects, "full", None) is not None:
                    try:
                        effects.full.setVisibility(8)
                    except Exception:
                        pass
            self._sync_strip_top_offset()
            self._style_m3e_lyrics_controls(force=True)
            self._schedule_immersive()
        elif not is_open and was_open:
            self._cancel_immersive()
            self._set_immersive_hidden(False)
            self.toggle_menu(False)
            self._sync_instrumental_anim(playing=False)
            self._reset_swipe_transforms()

    def on_colors(self, colors):
        """Applies M3E tonal surface palette derived strictly from real cover pixels."""
        if not self.attached or self.disposed or colors is None:
            return
        pal = m3e.tonal_palette(colors, area="controls")
        self._palette = pal
        glow = bool(m3e.get(self.plugin, "m3e_cover_glow"))
        self._cover_glow = glow
        key = (
            pal["surface"],
            pal["surface_high"],
            pal["surface_highest"],
            pal["primary"],
            pal["primary_container"],
            pal["on_primary_container"],
            pal["secondary_container"],
            pal["on_secondary_container"],
            pal["on_surface"],
            pal["on_surface_var"],
            glow,
            self.menu_open,
        )
        if key == self._last_colors_key:
            return
        self._last_colors_key = key

        on_surf = _signed(pal["on_surface"])
        on_surf_var = _signed(pal["on_surface_var"])
        primary = _signed(pal["primary"])
        surf_high = _signed(pal["surface_high"])
        surf_highest = _signed(pal["surface_highest"])
        sec_c = _signed(pal["secondary_container"])
        on_sec_c = _signed(pal["on_secondary_container"])
        prim_c = _signed(pal["primary_container"])

        if self.title_view is not None:
            self.title_view.setTextColor(on_surf)
        if self.time_view is not None:
            self.time_view.setTextColor(on_surf_var)
        if self.close_btn is not None:
            self.close_btn.setColorFilter(jint(on_surf), self._src_in)
            self._set_press_morph(self.close_btn, 0, surf_high, False)
        if self.menu_btn is not None:
            self._paint_menu_button()

        # Thin interactive progress bar colors
        if self._progress_java:
            fn = sculpt_method("sculpt.LyricsFx", "setM3eProgressColors")
            if fn is not None and self.progress_wrap is not None:
                try:
                    fn.invoke(None, self.progress_wrap, JInteger(primary), JInteger(surf_highest))
                except Exception:
                    pass
        else:
            if self._fb_track is not None:
                self._fb_track.setColor(surf_highest)
            if self._fb_fill is not None:
                self._fb_fill.setColor(primary)

        # Context menu colors (strictly opaque surface_high, zero borders/outlines)
        if self._menu_bg is not None:
            self._menu_bg.setColor(_signed(0xFF000000 | (int(pal["surface_high"]) & 0x00FFFFFF)))
        for row, icon_v, label_v, _, _ in self._menu_rows.values():
            label_v.setTextColor(on_surf)
            icon_v.setColorFilter(jint(on_surf_var), self._src_in)
            self._set_press_morph(row, 0, surf_highest, False)
        self._sync_menu_badges()
        self._style_m3e_lyrics_controls(force=True)

        # Horizontal swipe preview pills (secondary_container / on_secondary_container)
        for pill_bg, icon_v, text_v in (
            (self.pill_prev_bg, self.pill_prev_icon, self.pill_prev_text),
            (self.pill_next_bg, self.pill_next_icon, self.pill_next_text),
        ):
            if pill_bg is not None:
                pill_bg.setColor(sec_c)
            if icon_v is not None:
                icon_v.setColorFilter(jint(on_sec_c), self._src_in)
            if text_v is not None:
                text_v.setTextColor(on_sec_c)

        # Instrumental track screen colors
        self._paint_instrumental_bg(pal, glow)
        if self.inst_title is not None:
            self.inst_title.setTextColor(on_surf)
        if self.inst_sub is not None:
            self.inst_sub.setTextColor(on_surf_var)
        if self.inst_passport_bg is not None:
            self.inst_passport_bg.setColor(surf_high)
        if self.inst_passport is not None:
            self.inst_passport.setTextColor(on_surf_var)
        if self.inst_btn is not None:
            self.inst_btn.setTextColor(on_sec_c)
            self._set_press_morph(self.inst_btn, sec_c, sec_c, False)
        if self.inst_holder is not None:
            fn = sculpt_method("sculpt.M3eShapes", "setInstrumentalColors")
            if fn is not None:
                try:
                    fn.invoke(None, self.inst_holder, JInteger(primary), JInteger(sec_c), JInteger(prim_c))
                except Exception:
                    pass

        effects = getattr(self.player, "effects", None)
        if effects is not None and self.is_active():
            try:
                effects.sync_m3e(colors=colors)
            except Exception:
                pass

    def on_song(self):
        """Updates track passport pill, prev/next swipe labels, progress, and instrumental state on song change."""
        if not self.attached or self.disposed:
            return
        self._neighbors_key = None
        self._last_clock_key = None
        if self.open_now and self.is_active():  # unseen words would lay out the whole player as a swiped cover lands
            self._update_passport_pill()
            self._refresh_neighbors(force=True)
            self._refresh_instrumental(pop=False)
            self._sync_progress_from_controller()
            self._style_m3e_lyrics_controls(force=True)

    def on_progress(self, pos_ms, dur_ms, playing):
        """Updates top bar tabular timer, thin progress bar, and instrumental breathing state."""
        if not self.attached or self.disposed:
            return
        pos = max(0, int(pos_ms or 0))
        dur = max(0, int(dur_ms or 0))
        is_playing = bool(playing)
        self._last_pos_ms = pos
        self._last_dur_ms = dur
        self._playing = is_playing

        if not self._progress_dragging:
            frac = max(0.0, min(1.0, float(pos) / float(dur))) if dur > 0 else 0.0
            self._set_progress_bar(frac)
            self._set_clock_text(pos, dur)

        if self._inst_visible and self.open_now and self.is_active():
            self._sync_instrumental_anim(playing=is_playing)

    def on_config(self):
        """Applies live M3E setting changes (design switch, blur, align, size, auto-immersive, inst style)."""
        if not self.attached or self.disposed:
            return
        active = self.is_active()
        m3e.apply_java(self.plugin)

        if getattr(self.player, "immersive", None) is not None:
            self.player.immersive.suppress_native(active)

        effects = getattr(self.player, "effects", None)
        if effects is not None:
            try:
                effects.sync_m3e(force=True)
                effects.align()
            except Exception as e:
                _log("m3e lyrics config sync: %s" % e)

        if not active:
            self.open_now = False
            self._hide_all_immediate()
            return

        cur_align = int(m3e.get(self.plugin, "m3e_lyrics_align"))
        if cur_align != self._last_m3e_align:
            self._last_m3e_align = cur_align
            self._sync_align_to_pane(force=True)

        self._sync_fullscreen_menu_row()
        self._sync_menu_badges()
        glow = bool(m3e.get(self.plugin, "m3e_cover_glow"))
        if glow != self._cover_glow and self._palette is not None:
            self._cover_glow = glow
            self._paint_instrumental_bg(self._palette, glow)

        if self._inst_visible and self.open_now:
            self._sync_instrumental_anim(playing=self._playing)

        if not bool(m3e.get(self.plugin, "m3e_lyrics_immersive")):
            self._cancel_immersive()
            self._set_immersive_hidden(False)
        elif self.open_now:
            self._schedule_immersive()

        if self.open_now:
            self._sync_strip_top_offset()
            self._style_m3e_lyrics_controls(force=True)
            self._refresh_lyrics_focus()

    def wake_chrome(self):
        """Reveals hidden auto-immersive chrome and resets the inactivity hide timer."""
        if not self.attached or self.disposed:
            return
        if not self.open_now or not self.is_active():
            self._cancel_immersive()
            self._set_immersive_hidden(False)
            return
        if self._immersive_hidden:
            self._set_immersive_hidden(False)
        self._schedule_immersive()

    def is_immersive_hidden(self):
        """True while M3E auto-immersive mode currently hides chrome over lyrics."""
        return bool(self._immersive_hidden)

    def layout_bounds(self, w, h, landscape, p138):
        """Positions all overlay views strictly via FrameLayout.LayoutParams and measures/lays out root."""
        if not self.attached or self.disposed or self.root is None:
            return
        w = max(0, int(w))
        h = max(0, int(h))
        land = bool(landscape)
        no_player = bool(p138)
        self._bounds = (w, h, land, no_player)
        if w <= 0 or h <= 0:
            return

        safe_top = self._safe_top_inset()
        top_y = safe_top + _dp(12)
        if land:
            dock_side = getattr(self.player, "dock_side", "right")
            if no_player:
                left_pad, right_pad, bottom_pad = _dp(24), _dp(24), _dp(24)
            elif dock_side == "left":
                left_pad, right_pad, bottom_pad = _dp(124), _dp(24), _dp(24)
            elif dock_side == "bottom":
                left_pad, right_pad, bottom_pad = _dp(24), _dp(24), _dp(72)
            else:
                left_pad, right_pad, bottom_pad = _dp(24), _dp(124), _dp(24)
        else:
            left_pad = _dp(20)
            right_pad = _dp(20)
            bottom_pad = _dp(100) if no_player else _dp(164)

        bar_w = max(1, w - left_pad - right_pad)
        bar_h = _dp(48)
        prog_top = top_y + bar_h + _dp(4)
        prog_h = _dp(18)
        extra_top = 0
        try:
            from .styles import theme_get
            if (not self.plugin.power.cut_vis
                    and (bool(theme_get(self.plugin, "vis_top", True))
                         or bool(theme_get(self.plugin, "vis_bottom", True)))
                    and int(theme_get(self.plugin, "lyrics_vis", 0)) == 1):
                extra_top = _dp(38)
        except Exception:
            extra_top = 0
        body_top = prog_top + prog_h + _dp(6) + extra_top
        body_h = max(1, h - body_top - bottom_pad)
        pill_top = max(body_top, body_top + (body_h - _dp(40)) // 2)

        FLParams = jclass("android.widget.FrameLayout$LayoutParams")

        root_lp = self.root.getLayoutParams()
        if root_lp is None or int(root_lp.width) != w or int(root_lp.height) != h:
            self.root.setLayoutParams(FLParams(w, h))

        self._set_fl_params(self.top_bar, bar_w, bar_h, 51, left=left_pad, top=top_y)
        self._set_fl_params(
            self.progress_wrap,
            max(1, bar_w - _dp(8)),
            prog_h,
            51,
            left=left_pad + _dp(4),
            top=prog_top,
        )
        self._set_fl_params(self.swipe_guard, bar_w, max(1, h - body_top), 51, left=left_pad, top=body_top)
        self.inst_box.setPadding(_dp(16), _dp(16), _dp(16), _dp(16) + bottom_pad)
        self._set_fl_params(self.inst_box, bar_w, max(1, h - body_top), 51, left=left_pad, top=body_top)

        prev_left = left_pad if land else _dp(16)
        next_right = right_pad if (land and not no_player) else _dp(16)
        self._set_fl_params(self.pill_prev, -2, _dp(40), 51, left=prev_left, top=pill_top)
        self._set_fl_params(self.pill_next, -2, _dp(40), 53, right=next_right, top=pill_top)

        self._set_fl_params(self.menu_scrim, w, h, 51)
        menu_w = min(_dp(264), max(_dp(216), bar_w))
        self._set_fl_params(self.menu_card, menu_w, -2, 53, right=right_pad, top=top_y + bar_h + _dp(6))

        MeasureSpec = jclass("android.view.View$MeasureSpec")
        self.root.measure(
            MeasureSpec.makeMeasureSpec(w, MeasureSpec.EXACTLY),
            MeasureSpec.makeMeasureSpec(h, MeasureSpec.EXACTLY),
        )
        self.root.layout(0, 0, w, h)
        if self.open_now and self.is_active():
            self._sync_strip_top_offset()
            self._style_m3e_lyrics_controls()

    def release(self):
        """Detaches overlay, releases Java DEX spring views/animators, and clears all proxies."""
        if self.disposed and not self.attached:
            return
        self.disposed = True
        self.attached = False
        self.open_now = False
        self._cancel_immersive()
        if self._immersive_hidden:
            self._immersive_hidden = False
            if self.on_immersive_chrome is not None:
                try:
                    self.on_immersive_chrome(False)
                except Exception:
                    pass

        self._reset_swipe_transforms()
        self._clear_strip_top_offset()
        self._send_strip_base(0.0, 0.0)
        self._hide_client_empty(False)
        self._restore_lyrics_controls()

        if self._imm_timer is not None:
            self._imm_timer.fn = None
            self._imm_timer = None
        if self._live_run is not None:
            self._live_run.fn = None
            self._live_run = None
        if self._done_run is not None:
            self._done_run.fn = None
            self._done_run = None
        if self._menu_closed_run is not None:
            self._menu_closed_run.fn = None
            self._menu_closed_run = None

        for view in self._clickable_views:
            try:
                view.setOnClickListener(None)
                view.setOnTouchListener(None)
            except Exception:
                pass
        self._clickable_views = []

        # Release Java DEX views and spring animators
        self._invoke_release("sculpt.M3eShapes", "releaseInstrumental", self.inst_holder)
        self._invoke_release("sculpt.LyricsFx", "releaseM3eProgress", self.progress_wrap)
        self._invoke_release("sculpt.LyricsFx", "releaseM3eMenu", self.menu_card)
        self._invoke_release("sculpt.LyricsFx", "releaseM3eChrome", self.top_bar)
        self._invoke_release("sculpt.LyricsFx", "releaseM3eSwipe", self.inst_box)
        if self._last_swipe_target is not None:
            self._invoke_release("sculpt.LyricsFx", "releaseM3eSwipe", self._last_swipe_target)
            self._last_swipe_target = None
        if self.player is not None and getattr(self.player, "lyricsView", None) is not None:
            self._invoke_release("sculpt.LyricsFx", "releaseM3eSwipe", self.player.lyricsView)
        for v in [self.close_btn, self.menu_btn, self.inst_btn] + [r[0] for r in self._menu_rows.values()]:
            if v is not None:
                self._invoke_release("sculpt.M3eControls", "releasePressMorph", v)

        if self.player is not None:
            if getattr(self.player, "immersive", None) is not None:
                try:
                    self.player.immersive.set_m3e_controller(None)
                    self.player.immersive.suppress_native(False)
                except Exception:
                    pass
            if getattr(self.player, "m3e_lyrics", None) is self:
                self.player.m3e_lyrics = None
            if self.root is not None and getattr(self.player, "layout", None) is not None:
                try:
                    self.root.animate().cancel()
                    self.player.layout.removeView(self.root)
                except Exception:
                    pass

        self.root = None
        self.swipe_guard = None
        self.top_bar = None
        self.close_btn = None
        self.title_view = None
        self.time_view = None
        self.menu_btn = None
        self.progress_wrap = None
        self._fb_track = None
        self._fb_fill = None
        self.menu_scrim = None
        self.menu_card = None
        self._menu_bg = None
        self._menu_rows = {}
        self.pill_prev = None
        self.pill_prev_icon = None
        self.pill_prev_text = None
        self.pill_prev_bg = None
        self.pill_next = None
        self.pill_next_icon = None
        self.pill_next_text = None
        self.pill_next_bg = None
        self.inst_box = None
        self.inst_holder = None
        self.inst_title = None
        self.inst_sub = None
        self.inst_passport = None
        self.inst_passport_bg = None
        self.inst_btn = None
        self.on_immersive_chrome = None
        self.on_close_lyrics = None
        self.on_open_info = None
        self.player = None
        self.plugin = None
        self.context = None
        self.handler = None

    # =========================================================================
    # Coordination Hooks (from sculpt/immersive.py and sculpt/lyrics_fx.py)
    # =========================================================================

    def on_lyrics_state(self, view=None):
        """Called from LyricsEffects.state() / lyrics_set() to sync Instrumental vs Lyrics state."""
        if not self.attached or self.disposed or not self.is_active():
            return
        effects = getattr(self.player, "effects", None)
        if effects is not None and getattr(effects, "full", None) is not None:
            try:
                if effects.full.getVisibility() != 8:
                    effects.full.setVisibility(8)
            except Exception:
                pass
        self._refresh_instrumental(view=view)  # called twice a second: popping each time, the screen blinked
        self._sync_fullscreen_menu_row()
        if self.open_now:
            self._style_m3e_lyrics_controls(force=True)
            self._sync_strip_base()

    def handle_touch(self, event):
        """Intercepts sheet-level touches for Auto-Immersive wake and Horizontal Swipe Track Switching
        without breaking vertical lyrics scrolling or line seeking. True: the rest of this touch is wanted too."""
        self._touched(event)
        return self._waking is not None or self._swipe_start is not None or self._swipe_active

    def _touched(self, event):
        if not self.open_now or not self.is_active() or self.root is None:
            return
        if getattr(self.player, "active_tab", PANEL_ACTIVE) != PANEL_ACTIVE:
            return
        if self.menu_open:
            return  # menu_scrim and menu_card own touches while context menu is open

        action = int(event.getActionMasked())
        x = float(event.getRawX())
        y = float(event.getRawY())
        t_ms = int(event.getEventTime())

        if action == 0:  # ACTION_DOWN
            self._waking = None
            self._swipe_start = None
            self._swipe_axis = None
            self._swipe_active = False
            self._swipe_pull = 0.0
            self._swipe_vel = 0.0

            if self._immersive_hidden:
                hit_top_chrome = self._in_view(self.top_bar, x, y) or self._in_view(self.progress_wrap, x, y)
                self._waking = (x, y, t_ms)
                self.wake_chrome()
                if hit_top_chrome:
                    # Wake chrome without triggering hidden progress seek or top bar buttons on ACTION_DOWN
                    event.setAction(3)
                    return
            else:
                if not self._in_view(self.top_bar, x, y) and not self._in_view(self.progress_wrap, x, y):
                    self._schedule_immersive()

            # Start horizontal swipe detection only inside the lyrics body (not top bar, seek bar, or controls)
            if (
                self._in_lyrics_body(x, y)
                and not self._in_view(self.inst_btn, x, y)
                and not self._in_any_lyrics_control(x, y)
            ):
                self._swipe_start = (x, y, t_ms)
                self._swipe_last = (x, time.monotonic())
            return

        if action == 2:  # ACTION_MOVE
            if self._waking is not None:
                wx, wy, _ = self._waking
                if abs(x - wx) > self.slop or abs(y - wy) > self.slop:
                    self._waking = None  # finger moved into a scroll or swipe
                    self._schedule_immersive()

            if self._swipe_start is None:
                return

            x0, y0, _ = self._swipe_start
            dx = x - x0
            dy = y - y0

            if self._swipe_axis is None:
                if abs(dx) > self.slop and abs(dx) > abs(dy) * SWIPE_RATIO:
                    self._swipe_axis = "x"
                    self._swipe_active = True
                    self._waking = None
                    self._cancel_immersive()
                    self._refresh_neighbors(force=False)
                elif abs(dy) > self.slop:
                    self._swipe_axis = "y"
                    self._swipe_start = None
                    self.wake_chrome()  # vertical lyrics scroll wakes/resets auto-immersive
                    return
                else:
                    return

            if self._swipe_axis == "x":
                now = time.monotonic()
                lx, lt = self._swipe_last
                dt = now - lt
                if dt > 0.004:
                    self._swipe_vel = 0.6 * self._swipe_vel + 0.4 * (x - lx) / dt
                    self._swipe_last = (x, now)
                event.setAction(3)  # ACTION_CANCEL stops LyricsView from scrolling/tapping during horizontal swipe
                self._update_swipe_drag(dx)
            return

        if action in (1, 3, 5):  # UP, CANCEL, POINTER_DOWN
            if self._swipe_active:
                cancelled = action != 1
                dx = (x - self._swipe_start[0]) if self._swipe_start is not None else 0.0
                event.setAction(3)  # never trigger a lyric line seek on swipe release
                self._finish_swipe(dx, cancelled)
                return

            self._swipe_start = None
            self._swipe_axis = None
            if self._waking is not None:
                _, _, t0 = self._waking
                self._waking = None
                if action == 1 and (t_ms - t0) < WAKE_TAP_MS:
                    # First tap while auto-immersive chrome was hidden wakes chrome without seeking!
                    event.setAction(3)

    # =========================================================================
    # View Hierarchy Construction
    # =========================================================================

    def _build_views(self):
        ctx = self.context
        FrameLayout = jclass("android.widget.FrameLayout")
        LinearLayout = jclass("android.widget.LinearLayout")
        ImageView = jclass("android.widget.ImageView")
        TextView = jclass("android.widget.TextView")
        View = jclass("android.view.View")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")
        ScaleType = jclass("android.widget.ImageView$ScaleType")
        FLParams = jclass("android.widget.FrameLayout$LayoutParams")
        LLParams = jclass("android.widget.LinearLayout$LayoutParams")
        bold = _bold_typeface()

        root = FrameLayout(ctx)
        root.setClipChildren(False)
        root.setClipToPadding(False)
        root.setVisibility(4)  # INVISIBLE until lyrics open
        self.root = root

        # 1. Non-clickable horizontal-swipe guard tag over lyrics body (prevents TabPager stealing drags)
        guard = View(ctx)
        guard.setTag(DRAG_TAG)
        guard.setClickable(False)
        guard.setFocusable(False)
        guard.setBackground(None)
        guard.setAlpha(1.0)
        guard.setVisibility(4)
        root.addView(guard, FLParams(-1, -1))
        self.swipe_guard = guard

        # 2. Instrumental Track View (shown only when track has no lyrics / is instrumental)
        inst_box = LinearLayout(ctx)
        inst_box.setOrientation(1)  # VERTICAL
        inst_box.setGravity(17)  # CENTER
        inst_box.setPadding(_dp(16), _dp(16), _dp(16), _dp(16))
        inst_box.setTag(DRAG_TAG)
        inst_box.setVisibility(4)
        root.addView(inst_box, FLParams(-1, -1))
        self.inst_box = inst_box

        inst_holder = FrameLayout(ctx)
        holder_lp = LLParams(_dp(144), _dp(144))
        holder_lp.gravity = 1  # CENTER_HORIZONTAL
        inst_box.addView(inst_holder, holder_lp)
        self.inst_holder = inst_holder
        self._attach_instrumental_view()

        inst_title = TextView(ctx)
        inst_title.setText(tr("Инструментал"))
        inst_title.setTextSize(2, 22.0)
        inst_title.setTypeface(bold)
        inst_title.setGravity(17)
        title_lp = LLParams(-2, -2)
        title_lp.gravity = 1
        title_lp.topMargin = _dp(14)
        inst_box.addView(inst_title, title_lp)
        self.inst_title = inst_title

        inst_sub = TextView(ctx)
        inst_sub.setText(tr("Текст для этого трека не найден"))
        inst_sub.setTextSize(2, 14.0)
        inst_sub.setGravity(17)
        inst_sub.setMaxWidth(_dp(260))
        inst_sub.setLineSpacing(0.0, 1.35)
        sub_lp = LLParams(-2, -2)
        sub_lp.gravity = 1
        sub_lp.topMargin = _dp(8)
        inst_box.addView(inst_sub, sub_lp)
        self.inst_sub = inst_sub

        inst_passport = TextView(ctx)
        inst_passport.setTextSize(2, 12.0)
        inst_passport.setSingleLine(True)
        inst_passport.setEllipsize(TruncateAt.END)
        inst_passport.setGravity(17)
        inst_passport.setPadding(_dp(12), 0, _dp(12), 0)
        self._set_tabular_nums(inst_passport)
        self.inst_passport_bg = _solid_drawable(0xFF2A2A2A, 14.0)
        inst_passport.setBackground(self.inst_passport_bg)
        inst_passport.setVisibility(4)
        pass_lp = LLParams(-2, _dp(28))
        pass_lp.gravity = 1
        pass_lp.topMargin = _dp(14)
        inst_box.addView(inst_passport, pass_lp)
        self.inst_passport = inst_passport

        inst_btn = TextView(ctx)
        inst_btn.setText(tr("К обложке"))
        inst_btn.setTextSize(2, 14.0)
        inst_btn.setTypeface(bold)
        inst_btn.setSingleLine(True)
        inst_btn.setGravity(17)
        inst_btn.setPadding(_dp(22), 0, _dp(22), 0)
        inst_btn.setClickable(True)
        inst_btn.setOnClickListener(OnClickListener(lambda _: self._close_lyrics()))
        self._clickable_views.append(inst_btn)
        self._attach_press_morph(inst_btn, 22, 14, 22, 0xFF3A3A3A, 0xFF3A3A3A, False)
        btn_lp = LLParams(-2, _dp(44))
        btn_lp.gravity = 1
        btn_lp.topMargin = _dp(18)
        inst_box.addView(inst_btn, btn_lp)
        self.inst_btn = inst_btn

        # 3. Horizontal Swipe Floating Track Preview Pills (prev & next)
        self.pill_prev, self.pill_prev_bg, self.pill_prev_icon, self.pill_prev_text = self._make_swipe_pill(True)
        root.addView(self.pill_prev, FLParams(-2, _dp(40), 51))
        self.pill_next, self.pill_next_bg, self.pill_next_icon, self.pill_next_text = self._make_swipe_pill(False)
        root.addView(self.pill_next, FLParams(-2, _dp(40), 53))

        # 4. Top Bar: collapse chevron | center label + live tabular timer | menu button
        top_bar = LinearLayout(ctx)
        top_bar.setOrientation(0)  # HORIZONTAL
        top_bar.setGravity(16)  # CENTER_VERTICAL
        top_bar.setClipChildren(False)
        top_bar.setClipToPadding(False)
        root.addView(top_bar, FLParams(-1, _dp(48), 51))
        self.top_bar = top_bar

        close_btn = ImageView(ctx)
        close_btn.setScaleType(ScaleType.CENTER)
        close_btn.setImageDrawable(_vector_icon("chevron_down", 22.0))
        close_btn.setContentDescription(tr("К обложке"))
        close_btn.setClickable(True)
        close_btn.setOnClickListener(OnClickListener(lambda _: self._close_lyrics()))
        self._clickable_views.append(close_btn)
        self._attach_press_morph(close_btn, 20, 12, 20, 0, 0x22FFFFFF, False)
        top_bar.addView(close_btn, LLParams(_dp(40), _dp(40)))
        self.close_btn = close_btn

        center_col = LinearLayout(ctx)
        center_col.setOrientation(1)
        center_col.setGravity(17)
        center_col.setClipChildren(False)
        center_col.setClipToPadding(False)
        center_lp = LLParams(0, -2, 1.0)
        center_lp.leftMargin = _dp(12)
        center_lp.rightMargin = _dp(12)
        top_bar.addView(center_col, center_lp)

        title_v = TextView(ctx)
        title_v.setText(tr("Текст песни"))
        title_v.setTextSize(2, 14.0)
        title_v.setTypeface(bold)
        title_v.setIncludeFontPadding(False)
        title_v.setSingleLine(True)
        title_v.setEllipsize(TruncateAt.END)
        title_v.setGravity(17)
        center_col.addView(title_v, LLParams(-1, -2))
        self.title_view = title_v

        time_v = TextView(ctx)
        time_v.setText("0:00 / 0:00")
        time_v.setTextSize(2, 11.5)
        time_v.setIncludeFontPadding(False)
        time_v.setSingleLine(True)
        time_v.setGravity(17)
        self._set_tabular_nums(time_v)
        time_lp = LLParams(-1, -2)
        time_lp.topMargin = _dp(2)
        center_col.addView(time_v, time_lp)
        self.time_view = time_v

        menu_btn = ImageView(ctx)
        menu_btn.setScaleType(ScaleType.CENTER)
        menu_btn.setImageDrawable(_vector_icon("more_vert", 20.0))
        menu_btn.setContentDescription(tr("Меню текста"))
        menu_btn.setClickable(True)
        menu_btn.setOnClickListener(OnClickListener(lambda _: self.toggle_menu()))
        self._clickable_views.append(menu_btn)
        self._attach_press_morph(menu_btn, 20, 12, 14, 0, 0xFF3A3A3A, False)
        top_bar.addView(menu_btn, LLParams(_dp(40), _dp(40)))
        self.menu_btn = menu_btn

        # 5. Thin Interactive Progress Bar under top bar
        progress_wrap = FrameLayout(ctx)
        progress_wrap.setTag(DRAG_TAG)
        progress_wrap.setContentDescription(tr("Перемотка трека"))
        root.addView(progress_wrap, FLParams(-1, _dp(18), 51))
        self.progress_wrap = progress_wrap
        self._attach_progress_bar()

        # 6. Outside-tap dismiss scrim for context menu
        scrim = View(ctx)
        scrim.setBackground(None)
        scrim.setClickable(True)
        scrim.setVisibility(4)
        scrim.setOnClickListener(OnClickListener(lambda _: self.toggle_menu(False)))
        self._clickable_views.append(scrim)
        root.addView(scrim, FLParams(-1, -1))
        self.menu_scrim = scrim

        # 7. Spring-driven Context Menu (surface_high, 22dp radius, zero outlines)
        menu_card = LinearLayout(ctx)
        menu_card.setOrientation(1)
        menu_card.setPadding(_dp(6), _dp(6), _dp(6), _dp(6))
        menu_card.setTag(DRAG_TAG)
        menu_card.setClickable(True)  # prevent clicks on gaps leaking to scrim
        self._menu_bg = _solid_drawable(0xFF282828, 22.0)
        menu_card.setBackground(self._menu_bg)
        try:
            menu_card.setElevation(float(_dp(12)))
        except Exception:
            pass
        menu_card.setAlpha(0.0)
        menu_card.setVisibility(4)
        root.addView(menu_card, FLParams(_dp(256), -2, 53))
        self.menu_card = menu_card

        self._add_menu_row("immersive", "immersive", tr("Иммерсивный режим"), True, self._on_menu_immersive)
        self._add_menu_row("delay", "timer", tr("Автоскрытие через"), True, self._on_menu_delay)
        self._add_menu_row("align", "align_center", tr("Текст по центру"), True, self._on_menu_align)
        self._add_menu_row("blur", "blur", tr("Размытие строк"), True, self._on_menu_blur)
        self._add_menu_row("fullscreen", "fullscreen", tr("На весь экран"), False, self._on_menu_fullscreen)
        self._add_menu_row("info", "info", tr("О треке"), False, self._on_menu_info)
        self._sync_fullscreen_menu_row()

        # Add our single root FrameLayout into PlayerLayout
        self.player.add_own(root)
        root.setLayoutParams(FLParams(-1, -1))

    def _make_swipe_pill(self, is_prev):
        ctx = self.context
        LinearLayout = jclass("android.widget.LinearLayout")
        ImageView = jclass("android.widget.ImageView")
        TextView = jclass("android.widget.TextView")
        LLParams = jclass("android.widget.LinearLayout$LayoutParams")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")

        pill = LinearLayout(ctx)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(14), 0, _dp(14), 0)
        pill.setClickable(False)
        pill.setFocusable(False)
        bg = _solid_drawable(0xFF3A3A3A, 20.0)
        pill.setBackground(bg)
        try:
            pill.setElevation(float(_dp(3)))
        except Exception:
            pass
        pill.setAlpha(0.0)
        pill.setVisibility(4)

        icon = ImageView(ctx)
        icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        icon.setImageDrawable(_vector_icon("chevron_left" if is_prev else "chevron_right", 16.0))

        label = TextView(ctx)
        label.setTextSize(2, 13.0)
        label.setTypeface(_bold_typeface())
        label.setSingleLine(True)
        label.setEllipsize(TruncateAt.END)
        label.setMaxWidth(_dp(136))

        icon_lp = LLParams(_dp(16), _dp(16))
        text_lp = LLParams(-2, -2)
        if is_prev:
            text_lp.leftMargin = _dp(6)
            pill.addView(icon, icon_lp)
            pill.addView(label, text_lp)
        else:
            icon_lp.leftMargin = _dp(6)
            pill.addView(label, text_lp)
            pill.addView(icon, icon_lp)
        return pill, bg, icon, label

    def _add_menu_row(self, key, icon_kind, title, has_badge, action):
        ctx = self.context
        LinearLayout = jclass("android.widget.LinearLayout")
        ImageView = jclass("android.widget.ImageView")
        TextView = jclass("android.widget.TextView")
        LLParams = jclass("android.widget.LinearLayout$LayoutParams")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")

        row = LinearLayout(ctx)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(12), 0, _dp(12), 0)
        row.setClickable(True)
        row.setOnClickListener(OnClickListener(lambda _: self._guarded(action)))
        self._clickable_views.append(row)
        self._attach_press_morph(row, 16, 12, 16, 0, 0x22FFFFFF, False)

        icon_v = ImageView(ctx)
        icon_v.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        icon_v.setImageDrawable(_vector_icon(icon_kind, 18.0))
        row.addView(icon_v, LLParams(_dp(18), _dp(18)))

        label_v = TextView(ctx)
        label_v.setText(title)
        label_v.setTextSize(2, 13.0)
        label_v.setSingleLine(True)
        label_v.setEllipsize(TruncateAt.END)
        lbl_lp = LLParams(0, -2, 1.0)
        lbl_lp.leftMargin = _dp(10)
        lbl_lp.rightMargin = _dp(8)
        row.addView(label_v, lbl_lp)

        badge_v = None
        badge_bg = None
        if has_badge:
            badge_v = TextView(ctx)
            badge_v.setTextSize(2, 11.0)
            badge_v.setTypeface(_bold_typeface())
            badge_v.setSingleLine(True)
            badge_v.setGravity(17)
            badge_v.setPadding(_dp(10), 0, _dp(10), 0)
            self._set_tabular_nums(badge_v)
            badge_bg = _solid_drawable(0xFF3A3A3A, 12.0)
            badge_v.setBackground(badge_bg)
            row.addView(badge_v, LLParams(-2, _dp(24)))

        row_lp = LLParams(-1, _dp(44))
        if self._menu_rows:
            row_lp.topMargin = _dp(2)
        self.menu_card.addView(row, row_lp)
        self._menu_rows[key] = (row, icon_v, label_v, badge_v, badge_bg)

    def _attach_progress_bar(self):
        """Attaches Java DEX M3eProgressView (zero per-frame Python), with a safe View fallback."""
        attach = sculpt_method("sculpt.LyricsFx", "attachM3eProgress")
        if attach is not None:
            try:
                self._live_run = _run_proxy(self._on_progress_live)
                self._done_run = _run_proxy(self._on_progress_done)
                attach.invoke(
                    None,
                    self.progress_wrap,
                    JInteger(_signed(0xFFD9D07E)),
                    JInteger(_signed(0xFF3A3A3A)),
                    self._live_run,
                    self._done_run,
                )
                self._progress_java = True
                return
            except Exception as e:
                _log("m3e progress attach: %s" % e)

        # Pure Android View fallback when running against an older sculpt.dex
        self._progress_java = False
        View = jclass("android.view.View")
        FLParams = jclass("android.widget.FrameLayout$LayoutParams")
        track_v = View(self.context)
        self._fb_track = _solid_drawable(0xFF3A3A3A, 2.0)
        track_v.setBackground(self._fb_track)
        self.progress_wrap.addView(track_v, FLParams(-1, _dp(4), 16))
        fill_v = View(self.context)
        self._fb_fill = _solid_drawable(0xFFD9D07E, 2.0)
        fill_v.setBackground(self._fb_fill)
        self.progress_wrap.addView(fill_v, FLParams(0, _dp(4), 19))  # CENTER_VERTICAL | LEFT
        self._fb_fill_view = fill_v
        self.progress_wrap.setOnTouchListener(_touch_proxy(self._on_fallback_progress_touch))
        self._clickable_views.append(self.progress_wrap)

    def _attach_instrumental_view(self):
        fn = sculpt_method("sculpt.M3eShapes", "attachInstrumental")
        if fn is None or self.inst_holder is None:
            return
        try:
            mode = int(m3e.get(self.plugin, "m3e_inst_style"))
            fn.invoke(
                None,
                self.inst_holder,
                JInteger(mode),
                JInteger(_signed(0xFFD9D07E)),
                JInteger(_signed(0xFF3A3A3A)),
                JInteger(_signed(0xFFD9D07E)),
                JBoolean(False),
            )
            self._inst_state_sent = (mode, False)
        except Exception as e:
            _log("m3e instrumental attach: %s" % e)

    # =========================================================================
    # Thin Progress Bar Interaction & Safe Seeking (13.1.1 & 13.2.2)
    # =========================================================================

    def _on_progress_live(self):
        if not self.attached or self.disposed:
            return
        self._progress_dragging = True
        self._cancel_immersive()
        fn = sculpt_method("sculpt.LyricsFx", "getM3eProgress")
        if fn is not None and self.progress_wrap is not None:
            try:
                frac = max(0.0, min(1.0, float(fn.invoke(None, self.progress_wrap))))
                if self._last_dur_ms > 0:
                    self._set_clock_text(int(round(frac * self._last_dur_ms)), self._last_dur_ms)
            except Exception:
                pass

    def _on_progress_done(self):
        if not self.attached or self.disposed:
            return
        self._progress_dragging = False
        committed = False
        frac = 0.0
        try:
            c_fn = sculpt_method("sculpt.LyricsFx", "wasM3eProgressCommitted")
            g_fn = sculpt_method("sculpt.LyricsFx", "getM3eProgress")
            if c_fn is not None:
                committed = bool(c_fn.invoke(None, self.progress_wrap))
            if g_fn is not None:
                frac = max(0.0, min(1.0, float(g_fn.invoke(None, self.progress_wrap))))
        except Exception:
            pass
        if committed:
            self._seek_to(frac)
            if self._last_dur_ms > 0:
                self._set_clock_text(int(round(frac * self._last_dur_ms)), self._last_dur_ms)
        else:
            self._set_clock_text(self._last_pos_ms, self._last_dur_ms)
        self._schedule_immersive()

    def _on_fallback_progress_touch(self, view, event):
        if not self.attached or self.disposed:
            return False
        action = int(event.getActionMasked())
        w = max(1, int(view.getWidth()))
        frac = max(0.0, min(1.0, float(event.getX()) / float(w)))
        if action == 0:
            parent = view.getParent()
            if parent is not None:
                parent.requestDisallowInterceptTouchEvent(True)
            self._progress_dragging = True
            self._cancel_immersive()
            self._set_progress_bar(frac)
            if self._last_dur_ms > 0:
                self._set_clock_text(int(round(frac * self._last_dur_ms)), self._last_dur_ms)
            return True
        if action == 2 and self._progress_dragging:
            self._set_progress_bar(frac)
            if self._last_dur_ms > 0:
                self._set_clock_text(int(round(frac * self._last_dur_ms)), self._last_dur_ms)
            return True
        if action in (1, 3) and self._progress_dragging:
            self._progress_dragging = False
            if action == 1:
                self._set_progress_bar(frac)
                self._seek_to(frac)
            self._schedule_immersive()
            return True
        return False

    def _set_progress_bar(self, frac):
        frac = max(0.0, min(1.0, float(frac)))
        if self._progress_java:
            fn = sculpt_method("sculpt.LyricsFx", "setM3eProgress")
            if fn is not None and self.progress_wrap is not None:
                try:
                    fn.invoke(None, self.progress_wrap, JFloat(frac))
                except Exception:
                    pass
        elif getattr(self, "_fb_fill_view", None) is not None and self.progress_wrap is not None:
            self._fallback_frac = frac
            w = int(self.progress_wrap.getWidth() or 0)
            if w > 0:
                lp = self._fb_fill_view.getLayoutParams()
                target_w = max(0, int(round(w * frac)))
                if int(lp.width) != target_w:
                    lp.width = target_w
                    self._fb_fill_view.setLayoutParams(lp)

    def _seek_to(self, frac):
        """Seeks the playing track safely on both exteraGram 13.2.2 and AyuGram 13.1.1."""
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            msg = controller.getPlayingMessageObject()
            if msg is not None:
                controller.seekToProgress(msg, max(0.0, min(1.0, float(frac))))
        except Exception as e:
            _log("m3e lyrics seek: %s" % e)

    def _sync_progress_from_controller(self):
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            msg = controller.getPlayingMessageObject()
            if msg is None:
                return
            playing = not bool(controller.isMessagePaused())
            dur = 0
            try:
                audio_player = self.plugin.media_fields.get(controller, "audioPlayer")
                if audio_player is not None:
                    dur = int(audio_player.getDuration())
            except Exception:
                dur = 0
            if dur <= 0:
                dur = int(float(msg.getDuration() or 0) * 1000)
            pos = 0
            try:
                pos = int(controller.getProgressMs(msg))
            except Exception:
                try:
                    pos = int(float(getattr(msg, "audioProgress", 0.0) or 0.0) * dur)
                except Exception:
                    pos = 0
            self.on_progress(pos, dur, playing)
        except Exception:
            pass

    def _set_clock_text(self, pos_ms, dur_ms):
        if self.time_view is None:
            return
        key = (max(0, int(pos_ms) // 1000), max(0, int(dur_ms) // 1000))
        if key == self._last_clock_key:
            return
        self._last_clock_key = key
        self.time_view.setText("%s / %s" % (_format_clock(pos_ms), _format_clock(dur_ms)))

    # =========================================================================
    # Context Menu Actions & Spring Animation
    # =========================================================================

    def toggle_menu(self, force=None):
        if not self.attached or self.disposed or self.menu_card is None:
            return
        want = (not self.menu_open) if force is None else bool(force)
        if want == self.menu_open:
            return
        self.menu_open = want
        self._sync_fullscreen_menu_row()
        self._sync_menu_badges()
        self._paint_menu_button()

        if self.menu_scrim is not None:
            self.menu_scrim.setVisibility(0 if want else 4)

        if want:
            self._cancel_immersive()
            self._set_immersive_hidden(False)
            if self.root is not None:
                try:
                    self.root.setTranslationZ(float(_dp(24)))
                except Exception:
                    pass
            if self.menu_scrim is not None:
                self.menu_scrim.bringToFront()
            if self.menu_card is not None:
                self.menu_card.bringToFront()
            if hasattr(self.player, "_raise_m3e_dock_chrome"):
                try:
                    self.player._raise_m3e_dock_chrome()
                except Exception:
                    pass
        elif self.open_now:
            self._schedule_immersive()

        fn = sculpt_method("sculpt.LyricsFx", "animateM3eMenu")
        if fn is not None:
            try:
                if self._menu_closed_run is None:
                    self._menu_closed_run = _run_proxy(self._on_menu_closed_done)
                fn.invoke(None, self.menu_card, JBoolean(want), None if want else self._menu_closed_run)
                return
            except Exception as e:
                _log("m3e menu spring: %s" % e)

        # Fallback animation if running against an older sculpt.dex
        self.menu_card.animate().cancel()
        if want:
            self.menu_card.setVisibility(0)
            self.menu_card.setAlpha(0.0)
            self.menu_card.setScaleX(0.88)
            self.menu_card.setScaleY(0.88)
            self.menu_card.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).setDuration(180).start()
        else:
            self.menu_card.setAlpha(0.0)
            self.menu_card.setVisibility(4)
            self._on_menu_closed_done()

    def _on_menu_closed_done(self):
        if not self.menu_open:
            if self.menu_scrim is not None:
                self.menu_scrim.setVisibility(4)
            if self.root is not None:
                try:
                    self.root.setTranslationZ(0.0)
                except Exception:
                    pass
            if self.player is not None and hasattr(self.player, "_raise_m3e_dock_chrome"):
                try:
                    self.player._raise_m3e_dock_chrome()
                except Exception:
                    pass

    def _paint_menu_button(self):
        if self.menu_btn is None or self._palette is None:
            return
        pal = self._palette
        sec_c = _signed(pal["secondary_container"])
        on_sec_c = _signed(pal["on_secondary_container"])
        on_surf = _signed(pal["on_surface"])
        self._set_press_morph(self.menu_btn, 0, sec_c, self.menu_open)
        self.menu_btn.setColorFilter(jint(on_sec_c if self.menu_open else on_surf), self._src_in)

    def _sync_menu_badges(self):
        if not self._menu_rows or self.plugin is None:
            return
        imm_on = bool(m3e.get(self.plugin, "m3e_lyrics_immersive"))
        delay_s = int(m3e.get(self.plugin, "m3e_immersive_delay"))
        centered = int(m3e.get(self.plugin, "m3e_lyrics_align")) == m3e.ALIGN_CENTER
        blur_on = bool(m3e.get(self.plugin, "m3e_lyrics_blur"))

        pal = self._palette
        on_bg = _signed(pal["primary_container"]) if pal else _signed(0xFFD9D07E)
        on_fg = _signed(pal["on_primary_container"]) if pal else _signed(0xFF1A1C10)
        off_bg = _signed(pal["surface_highest"]) if pal else _signed(0xFF3A3A3A)
        off_fg = _signed(pal["on_surface_var"]) if pal else _signed(0xFFCCCCCC)

        states = {
            "immersive": (tr("Вкл") if imm_on else tr("Выкл"), imm_on),
            "delay": ("%d %s" % (delay_s, tr("с")), imm_on),
            "align": (tr("Вкл") if centered else tr("Выкл"), centered),
            "blur": (tr("Вкл") if blur_on else tr("Выкл"), blur_on),
        }
        for key, (text, is_on) in states.items():
            entry = self._menu_rows.get(key)
            if entry is None or entry[3] is None:
                continue
            badge_v, badge_bg = entry[3], entry[4]
            if str(badge_v.getText()) != text:  # setText asks for a layout of the whole player even with the same words
                badge_v.setText(text)
            badge_v.setTextColor(on_fg if is_on else off_fg)
            badge_bg.setColor(on_bg if is_on else off_bg)

    def _on_menu_immersive(self):
        next_val = not bool(m3e.get(self.plugin, "m3e_lyrics_immersive"))
        m3e.put(self.plugin, "m3e_lyrics_immersive", next_val)
        self.toggle_menu(False)
        self._sync_menu_badges()
        if next_val:
            self._schedule_immersive()
        else:
            self._cancel_immersive()
            self._set_immersive_hidden(False)

    def _on_menu_delay(self):
        cur = int(m3e.get(self.plugin, "m3e_immersive_delay"))
        if cur in DELAY_CYCLE:
            nxt = DELAY_CYCLE[(DELAY_CYCLE.index(cur) + 1) % len(DELAY_CYCLE)]
        else:
            nxt = DELAY_CYCLE[0]
            for step in DELAY_CYCLE:
                if step > cur:
                    nxt = step
                    break
        m3e.put(self.plugin, "m3e_immersive_delay", int(nxt))
        self._sync_menu_badges()

    def _on_menu_align(self):
        from .styles import theme_set
        cur = int(m3e.get(self.plugin, "m3e_lyrics_align"))
        nxt = m3e.ALIGN_LEFT if cur == m3e.ALIGN_CENTER else m3e.ALIGN_CENTER
        self._last_m3e_align = int(nxt)
        m3e.put(self.plugin, "m3e_lyrics_align", int(nxt))
        theme_set(self.plugin, "lyrics_align", 1 if nxt == m3e.ALIGN_CENTER else 0)
        self._sync_menu_badges()
        effects = getattr(self.player, "effects", None)
        if effects is not None:
            effects.sync_m3e(force=True)
            effects.align()
        self._notify_lyrics_pane_align()
        self._refresh_lyrics_focus()

    def _on_menu_blur(self):
        nxt = not bool(m3e.get(self.plugin, "m3e_lyrics_blur"))
        m3e.put(self.plugin, "m3e_lyrics_blur", nxt)
        self._sync_menu_badges()
        effects = getattr(self.player, "effects", None)
        if effects is not None:
            effects.sync_m3e(force=True)
        self._refresh_lyrics_focus()

    def _has_fullscreen_viewer(self):
        try:
            from .lyrics_more import MODE_PLAYER as LM_PLAYER, mode as lm_mode
            modules = getattr(self.plugin, "modules", None)
            return modules is not None and modules.get("lyrics_viewer") is not None and lm_mode(self.plugin) == LM_PLAYER
        except Exception:
            return False

    def _sync_fullscreen_menu_row(self):
        entry = self._menu_rows.get("fullscreen")
        if entry is None:
            return
        row = entry[0]
        want = 0 if (self._has_fullscreen_viewer() and not self._inst_visible) else 8
        if row.getVisibility() != want:
            row.setVisibility(want)

    def _on_menu_fullscreen(self):
        self.toggle_menu(False)
        effects = getattr(self.player, "effects", None)
        if effects is not None:
            effects.open_full()
            return
        modules = getattr(self.plugin, "modules", None)
        viewer = modules.get("lyrics_viewer") if modules is not None else None
        if viewer is not None:
            viewer()

    def _sync_align_to_pane(self, force=False):
        try:
            from .styles import theme_get, theme_set
            want = 1 if int(m3e.get(self.plugin, "m3e_lyrics_align")) == m3e.ALIGN_CENTER else 0
            cur = int(theme_get(self.plugin, "lyrics_align", 0))
            if m3e.theme() is not None:  # a theme has one word for both, and may say "end"
                if force:
                    self._notify_lyrics_pane_align()
            elif force or cur != want:
                theme_set(self.plugin, "lyrics_align", want)
                self._notify_lyrics_pane_align()
        except Exception as e:
            _log("m3e align sync: %s" % e)

    def _notify_lyrics_pane_align(self):
        try:
            modules = getattr(self.plugin, "modules", None)
            link = modules.get("lyrics_pane") if modules is not None else None
            changed = getattr(link, "settings_changed", None)
            if changed is not None:
                changed()
            lv = getattr(self.player, "lyricsView", None)
            if lv is not None:
                lv.invalidate()
        except Exception as e:
            _log("m3e pane align: %s" % e)

    def _on_menu_info(self):
        self.toggle_menu(False)
        if self.on_open_info is not None:
            self.on_open_info()
            return
        self._open_default_track_info()

    def _open_default_track_info(self):
        """Fallback track info sheet opener if player.py did not pass on_open_info."""
        try:
            msg = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
            if msg is None:
                return
            path = local_path(msg)
            file_path = path
            if file_path is None:
                try:
                    f = jclass("org.telegram.messenger.FileLoader").getInstance(msg.currentAccount).getPathToMessage(msg.messageOwner)
                    if f is not None and f.exists():
                        file_path = str(f.getAbsolutePath())
                except Exception:
                    file_path = None
            track = self.plugin.music.by_path.get(path) if path else None
            fallback = {
                "title": str(msg.getMusicTitle() or ""),
                "artist": str(msg.getMusicAuthor() or ""),
                "album": (track or {}).get("album") or "",
                "seconds": int(float(msg.getDuration() or 0)),
            }
            from .song_info import SongInfo
            SongInfo(self.player, file_path, path, fallback).show()
        except Exception as e:
            _log("m3e lyrics info: %s" % e)

    # =========================================================================
    # Auto-Immersive Mode
    # =========================================================================

    def _can_auto_hide(self):
        return (
            self.attached
            and not self.disposed
            and self.is_active()
            and self.open_now
            and bool(m3e.get(self.plugin, "m3e_lyrics_immersive"))
            and not self.menu_open
            and not self._progress_dragging
            and not self._swipe_active
            and getattr(self.player, "active_tab", PANEL_ACTIVE) == PANEL_ACTIVE
        )

    def _schedule_immersive(self):
        if self.handler is None or self._imm_timer is None:
            return
        self.handler.removeCallbacks(self._imm_timer)
        if self._can_auto_hide():
            delay_s = max(2, min(12, int(m3e.get(self.plugin, "m3e_immersive_delay"))))
            self.handler.postDelayed(self._imm_timer, int(delay_s * 1000))

    def _cancel_immersive(self):
        if self.handler is not None and self._imm_timer is not None:
            self.handler.removeCallbacks(self._imm_timer)

    def _on_immersive_timeout(self):
        try:
            if self._can_auto_hide():
                self._set_immersive_hidden(True)
        except Exception as e:
            _log("m3e immersive timeout: %s" % e)

    def _set_immersive_hidden(self, hidden):
        want = bool(hidden)
        if want == self._immersive_hidden:
            return
        self._immersive_hidden = want
        self._immersive_changed_at = time.monotonic()

        for v in (self.close_btn, self.menu_btn, self.progress_wrap):
            if v is not None:
                v.setEnabled(not want)

        fn = sculpt_method("sculpt.LyricsFx", "animateM3eChrome")
        if fn is not None and self.top_bar is not None:
            try:
                fn.invoke(None, self.top_bar, self.progress_wrap, JBoolean(want))
            except Exception:
                self._fallback_chrome_anim(want)
        else:
            self._fallback_chrome_anim(want)

        if self.on_immersive_chrome is not None:
            try:
                self.on_immersive_chrome(want)
            except Exception as e:
                _log("m3e on_immersive_chrome: %s" % e)
        self._sync_strip_top_offset()

    def _fallback_chrome_anim(self, hidden):
        alpha = 0.0 if hidden else 1.0
        if self.top_bar is not None:
            self.top_bar.animate().cancel()
            self.top_bar.animate().alpha(alpha).translationY(float(-_dp(28) if hidden else 0)).setDuration(220).start()
        if self.progress_wrap is not None:
            self.progress_wrap.animate().cancel()
            self.progress_wrap.animate().alpha(alpha).translationY(float(-_dp(20) if hidden else 0)).setDuration(220).start()

    # =========================================================================
    # Horizontal Swipe Track Switching
    # =========================================================================

    def _swipe_target_view(self):
        """Returns ONLY the inner lyrics content view (LyricFy Pane or LyricsView.scrollView),
        never lyricsView itself, so floating module controls (ChoiceBar/save) stay pinned."""
        if self._inst_visible and self.inst_box is not None:
            self._last_swipe_target = self.inst_box
            return self.inst_box
        lv = getattr(self.player, "lyricsView", None)
        if lv is None:
            return None
        effects = getattr(self.player, "effects", None)
        excluded = {v.hashCode() for v in self._module_lyrics_controls()}
        if effects is not None and getattr(effects, "full", None) is not None:
            excluded.add(effects.full.hashCode())
        scroll_v = effects._field_get(lv, "scrollView", None) if effects is not None else None
        scroll_id = scroll_v.hashCode() if scroll_v is not None else 0
        target = None
        try:
            count = int(lv.getChildCount())
            for i in range(count):
                ch = lv.getChildAt(i)
                if ch is None or ch.getVisibility() != 0:
                    continue
                cid = ch.hashCode()
                if cid in excluded or cid == scroll_id:
                    continue
                cls_name = str(ch.getClass().getName())
                if "Pane" in cls_name or int(ch.getWidth() or 0) >= int(lv.getWidth() or 0) - _dp(4):
                    target = ch
                    break
        except Exception:
            target = None
        if target is None and scroll_v is not None and scroll_v.getVisibility() == 0:
            target = scroll_v
        if target is None:
            target = lv
        self._last_swipe_target = target
        return target

    def _update_swipe_drag(self, dx):
        prev_title, next_title = self._neighbors
        has_prev = prev_title is not None
        has_next = next_title is not None
        width = float(max(1, self._bounds[0] if self._bounds else _dp(360)))
        if (dx > 0 and not has_prev) or (dx < 0 and not has_next):
            pull = dx * 0.22
        else:
            pull = dx * 0.72
        limit = width * 0.55
        pull = max(-limit, min(limit, pull))
        self._swipe_pull = pull

        content = self._swipe_target_view()
        lv = getattr(self.player, "lyricsView", None)
        controls_follow_lv = (content is not None and lv is not None and content.hashCode() == lv.hashCode())
        if not self._immersive_hidden:
            ctrl_alpha = max(0.0, 1.0 - abs(pull) / float(max(1, _dp(48))))
            for ctrl in self._module_lyrics_controls():
                try:
                    ctrl.animate().cancel()
                    ctrl.setAlpha(float(ctrl_alpha))
                    if controls_follow_lv:
                        ctrl.setTranslationX(float(-pull))
                except Exception:
                    pass
        elif controls_follow_lv:
            for ctrl in self._module_lyrics_controls():
                try:
                    ctrl.setTranslationX(float(-pull))
                except Exception:
                    pass
        fn = sculpt_method("sculpt.LyricsFx", "dragM3eSwipe")
        if fn is not None and content is not None:
            try:
                fn.invoke(
                    None,
                    content,
                    self.pill_prev,
                    self.pill_next,
                    JFloat(float(pull)),
                    JBoolean(has_prev),
                    JBoolean(has_next),
                )
                return
            except Exception:
                pass
        if content is not None:
            content.setTranslationX(float(pull))

    def _finish_swipe(self, dx, cancelled):
        self._swipe_active = False
        self._swipe_start = None
        self._swipe_axis = None

        prev_title, next_title = self._neighbors
        has_prev = prev_title is not None
        has_next = next_title is not None
        width = float(max(1, self._bounds[0] if self._bounds else _dp(360)))
        threshold = max(float(_dp(SWIPE_MIN_DP)), width * SWIPE_COMMIT_SHARE)
        fling = abs(self._swipe_vel) > SWIPE_FLING_DP_S * self.density and (self._swipe_vel > 0) == (dx > 0)

        direction = 0
        if not cancelled and (abs(dx) > threshold or fling):
            if dx < 0 and has_next:
                direction = 1
            elif dx > 0 and has_prev:
                direction = -1

        content = self._swipe_target_view()
        if direction != 0:
            self._switch_track(direction)
            start_px = float(_dp(220) if direction > 0 else -_dp(220))
            self._settle_swipe(content, start_px, True)
            self.wake_chrome()
        else:
            self._settle_swipe(content, 0.0, False)
            self._schedule_immersive()

    def _settle_swipe(self, content, start_px, committed):
        want_ctrl_alpha = 0.0 if self._immersive_hidden else 1.0
        for ctrl in self._module_lyrics_controls():
            try:
                ctrl.animate().cancel()
                ctrl.setTranslationX(0.0)
                if want_ctrl_alpha > 0.5:
                    ctrl.animate().alpha(1.0).setDuration(180).start()
                else:
                    ctrl.setAlpha(0.0)
            except Exception:
                pass
        fn = sculpt_method("sculpt.LyricsFx", "settleM3eSwipe")
        if fn is not None and content is not None:
            try:
                fn.invoke(None, content, self.pill_prev, self.pill_next, JFloat(float(start_px)), JBoolean(bool(committed)))
                return
            except Exception:
                pass
        if content is not None:
            content.animate().cancel()
            if committed:
                content.setTranslationX(float(start_px))
            content.animate().translationX(0.0).scaleX(1.0).scaleY(1.0).alpha(1.0).setDuration(240).start()
        for pill in (self.pill_prev, self.pill_next):
            if pill is not None:
                pill.setAlpha(0.0)
                pill.setVisibility(4)

    def _reset_swipe_transforms(self):
        targets = []
        seen = set()
        lv = getattr(self.player, "lyricsView", None)
        effects = getattr(self.player, "effects", None)
        scroll_v = effects._field_get(lv, "scrollView", None) if (effects is not None and lv is not None) else None
        for view in (self.inst_box, self._last_swipe_target, scroll_v, lv):
            if view is None:
                continue
            vid = view.hashCode()
            if vid not in seen:
                seen.add(vid)
                targets.append(view)
        for view in targets:
            fn = sculpt_method("sculpt.LyricsFx", "releaseM3eSwipe")
            if fn is not None:
                try:
                    fn.invoke(None, view)
                    continue
                except Exception:
                    pass
            try:
                view.setTranslationX(0.0)
                view.setScaleX(1.0)
                view.setScaleY(1.0)
                view.setAlpha(1.0)
            except Exception:
                pass
        for pill in (self.pill_prev, self.pill_next):
            if pill is not None:
                pill.setAlpha(0.0)
                pill.setVisibility(4)
        want_ctrl_alpha = 0.0 if self._immersive_hidden else 1.0
        for ctrl in self._module_lyrics_controls():
            try:
                ctrl.animate().cancel()
                ctrl.setTranslationX(0.0)
                ctrl.setAlpha(float(want_ctrl_alpha))
            except Exception:
                pass

    def _refresh_neighbors(self, force=False):
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            playing = controller.getPlayingMessageObject()
            key = None if playing is None else (int(playing.getDialogId()), int(playing.getId()))
            if not force and key == self._neighbors_key:
                return
            self._neighbors_key = key
            prev_msg = self._neighbor_message(-1, controller, playing)
            next_msg = self._neighbor_message(1, controller, playing)
            prev_title = self._track_label(prev_msg, tr("Предыдущий трек")) if prev_msg is not None else None
            next_title = self._track_label(next_msg, tr("Следующий трек")) if next_msg is not None else None
            self._neighbors = (prev_title, next_title)
            if self.pill_prev_text is not None:
                self.pill_prev_text.setText(prev_title or "")
            if self.pill_next_text is not None:
                self.pill_next_text.setText(next_title or "")
        except Exception as e:
            _log("m3e lyrics neighbors: %s" % e)
            self._neighbors = (None, None)

    def _neighbor_message(self, direction, controller, playing):
        """Resolves prev (-1) or next (+1) queue MessageObject safely on 13.1.1 and 13.2.2."""
        if playing is None:
            return None
        try:
            cover = getattr(self.player, "coverView", None)
            if cover is not None:
                delegate = self.plugin.cover_fields.get(cover, "delegate")
                if delegate is not None:
                    d = cast(jclass("com.exteragram.messenger.player.ui.PlayerCoverView$Delegate"), delegate)
                    msg = d.getNeighbor(int(direction))
                    if msg is not None:
                        return msg
        except Exception:
            pass
        try:
            config = jclass("org.telegram.messenger.SharedConfig")
            if bool(config.shuffleMusic):
                from .peeks import shuffled_neighbor
                return shuffled_neighbor(self.plugin.media_fields, int(direction), getattr(self.plugin, "new_round", None))
            if direction > 0:
                from .transitions import next_song
                return next_song(self.plugin, controller, playing)
            playlist = controller.getPlaylist()
            if playlist is None or playlist.size() < 2:
                return None
            idx = int(playlist.indexOf(playing))
            if idx < 0:
                return None
            forward = bool(config.playOrderReversed) != profile_order(controller)
            step = 1 if forward else -1
            target = idx + int(direction) * step
            size = int(playlist.size())
            if target < 0 or target >= size:
                if int(config.repeatMode) != 1:
                    return None
                target = (target + size) % size
            return playlist.get(target)
        except Exception:
            return None

    @staticmethod
    def _track_label(message, fallback):
        try:
            title = str(message.getMusicTitle() or "").strip()
            if title:
                return title
            author = str(message.getMusicAuthor() or "").strip()
            if author:
                return author
        except Exception:
            pass
        return fallback

    def _switch_track(self, direction):
        try:
            if hasattr(self.player, "hold_behind"):
                self.player.hold_behind()
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            if direction > 0:
                controller.playNextMessage()
            else:
                playing = controller.getPlayingMessageObject()
                if playing is not None:
                    try:
                        playing.audioProgressSec = 0
                    except Exception:
                        pass
                controller.playPreviousMessage()
        except Exception as e:
            _log("m3e lyrics switch: %s" % e)

    # =========================================================================
    # Instrumental Track View Detection & Passport Pill
    # =========================================================================

    def _detect_instrumental(self, view=None):
        """True when current track is instrumental or has no lyrics found (never true while loading,
        showing the online-search consent offer, or when LyricFy's Pane is drawing lyrics)."""
        effects = getattr(self.player, "effects", None)
        lv = view if view is not None else (effects.view() if effects is not None else getattr(self.player, "lyricsView", None))
        if lv is None:
            return False

        # Respect LyricFy's pane if active
        if effects is not None:
            pane = effects.pane()
            if pane is not None:
                try:
                    if pane.showing(lv):
                        return False
                except Exception:
                    pass

        consts = _read_lyrics_state_constants(lv)
        loading_state = consts.get("STATE_LOADING", STATE_LOADING)
        ready_state = consts.get("STATE_READY", STATE_READY)
        inst_state = consts.get("STATE_INSTRUMENTAL")
        offer_states = {
            consts[k]
            for k in (
                "STATE_OFFER",
                "STATE_CONSENT",
                "STATE_PROMPT",
                "STATE_OPT_IN",
                "STATE_ASK",
                "STATE_PERMISSION",
                "STATE_IDLE",
                "STATE_NONE",
            )
            if k in consts
        }
        if not offer_states:
            offer_states = {0, 1}

        state = effects._field_int(lv, "state", -1) if effects is not None else -1
        if inst_state is not None and state == inst_state:
            return True
        if state == loading_state or state in offer_states:
            return False

        lyrics = effects._field_get(lv, "lyrics", None) if effects is not None else None
        if state == ready_state:
            if lyrics is None:
                return True
            if effects is not None and effects._lyrics_bool(lyrics, "instrumental", False):
                return True
            try:
                lines = lyrics.lines
                return lines is None or int(lines.size()) == 0
            except Exception:
                return False

        # States beyond STATE_READY (not found / empty / instrumental / error)
        if state > ready_state:
            return True
        return False

    def _refresh_instrumental(self, pop=False, view=None):
        want = self._detect_instrumental(view)
        changed = want != self._inst_visible
        self._inst_visible = want

        if self.title_view is not None:
            self.title_view.setText(tr("Инструментал") if want else tr("Текст песни"))

        if self.inst_box is not None:
            # until the lyrics are gone, not only until they start to close
            seen = self.open_now or self.mode_progress > 0.01
            want_vis = 0 if (want and seen and self.is_active()) else 4
            self._hide_client_empty(want and self.is_active())
            if self.inst_box.getVisibility() != want_vis:
                self.inst_box.setVisibility(want_vis)
                changed = True
            if want_vis == 0 and (changed or pop):
                self._update_passport_pill()
                pop_fn = sculpt_method("sculpt.LyricsFx", "popM3eInstrumental")
                if pop_fn is not None:
                    try:
                        pop_fn.invoke(None, self.inst_box)
                    except Exception:
                        pass

        self._sync_instrumental_anim(playing=want and self.open_now and self.is_active() and self._playing)

    def _hide_client_empty(self, hide):
        """The client's own "no lyrics" picture and words stay unseen while the instrumental screen stands for them."""
        view = self._empty_hidden
        try:
            if hide:
                current = self._client_empty()
                if view is not None and (current is None or current.hashCode() != view.hashCode()):
                    view.setTransitionAlpha(1.0)
                    self._empty_hidden = None
                if current is not None:
                    current.setTransitionAlpha(0.0)
                    self._empty_hidden = current
            elif view is not None:
                view.setTransitionAlpha(1.0)
                self._empty_hidden = None
        except Exception as e:
            _log("m3e client empty: %s" % e)

    def _client_empty(self):
        effects = getattr(self.player, "effects", None)
        lv = getattr(self.player, "lyricsView", None)
        if effects is None or lv is None:
            return None
        return effects._field_get(lv, "emptyView", None)

    def _sync_instrumental_anim(self, playing):
        if self.inst_holder is None or self.plugin is None:
            return
        mode = int(m3e.get(self.plugin, "m3e_inst_style"))
        state = (mode, bool(playing))
        if state == self._inst_state_sent:
            return
        fn = sculpt_method("sculpt.M3eShapes", "setInstrumentalState")
        if fn is not None:
            try:
                fn.invoke(None, self.inst_holder, JInteger(mode), JBoolean(bool(playing)))
                self._inst_state_sent = state
            except Exception:
                pass

    def _paint_instrumental_bg(self, pal, glow):
        if self.inst_box is None or pal is None:
            return
        if self._client_empty() is not None:
            # nothing to cover: the client's own view is hidden (_hide_client_empty). A filled box narrower than the
            # screen showed its sides and cut the visualizer (BroNik 2026-12-19)
            self.inst_box.setBackground(None)
            return
        surface = _signed(pal["surface"])
        if glow:
            try:
                GD = jclass("android.graphics.drawable.GradientDrawable")
                Orient = jclass("android.graphics.drawable.GradientDrawable$Orientation")
                dark = m3e.is_dark({"background": pal["surface"]})
                center_c = _blend_rgb(pal["surface"], pal["primary"], 0.16 if dark else 0.12)
                bg = GD(Orient.TOP_BOTTOM, jarray(jint)([center_c, surface]))
                bg.setGradientType(1)  # RADIAL_GRADIENT
                bg.setGradientCenter(0.5, 0.24)
                bg.setGradientRadius(float(_dp(260)))
                bg.setStroke(0, 0)
                self.inst_box.setBackground(bg)
                return
            except Exception:
                pass
        self.inst_box.setBackground(_solid_drawable(surface, 0.0))

    def _update_passport_pill(self):
        """Populates the instrumental passport pill with 'BPM · LUFS' from plugin.passports, else codec/bitrate."""
        if self.inst_passport is None or self.plugin is None:
            return
        label = self._passport_text()
        if label:
            self.inst_passport.setText(label)
            self.inst_passport.setVisibility(0)
        else:
            self.inst_passport.setText("")
            self.inst_passport.setVisibility(4)

    def _passport_text(self):
        try:
            msg = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        except Exception:
            msg = None
        path = local_path(msg) if msg is not None else None
        passports = getattr(self.plugin, "passports", None)
        if passports is not None and path:
            try:
                item = passports.get(path)
            except Exception:
                item = None
            if isinstance(item, dict):
                parts = []
                bpm = item.get("bpm")
                if bpm is not None and float(bpm) > 0:
                    parts.append("%d BPM" % int(round(float(bpm))))
                loud = item.get("loud")
                if loud is not None:
                    parts.append("%.1f LUFS" % float(loud))
                if parts:
                    return " · ".join(parts)

        # Fallback: codec / bitrate from player.quality or TrackQuality
        try:
            from .quality import short_text
            quality = getattr(self.player, "quality", None)
            if quality is not None and getattr(quality, "info", None) is not None:
                text = short_text(quality.info)
                if text:
                    return text
            if msg is not None:
                info = jclass("com.exteragram.messenger.player.TrackQuality").get(msg)
                text = short_text(info)
                if text:
                    return text
        except Exception:
            pass
        return ""

    # =========================================================================
    # Internal Helpers
    # =========================================================================

    def _close_lyrics(self):
        self.toggle_menu(False)
        self.wake_chrome()
        if self.on_close_lyrics is not None:
            self._guarded(self.on_close_lyrics)
            return
        if self.player is not None:
            self._guarded(lambda: self.player.set_mode(MODE_PLAYER))

    def _hide_all_immediate(self):
        self._cancel_immersive()
        self._set_immersive_hidden(False)
        self.toggle_menu(False)
        self._sync_instrumental_anim(playing=False)
        self._reset_swipe_transforms()
        self._clear_strip_top_offset()
        self._send_strip_base(0.0, 0.0)
        self._hide_client_empty(self._inst_visible and self.is_active())
        if self.swipe_guard is not None:
            self.swipe_guard.setVisibility(4)
        if self.inst_box is not None:
            self.inst_box.setVisibility(4)
        if self.menu_scrim is not None:
            self.menu_scrim.setVisibility(4)
        if self.menu_card is not None:
            self.menu_card.setVisibility(4)
            self.menu_card.setAlpha(0.0)
        if self.root is not None:
            try:
                self.root.setTranslationZ(0.0)
            except Exception:
                pass
            self.root.setAlpha(0.0)
            self.root.setVisibility(4)

    def _refresh_lyrics_focus(self):
        effects = getattr(self.player, "effects", None)
        if effects is None:
            return
        try:
            effects.last = None
            frame = getattr(self.plugin, "frame", None)
            if frame is not None:
                frame.lyrics_set()
            view = effects.view()
            if view is not None:
                effects.position(view)
        except Exception:
            pass

    def _safe_top_inset(self):
        content_top = 0
        status_top = 0
        try:
            content_top = max(0, int(self.plugin.layout_fields.int(self.player.layout, "contentTop")))
        except Exception:
            content_top = 0
        try:
            status_top = max(0, int(jclass("org.telegram.messenger.AndroidUtilities").statusBarHeight))
        except Exception:
            status_top = 0
        return max(content_top, status_top)

    # -- Top-edge visualizer strip offset & M3E styling of module lyrics controls (LyricFy ChoiceBar / save)

    def _sync_strip_base(self):
        """The strip at the bottom stands right over what is at the bottom of this lyrics screen: LyricFy's buttons, or
        the mini player's card / the dock with the buttons hidden. The title it stands on in the other designs is in
        the middle of the screen here. Kept until the lyrics are gone (_hide_all_immediate)."""
        if not self.open_now or not self.is_active():
            return
        base = room = 0.0
        lv = getattr(self.player, "lyricsView", None)
        if lv is not None and int(lv.getBottom()) > 0:
            base = float(int(lv.getBottom()) - self._controls_bottom_margin_px())
            if not self._immersive_hidden and not self.player.landscape:  # lying down they are in the other half
                for view in self._module_lyrics_controls():
                    if int(view.getVisibility()) != 0:
                        continue
                    if hasattr(view, "getChildCount") and int(view.getChildCount()) > 0:
                        base -= float((view.getHeight() or _dp(44)) + _dp(8))
                    else:
                        room = float(_dp(44 + 8))  # the save button over the bar's right end
        self._send_strip_base(base, room)

    def _send_strip_base(self, base, room):
        if self._strip_base_sent == (base, room) or (self._strip_base_sent is None and base == 0.0):
            return
        self._strip_base_sent = (base, room)
        setter = sculpt_method("sculpt.Bars", "setStripBase")
        if setter is None:
            return
        try:
            setter.invoke(None, JFloat(base), JFloat(room))
            lay = getattr(self.player, "layout", None)
            if lay is not None:
                lay.invalidate()
        except Exception as e:
            _log("m3e strip base: %s" % e)

    def _sync_strip_top_offset(self):
        """Anchors the top-edge lyrics visualizer strip below the thin progress bar when chrome is shown,
        or cleanly below the status bar when auto-immersive hides chrome."""
        self._sync_strip_base()
        if not self.open_now or not self.is_active():
            if self.mode_progress <= 0.5 or not self.is_active():  # until then the strip is still seen fading
                self._clear_strip_top_offset()
            return
        safe_top = self._safe_top_inset()
        if self._immersive_hidden:
            offset = float(safe_top + _dp(8))
        else:
            offset = float(safe_top + _dp(12 + 48 + 4 + 18 + 4))
        self.strip_top_px = offset
        if self._strip_top_sent == offset:
            return
        self._strip_top_sent = offset
        setter = sculpt_method("sculpt.Bars", "setStripTopOffset")
        if setter is not None:
            try:
                setter.invoke(None, JFloat(offset))
            except Exception:
                pass
        lay = getattr(self.player, "layout", None)
        if lay is not None:
            try:
                lay.invalidate()
            except Exception:
                pass

    def _clear_strip_top_offset(self):
        self.strip_top_px = 0.0
        if self._strip_top_sent == 0.0 or self._strip_top_sent is None:
            self._strip_top_sent = 0.0
            return
        self._strip_top_sent = 0.0
        setter = sculpt_method("sculpt.Bars", "setStripTopOffset")
        if setter is not None:
            try:
                setter.invoke(None, JFloat(0.0))
            except Exception:
                pass
        lay = getattr(self.player, "layout", None)
        if lay is not None:
            try:
                lay.invalidate()
            except Exception:
                pass

    def _module_lyrics_controls(self):
        """Returns floating module controls (e.g. LyricFy ChoiceBar + save) attached directly to lyricsView."""
        lv = getattr(self.player, "lyricsView", None)
        modules = getattr(self.plugin, "modules", None)
        more = modules.get("lyrics_controls") if modules is not None else None
        if lv is None or more is None:
            return []
        lv_id = lv.hashCode()
        result = []
        try:
            for v in list(more()):
                if v is None or not v.isAttachedToWindow():
                    continue
                parent = v.getParent()
                if parent is not None and parent.hashCode() == lv_id:
                    result.append(v)
        except Exception:
            pass
        return result

    def _in_any_lyrics_control(self, x, y):
        if self._immersive_hidden:
            return False
        for v in self._module_lyrics_controls():
            if self._in_view(v, x, y):
                return True
        return False

    def _controls_bottom_margin_px(self):
        lay = getattr(self.player, "layout", None)
        h = int(lay.getHeight() or lay.getMeasuredHeight() or 0) if lay is not None else 0
        lv = getattr(self.player, "lyricsView", None)
        lv_bottom = int(lv.getBottom()) if (lv is not None and int(lv.getBottom() or 0) > 0) else max(0, h - _dp(24))
        mini = getattr(self.player, "mini", None)
        if mini is not None and mini.enabled():
            base_top = int(getattr(mini, "base_top", 0) or 0)
            if base_top > 0:
                ceiling = base_top - _dp(12)
                return max(_dp(12), lv_bottom - ceiling)
            nav_b = int(self.player.nav_bottom()) if hasattr(self.player, "nav_bottom") else 0
            bottom_dp = float(mini._m3e_bottom_dp()) + float(mini.card_height_dp()) + 12.0
            return max(_dp(12), nav_b + _dp(bottom_dp) - _dp(24))
        if not self._is_p138() and getattr(self.player, "dock_side", "bottom") == "bottom":
            ceilings = []
            dock_rect = getattr(self.player, "_m3e_dock_rect", None)
            if dock_rect is not None and len(dock_rect) >= 2 and int(dock_rect[1]) > 0:
                ceilings.append(int(dock_rect[1]))
            panel_top = int(getattr(self.player, "panel_top", 0) or 0)
            if panel_top > 0:
                ceilings.append(panel_top)
            if ceilings:
                return max(_dp(12), lv_bottom - (min(ceilings) - _dp(12)))
            nav_b = int(self.player.nav_bottom()) if hasattr(self.player, "nav_bottom") else 0
            return max(_dp(12), nav_b + _dp(80) - _dp(24))
        return _dp(16)

    def _style_m3e_lyrics_controls(self, force=False):
        """Repositions LyricFy ChoiceBar + save cleanly above the M3E mini-player/dock, applies M3E tonal
        Floating Toolbar + FAB styling (opaque surface_high & secondary_container), and syncs auto-immersive state."""
        if not self.attached or self.disposed or not self.is_active():
            return
        controls = self._module_lyrics_controls()
        if not controls:
            return
        pal = self._palette
        if pal is None:
            try:
                colors = self.plugin.sheet_fields.get(self.player.sheet, "colors")
                if colors is not None:
                    pal = m3e.tonal_palette(colors, area="controls")
                    self._palette = pal
            except Exception:
                pal = None
        if pal is None:
            return

        surf_high_u = 0xFF000000 | (int(pal["surface_high"]) & 0x00FFFFFF)
        sec_c_u = 0xFF000000 | (int(pal["secondary_container"]) & 0x00FFFFFF)
        on_surf_u = m3e._ensure_contrast(int(pal["on_surface"]), surf_high_u, 4.5)
        on_sec_c_u = m3e._ensure_contrast(int(pal["on_secondary_container"]), sec_c_u, 4.5)
        surf_high = _signed(surf_high_u)
        on_surf = _signed(on_surf_u)
        sec_c = _signed(sec_c_u)
        on_sec_c = _signed(on_sec_c_u)
        ripple_c = _signed((int(on_surf_u) & 0x00FFFFFF) | 0x22000000)
        bar_bottom = self._controls_bottom_margin_px()
        hidden = bool(self._immersive_hidden)
        fade_settled = (time.monotonic() - self._immersive_changed_at) > 0.35
        ImageView = jclass("android.widget.ImageView")
        TextView = jclass("android.widget.TextView")
        Theme = jclass("org.telegram.ui.ActionBar.Theme")

        for view in controls:
            try:
                vid = view.hashCode()
                is_bar = hasattr(view, "getChildCount") and int(view.getChildCount()) > 0
                is_new = vid not in self._styled_controls
                lp = view.getLayoutParams()
                if is_new:
                    orig_fg = None
                    try:
                        orig_fg = view.getForeground()
                    except Exception:
                        orig_fg = None
                    self._styled_controls[vid] = (
                        view,
                        int(lp.width) if lp is not None else -2,
                        int(lp.height) if lp is not None else -2,
                        int(getattr(lp, "bottomMargin", 0)) if lp is not None else 0,
                        int(lp.getMarginEnd()) if lp is not None else 0,
                        (
                            int(view.getPaddingLeft()),
                            int(view.getPaddingTop()),
                            int(view.getPaddingRight()),
                            int(view.getPaddingBottom()),
                        ),
                        view.getBackground(),
                        float(view.getElevation()) if hasattr(view, "getElevation") else 0.0,
                        orig_fg,
                    )

                prev = self._styled_control_state.get(vid)
                cached_bg = prev[0] if prev is not None else None
                style_key = (surf_high, on_surf, sec_c, on_sec_c, bar_bottom, is_bar)
                need_style = force or is_new or prev is None or prev[1] != style_key
                if not need_style and cached_bg is not None:
                    try:
                        cur_bg = view.getBackground()
                        if cur_bg is None or cur_bg.hashCode() != cached_bg.hashCode():
                            need_style = True
                    except Exception:
                        need_style = True

                if need_style:
                    if is_bar:
                        pad_h = _dp(4)
                        if int(view.getPaddingLeft()) != pad_h or int(view.getPaddingTop()) != pad_h:
                            view.setPadding(pad_h, pad_h, pad_h, pad_h)
                        if cached_bg is None:
                            cached_bg = _solid_drawable(surf_high, 22.0)
                        else:
                            cached_bg.setColor(surf_high)
                        view.setBackground(cached_bg)
                        try:
                            view.setElevation(float(_dp(4)))
                        except Exception:
                            pass
                        if lp is not None:
                            changed_lp = False
                            if int(lp.bottomMargin) != bar_bottom:
                                lp.bottomMargin = bar_bottom
                                changed_lp = True
                            if int(lp.getMarginEnd()) != 0:
                                lp.setMarginEnd(0)
                                changed_lp = True
                            if changed_lp:
                                view.setLayoutParams(lp)
                        for ci in range(int(view.getChildCount())):
                            ch = view.getChildAt(ci)
                            if ch is None:
                                continue
                            try:
                                ch.setBackground(Theme.createSelectorDrawable(jint(ripple_c), 1))
                            except Exception:
                                pass
                    else:
                        # Standalone contextual action (LyricFy save button) as M3E Tonal FAB above ChoiceBar
                        btn_sz = _dp(44)
                        save_bottom = bar_bottom + _dp(44 + 8)
                        try:
                            view.setForeground(None)
                        except Exception:
                            pass
                        if cached_bg is None:
                            cached_bg = _solid_drawable(sec_c, 22.0)
                        else:
                            cached_bg.setColor(sec_c)
                        view.setBackground(cached_bg)
                        self._attach_press_morph(view, 22, 14, 22, sec_c, sec_c, False)
                        self._set_press_morph(view, sec_c, sec_c, False)
                        try:
                            view.setElevation(float(_dp(4)))
                        except Exception:
                            pass
                        if lp is not None:
                            changed_lp = False
                            if int(lp.width) != btn_sz or int(lp.height) != btn_sz:
                                lp.width = btn_sz
                                lp.height = btn_sz
                                changed_lp = True
                            if int(lp.bottomMargin) != save_bottom:
                                lp.bottomMargin = save_bottom
                                changed_lp = True
                            if int(lp.getMarginEnd()) != 0:
                                lp.setMarginEnd(0)
                                changed_lp = True
                            if changed_lp:
                                view.setLayoutParams(lp)
                    self._styled_control_state[vid] = (cached_bg, style_key)

                # Always enforce M3E icon tints (LyricFy ChoiceBar.put() / update_heart() re-tints with legacy soft alpha)
                if is_bar:
                    for ci in range(int(view.getChildCount())):
                        ch = view.getChildAt(ci)
                        if ch is None:
                            continue
                        if isinstance(ch, ImageView):
                            ch.setColorFilter(jint(on_surf), self._src_in)
                        elif isinstance(ch, TextView):
                            ch.setTextColor(on_surf)
                        ch.setEnabled(not hidden)
                        ch.setClickable(not hidden)
                else:
                    if isinstance(view, ImageView):
                        view.setColorFilter(jint(on_sec_c), self._src_in)
                    elif isinstance(view, TextView):
                        view.setTextColor(on_sec_c)

                # Enforce current auto-immersive hidden state (keep Visibility == 0 so ChoiceBar.views() tracks it)
                if is_new or force or fade_settled:
                    view.setEnabled(not hidden)
                    view.setClickable(not hidden)
                    if is_bar:
                        for ci in range(int(view.getChildCount())):
                            ch = view.getChildAt(ci)
                            if ch is not None:
                                ch.setEnabled(not hidden)
                                ch.setClickable(not hidden)
                    if not self._swipe_active:
                        if hidden and float(view.getAlpha()) > 0.01:
                            view.animate().cancel()
                            view.setAlpha(0.0)
                        elif not hidden and float(view.getAlpha()) < 0.99:
                            view.animate().cancel()
                            view.setAlpha(1.0)
            except Exception as e:
                _log("m3e lyrics control style: %s" % e)

    def _restore_lyrics_controls(self):
        """Restores original layout/background of LyricFy ChoiceBar/save when switching off M3E."""
        for entry in list(self._styled_controls.values()):
            view, w, h, bm, me, pad, bg, elev = entry[:8]
            orig_fg = entry[8] if len(entry) > 8 else None
            try:
                self._invoke_release("sculpt.M3eControls", "releasePressMorph", view)
                view.animate().cancel()
                view.setTranslationX(0.0)
                view.setAlpha(1.0)
                view.setEnabled(True)
                view.setClickable(True)
                view.setPadding(*pad)
                view.setBackground(bg)
                if hasattr(view, "setForeground"):
                    view.setForeground(orig_fg)
                if hasattr(view, "setElevation"):
                    view.setElevation(elev)
                lp = view.getLayoutParams()
                if lp is not None:
                    lp.width = w
                    lp.height = h
                    lp.bottomMargin = bm
                    lp.setMarginEnd(me)
                    view.setLayoutParams(lp)
                if hasattr(view, "getChildCount"):
                    for ci in range(int(view.getChildCount())):
                        ch = view.getChildAt(ci)
                        if ch is not None:
                            ch.setEnabled(True)
                            ch.setClickable(True)
            except Exception:
                pass
        self._styled_controls.clear()
        self._styled_control_state.clear()

    def _is_p138(self):
        try:
            fold = getattr(self.player, "fold", None)
            return bool(fold is not None and getattr(fold, "on", False))
        except Exception:
            return False

    def _in_view(self, view, x, y):
        if view is None or view.getVisibility() != 0 or self._where is None:
            return False
        try:
            view.getLocationOnScreen(self._where)
            left, top = int(self._where[0]), int(self._where[1])
            return left <= x < left + int(view.getWidth()) and top <= y < top + int(view.getHeight())
        except Exception:
            return False

    def _in_lyrics_body(self, x, y):
        if self._inst_visible and self._in_view(self.inst_box, x, y):
            return True
        if self._in_view(self.swipe_guard, x, y):
            return True
        lv = getattr(self.player, "lyricsView", None)
        return self._in_view(lv, x, y) and not self._in_view(self.top_bar, x, y) and not self._in_view(self.progress_wrap, x, y)

    @staticmethod
    def _set_tabular_nums(text_view):
        try:
            text_view.setFontFeatureSettings("tnum")
        except Exception:
            pass

    @staticmethod
    def _set_fl_params(view, width, height, gravity, left=0, top=0, right=0, bottom=0):
        if view is None:
            return
        FLParams = jclass("android.widget.FrameLayout$LayoutParams")
        lp = FLParams(int(width), int(height), int(gravity))
        lp.setMargins(int(left), int(top), int(right), int(bottom))
        view.setLayoutParams(lp)

    @staticmethod
    def _attach_press_morph(view, rest_dp, press_dp, active_dp, bg_color, active_bg, active):
        fn = sculpt_method("sculpt.M3eControls", "attachPressMorph")
        if fn is not None:
            try:
                fn.invoke(
                    None,
                    view,
                    JInteger(int(rest_dp)),
                    JInteger(int(press_dp)),
                    JInteger(int(active_dp)),
                    JInteger(_signed(bg_color)),
                    JInteger(_signed(active_bg)),
                    JBoolean(bool(active)),
                )
                return
            except Exception:
                pass
        view.setBackground(_solid_drawable(active_bg if active else bg_color, float(active_dp if active else rest_dp)))

    @staticmethod
    def _set_press_morph(view, bg_color, active_bg, active):
        fn = sculpt_method("sculpt.M3eControls", "setPressMorphState")
        if fn is not None:
            try:
                fn.invoke(None, view, JInteger(_signed(bg_color)), JInteger(_signed(active_bg)), JBoolean(bool(active)))
                return
            except Exception:
                pass
        bg = view.getBackground()
        if bg is not None:
            try:
                bg.setColor(_signed(active_bg if active else bg_color))
            except Exception:
                pass

    @staticmethod
    def _invoke_release(cls_name, method_name, view):
        if view is None:
            return
        fn = sculpt_method(cls_name, method_name)
        if fn is not None:
            try:
                fn.invoke(None, view)
            except Exception:
                pass

    def _guarded(self, action):
        try:
            action()
        except Exception as e:
            if self.plugin is not None and hasattr(self.plugin, "report"):
                self.plugin.report("m3e lyrics", e)
            else:
                _log("m3e lyrics: %s" % e)
