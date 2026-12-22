# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import os
import time

from base_plugin import MethodHook
from java import cast, dynamic_proxy, jarray, jclass, jint, jlong
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .i18n import language, tr
from .common import CHECKS, ID_OPEN_SETTINGS, MEDIA_CONTROLLER, MODE_LYRICS, PANEL_ACTIVE, PLAYER_COVERS, RHYTHM_TAP, _dp, _log, run_on_work, sculpt_method
from . import profiler
from .music import local_path


_java_refs = {}


def _media_controller():
    inst = _java_refs.get("media")
    if inst is None:
        inst = _java_refs["media"] = jclass(MEDIA_CONTROLLER).getInstance()
    return inst


def _cls(name):
    found = _java_refs.get(name)
    if found is None:
        found = _java_refs[name] = jclass(name)
    return found


def _cover_delegate(delegate):
    return cast(_cls("com.exteragram.messenger.player.ui.PlayerCoverView$Delegate"), delegate)


class _Hook(MethodHook):
    def __init__(self, plugin, name):
        self.plugin = plugin
        self.name = name

    def fail(self, exc):
        self.plugin.report(self.name, exc)


class ConstructorHook(_Hook):
    def after_hooked_method(self, param):
        try:
            self.plugin.open_player(param.thisObject, param.args[0])
        except Exception as e:
            self.fail(e)


class LayoutHook(_Hook):
    """PlayerLayout.computeGeometry / onMeasure / onLayout, after the original."""

    def __init__(self, plugin, name, action):
        super().__init__(plugin, name)
        self.action = action

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player_for(param.thisObject)
            if player is not None:
                self.action(player, param)
        except Exception as e:
            self.fail(e)


class ModeSegmentsHook(_Hook):
    """PlayerLayout.layoutModeSegments: lyrics and queue join the icon row instead of the two wide segments."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player_for(param.thisObject)
            if player is not None:
                player.place_mode_buttons()
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class ModeSegmentColorsHook(_Hook):
    """applyModeSegment(ImageView, ExpressiveStateDrawable, PlayerColors): plain icon, accent when selected."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self._apply = None

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.style.containers:
                return  # the design keeps the player's own toggle containers
            view, background, colors = param.args[0], param.args[1], param.args[2]
            method = self._apply
            if method is None:
                method = self._apply = sculpt_method("sculpt.Backdrop", "applyModeSegment") or False
            if method and method.invoke(None, view, background, colors):
                param.setResult(None)
                return
            from . import theme_colors
            acc = int(theme_colors.accent(colors, plugin=self.plugin, area="controls"))
            tint = jclass("androidx.core.graphics.ColorUtils").blendARGB(colors.icon, acc, background.getSelectProgress())
            view.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(tint, jclass("android.graphics.PorterDuff$Mode").SRC_IN))
            background.setColors(tint, 0).setSelectedContainerColor(0)
            param.setResult(None)
        except Exception as e:
            self.fail(e)


class ColorsHook(_Hook):
    """MusicPlayerSheet.applyColors: what this plugin added follows the cover colors too.

    The client calls it on every frame of a 450 ms change of colors, which is just when the covers of a swipe are
    still moving: a step that comes sooner than STEP after the last one is left out (the last one never is)."""

    STEP = 0.032

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.last = 0.0
        self.moving = False
        self.skipped = False

    def before_hooked_method(self, param):
        self.skipped = self.moving = False
        try:
            player = self.plugin.player
            if player is None or player.sheet != param.thisObject:
                return
            self.moving = player.colors_moving()
            now = time.monotonic()
            if self.moving and now - self.last < self.STEP:
                self.skipped = True
                param.setResult(None)
                return
            self.last = now
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        if self.skipped:
            return
        try:
            player = self.plugin.player
            if player is not None:
                player.apply_colors(param.args[0], self.moving)
        except Exception as e:
            self.fail(e)


class SpeedColorsHook(_Hook):
    """applySpeedColors: the speed button is a plain label like its neighbours, without the outline, and gets a dot
    under it when the playing song has its own speed or tone."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self._apply = None
        self._dot_dp = None

    def after_hooked_method(self, param):
        try:
            speed = self.plugin.speed
            player = self.plugin.player
            clear_outline = not (player is not None and player.style.containers)
            show_dot = bool(speed is not None and speed._dot_ok and speed.active_per_song)
            method = self._apply
            if method is None:
                method = self._apply = sculpt_method("sculpt.Backdrop", "applySpeedColors") or False
            if method:
                if self._dot_dp is None:
                    from .speed import TOGGLE_DOT_DP
                    self._dot_dp = JFloat(float(TOGGLE_DOT_DP))
                if method.invoke(None, param.thisObject, param.args[0],
                                 JBoolean.TRUE if show_dot else JBoolean.FALSE,
                                 self._dot_dp,
                                 JBoolean.TRUE if clear_outline else JBoolean.FALSE):
                    return
            if speed is not None:
                speed.apply_button_colors(param.thisObject, param.args[0])
            if clear_outline:
                self.plugin.sheet_fields.get(param.thisObject, "speedBackground").setOutline(0, 1.0)
        except Exception as e:
            self.fail(e)


class _AreaColorsHook(_Hook):
    """Tells Java which PlayerColors to use for an area instead of the sheet's own (None: the sheet's)."""

    sent = None  # what Java was last given, in a tuple

    def send(self, name, own):
        if self.sent is not None and self.sent[0] is own:
            return
        self.sent = (own,)
        try:
            method = sculpt_method("sculpt.Frame", name)
            if method is not None:
                # in an array: a bare None would mean "no arguments" to invoke
                method.invoke(None, jarray(jclass("java.lang.Object"))([own]))
        except Exception as e:
            self.fail(e)


class ControlsColorsHook(_AreaColorsHook):
    """PlayerControlsView.setColors(tonal, onTonal, accent, onAccent): no containers, only the icons."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None:
                icon = int(param.args[1])
                param.args[0] = JInteger(0)
                param.args[2] = JInteger(0)
                param.args[3] = JInteger(icon)
                return
            from . import theme_colors
            given = self.plugin.sheet_fields.get(player.sheet, "colors")
            colors = theme_colors.source(given, self.plugin, "controls")
            if colors is not given:
                for i, name in enumerate(("tonal", "onTonal", "accent", "onAccent")):
                    param.args[i] = JInteger(int(getattr(colors, name)))
            # the lyrics, queue and speed buttons are painted in Java right after this
            self.send("controlColors", None if colors is given else colors)
            player.style.controls_colors(param.args, colors)
            from .styles import theme_get
            if colors is not None and int(theme_get(self.plugin, "play_style", 0)) == 1:
                # "Как в exteraGram": the client's own pill in the accent over any design
                tg = theme_colors.palette(colors, plugin=self.plugin, area="controls")
                param.args[2] = JInteger(int(tg["accent"]) if tg is not None else int(colors.accent))
                param.args[3] = JInteger(int(tg["onAccent"]) if tg is not None else int(colors.onAccent))
        except Exception as e:
            self.fail(e)


class SeekColorsHook(_Hook):
    """WavySeekBar.setColors(wave, track, buffer, bubble, bubble's text): the theme's when the buttons and the seek bar
    do not take the cover's colors (theme_colors.source)."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None or param.thisObject != player.seekBar:
                return
            from . import theme_colors
            given = self.plugin.sheet_fields.get(player.sheet, "colors")
            colors = theme_colors.source(given, self.plugin, "controls")
            if colors is given:
                return
            for i, name in enumerate(("wave", "track", "buffer")):
                param.args[i] = JInteger(int(getattr(colors, name)))
        except Exception as e:
            self.fail(e)


class GlowColorsHook(_AreaColorsHook):
    """RhythmBackground.setColors(glow, background, dark): the theme's when the backdrop does not take the cover's."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None:
                return
            from . import theme_colors
            given = self.plugin.sheet_fields.get(player.sheet, "colors")
            colors = theme_colors.source(given, self.plugin, "backdrop")
            if param.thisObject != self.plugin.sheet_fields.get(player.sheet, "rhythmBackground"):
                return
            self.send("backdropColors", None if colors is given else colors)
            if colors is given:
                return
            param.args[0] = colors.glow
            param.args[1] = JInteger(int(colors.background))
        except Exception as e:
            self.fail(e)


class ToggleSourceHook(_Hook):
    """The sheet's own buttons (shuffle, repeat, lyrics, queue, speed) take a PlayerColors: the theme's when the buttons
    do not take the cover's."""

    def __init__(self, plugin, name, index):
        super().__init__(plugin, name)
        self.index = index

    def before_hooked_method(self, param):
        try:
            from . import theme_colors
            given = param.args[self.index]
            colors = theme_colors.source(given, self.plugin, "controls")
            if colors is not given:
                param.args[self.index] = colors
        except Exception as e:
            self.fail(e)


class Remote:
    """The Succubus transport: a round play in the accent (its breathing halo is sculpt.PlayHalo, the view's
    background), the previous and the next on fixed places around it (the client places them by the play's width of
    the moment, which its own morph changes). Places from the controls view's own size; dp numbers are the design's."""

    GAP = 14.0  # dp: between the play and a skip button
    SKIP = 48.0  # dp: a skip button's box

    def skip(self, param):
        """drawSkip(canvas, rect, radius, drawable, flip): the skip on its fixed place."""
        view = param.thisObject
        dp = _dp(1)
        reach = view.getHeight() / 2.0 + self.GAP * dp + self.SKIP * dp / 2.0
        cx, cy = view.getWidth() / 2.0, view.getHeight() / 2.0
        center = cx + reach if bool(param.args[4]) else cx - reach
        half = self.SKIP * dp / 2.0
        param.args[1].set(center - half, cy - half, center + half, cy + half)

    def play(self, param):
        """drawPlay(canvas, rect, radius): a circle, smaller while pressed. The client animates the radius it hands
        here (36 dp paused, 24 dp playing, down to 16 dp pressed): only the press is read from it, down to 92 %
        as the webview's button did."""
        view = param.thisObject
        dp = _dp(1)
        radius = float(param.args[2])
        press = 1.0 if radius >= 24 * dp else max(0.0, (radius - 16 * dp) / (8.0 * dp))
        size = view.getHeight() * (0.92 + 0.08 * press)
        cx, cy = view.getWidth() / 2.0, view.getHeight() / 2.0
        param.args[1].set(cx - size / 2.0, cy - size / 2.0, cx + size / 2.0, cy + size / 2.0)
        param.args[2] = JFloat(float(size / 2.0))


