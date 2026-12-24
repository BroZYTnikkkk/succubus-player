# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The player's backdrop and the glass under its tab bar, drawn in PlayerLayout.onDraw over the player's own
background and under its views (DrawHook). The pictures are made once per cover in sculpt.Backdrop."""

from java import jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import JINTS, PANEL_H, _dp, _log, sculpt_method
from .styles import style_of, theme_get, BACKDROP_COLOROS, BACKDROP_FROST, BACKDROP_GLOW, BACKDROP_GRADIENT, BACKDROP_LIQUID, BACKDROP_MUTED, \
    BACKDROP_STYLE

PLATES = (BACKDROP_FROST, BACKDROP_LIQUID, BACKDROP_COLOROS)  # kinds with a glass plate under the tab bar
PANEL_SHADE = 0.78  # how much of the player's own color lies under the tab bar over a blurred Canvas video
TAB_GLASS = "tabbar"  # the live glass under the tab bar (sculpt.Glass); more surfaces take other keys


def kind_of(plugin, own=None):
    """The backdrop drawn now: picked in the settings, or the design's (own; None: asked of the design)."""
    try:
        value = int(theme_get(plugin, "backdrop", BACKDROP_STYLE))
    except Exception:
        value = BACKDROP_STYLE
    if value == BACKDROP_STYLE:
        value = style_of(plugin).backdrop if own is None else own
    if plugin.power.cut_blur and value not in (BACKDROP_GRADIENT, BACKDROP_MUTED):  # no blur in them
        value = BACKDROP_GLOW
    return value