class RoundPlayHook(_Hook):
    """PlayerControlsView.drawPlay and drawSkip: in the designs with round_play the play morphs, the skips stay (Remote)."""

    remote = None

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None or not player.style.round_play:
                return
            if RoundPlayHook.remote is None:
                RoundPlayHook.remote = Remote()
            if len(param.args) == 3:
                RoundPlayHook.remote.play(param)
            else:
                RoundPlayHook.remote.skip(param)
        except Exception as e:
            self.fail(e)


class CoverRectHook(_Hook):
    """PlayerCoverView.setCoverRect(left, top, size, radius, compact): the big cover's corners."""

    def before_hooked_method(self, param):
        try:
            compact = float(param.args[4])
            player = self.plugin.player
            if compact > 0.0 and player is not None and player.effects is not None:
                # toward the lyrics the cover does not shrink away: it grows and dissolves into the backdrop
                f = self.plugin.layout_fields
                lay = player.layout
                size = f.float(lay, "coverSize")
                grown = size * (1.0 + 0.6 * compact)
                param.args[0] = JFloat(float(f.float(lay, "coverLeft") - (grown - size) / 2.0))
                param.args[1] = JFloat(float(f.float(lay, "coverTop") - (grown - size) / 2.0))
                param.args[2] = JFloat(float(grown))
                param.args[3] = self.plugin.cover_radius_jfloat()
                param.args[4] = JFloat(0.0)
                param.thisObject.setAlpha(max(0.0, 1.0 - compact * 1.6))
                return
            if player is not None:
                player.apply_cover_alpha(mode=compact)
            else:
                param.thisObject.setAlpha(1.0)
            if compact <= 0.0:
                param.args[3] = self.plugin.cover_radius_jfloat()
            else:
                radius = self.plugin.cover_radius_px() * (1.0 - compact) + float(self.plugin.dp14_jfloat()) * compact
                param.args[3] = JFloat(float(radius))
        except Exception as e:
            self.fail(e)


class TransitionsHook(_Hook):
    """applyTransitions runs on every frame of a mode change: the album line leaves with the big cover.

    With Spotify Canvas the player moves the title aside for a thumbnail of the cover; here the cover stays big
    (CanvasLayoutHook), so the title stays where it is: the title's share of the Canvas is 0 while it runs."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.title_canvas = None
        self._canvas_field = None
        self._mode_field = None
        self._kbd_field = None

    def before_hooked_method(self, param):
        try:
            field = self._canvas_field
            if field is None:
                field = self._canvas_field = self.plugin.sheet_fields.field("canvasTitleProgress")
            value = field.getFloat(param.thisObject)
            if value != 0.0:
                self.title_canvas = value
                field.setFloat(param.thisObject, 0.0)
        except Exception as e:
            self.title_canvas = None
            self.fail(e)

    def after_hooked_method(self, param):
        if self.title_canvas is not None:
            try:
                self._canvas_field.setFloat(param.thisObject, float(self.title_canvas))
            except Exception as e:
                self.fail(e)
            self.title_canvas = None
        self.follow()

    def follow(self):
        """The album line, the heart and the title follow the mode change (sculpt.Frame asks for it only when what
        they depend on moved, on the cover only: elsewhere every call, the client sets them again each time)."""
        try:
            player = self.plugin.player
            if player is not None and player.album is not None:
                mode_field = self._mode_field
                if mode_field is None:
                    mode_field = self._mode_field = self.plugin.sheet_fields.field("modeProgress")
                kbd_field = self._kbd_field
                if kbd_field is None:
                    kbd_field = self._kbd_field = self.plugin.layout_fields.field("keyboardLayout")
                mode_progress = max(0.0, min(1.0, mode_field.getFloat(player.sheet)))
                keyboard = kbd_field.getBoolean(player.layout)
                if mode_progress == 0.0 and not player.landscape and not keyboard:
                    if player._album_alpha != 1.0:
                        player._album_alpha = 1.0
                        player.album.setAlpha(1.0)
                    if player._like_alpha != 1.0:
                        player._like_alpha = 1.0
                        player.like.setAlpha(1.0)
                        player.add.setAlpha(1.0)
                    player.recenter(0.0)
                    if not player._lyrics_at_zero:
                        player.lyrics_layout(0.0)
                        if getattr(player, "quality", None) is not None:
                            player.quality.mode(0.0)
                        player.hide_panel(False)
                        player._lyrics_at_zero = True
                else:
                    player._lyrics_at_zero = False
                    player._album_alpha = None
                    player._like_alpha = None
                    player.album.setAlpha(1.0 if player.landscape else 1.0 - mode_progress)
                    # the heart and the plus come and go the way the player's own heart would
                    alpha = 1.0 if player.landscape else player.profileButton.getAlpha()
                    player.like.setAlpha(alpha)
                    player.add.setAlpha(alpha)
                    player.recenter(mode_progress)
                    player.lyrics_layout(mode_progress)
                    if getattr(player, "quality", None) is not None:
                        player.quality.mode(mode_progress)
                    player.hide_panel(keyboard)
        except Exception as e:
            self.fail(e)


class ImmersiveHook(_Hook):
    """MusicPlayerSheet.setImmersive(value, animated): with a Spotify Canvas, a tap on the cover hid the times, the
    play buttons and the row under the cover, and moved the title and the seek bar up to the toolbar. Here the
    cover stays big (NoCanvasHook) and the layout does not move, so the player just lost its buttons. Never on."""

    def before_hooked_method(self, param):
        param.args[0] = JBoolean.FALSE


class NoCanvasHook(_Hook):
    """PlayerCoverView.setCurrentCanvas(amount) and its delegate's hasCanvas(message): the cover view never turns into
    the small thumbnail of exteraGram's Canvas mode. In that mode every slot is drawn at the thumbnail's place, so a
    swipe changed the song while the cover stood still. The video still fills the screen (the sheet's own
    canvasProgress); the cover is the big one, see-through by its alpha (Player.apply_cover_alpha)."""

    def before_hooked_method(self, param):
        if self.name == "hasCanvas":
            param.setResult(JBoolean.FALSE)
        else:
            param.args[0] = JFloat(0.0)


class RhythmVisibleHook(_Hook):
    """RhythmBackground.isVisible: under a blurred backdrop the glow is covered, so the player need not draw and
    animate it every frame (PlayerLayout.onDraw asks this before drawing it)."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self._canvas_field = None

    def before_hooked_method(self, param):
        try:
            if self.plugin.power.cut_glow:
                param.setResult(JBoolean.FALSE)
                return
            player = self.plugin.player
            backdrop = player.backdrop if player is not None else None
            if backdrop is None or not backdrop.can_cover_glow():
                return
            if self.plugin.canvas_in_cover or self.plugin.video_cut():
                param.setResult(JBoolean.FALSE)
                return
            if player.canvas_swipe is not None:
                if player.canvas_swipe[0] <= 0.0:
                    param.setResult(JBoolean.FALSE)
                return
            field = self._canvas_field
            if field is None:
                field = self._canvas_field = self.plugin.sheet_fields.field("canvasProgress")
            if field.getFloat(player.sheet) <= 0.0:
                param.setResult(JBoolean.FALSE)
        except Exception as e:
            self.fail(e)


class CanvasBackgroundHook(_Hook):
    """CanvasBackground.draw (SpotifyCanvasBackground before 13.2): with the video set inside the cover (canvas_place), the player draws no video
    behind itself; CoverDrawHook draws the same frames in the cover's square.

    During a swipe to another song the video stays where it is and goes out of focus (Player.swipe_canvas): the player's
    own draw keeps only its books, with the videos' alphas at nothing."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.swiping = False
        self.nothing = JFloat(0.0)

    def before_hooked_method(self, param):
        self.swiping = False
        player = self.plugin.player
        if player is not None:
            player.canvas_swipe = None
        if self.plugin.video_cut():
            self.plugin.canvas_pause_check(param.thisObject)
            param.setResult(JBoolean.FALSE)
            return
        if self.plugin.canvas_pause:
            self.plugin.canvas_pause_check(param.thisObject)  # a pause that came by another way than the hooks
        if self.plugin.canvas_in_cover:
            param.setResult(JBoolean.FALSE)
            return
        # draw(canvas, rect, radius, alpha, currentAlpha, offset, pageWidth, previousAlpha, nextAlpha)
        if player is not None and player.canvas_band and self.plugin.frame is not None and self.plugin.frame.on:
            param.args[4] = self.nothing  # the video stands between the header and the tab bar (CanvasFx.drawBand)
        if player is not None and not player.canvas_swipe_broken and param.args[5] and param.args[3] > 0.0:
            self.swiping = True
            self.current = param.args[4]
            param.args[4] = param.args[7] = param.args[8] = JFloat(0.0)

    def after_hooked_method(self, param):
        if not self.swiping:
            return
        self.swiping = False
        player = self.plugin.player
        if player is not None:
            player.swipe_canvas(param.thisObject, param.args)


class CanvasEnabledHook(_Hook):
    """CanvasRepository.isEnabled: while power saving cuts Canvas, new songs do not fetch or start video."""

    def before_hooked_method(self, param):
        if self.plugin.power.cut_canvas:
            param.setResult(JBoolean.FALSE)


class CoverDrawHook(_Hook):
    """PlayerCoverView.onDraw, after the covers: the Canvas video in the current cover's square (sculpt.CanvasFx)."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.method = None

    def before_hooked_method(self, param):
        """"Только за обложкой": the player draws the blurred video in the cover's square (DrawHook). The cover's
        springs (pause shrink, swipes) redraw only the cover view: when they move the square, the player draws
        again, a frame later. The same for the shadow under the cover, which the player draws too: with nothing
        else moving (a paused Canvas video) it stayed at the cover's playing size."""
        player = self.plugin.player
        if player is None or param.thisObject.hashCode() != player.cover_id:
            return
        try:
            backdrop = player.backdrop
            if backdrop is not None and player.style.cover_shadow and backdrop.shadow_moved():
                player.layout.invalidate()
                return
            if getattr(self.plugin, "canvas_blur_mode", 0) != 1 or self.plugin.canvas_in_cover:
                return
            if player.canvas_amount() > 0.01 and player.tab_amount() < 1.0 and player.cover_square_moved():
                player.layout.invalidate()
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        if not self.plugin.canvas_in_cover or self.plugin.video_cut():
            return
        player = self.plugin.player
        if player is None or param.thisObject.hashCode() != player.cover_id:
            return
        try:
            if self.method is None:
                from .common import sculpt_method
                self.method = sculpt_method("sculpt.CanvasFx", "inCover")
            if self.method is not None:
                self.method.invoke(None, player.sheet, param.thisObject, param.args[0])
        except Exception as e:
            self.method = None
            self.fail(e)


class DrawHook(_Hook):
    """PlayerLayout.onDraw, after the background and under the views: the visualizer."""

    def after_hooked_method(self, param):
        try:
            mark = profiler.Marks() if profiler.enabled() else None
            player = self.plugin.player_for(param.thisObject)
            if mark:
                mark("draw.player_for")
            if player is not None and getattr(player, "viewer_open", False):
                return  # LyricFy's full-screen viewer stands over the player: nothing here shows, nothing is asked
            if player is not None and player.visualizer is not None:
                canvas = param.args[0]
                visualizer = player.visualizer
                covered = player.library_visible() or player.queue_visible()
                if player.backdrop is not None:
                    player.backdrop.draw(canvas)  # the blurred cover or glass, by the design and "Фон"
                if mark:
                    mark("draw.backdrop")
                progress = visualizer.lyrics_progress() if not covered else 0.0
                if progress > 0.003 and player.effects is not None and player.style.lyrics_backdrop and not self.plugin.power.cut_blur:
                    player.effects.draw(canvas, min(1.0, progress))
                if player.backdrop is not None:
                    player.backdrop.draw_plate(canvas)
                if mark:
                    mark("draw.lyrics_backdrop")
                player.draw_canvas_fx(canvas)
                if mark:
                    mark("draw.canvas_blur")
                # over a Spotify Canvas video the bars stay away from the moving picture; the names a swipe brings in
                # are drawn as always, since the cover stays big there (NoCanvasHook)
                video = not covered and visualizer.bars is None and visualizer.video()
                if mark:
                    mark("draw.canvas_check")
                shift = player.player_shift
                if shift:
                    canvas.save()
                    canvas.translate(shift, 0.0)
                if not video or visualizer.bars is not None:
                    visualizer.draw(canvas)  # the Java frame sees the video itself, and must keep looking
                if mark:
                    mark("draw.visualizer")
                if player.peeks is not None and not covered and (getattr(visualizer, "raw_flags", 0) & 96) != 32:
                    player.peeks.draw(canvas, visualizer.colors)
                if shift:
                    canvas.restore()
                if mark:
                    mark("draw.peeks")
                # the file's tags arrive after bindMessage, with nothing to tell when
                now = time.monotonic()
                if now - player.album_checked > 1.0:
                    player.album_checked = now
                    player.update_album()
                if mark:
                    mark("draw.album")
        except Exception as e:
            self.fail(e)


class CoverSwapHook(_Hook):
    """PlayerCoverView.setCover(message, animated, direction): after a swipe the cover view makes the neighbor's
    slot the current one and loads nothing if that slot already holds this very song. The neighbor was loaded for
    the swipe, from a preview or a small copy, maybe before the file's cover was read: the playing song then kept
    that, or an empty cover. Here the playing song is loaded again only if needed (or starts full-res async)."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.swapped = False
        self.msg = None

    def before_hooked_method(self, param):
        try:
            cover = param.thisObject
            f = self.plugin.cover_fields
            waiting = f.int(cover, "awaitingDirection")
            neighbor = f.int(cover, "neighbor")
            self.swapped = (waiting != 0 and neighbor >= 0 and f.int(cover, "neighborDirection") == waiting
                            and f.get(cover, "messages")[neighbor] == param.args[0])
            self.msg = param.args[0] if self.swapped else None
        except Exception as e:
            self.swapped = False
            self.msg = None
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            cover = param.thisObject
            if player is not None and player._is_m3e():
                player._check_m3e_song_changed(force=True)
            if not self.swapped:
                return
            self.swapped = False
            msg, self.msg = self.msg, None
            cover = param.thisObject
            f = self.plugin.cover_fields
            current = f.int(cover, "current")
            if bool(f.get(cover, "placeholders")[current]):
                cover.refreshCover()
                return
            path = audio_file(msg)
            if path is not None:
                if full_cover_of(path) is not None or self.plugin.music.covers.big(path) is None:
                    cover.refreshCover()
                else:
                    # neighbor slot already displays the 1080 px big cover: kick off full-res decode without re-setting it
                    load_full_cover(self.plugin, path)
                return
            cover.refreshCover()
        except Exception as e:
            self.fail(e)


class SwipeHook(_Hook):
    """onSwipe(direction) of the cover view's delegate: the song of a swipe is changed once its cover has landed. The
    change takes the UI thread 100 ms and more, and the client made it right as the finger let go: the covers stopped
    in mid-air. The cover view waits for an answer as it is (awaitingDirection): it brings the neighbor to the middle
    and keeps it there. A finger on the cover before that changes the song at once (CoverTouchHook)."""

    STEP_MS = 8
    LONGEST = 0.45  # seconds: the cover never got there (the player closed, its size changed)
    QUICKER = 2.5  # the cover's spring while it lands, against the client's: the song is heard that much sooner

    def __init__(self, plugin, name, method):
        super().__init__(plugin, name)
        self.method = method
        self.waiting = None  # (delegate, player, direction, song, since)
        self.stiffness = None  # the client's own
        self.through = False

    def before_hooked_method(self, param):
        player = self.plugin.player
        if self.through or player is None or self.waiting is not None:
            return
        try:
            direction = int(param.args[0])
            self.waiting = (param.thisObject, player, direction, self.song(), time.monotonic())
            player.landing = direction
            player.hold_behind()
            param.setResult(None)
            self.later()
            self.hurry(player.coverView, self.QUICKER)
        except Exception as e:
            self.waiting = None
            player.landing = 0
            self.fail(e)
            return
        try:
            from java import cast
            from . import words
            # the sheet's delegate is an anonymous class: called through its public interface
            delegate = cast(jclass("com.exteragram.messenger.player.ui.PlayerCoverView$Delegate"), param.thisObject)
            words.leave(self.plugin, player, direction, delegate.getNeighbor(direction))
        except Exception as e:
            self.fail(e)  # the words then change after the landing, as with the buttons

    def hurry(self, cover, times):
        """The spring that brings the covers to their places, this many times as stiff as the client made it."""
        try:
            spring = self.plugin.cover_fields.get(cover, "offsetSpring").getSpring()
            if self.stiffness is None:
                self.stiffness = float(spring.getStiffness())
            spring.setStiffness(self.stiffness * times)  # a plain float: Chaquopy has no way from Float to float here
        except Exception as e:
            _log("swipe spring: %s" % type(e).__name__)

    @staticmethod
    def song():
        playing = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
        return None if playing is None else (playing.getDialogId(), playing.getId())

    def later(self):
        from android_utils import run_on_ui_thread
        run_on_ui_thread(self.look, self.STEP_MS)

    def look(self):
        if self.waiting is None:
            return
        _, player, direction, _, since = self.waiting
        if player is not self.plugin.player:
            self.waiting = None
            return
        try:
            cover = player.coverView
            page = float(cover.getPageWidth())
            left = abs(float(cover.getPageOffset()) + direction * page)
            if left > page * 0.02 and time.monotonic() - since < self.LONGEST:
                self.later()
                return
        except Exception as e:
            _log("swipe landing: %s" % type(e).__name__)
        self.land()

    def land(self):
        """Changes the song of the swipe now, if that is still to be done."""
        if self.waiting is None:
            return
        delegate, player, direction, song, _ = self.waiting
        self.waiting = None
        self.hurry(player.coverView, 1.0)
        self.through = True
        try:
            if self.song() == song:
                self.method.invoke(delegate, JInteger(direction))
                if player._is_m3e():
                    player._check_m3e_song_changed(force=True)
            else:
                player.coverView.cancelPendingSwipe()  # the song ended or a button changed it meanwhile
        except Exception as e:
            self.fail(e)
        finally:
            player.landing = 0
            self.through = False


class ShowMenuHook(_Hook):
    """MusicPlayerSheet.showMenu: the ⋯ opens the song's own menu; if that fails, the player's own one still opens."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.open_song_menu():
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class LyricsStateHook(_Hook):
    """LyricsView.setState: the offer to look a text up names only one service, and there are more."""

    def before_hooked_method(self, param):
        try:
            # a language the plugin has no words for keeps exteraGram's own sentence
            if "LRCLIB" in str(param.args[2] or "") and language() in ("ru", "uk", "en"):
                param.args[2] = tr("Название и исполнитель уйдут сервисам поиска текстов, а не через Telegram.")
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.effects is not None:
                player.effects.full_button(param.thisObject)  # shown with a text, hidden without
                player.effects.state(param.thisObject)
        except Exception as e:
            self.fail(e)


class LyricsPositionHook(_Hook):
    """LyricsView.setPosition: the lines' blur follows the current line."""

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.effects is not None:
                player.effects.position(param.thisObject)
        except Exception as e:
            self.fail(e)