class Backdrop:
    # whether the live glass is attached: the Java frame draws the plate with it or without (frame.py)
    @property
    def glass(self):
        return self._glass

    @glass.setter
    def glass(self, value):
        changed = value != getattr(self, "_glass", None)
        self._glass = value
        link = getattr(self.plugin, "frame", None)
        if changed and link is not None:
            link.soon()

    def invalidate_box(self):
        self._plate_box = None
        self._plate_box_java = None
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.soon()  # the plate's new box, worked out between frames

    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.bitmap = None
        self.key = None
        self.kind_value = None
        self.strength = 0.5
        self.dark = True
        self.dark_of = None
        self.failed = False
        self.pending = None  # the plate's numbers, from draw to draw_plate in the same frame
        self.glass = False  # whether the live glass (sculpt.Glass) is attached under the tab bar
        self.holder = None
        self.glass_shown = False
        self.passing = False
        self.shade_paints = None
        self.shade_key = None
        self.base_color = None
        self.panel_paint = None
        self.panel_color = None
        self.painted = False
        self._draw_frame = None
        self._draw_plate = None
        self._shadow_moved = None
        self._kind_jint = None
        self._strength_jfloat = None
        self._density_jfloat = None
        self._neg_one = JFloat(-1.0)
        self._plate_box = None
        self._plate_box_java = None
        self._pending_plate = False
        self._has_bitmap = False
        self._has_canvas = False

    def settings_changed(self):
        self.kind_value = None
        self.key = None
        self._kind_jint = None
        self._strength_jfloat = None
        self._density_jfloat = None
        self._has_bitmap = False
        self.invalidate_box()
        inv = sculpt_method("sculpt.Backdrop", "invalidate")
        if inv is not None:
            inv.invoke(None)
        if self.glass:
            if self.kind() not in PLATES:
                self.hide_glass()
            self.log_glass_later()

    def kind(self):
        from . import theme_colors
        if theme_colors.own_background() or not theme_colors.use_cover(self.plugin, "backdrop"):
            self.strength = 0.0
            return BACKDROP_GLOW
        if self.kind_value is None:
            value = kind_of(self.plugin, self.player.style.backdrop)
            self.kind_value = value
            self.strength = max(0.0, min(100.0, float(theme_get(self.plugin, "blur_strength", 50)))) / 100.0
        return self.kind_value

    def is_dark(self, colors):
        from . import theme_colors
        background = theme_colors.background(colors, plugin=self.plugin, area="backdrop")
        if self.dark_of != background:
            self.dark_of = background
            self.dark = jclass("androidx.core.graphics.ColorUtils").calculateLuminance(background) < 0.5
        return self.dark

    def refresh(self, kind):
        cover = self.player.coverView
        message = cover.getMessageObject()
        bitmap = cover.getImageReceiver().getBitmap()
        if bitmap is None:
            return
        key = (None if message is None else message.getId(), bitmap.hashCode(), kind, self.strength)
        if key == self.key:
            return
        make = sculpt_method("sculpt.Backdrop", "make")
        if make is None:
            self.failed = True
            return
        made = make.invoke(None, bitmap, JInteger(kind), JFloat(float(self.strength)))
        if made is not None:
            self.bitmap = made
            self.key = key
            self.refresh_glass()  # its recording holds the old picture

    def draw(self, canvas):
        """The backdrop over the player's background, fading out where a Spotify Canvas video comes in."""
        if self.failed:
            return
        self._pending_plate = False
        self.passing = False
        kind = self.kind()
        player = self.player
        if kind == BACKDROP_GLOW and not player.style.cover_shadow:
            return
        method = self._draw_frame
        if method is None:
            method = self._draw_frame = sculpt_method("sculpt.Backdrop", "drawFrame")
            if method is None:
                self.failed = True
                return
        try:
            kind_j = self._kind_jint
            if kind_j is None:
                kind_j = self._kind_jint = JInteger(kind)
            strength_j = self._strength_jfloat
            if strength_j is None:
                strength_j = self._strength_jfloat = JFloat(float(self.strength))
            density_j = self._density_jfloat
            if density_j is None:
                density_j = self._density_jfloat = JFloat(self.plugin.density())
            flags = ((1 if player.style.cover_shadow else 0)
                     | (2 if player.style.shade else 0)
                     | (4 if self.plugin.canvas_in_cover else 0)
                     | (8 if self.plugin.video_cut() else 0)
                     | (16 if player.panel_hidden else 0)
                     | (32 if player.player_shift else 0)
                     | (64 if self.glass else 0)
                     | (0 if self.plugin.power.cut_glow else 128)  # Backdrop.LIVE_MOTION
                     | (256 if getattr(player.style, "shadow_pause", False) else 0))  # Backdrop.SHADOW_PAUSE
            swipe = player.canvas_swipe
            swipe_j = self._neg_one if swipe is None else JFloat(float(swipe[0]))
            res = int(method.invoke(
                None, canvas, player.sheet, player.layout, player.coverView,
                kind_j, strength_j, self.plugin.cover_radius_jfloat(), density_j, JINTS[flags], swipe_j))
            if res < 0:
                self.failed = True  # one report, then the player goes on without it
                why = sculpt_method("sculpt.Backdrop", "why")
                self.plugin.report("backdrop", RuntimeError(str(why.invoke(None)) if why is not None else "drawFrame"))
                return
            if res & 1:
                self.passing = True
                return
            self._pending_plate = bool(res & 2)
            self._has_canvas = bool(res & 4)
            self._has_bitmap = bool(res & 8)
        except Exception as e:
            self.failed = True  # one report, then the player goes on without it
            self.plugin.report("backdrop", e)

    def draw_shade(self, canvas, width, height, amount):
        """The webview player's .pshade: an ellipse from the top center going dark toward its edge (5 % to 55 % at
        70 % of its radii, 120 % of the width by 80 % of the height), and over it a fall from 15 % to 65 % black."""
        if self.shade_key != (width, height):
            self.shade_key = (width, height)
            from java import jarray, jfloat
            clamp = jclass("android.graphics.Shader$TileMode").CLAMP
            Paint = jclass("android.graphics.Paint")

            def black(alpha):
                value = int(round(alpha * 255)) << 24
                return jint(value - (1 << 32) if value >= (1 << 31) else value)

            rx = max(1.0, 1.2 * width)
            ry = max(1.0, 0.8 * height)
            radial = jclass("android.graphics.RadialGradient")(width / 2.0, 0.0, rx, jarray(jint)([black(0.05), black(0.55)]),
                                                               jarray(jfloat)([0.0, 0.7]), clamp)
            stretch = jclass("android.graphics.Matrix")()
            stretch.setScale(1.0, ry / rx, width / 2.0, 0.0)
            radial.setLocalMatrix(stretch)
            linear = jclass("android.graphics.LinearGradient")(0.0, 0.0, 0.0, float(max(1, height)), black(0.15), black(0.65), clamp)
            self.shade_paints = []
            for shader in (radial, linear):
                paint = Paint(1)
                paint.setShader(shader)
                self.shade_paints.append(paint)
        alpha = int(255 * max(0.0, min(1.0, amount)))
        for paint in self.shade_paints:
            paint.setAlpha(alpha)
            canvas.drawRect(0.0, 0.0, float(width), float(height), paint)

    def shade_panel(self, canvas, amount):
        """Over a blurred Canvas video the tab bar gets the player's own color under it: the tabs' screens end above
        the bar, so a bright video came through there as it is and the names of the tabs drowned in it."""
        if amount <= 0.01 or self.player.panel_hidden or (self.glass and self.plate_shown()):
            return
        f = self.plugin.sheet_fields
        colors = f.get(self.player.sheet, "colors")
        if colors is None:
            return
        mode = min(1.0, max(0.0, f.float(self.player.sheet, "modeProgress")))
        paint = self.panel_paint
        if paint is None:
            paint = self.panel_paint = jclass("android.graphics.Paint")()
        from . import theme_colors
        background = theme_colors.background(colors, plugin=self.plugin, area="backdrop")
        if background != self.panel_color:
            self.panel_color = background
            paint.setColor(jint(background))  # a bare int goes to setColor(long), which is another thing
        paint.setAlpha(int(255 * PANEL_SHADE * min(1.0, amount) * (1.0 - mode)))
        lay = self.player.layout
        left, top, right, bottom = self.player.dock_box()
        canvas.drawRect(float(left), float(top), float(right), float(bottom), paint)

    # -- the live glass

    def attach_glass(self):
        """The tab bar's glass, put right under the tabs in the player's drawing order: what is below it, it shows."""
        attach = sculpt_method("sculpt.Glass", "attach")
        if attach is None:
            return
        try:
            layout = self.player.layout
            index = layout.indexOfChild(self.player.tabs[0])
            # a plain FrameLayout with the glass inside: the player counts it with the tab bar (Player.panel_views)
            self.holder = attach.invoke(None, layout, TAB_GLASS, JInteger(index))
            self.glass = self.holder is not None
            self.log_glass_later()
        except Exception as e:
            self.glass = False
            self.plugin.report("glass", e)

    def log_glass_later(self):
        """A line in the log a moment after the glass changed: where it is and whether it draws live."""
        from android_utils import run_on_ui_thread

        def log():
            try:
                state = sculpt_method("sculpt.Glass", "state")
                if state is not None:
                    _log("glass: kind %s, %s" % (self.kind(), state.invoke(None, TAB_GLASS)))
            except Exception as e:
                _log("glass state: %s" % e)

        run_on_ui_thread(log, 2500)

    def refresh_glass(self):
        if self.glass:
            refresh = sculpt_method("sculpt.Glass", "refresh")
            if refresh is not None:
                refresh.invoke(None)

    def hide_glass(self):
        link = getattr(self.plugin, "frame", None)
        if link is not None:
            link.glass_hidden()
        if self.glass_shown:
            _log("glass hidden: kind %s, failed %s, panel hidden %s" % (self.kind(), self.failed, self.player.panel_hidden))
            self.glass_shown = False
            sculpt_method("sculpt.Glass", "hide").invoke(None, TAB_GLASS)

    def glass_box(self, width):
        """The glass under the tabs: frosted glass edge to edge and down over the navigation bar, a capsule over the
        bar's bottom for the rest (the navigation bar under it then shows what scrolls under it)."""
        lay = self.player.layout
        if self.player.dock_side != "bottom":
            if self.kind() == BACKDROP_FROST:
                return self.player.dock_box() + (0.0,)
            start, width = self.player.strip()
            inset = _dp(8)
            outer = (start + _dp(2), start + width - _dp(6)) if self.player.dock_side == "right" else (start + _dp(6), start + width - _dp(2))
            box = (outer[0], self.player.dock_top + inset, outer[1], lay.getHeight() - inset)
            return box + (float(min((box[2] - box[0]) / 2.0, _dp(28))),)
        left, content_width = self.player.content_span()
        right = left + content_width
        top = self.player.panel_top
        bottom = top + self.player.panel_h
        if self.kind() == BACKDROP_FROST:
            if self.player.landscape:
                return 0, top, lay.getWidth(), max(bottom, lay.getHeight()), 0.0
            return left, top, right, max(bottom, lay.getHeight()), 0.0
        inset = _dp(12) if self.kind() == BACKDROP_LIQUID else _dp(10)
        box = (left + inset, top + _dp(2), right - inset, bottom - _dp(6))
        return box + (float(min((box[3] - box[1]) / 2.0, _dp(28))),)

    def under_glass(self, roots, panel):
        """The tabs' screens go under the glass, the tab bar's own views over it, and the screens' lists scroll on
        under the tab bar. roots: the screens' root views; panel: the bar's views, bottom to top."""
        if not self.glass or not self.plate_shown():
            return False
        from java import jarray
        View = jclass("android.view.View")
        sculpt_method("sculpt.Glass", "front").invoke(None, TAB_GLASS, jarray(View)([v for v in panel if v is not None]))
        underlay = sculpt_method("sculpt.Glass", "underlay")
        # the bar and the navigation bar; with the bar at a side still the upright one's: a list gets its room once
        room = (max(self.player.panel_h, self.player.layout.getHeight() - self.player.panel_top) if self.player.dock_side == "bottom"
                else _dp(PANEL_H) + self.player.nav_bottom())
        for root in roots:
            underlay.invoke(None, root, JInteger(room))
        return True

    def draw_plate(self, canvas):
        """The glass under the tab bar, after the lyrics' own backdrop so that does not cover it."""
        pending, self._pending_plate = self._pending_plate, False
        if not pending or self.failed:
            if not self.passing:
                self.hide_glass()
            return
        method = self._draw_plate
        if method is None:
            method = self._draw_plate = sculpt_method("sculpt.Backdrop", "drawPlate")
            if method is None:
                self.failed = True
                return
        kind = self.kind()
        box_java = self._plate_box_java
        if box_java is None:
            width = self.player.layout.getWidth()
            if self.glass:
                box = self.glass_box(width)
            else:
                left, top, right, bottom = self.player.dock_box()
                if self.player.dock_side == "bottom":
                    left, right, bottom = 0, width, top + self.player.panel_h
                box = (left, top, right, bottom, 0.0)
            box_java = tuple(JFloat(float(v)) for v in box)
            if width > 0:
                self._plate_box = box
                self._plate_box_java = box_java
        try:
            res = int(method.invoke(
                None, canvas, box_java[0], box_java[1], box_java[2], box_java[3], box_java[4],
                self._kind_jint, self._strength_jfloat, self._density_jfloat,
                JBoolean.TRUE if self.glass else JBoolean.FALSE))
            if self.glass:
                if res < 0:
                    self.glass = False  # the picture-only plate below from now on
                    self.invalidate_box()
                    self._pending_plate = True
                    self.draw_plate(canvas)
                    return
                if not self.glass_shown:
                    _log("glass shown: box %s" % (self._plate_box,))
                    self.log_glass_later()
                self.glass_shown = True
        except Exception as e:
            self.failed = True
            self.plugin.report("backdrop plate", e)

    def shadow(self, canvas, colors):
        """Under the big cover while it stands still: a swipe between songs or tabs moves the cover, not this."""
        player = self.player
        cover = player.coverView
        # kept even when nothing is drawn, so shadow_moved does not ask for frames over and over
        scale = self.shadow_scale = self.cover_scale()
        if player.player_shift or cover.getPageOffset() != 0.0 or cover.getTransitionAlpha() < 0.5:
            return
        sf, f = self.plugin.sheet_fields, self.plugin.layout_fields
        mode = min(1.0, max(0.0, sf.float(player.sheet, "modeProgress")))
        alpha = cover.getAlpha() * (1.0 - mode)
        if alpha <= 0.01:
            return
        lay = player.layout
        # the cover shrinks on pause (its pauseScale spring, none in compact mode): the shadow shrinks with it, about
        # the same center, or its edge showed around the smaller cover
        size = f.float(lay, "coverSize")
        small = size * scale
        left = f.float(lay, "coverLeft") + (size - small) / 2.0
        top = f.float(lay, "coverTop") + (size - small) / 2.0
        sculpt_method("sculpt.Backdrop", "shadow").invoke(
            None, canvas, JFloat(float(left)), JFloat(float(top)), JFloat(float(small)),
            JFloat(float(_dp(self.plugin.cover_radius())) * scale), JFloat(float(_dp(100)) / 100.0), JFloat(float(alpha)),
            JBoolean(self.is_dark(colors)))

    def cover_scale(self):
        """How far the pause spring has shrunk the big cover, the way PlayerCoverView.onDraw scales it."""
        cover = self.player.coverView
        cf = self.plugin.cover_fields
        compact = min(1.0, max(0.0, cf.float(cover, "compact")))
        pause = cf.float(cover, "pauseScale")
        return pause + (1.0 - pause) * compact

    def shadow_moved(self):
        """The cover view is drawing itself: True when its pause spring has moved since the shadow was drawn."""
        try:
            method = self._shadow_moved
            if method is None:
                method = self._shadow_moved = sculpt_method("sculpt.Backdrop", "shadowMoved")
            if method is not None:
                return bool(method.invoke(None, self.player.coverView))
            return abs(self.cover_scale() - getattr(self, "shadow_scale", 1.0)) > 0.0005
        except Exception:
            return False

    def plate_shown(self):
        """Whether the tab bar sits on glass: its own divider line goes then."""
        return self.kind() in PLATES and not self.failed

    def can_cover_glow(self):
        """Cheap pre-check for RhythmVisibleHook before reading canvasProgress."""
        from . import theme_colors
        if theme_colors.own_background():
            return True  # the theme's own color, as it is picked: no glow over it
        return self.kind() != BACKDROP_GLOW and not self.failed and self._has_bitmap

    def covers_glow(self):
        """Whether the backdrop hides the player's glow completely: a blurred cover is drawn, no video comes in."""
        return (self.can_cover_glow()
                and (self.plugin.canvas_in_cover or self.player.canvas_amount() <= 0.0))

    def floating(self):
        """Whether the glass is a capsule floating over the bar's bottom (liquid and ColorOS), not edge to edge."""
        return self.kind() in (BACKDROP_LIQUID, BACKDROP_COLOROS) and not self.failed and not self.player.panel_hidden

    def dispose(self):
        self.bitmap = None
        self._has_bitmap = False
        self._plate_box = None
        self._plate_box_java = None
        if self.glass:
            try:
                sculpt_method("sculpt.Glass", "release").invoke(None)
            except Exception:
                pass
            self.glass = False
            self.holder = None
        release = sculpt_method("sculpt.Backdrop", "release")
        if release is not None:
            try:
                release.invoke(None)
            except Exception:
                pass