class LyricsSetHook(_Hook):
    """LyricsView.setLyrics: new line views, which take the chosen alignment."""

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.effects is not None:
                player.effects.lyrics_set(param.thisObject)
        except Exception as e:
            self.fail(e)


class LyricsHook(_Hook):
    """LyricsRepository.requestLrclib, on its own thread: the extensions are asked first, LRCLIB when they have nothing."""

    def before_hooked_method(self, param):
        upgrade = getattr(self.plugin, "lyrics_upgrade", None)
        try:
            if upgrade is not None and upgrade.legacy_lookup(param):
                return  # exteraGram 13.1: LyricFy answered (lyrics_more.Upgrade.legacy_lookup)
        except Exception as e:
            _log("lyricfy lookup: %s" % e)
        extensions = self.plugin.extensions  # the module mornye_search
        if extensions is None:
            return
        try:
            found = extensions.lyrics_for(param.args[0])
            if found is not None:
                param.setResult(found)
        except Exception as e:
            _log("lyrics from extensions: %s" % e)


class LyricsRequestHook(_Hook):
    """LyricsRepository.request, on exteraGram's lyrics thread: LyricFy looks first, the client's search after it
    only when LyricFy has nothing timed (lyrics_more.Upgrade)."""

    def __init__(self, plugin, name, upgrade):
        super().__init__(plugin, name)
        self.upgrade = upgrade

    def before_hooked_method(self, param):
        try:
            self.upgrade.before_request(param)
        except Exception as e:
            _log("lyricfy lookup: %s" % e)

    def after_hooked_method(self, param):
        try:
            self.upgrade.after_request(param)
        except Exception as e:
            _log("lyricfy lookup: %s" % e)


class LyricsShowHook(_Hook):
    """MusicPlayerSheet.showLyrics and showLyricsState, before: the old song's text plays on through a crossfade
    (lyrics_next.LyricsNext)."""

    def __init__(self, plugin, name, action):
        super().__init__(plugin, name)
        self.action = action

    def before_hooked_method(self, param):
        try:
            self.action(param)
        except Exception as e:
            self.fail(e)


class LyricsCacheHook(_Hook):
    """MusicPlayerSheet.loadLyrics (before) and LyricsRepository.readDisk (after): the client's caches step aside for a
    song LyricFy has not looked for yet (lyrics_more.Upgrade)."""

    def __init__(self, plugin, name, action):
        super().__init__(plugin, name)
        self.action = action

    def before_hooked_method(self, param):
        if self.name in ("loadLyrics", "fromTags"):
            try:
                self.action(param)
            except Exception as e:
                _log("lyricfy cache: %s" % e)

    def after_hooked_method(self, param):
        if self.name == "readDisk":
            try:
                self.action(param)
            except Exception as e:
                _log("lyricfy cache: %s" % e)


class CoverTouchHook(_Hook):
    """PlayerCoverView.dispatchTouchEvent: the cover's touches also go to the player's taps (a tap, a long press);
    the cover view itself handles them as before, so a swipe is still a swipe."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and param.thisObject.hashCode() == player.cover_id:
                event = param.args[0]
                action = event.getActionMasked()
                quality = getattr(player, "quality", None)
                if quality is not None and (action == 0 or quality.pressed is not None) and quality.touch(param.thisObject, event):
                    param.setResult(JBoolean.TRUE)  # a tap on the quality pill, which lies under the cover view
                    return
                if action == 0:
                    if player.landing and self.plugin.swipe_hook is not None:
                        self.plugin.swipe_hook.land()  # the next swipe already: the last one's song starts now
                    player.hold_behind()  # it may become a swipe to another song
                swipes = getattr(player, "swipes", None)
                if swipes is not None and (action == 0 or swipes.start is not None or swipes.active) and swipes.touch(param.thisObject, event):
                    param.setResult(JBoolean.TRUE)  # up or down: the volume, the brightness, the cover's alpha
                    return
                if player.taps is not None and (action == 0 or player.taps.inside):
                    player.taps.cover_touch(param.thisObject, event)
        except Exception as e:
            self.fail(e)


class NeighborHook(_Hook):
    """MusicPlayerSheet.getNeighborMessage(direction): exteraGram gives no neighbor while the queue plays mixed, so
    a swipe showed an empty cover. The mixed queue has one too: the song MediaController would play next."""

    def before_hooked_method(self, param):
        try:
            if jclass("org.telegram.messenger.SharedConfig").shuffleMusic:
                from .peeks import shuffled_neighbor
                param.setResult(shuffled_neighbor(self.plugin.media_fields, int(param.args[0]), self.plugin.new_round))
        except Exception as e:
            self.fail(e)


class RhythmHook(_Hook):
    """updateRhythm: the analyzer also runs for the visualizer, even with the rhythm background off.

    Under a tab only the glow shows. It keeps moving unless the "living glow" setting is off: the moving
    background redraws the whole screen 120 times a second even while a list stands still, which warms the phone."""

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None:
                return
            sheet = param.thisObject
            power = self.plugin.power
            background = self.plugin.sheet_fields.get(sheet, "rhythmBackground")
            from .styles import theme_get
            covered = player.library_visible() or player.queue_visible()
            if covered and (power.cut_tab_glow or not theme_get(self.plugin, "glow_under_tabs", True)):
                jclass(RHYTHM_TAP).setEnabled(False)
                if background is not None:
                    background.setAnimating(False)
                    background.setParticlesEnabled(False)
                return
            if power.cut_glow and background is not None:
                background.setActive(False)
                background.setAnimating(False)
                background.setParticlesEnabled(False)
            elif power.cut_particles and background is not None:
                background.setParticlesEnabled(False)
            vis_on = not power.cut_vis and (theme_get(self.plugin, "vis_top", True) or theme_get(self.plugin, "vis_bottom", True))
            if vis_on:
                shown = sheet.isShowing() and not sheet.isDismissed() and player.layout.getWindowVisibility() == 0
                jclass(RHYTHM_TAP).setEnabled(bool(shown))
            elif power.cut_glow:
                jclass(RHYTHM_TAP).setEnabled(False)
        except Exception as e:
            self.fail(e)


class SwitcherTextHook(_Hook):
    """ClippingTextViewSwitcher.setText(CharSequence, boolean): suppresses the client's own clip animation during
    bindMessage so sculpt.Words owns the transition without two animations fighting on the same views."""

    def before_hooked_method(self, param):
        if not getattr(self.plugin, "_suppress_switcher", False):
            return
        player = self.plugin.player
        if player is None:
            return
        try:
            target = param.thisObject
            if target == player.titleView or target == player.artistView:
                param.args[1] = JBoolean(False)
        except Exception as e:
            self.fail(e)


class BindHook(_Hook):
    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.same = False

    def before_hooked_method(self, param):
        self.same = False
        try:
            player = self.plugin.player
            playing = last = None
            if player is not None and player.sheet == param.thisObject:
                playing = _media_controller().getPlayingMessageObject()
                last = self.plugin.sheet_fields.get(param.thisObject, "lastMessageObject")
                self.same = playing is not None and last is not None and playing == last
            from . import words
            words.before_bind(self.plugin, param.thisObject, bool(param.args[1]), playing=playing, last=last)
        except Exception as e:
            self.plugin._suppress_switcher = False
            self.plugin._words_pending = None
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None:
                player._lyrics_at_zero = False
                player._album_alpha = None
                player._like_alpha = None
                if player._is_m3e():
                    reset_tr = sculpt_method("sculpt.Frame", "resetTransportTouch")
                    if reset_tr is not None:
                        try:
                            reset_tr.invoke(None)
                        except Exception:
                            pass
                    if player.controlsView is not None:
                        player.controlsView.invalidate()
                from . import words
                if player.active_tab != PANEL_ACTIVE:
                    # a tab covers the big player: defer its hidden views until song_settled or show_tab(PANEL_ACTIVE)
                    player.bind_dirty = True
                    if not self.same:
                        recheck_colors(self.plugin)
                        if player.queue_visible():
                            player.queue_screen.playing_changed()
                    return
                if self.same and not player.bind_dirty:
                    # client bound the exact same song again (e.g. play/pause or duplicate notify): skip heavy refresh
                    if player._is_m3e():
                        player.style.m3e_apply_tray()
                    return
                player.bind_dirty = False
                in_wave = self.plugin._words_pending is not None
                if in_wave:
                    new_album = player.album_text()
                else:
                    player.update_album(animate=words.moving(player))
                player.update_like()
                self.empty_cover(player)
                want_neighbor_covers(self.plugin, player)
                if getattr(player, "quality", None) is not None:
                    player.quality.update()
                if in_wave:
                    words.after_bind(self.plugin, param.thisObject, new_album)
                    player.recenter()
                if player._is_m3e():
                    player.style.m3e_apply_tray()
                    player.style.m3e_update_top_right()
                    player._check_m3e_song_changed(force=not self.same)
                recheck_colors(self.plugin)
                if player.queue_visible():
                    player.queue_screen.playing_changed()
        except Exception as e:
            self.fail(e)
        finally:
            self.plugin._suppress_switcher = False
            self.plugin._words_pending = None


def _empty_cover(plugin, player):
    """The current slot shows the empty note although the cover of its song is kept by now: drawn again."""
    try:
        f = plugin.cover_fields
        cover = player.coverView
        current = f.int(cover, "current")
        if not f.get(cover, "placeholders")[current]:
            return
        path = local_path(f.get(cover, "messages")[current])
        if path is not None and plugin.music.covers.cached(path)[1] is not None:
            cover.refreshCover()
    except Exception as e:
        _log("empty cover: %s" % e)


BindHook.empty_cover = staticmethod(lambda player: _empty_cover(player.plugin, player))


class SettingsFillHook(_Hook):
    """PlayerSettingsSheet.fillItems(items, adapter): this plugin's settings live in the player's own sheet."""

    def after_hooked_method(self, param):
        try:
            self.plugin.fill_settings(param.args[0])
        except Exception as e:
            self.fail(e)


class SettingsClickHook(_Hook):
    """PlayerSettingsSheet.onItemClick(item, view): the switches of this plugin."""

    def before_hooked_method(self, param):
        try:
            item_id = int(param.args[0].id)
            if item_id == ID_OPEN_SETTINGS:
                param.thisObject.dismiss()
                self.plugin.open_settings_tab()
                param.setResult(None)
                return
            key = CHECKS.get(item_id)
            if key is None:
                return
            value = not self.plugin.get_setting(key, True)
            self.plugin.set_setting(key, value)
            param.args[1].setChecked(value)
            self.plugin.settings_changed()
            param.setResult(None)
        except Exception as e:
            self.fail(e)


class BackHook(_Hook):
    """MusicPlayerSheet.onBackPressed: inside the media library, back goes up one level at a time; from the
    queue tab it goes to the player tab, the way it leaves the library, instead of closing the player."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.wants_back():
                player.go_back()
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class ShareInHook(_Hook):
    """LaunchActivity.onNewIntent(Intent): whatever Telegram opens from outside (a file or text shared into it, a link,
    a tap on a message notification) shows under the player's window, out of sight. The player just closes (BroNik
    2026-12-11) and is not opened again. It stays for the launcher icon, the music notification (it opens the player)
    and a link to one of the player's own settings (SettingLinkHook opens it on that setting)."""

    KEEP = ("android.intent.action.MAIN", "com.tmessages.openplayer")

    def before_hooked_method(self, param):
        try:
            intent = param.args[0]
            player = self.plugin.player
            if intent is None or player is None or player.sheet.isDismissed():
                return
            if str(intent.getAction()) in self.KEEP:
                return
            data = intent.getDataString()
            if data is not None and "exteraSettings" in str(data) and "succubus_player" in str(data):
                return
            player.sheet.dismiss()
        except Exception as e:
            self.fail(e)


class PredictiveBackHook(_Hook):
    """BottomSheet's OnBackAnimationCallback. With predictive back on (Android 13+), the back gesture and key
    reach this callback, whose onBackInvoked dismisses the sheet without asking onBackPressed: the player's own
    way back out of lyrics and queue, and the library's, never run. While the player has somewhere to go back
    to, the closing preview is skipped and the back is a step back, cancelled the way BottomSheet cancels it
    when its delegate refuses to be dismissed."""

    def __init__(self, plugin, name, kind):
        super().__init__(plugin, name)
        self.kind = kind
        self.outer = None

    def sheet(self, callback):
        if self.outer is None:
            field = callback.getClass().getDeclaredField("this$0")
            field.setAccessible(True)
            self.outer = field
        return self.outer.get(callback)

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None or not player.sheet.equals(self.sheet(param.thisObject)) or not player.wants_back():
                return
            if self.kind == "invoked":
                param.thisObject.onBackCancelled()
                player.go_back()
            param.setResult(None)
        except Exception as e:
            self.fail(e)


class SwipeAreaHook(_Hook):
    """isSwipeDismissArea(x, y): the lists scroll under the finger, so only the screen's header drags the player down."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and (player.library_visible() or player.queue_visible()):
                if float(param.args[1]) >= self.plugin.layout_fields.int(player.layout, "headerBottom"):
                    param.setResult(JBoolean.FALSE)
            elif player is not None and self.plugin.sheet_fields.float(player.sheet, "modeProgress") < 0.01:
                # up and down on the cover set the volume and the rest (CoverSwipes): the player closes from elsewhere
                cover = player.coverView
                x = float(param.args[0]) - player.layout.getX() - cover.getX()
                y = float(param.args[1]) - player.layout.getY() - cover.getY()
                if cover.getCoverRect().contains(x, y):
                    param.setResult(JBoolean.FALSE)
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        """Without the Player button the player open whole is not dragged away: the same drag folds it; nor is the Queue
        opened from it: that drag goes back to the player (fold.py)."""
        try:
            player = self.plugin.player
            if player is not None and (player.fold.expanded() or player.fold.returns()):
                player.fold.area = bool(param.getResult())
                param.setResult(JBoolean.FALSE)
        except Exception as e:
            self.fail(e)


class ArtworkHook(_Hook):
    """MessageObject.getArtworkUrl(boolean): the file's own cover for a song from the library, never a search by title."""

    def before_hooked_method(self, param):
        try:
            path = local_path(param.thisObject)
            if path is not None:
                param.setResult(self.plugin.music.covers.get(path))
        except Exception as e:
            self.fail(e)


_audio_files = {}  # (account, dialog_id, msg_id) -> (path_or_none, monotonic_time)


def _msg_key(message):
    return (int(message.currentAccount), int(message.getDialogId()), int(message.getId()))


def audio_file(message):
    """The song's file on the phone: a library song's own, or a Telegram song's once it is downloaded; else None."""
    path = local_path(message)
    if path is not None:
        return path
    try:
        if message is None or not message.isMusic():
            return None
        key = _msg_key(message)
        now = time.monotonic()
        cached = _audio_files.get(key)
        if cached is not None:
            cached_path, checked_at = cached
            if cached_path is not None:
                if now - checked_at < 15.0 or os.path.exists(cached_path):
                    if now - checked_at >= 15.0:
                        _audio_files[key] = (cached_path, now)
                    return cached_path
                _audio_files.pop(key, None)
            elif now - checked_at < 2.0:
                return None
        attach = str(message.messageOwner.attachPath or "")
        if attach and os.path.exists(attach):
            if len(_audio_files) >= 96:
                _audio_files.clear()
            _audio_files[key] = (attach, now)
            return attach
        loader = _cls("org.telegram.messenger.FileLoader").getInstance(message.currentAccount)
        file = loader.getPathToMessage(message.messageOwner)
        result = str(file.getAbsolutePath()) if file is not None and file.exists() else None
        if len(_audio_files) >= 96:
            _audio_files.clear()
        _audio_files[key] = (result, now)
        return result
    except Exception:
        return None


def want_big_covers(plugin, paths):
    """Big covers for these songs' files; the song in the cover view's middle is drawn again once its own is made."""

    def made(path):
        def redraw():
            """Each slot of the cover view showing this song loads it again: the middle one, and a swipe's neighbor
            that came in with the small thumbnail while its file was still being read."""
            try:
                player = plugin.player
                if player is None:
                    return
                f = plugin.cover_fields
                cover = player.coverView
                messages = f.get(cover, "messages")
                current = f.int(cover, "current")
                for slot in range(len(messages)):
                    if messages[slot] is None or audio_file(messages[slot]) != path:
                        continue
                    if slot == current:
                        cover.refreshCover()
                    else:
                        # PlayerCoverView.COVER_SIZE_DP, the size the cover view asks for
                        shown = _cls(PLAYER_COVERS).setCover(f.get(cover, "receivers")[slot], messages[slot], jint(360), True)
                        f.get(cover, "placeholders")[slot] = not shown
                        cover.invalidate()
            except Exception as e:
                _log("big cover redraw: %s" % e)

        from android_utils import run_on_ui_thread
        run_on_ui_thread(redraw)

    plugin.music.covers.want_big(paths, made)


def want_neighbor_covers(plugin, player):
    """The playing song's neighbors get their big covers ahead: the cover view loads a neighbor only when a swipe
    starts, and then it shows whatever is ready. A Telegram song not downloaded yet has no file to read: its
    picture from the web (the big artwork) is fetched ahead instead, where the client fetched only the small one.
    Disk checks run on sculptWork so bindMessage never stats FUSE storage on the UI thread."""
    try:
        cover = player.coverView
        f = plugin.cover_fields
        delegate = f.get(cover, "delegate")
        if delegate is not None:
            # the sheet's delegate is an anonymous class: called through its public interface
            delegate = _cover_delegate(delegate)
        songs = [f.get(cover, "messages")[f.int(cover, "current")]]
        if delegate is not None:
            songs += [delegate.getNeighbor(d) for d in (1, -1)]
        songs = [s for s in songs if s is not None]
        if not songs:
            return

        def work():
            try:
                paths = []
                web = []
                for song in songs:
                    path = audio_file(song)
                    if path is not None:
                        paths.append(path)
                    else:
                        web.append(song)
                if paths:
                    want_big_covers(plugin, paths)
                if web:
                    def preload():
                        if plugin.player is None:
                            return
                        loader = _cls("org.telegram.messenger.ImageLoader").getInstance()
                        for song in web:
                            url = song.getArtworkUrl(False)
                            if url:
                                loader.preloadArtwork(url)

                    from android_utils import run_on_ui_thread
                    run_on_ui_thread(preload)
            except Exception as e:
                _log("neighbor covers: %s" % e)

        run_on_work(work)
    except Exception as e:
        _log("neighbor covers: %s" % e)


class CoverSourceHook(_Hook):
    """PlayerCovers.setCover: the playing song's big cover would come from the file's own picture, cut to a square
    by the view; a song from the phone shows the square cover kept by this plugin instead, the whole picture in it."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.told = set()  # songs whose missing cover was written to the log once
        self._size_cache = None

    def before_hooked_method(self, param):
        if not bool(param.args[3]):
            return
        try:
            if self.big_cover(param):
                return
        except Exception as e:
            self.fail(e)
        try:
            message = param.args[1]
            path = local_path(message)
            if path is None:
                self.plugin.cover_from_cache = False
                return
            covers = self.plugin.music.covers
            known, jpg = covers.cached(path)
            self.plugin.cover_from_cache = jpg is not None
            if path not in self.told:
                # one line per song for the next time a cover stays empty: what the cache and its queue knew
                if len(self.told) >= 512:
                    self.told.clear()
                self.told.add(path)
                size = os.path.getsize(jpg) if jpg is not None and os.path.exists(jpg) else -1
                _log("cover: %s read %s, kept %s (%d bytes), queue %s, waiting %d, last step %.0f s ago" % (
                    path.rsplit("/", 1)[-1], known, jpg is not None, size, covers.working, len(covers.wanted),
                    time.time() - covers.beat))
        except Exception as e:
            self.plugin.cover_from_cache = False
            self.fail(e)

    def after_hooked_method(self, param):
        if self.plugin.cover_from_cache:
            self.plugin.cover_from_cache = False

    def big_cover(self, param):
        """The big cover (the playing song and a swipe's neighbor alike) from the song's file, at most 1080 px: the
        client showed a neighbor's small Telegram thumbnail stretched over the screen, and the playing song's own
        picture up to 1280 px. Not made yet: the client's way this time, the file is read for the next."""
        receiver, message = param.args[0], param.args[1]
        path = audio_file(message)
        if path is None:
            return False
        if _is_playing(message):
            # the playing song from the file's own picture, as sharp as the screen shows it; only one is kept
            full = full_cover_of(path)
            if full is not None:
                receiver.setImageBitmap(full)
                param.setResult(JBoolean.TRUE)
                return True
            load_full_cover(self.plugin, path)
        covers = self.plugin.music.covers
        jpg = covers.big(path)
        if jpg is None:
            want_big_covers(self.plugin, [path])
            return False
        # the client's filter (360 dp) has ImageLoader shrink the picture to about 540 px: asked for at the big
        # cover's own size instead, so the 1080 px copy is drawn as it is
        req = int(param.args[2])
        if self._size_cache is None or self._size_cache[0] != req:
            from .common import BIG_COVER_SIZE
            density = float(_cls("org.telegram.messenger.AndroidUtilities").density) or 1.0
            side = max(req, int(BIG_COVER_SIZE / density) + 1)
            self._size_cache = (req, "%d_%d" % (side, side))
        size = self._size_cache[1]
        thumb = _cls(PLAYER_COVERS).getThumbLocation(message)
        receiver.setImage(_cls("org.telegram.messenger.ImageLocation").getForPath(jpg), size, thumb, size, jlong(0), None, message, jint(1))
        param.setResult(JBoolean.TRUE)
        return True


# the playing song's cover from the file's own picture, about twice as many pixels as it takes on the screen: one at a
# time, the last song's is let go. Not its full size: a 4000 x 4000 cover stopped the render thread for 90 ms and more
# right in the swipe to it, twice (a texture of 64 MB). Not the screen's width either: scaled twice, it lost a third of
# its finest detail, while from twice the pixels the screen's own scaling comes closest to the ideal one (measured on
# two covers, 2026-12-12). The full-screen cover shows the whole file (player_taps)
_full = {"path": None, "bitmap": None, "loading": None, "wanted": None, "queue": None, "side": 0, "token": 0}


def clear_full_cover():
    """Drops the cached full-resolution cover, invalidates in-flight decodes, and cancels color rechecks."""
    _full["token"] += 1
    _full["path"] = None
    _full["bitmap"] = None
    _full["loading"] = None
    _full["wanted"] = None
    handler = _recheck.get("handler")
    runnable = _recheck.get("runnable")
    if handler is not None and runnable is not None:
        try:
            handler.removeCallbacks(runnable)
        except Exception:
            pass
    _recheck["plugin"] = None


def full_cover_of(path):
    return _full["bitmap"] if path is not None and _full["path"] == path else None


def _is_playing(message):
    playing = _media_controller().getPlayingMessageObject()
    return (playing is not None and message is not None and playing.getId() == message.getId()
            and playing.getDialogId() == message.getDialogId())


def load_full_cover(plugin, path):
    """Reads the playing song's picture on a dedicated DispatchQueue, then puts it in the cover view's middle slot if
    that still shows this song. The copy kept on the disk is shown meanwhile."""
    if full_cover_of(path) is not None or _full["loading"] == path or _full["wanted"] == path:
        return
    _full["wanted"] = path
    _full["token"] += 1
    token = _full["token"]
    _full["loading"] = path
    from android_utils import run_on_ui_thread
    from .common import BIG_COVER_SIZE, FULL_COVER_MAX
    from .music import decode_picture
    short = _full["side"]
    if not short:
        screen = _cls("org.telegram.messenger.AndroidUtilities").displaySize
        short = _full["side"] = min(int(screen.x), int(screen.y))
    # the cover is about nine tenths of the screen's width in every design: 1.8 times it on High, the big cover's
    # size on lighter graphics levels (a 4K picture costs 64 MB of memory)
    from .graphics import full_cover_side
    side = full_cover_side(plugin.power.numbers[2], short, BIG_COVER_SIZE)

    def work():
        if token != _full["token"] or _full["wanted"] != path:
            return
        try:
            bitmap = decode_picture(path, FULL_COVER_MAX, side)
        except Exception as e:
            bitmap = None
            _log("full player cover: %s" % e)
        if token != _full["token"] or _full["wanted"] != path:
            if bitmap is not None:
                try:
                    bitmap.recycle()
                except Exception:
                    pass
            return

        def done():
            stale = token != _full["token"]  # another song was asked for since: its own read clears the marks
            if not stale:
                _full["loading"] = _full["wanted"] = None
            if bitmap is None:
                return
            if stale or plugin.player is None:
                try:
                    bitmap.recycle()
                except Exception:
                    pass
                return
            _full["path"], _full["bitmap"] = path, bitmap
            try:
                player = plugin.player
                if player is None:
                    return
                f = plugin.cover_fields
                cover = player.coverView
                if audio_file(f.get(cover, "messages")[f.int(cover, "current")]) == path:
                    cover.refreshCover()  # CoverSourceHook.big_cover hands it the full picture now
            except Exception as e:
                _log("full player cover shown: %s" % e)

        run_on_ui_thread(done)

    queue = _full["queue"]
    if queue is None:
        queue = _full["queue"] = _cls("org.telegram.messenger.DispatchQueue")("sculptFullCover")
    if "mock" in type(queue).__module__:
        work()
        return

    queue.postRunnable(_full_cover_job()(work))


def _full_cover_job():
    """The Runnable class of load_full_cover, made once: a proxy class per song would stay in memory."""
    made = _full.get("job")
    if made is None:
        class FullCoverJob(dynamic_proxy(_cls("java.lang.Runnable"))):
            def __init__(self, job):
                super().__init__()
                self.job = job

            def run(self):
                job, self.job = self.job, None
                if job is not None:
                    job()

        made = _full["job"] = FullCoverJob
    return made


_recheck = {"handler": None, "runnable": None, "plugin": None, "step": 0}
_RECHECK_GAPS = (400, 900, 1700)  # cumulative 400 ms, 1300 ms, 3000 ms


def _run_recheck():
    plugin = _recheck["plugin"]
    if plugin is None or plugin.player is None:
        return
    try:
        plugin.sheet_method("updateCoverColors", jclass("java.lang.Boolean").TYPE).invoke(plugin.player.sheet, True)
    except Exception as e:
        _log("colors recheck: %s" % e)
    step = _recheck["step"] + 1
    if step < len(_RECHECK_GAPS) and _recheck["handler"] is not None:
        _recheck["step"] = step
        _recheck["handler"].postDelayed(_recheck["runnable"], _RECHECK_GAPS[step])


def recheck_colors(plugin):
    """MusicPlayerSheet takes the new song's colors only if the extraction of its cover ends while the sheet still
    holds the very MessageObject that started it, and only after waiting a second for it. Uses one reusable Handler
    and Runnable so rapid cover/song switches cancel older checks instead of stacking 15 closures per song."""
    handler = _recheck["handler"]
    if handler is None:
        try:
            looper = jclass("android.os.Looper").getMainLooper()
            handler = jclass("android.os.Handler")(looper)

            class Recheck(dynamic_proxy(jclass("java.lang.Runnable"))):
                def run(self):
                    _run_recheck()

            _recheck["handler"] = handler
            _recheck["runnable"] = Recheck()
        except Exception:
            # fallback for test mocks without Android Handler/Looper
            from android_utils import run_on_ui_thread
            for delay in (400, 1300, 3000):
                run_on_ui_thread(lambda: (
                    plugin.sheet_method("updateCoverColors", jclass("java.lang.Boolean").TYPE).invoke(plugin.player.sheet, True)
                    if plugin.player is not None else None), delay)
            return
    _recheck["plugin"] = plugin
    _recheck["step"] = 0
    handler.removeCallbacks(_recheck["runnable"])
    handler.postDelayed(_recheck["runnable"], _RECHECK_GAPS[0])


class CoverColorsHook(_Hook):
    """MusicPlayerSheet.onCoverBitmapLoaded: a cover came in for the playing song, recheck its colors once per bitmap."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.last = None

    def after_hooked_method(self, param):
        try:
            if self.plugin.player is None:
                return
            msg, receiver = param.args[0], param.args[1]
            if not _is_playing(msg):
                return  # preloaded neighbor: CoverColorExtractor already caches its seed for when it plays
            bmp = receiver.getBitmap() if receiver is not None else None
            key = (_msg_key(msg), bmp.hashCode() if bmp is not None else 0)
            if key == self.last:
                return
            self.last = key
            recheck_colors(self.plugin)
            if self.plugin.smart_canvas is not None:
                self.plugin.smart_canvas.cover_loaded()
        except Exception as e:
            self.fail(e)


class FileLoadedHook(_Hook):
    """PlayerCovers.onFileLoaded(name): a song finished downloading, maybe a neighbor that had no file when the
    playing song started: its big cover is read now, before a swipe shows it."""

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is None:
                return
            file_name = str(param.args[0] or "")
            if not file_name:
                return
            cover = player.coverView
            f = self.plugin.cover_fields
            delegate = f.get(cover, "delegate")
            songs = [f.get(cover, "messages")[f.int(cover, "current")]]
            if delegate is not None:
                d = _cover_delegate(delegate)
                songs += [d.getNeighbor(1), d.getNeighbor(-1)]
            loader = _cls("org.telegram.messenger.FileLoader")
            matched = False
            for song in songs:
                if song is None or local_path(song) is not None:
                    continue
                doc = song.getDocument()
                if doc is not None and str(loader.getAttachFileName(doc)) == file_name:
                    _audio_files.pop(_msg_key(song), None)
                    matched = True
            if matched:
                want_neighbor_covers(self.plugin, player)
        except Exception as e:
            self.fail(e)


class AudioInfoHook(_Hook):
    """PlayerCovers.getPlayingAudioInfo, while setCover runs for a kept cover: none, so the cover comes from the
    artwork url, which is the kept square file (ArtworkHook). Lyrics and the rest still read the file's tags."""

    def before_hooked_method(self, param):
        if self.plugin.cover_from_cache:
            param.setResult(None)


class PreloadArtworkHook(_Hook):
    """ImageLoader.preloadArtwork(url): the cover view loads the next and previous songs' covers ahead, and this
    takes any path for an iTunes search address. A phone's song has a kept square file there (ArtworkHook): it
    turned into a "web" load that fails and is queued again forever, under the very key the cover view uses for
    that file, so when the song started its cover waited on it and stayed empty. Files load as they are."""

    def before_hooked_method(self, param):
        try:
            url = str(param.args[0] or "")
            if not url.startswith(("athumb", "http")):
                param.setResult(None)
        except Exception as e:
            self.fail(e)


def unstick_artwork(done=None):
    """The loads PreloadArtworkHook keeps from starting, started before it was in place (the plugin loads after the
    app and may be reloaded): they leave ImageLoader, on its own queue, and done runs on the UI thread after."""
    from java import dynamic_proxy
    loader = jclass("org.telegram.messenger.ImageLoader").getInstance()

    def field(obj, name):
        f = obj.getClass().getDeclaredField(name)
        f.setAccessible(True)
        return f

    def clean():
        dropped = 0
        try:
            by_url = field(loader, "imageLoadingByUrl").get(loader)
            tasks = field(loader, "artworkTasks").get(loader)
            for url in list(by_url.keySet().toArray()):
                image = by_url.get(url)
                if image is None:
                    continue
                location = field(image, "imageLocation").get(image)
                path = str(location.path) if location is not None and location.path is not None else ""
                task_field = field(image, "artworkTask")
                task = task_field.get(image)
                if task is None or path.startswith(("athumb", "http")):
                    continue
                if not tasks.remove(task):
                    task.cancel(True)  # running: its onCancelled frees its place among the four at a time
                task_field.set(image, None)
                by_url.remove(url)
                dropped += 1
        except Exception as e:
            _log("artwork queue: %s" % e)
        if dropped:
            _log("artwork queue: %d stuck cover loads dropped" % dropped)
        if done is not None:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(done)

    class Clean(dynamic_proxy(jclass("java.lang.Runnable"))):
        def run(self):
            clean()

    field(loader, "imageLoadQueue").get(loader).postRunnable(Clean())


class NeedsArtworkHook(_Hook):
    """PlayerCovers.needsArtwork: a small cover in a phone's file is still that song's cover, so no looking online."""

    def before_hooked_method(self, param):
        try:
            if local_path(param.args[0]) is not None:
                param.setResult(JBoolean.FALSE)
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        smart = self.plugin.smart_canvas
        if smart is None or not param.getResult():
            return
        try:
            if local_path(param.args[0]) is None and not smart.artwork_allowed(param.args[0]):
                param.setResult(JBoolean.FALSE)  # the web's picture is another one (P-144)
        except Exception as e:
            self.fail(e)


class PlayHook(_Hook):
    """MediaController.playMessage: something started, so the time spent listening is counted from here.
    One overload calls the other, so both run for one start: the work is done once, after the inner one."""

    def __init__(self, plugin, name):
        super().__init__(plugin, name)
        self.done = False

    def before_hooked_method(self, param):
        self.done = False
        try:
            queues = self.plugin.queues
            if queues is not None and len(param.args):
                queues.before_play(param.args[0])  # a profile's music: the queue it breaks into keeps its place
        except Exception as e:
            self.fail(e)
        try:
            resume = self.plugin.resume
            if resume is not None:
                resume.before_play(param.args[0] if len(param.args) else None)
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and resume.after_play():
                return
            if self.done:
                self.done = False
                return
            self.done = True
            if self.plugin.queues is not None:
                self.plugin.fab.put_away(False)  # its menu puts it away until the next song
                self.plugin.queues.after_play()  # before song_started: the endless playlist asks the active queue
            self.plugin.listen.kick()
            self.plugin.song_started()
            self.plugin.canvas_pause_sync()  # a resume comes through here too
        except Exception as e:
            self.fail(e)


class OrderButtonsHook(_Hook):
    """MusicPlayerSheet.updateOrderButtons(animated): the repeat button shows the endless playlist (endless.py)."""

    def after_hooked_method(self, param):
        try:
            endless = self.plugin.endless
            if endless is not None:
                endless.order_buttons(param.thisObject, param.args[0])
            smart = getattr(self.plugin, "smart", None)
            if smart is not None:
                smart.order_buttons(param.thisObject)
            player = self.plugin.player
            if player is not None and player.sheet == param.thisObject:
                if player._is_m3e():
                    player.style.m3e_apply_tray()
                    player.style.m3e_update_top_right()
                if player.queue_screen is not None and player.queue_visible():
                    player.queue_screen.sync_order_pills()
        except Exception as e:
            self.fail(e)


class SpeedClickHook(_Hook):
    """MusicPlayerSheet.cycleSpeed / showSpeedMenu: both open the plugin's speed and tone sheet."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.sheet == param.thisObject and player.open_speed_sheet():
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class ToggleColorsHook(_Hook):
    """MusicPlayerSheet.updateToggleColors: re-applies M3E action tray & lyrics toggle tints synchronously so client
    colors.accent never overwrites active shuffle/repeat icons or causes flicker on track change."""

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.sheet == param.thisObject and player._is_m3e():
                colors = self.plugin.sheet_fields.get(param.thisObject, "colors")
                player.style.m3e_apply_tray(colors)
                player.style._apply_lyrics_button(player.style._m3e_palette(colors))
        except Exception as e:
            self.fail(e)


class SpeedButtonsHook(_Hook):
    """MusicPlayerSheet.updateSpeedButtons(animated): exact 0.01 label, highlight and per-song dot."""

    def after_hooked_method(self, param):
        try:
            speed = self.plugin.speed
            if speed is not None:
                speed.update_button(param.thisObject, param.args[0])
            player = self.plugin.player
            if player is not None and player.sheet == param.thisObject and player._is_m3e():
                colors = self.plugin.sheet_fields.get(param.thisObject, "colors")
                player.style.m3e_apply_tray(colors)
        except Exception as e:
            self.fail(e)


class SetSpeedHook(_Hook):
    """MediaController.setPlaybackSpeed(music, speed): keep exact 0.01 speed/pitch when changed from outside."""

    def after_hooked_method(self, param):
        try:
            speed = self.plugin.speed
            if speed is not None:
                speed.on_external_speed(bool(param.args[0]), param.args[1])
        except Exception as e:
            self.fail(e)


class RestoreSpeedHook(_Hook):
    """MediaController.restoreMusicPlaybackSpeed: re-apply exact 0.01 speed and pitch after fast-forward rewind."""

    def after_hooked_method(self, param):
        try:
            speed = self.plugin.speed
            if speed is not None:
                speed.on_restore_speed()
        except Exception as e:
            self.fail(e)


class SongFadeHook(_Hook):
    """MediaController.playMessage, both overloads: the song heard now fades out under the new one (transitions.py)."""

    def before_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and resume.restoring:
                return
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.before_play(param.args[0])
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and resume.restoring:
                return
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.after_play()
        except Exception as e:
            self.fail(e)


class SongSilenceHook(_Hook):
    """VideoPlayer.play(): the song that fades in starts at silence, before the client lets it be heard.
    Also suppresses play() while PlayerResume restores a queue paused, so no audio blip can escape."""

    def before_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and resume.restoring:
                param.setResult(None)
                return
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.silence(param.thisObject)
        except Exception as e:
            self.fail(e)


class VolumeHoldHook(_Hook):
    """MediaController.setPlayerVolume: while a song fades in, its volume is the fade's; the client's write
    (full volume) is skipped."""

    def before_hooked_method(self, param):
        try:
            transitions = self.plugin.transitions
            if transitions is not None and transitions.holds_volume():
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class PauseFadeHook(_Hook):
    """MediaController.pauseMessage (both overloads) and resumeAudio: the client's 300 ms volume fade gets the length
    of the setting pause_fade. One pauseMessage overload calls the other: the work is done once, after the outer one."""

    def __init__(self, plugin, name, pausing):
        super().__init__(plugin, name)
        self.pausing = pausing
        self.depth = 0
        self.before = None

    def before_hooked_method(self, param):
        self.depth += 1
        if self.depth > 1:
            return
        self.before = None
        try:
            transitions = self.plugin.transitions
            if transitions is not None:
                self.before = transitions.volume_animator()
                if not self.pausing:
                    transitions.before_resume()
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        self.depth = max(0, self.depth - 1)
        if self.depth:
            return
        before, self.before = self.before, None
        try:
            transitions = self.plugin.transitions
            if transitions is not None and param.getResult():
                transitions.pause_fade(before, self.pausing)
        except Exception as e:
            self.fail(e)


class SettingLinkHook(_Hook):
    """PluginsController.openPluginSettings(pluginId, alias): exteraGram opens a t.me/exteraSettings?p=..&s=.. link
    here. A link to this plugin (ext_ui.setting_link) opens the player on that setting instead of the SDK page."""

    PAGE = ("", "open", "modules", "source")  # rows of the SDK page itself (plugin.create_settings): left to it

    def before_hooked_method(self, param):
        try:
            args = param.args
            if len(args) != 2 or args[1] is None:
                return
            from .common import PLUGIN_ID
            if str(args[0]) != PLUGIN_ID:
                return
            alias = str(args[1])
            if alias in self.PAGE:
                return
            param.setResult(None)
            from android_utils import run_on_ui_thread
            run_on_ui_thread(lambda: self.plugin.open_setting_link(alias))
        except Exception as e:
            self.fail(e)


class PauseHook(_Hook):
    """MediaController.pauseMessage: the Canvas video stands still with the song (setting canvas_pause),
    PlayerResume saves the paused position, and a pause by the listener clears the client's marks to play it again."""

    def after_hooked_method(self, param):
        try:
            marks = self.plugin.media_marks
            if marks is not None:
                marks.paused(param.thisObject)
            self.plugin.canvas_pause_sync()
            resume = self.plugin.resume
            if resume is not None:
                resume.on_pause()
        except Exception as e:
            self.fail(e)


class MarksResumeHook(_Hook):
    """MediaController.resumeAudio: the song plays again, the client's old marks to bring it back go (media_marks)."""

    def after_hooked_method(self, param):
        try:
            marks = self.plugin.media_marks
            if marks is not None and param.getResult():
                marks.resumed(param.thisObject)
        except Exception as e:
            self.fail(e)


class CleanupHook(_Hook):
    """MediaController.cleanupPlayer(notify, stopService, ...): the cross on Telegram's bar. The place in the song is
    saved, so the player can bring it back (PlayerResume). Songs changing over pass stopService=False."""

    def before_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and len(param.args) >= 2 and bool(param.args[1]):
                resume.on_cleanup()
                self.plugin.fab.closing()
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        """A chat's song heard for a moment went: the queue it broke into comes back (queues.py, the guest).
        Not when the client brought music back itself (after a voice message): something plays then."""
        try:
            if len(param.args) < 2 or not bool(param.args[1]) or self.plugin.queues is None:
                return
            if param.thisObject.getPlayingMessageObject() is not None:
                return
            self.plugin.fab.queue_changed()
            if self.plugin.queues.guest_stopped():
                resume = self.plugin.resume
                if resume is not None:
                    from android_utils import run_on_ui_thread
                    run_on_ui_thread(resume.bring_back)  # next frame: cleanupPlayer is over by then
        except Exception as e:
            self.fail(e)


class MusicBackHook(_Hook):
    """MediaController.restoreMusicPlaylistState: the music a voice message broke into is back (PlayerResume)."""

    def after_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None:
                resume.after_music_back(bool(param.getResult()))
        except Exception as e:
            self.fail(e)


class ShuffleHook(_Hook):
    """MediaController.buildShuffledPlayList: a chat's queue mixed before keeps its order (QueueStore.after_shuffle)."""

    def after_hooked_method(self, param):
        try:
            queues = self.plugin.queues
            if queues is not None:
                queues.after_shuffle()
        except Exception as e:
            self.fail(e)


class SheetTouchHook(_Hook):
    """MusicPlayerSheet.dispatchTouchEvent: every touch of the player, for the gestures on its empty places."""

    def before_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.immersive is not None:
                player.immersive.touch(param.args[0])  # a tap that only brings the hidden buttons back becomes a cancel
            if player is not None and player.gestures is not None and player.gestures.touch(param.args[0]):
                param.setResult(JBoolean(True))  # a finger paging between tabs: the views do not get it
        except Exception as e:
            self.fail(e)


class NextSongHook(_Hook):
    """MediaController.playNextMessageWithoutOrder: tells a song that ended by itself from a press of "next", and
    mixes a shuffled queue again when it goes round (new_round.py)."""

    def before_hooked_method(self, param):
        try:
            self.plugin.song_ended = bool(param.args[0])
            if self.plugin.new_round is not None:
                self.plugin.new_round.before(bool(param.args[0]))
            transitions = self.plugin.transitions
            lyrics_next = self.plugin.lyrics_next
            if bool(param.args[0]) and lyrics_next is not None and not (transitions is not None and transitions.mixing):
                # ended by itself, no crossfade: the endless text goes on into the next song
                lyrics_next.song_ending(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject())
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        self.plugin.song_ended = False
        try:
            if self.plugin.new_round is not None:
                self.plugin.new_round.after()
        except Exception as e:
            self.fail(e)


class DetachHook(_Hook):
    """PlayerLayout.onDetachedFromWindow: when the sheet is gone for good, the player lets go of what it built."""

    def after_hooked_method(self, param):
        try:
            self.plugin.close_player(param.thisObject)
        except Exception as e:
            self.fail(e)


class DismissHook(_Hook):
    """MusicPlayerSheet.dismiss: how the open tab looks is kept for the next opening (morph.closing)."""

    def before_hooked_method(self, param):
        player = self.plugin.player
        if player is not None and player.sheet.hashCode() == param.thisObject.hashCode():
            self.plugin.morph.closing(player)
            try:
                player.leaving.closing()
            except Exception as e:
                self.fail(e)


class PlaylistHook(_Hook):
    """MediaController.setPlaylist(list, message, dialog, loop, search): the queue it replaces keeps its song
    and place, and a chat's music becomes a queue of its own."""

    def before_hooked_method(self, param):
        try:
            if self.plugin.queues is not None:
                self.plugin.queues.before_playlist()
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            if self.plugin.queues is not None:
                self.plugin.queues.after_playlist()
            player = self.plugin.player
            if player is not None and player.queue_visible():
                player.queue_screen.refresh_soon()
        except Exception as e:
            self.fail(e)


class ModeHook(_Hook):
    """MusicPlayerSheet.setMode(mode, animated): the queue is a tab now, so the tabs follow the mode. With a lyrics
    module chosen (Settings -> Lyrics -> Экран текста), the lyrics mode opens that module's viewer instead."""

    def before_hooked_method(self, param):
        try:
            if int(param.args[0]) != MODE_LYRICS:
                return
            # only a tap in a player already on screen opens the module's viewer: exteraGram also restores the lyrics
            # mode while the sheet is being built (opened from a chat), and the viewer's window then fell under it
            player = self.plugin.player
            sheet = param.thisObject
            shown = (player is not None and player.sheet.equals(sheet) and sheet.isShowing()
                     and player.layout.isAttachedToWindow() and player.layout.getWidth() > 0)
            from .lyrics_more import mode, MODE_VIEWER
            if mode(self.plugin) == MODE_VIEWER and self.plugin.modules is not None and self.plugin.modules.get("lyrics_viewer"):
                if not shown:
                    param.args[0] = JInteger(0)  # MODE_COVER: the player opens on the cover instead
                elif self.plugin.open_lyrics_module():
                    param.setResult(None)
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        try:
            player = self.plugin.player
            if player is not None and player.sheet.equals(param.thisObject):
                player.mode_changed(int(param.args[0]))
        except Exception as e:
            self.fail(e)


class HeaderHook(_Hook):
    """MusicPlayerSheet.updateHeader: a song from the library belongs to Saved Messages, so Telegram would name
    that chat and count all of its music. The header names the list the queue was started from instead."""

    def after_hooked_method(self, param):
        try:
            self.plugin.library_header(param.thisObject)
            player = self.plugin.player
            if player is not None and player.sheet == param.thisObject:
                player.style.header()  # "Сейчас играет" over the list's name, in the designs that say it
        except Exception as e:
            self.fail(e)


class NewPlayerHook(_Hook):
    """ExteraConfig.getNewPlayerStyle: the sculpted player is the new one, so it is on while the plugin is."""

    def before_hooked_method(self, param):
        param.setResult(JBoolean.TRUE)


class OpenModeHook(_Hook):
    """ExteraConfig.getPlayerMode, read when a player is built: Settings -> Lyrics -> При открытии плеера."""

    def before_hooked_method(self, param):
        try:
            start = int(self.plugin.get_setting("open_mode", 0))  # 0: as it was left, 1: the cover, 2: the lyrics
            if start in (1, 2):
                param.setResult(JInteger(MODE_LYRICS if start == 2 else 0))
        except Exception as e:
            self.fail(e)


class OpenFileHook(_Hook):
    """AndroidUtilities.openForView(File, name, mime, Activity, ResourcesProvider, boolean): a .sbm or .sflx opens the
    player's install dialog, and succubus-backup-*.zip opens the backup restore sheet instead of the app chooser."""

    def before_hooked_method(self, param):
        try:
            args = param.args
            if len(args) != 6 or args[1] is None or args[0] is None or not args[0].exists():
                return
            name = str(args[1])
            low = name.lower()
            if low.endswith((".sbm", ".sflx")):
                self.plugin.ask_install(str(args[0].getAbsolutePath()), name, args[3])
                param.setResult(JBoolean.TRUE)
            elif low.startswith("succubus-backup-") and low.endswith(".zip"):
                self.plugin.ask_restore_backup(str(args[0].getAbsolutePath()), name, args[3])
                param.setResult(JBoolean.TRUE)
        except Exception as e:
            self.fail(e)


class AudioFocusHook(_Hook):
    """MediaController.checkAudioFocus(MessageObject, boolean): skipped on request=true while PlayerResume
    restores a queue paused, so audio in another app is not interrupted."""

    def before_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None and resume.restoring and len(param.args) >= 2 and bool(param.args[1]):
                param.setResult(None)
        except Exception as e:
            self.fail(e)


class SeekHook(_Hook):
    """MediaController.seekToProgress / seekToProgressMs: remembers a scrubbed position for Player Resume."""

    def after_hooked_method(self, param):
        try:
            resume = self.plugin.resume
            if resume is not None:
                resume.on_seek()
            next_info = self.plugin.next_info
            if next_info is not None:
                next_info.on_seek()  # a seek near the end: the next song is read ahead now, not at the next look
        except Exception as e:
            self.fail(e)


class AppLifecycleHook(_Hook):
    """LaunchActivity.onPause / onResume: saves position when leaving Telegram and runs a deferred restore
    if the app was woken up in the background."""

    def __init__(self, plugin, name, action, on_before=False):
        super().__init__(plugin, name)
        self.action = action
        self.on_before = on_before

    def before_hooked_method(self, param):
        if not self.on_before:
            return
        try:
            self.action()
        except Exception as e:
            self.fail(e)

    def after_hooked_method(self, param):
        if self.on_before:
            return
        try:
            self.action()
        except Exception as e:
            self.fail(e)

