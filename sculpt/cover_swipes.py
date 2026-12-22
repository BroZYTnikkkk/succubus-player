# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Up and down on the big cover: the right half sets the volume; the left half sets how solid the cover stays over
a Spotify Canvas video, or, without a video, the screen's brightness while the player is open.

A finger that goes sideways first is left to the cover view: that is a swipe to the next song. The player no longer
closes by a drag that starts on the cover (sculpt.Touch); it closes from anywhere else. The touches are told apart in Java
(sculpt.CoverTouch, P-208), and what they come to is answered here."""

from java import jarray, jclass
from java.lang import Integer as JInteger

from .i18n import tr
from .common import _dp, _log, add_own_view, sculpt_method
from .gestures import Asked

VOLUME, BRIGHTNESS, ALPHA = range(3)
STREAM_MUSIC = 3
LAND, BEGIN, VALUE, END, PILL, TAPPED, PRESSED = range(1, 8)  # what sculpt.CoverTouch asks
HINT_W = 220
HINT_H = 44


def call(name, *args):
    """A call to sculpt.CoverTouch; without the DEX the cover only takes its own swipe to another song."""
    method = sculpt_method("sculpt.CoverTouch", name)
    return method.invoke(None, *args) if method is not None else None


def install(cover_class):
    method = cover_class.getDeclaredMethod("dispatchTouchEvent", jclass("android.view.MotionEvent"))
    method.setAccessible(True)
    why = call("install", method)
    if why:
        _log("cover touch: not hooked (%s)" % why)


class CoverSwipes:
    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.kind = VOLUME
        self.base = 0.0
        self.value = 0.0
        self.brightness_set = False
        self.asked = Asked(self.answer, lambda e: plugin.report("cover touch", e))
        self.hint = None
        self.fill = None
        self.plates = None

    # -- touches, from sculpt.CoverTouch

    def listen(self):
        """Once the player is built: the quality pill lies under the cover view."""
        player = self.player
        slop = jclass("android.view.ViewConfiguration").get(player.context).getScaledTouchSlop()
        call("attach", player.coverView, player.quality.view, JInteger(int(slop)), self.asked)

    def answer(self, what, arg, event):
        player = self.player
        if what == LAND:
            if player.landing and self.plugin.swipe_hook is not None:
                self.plugin.swipe_hook.land()
        elif what == BEGIN:
            self.begin(arg == 1)
        elif what == VALUE:
            self.move(self.base + arg / 10000.0)
        elif what == END:
            self.finish()
        elif what == PILL:
            player.quality.tapped()
        elif what == TAPPED:
            player.taps.cover_tapped()
        elif what == PRESSED:
            player.taps.cover_pressed()
        return True

    def begin(self, left):
        """The finger went up or down, on the cover's left half or its right one."""
        video = self.player.canvas_amount() > 0.5 and not self.plugin.canvas_in_cover
        self.kind = VOLUME if not left else ALPHA if video else BRIGHTNESS
        self.base = self.read()
        self.value = self.base
        self.show()

    # -- the three values, each 0..1

    def fine_top(self, audio):
        """Samsung's own finer media volume: ten steps for each of the usual ones (0..150), so the swipe moves by
        the percent instead of by 15 steps of about 7%. 0 on a phone without it."""
        try:
            if audio.semIsFineVolumeSupported():
                return max(1, int(audio.getStreamMaxVolume(STREAM_MUSIC))) * 10
        except Exception:
            pass
        return 0

    def read(self):
        if self.kind == VOLUME:
            audio = self.audio()
            fine = self.fine_top(audio)
            if fine:
                return int(audio.semGetFineVolume(STREAM_MUSIC)) / float(fine)
            top = max(1, int(audio.getStreamMaxVolume(STREAM_MUSIC)))
            return audio.getStreamVolume(STREAM_MUSIC) / float(top)
        if self.kind == ALPHA:
            return self.plugin.canvas_cover_alpha()
        params = self.player.sheet.getWindow().getAttributes()
        if params.screenBrightness >= 0:
            return float(params.screenBrightness)
        try:
            resolver = self.player.context.getContentResolver()
            return jclass("android.provider.Settings$System").getInt(resolver, "screen_brightness") / 255.0
        except Exception:
            return 0.5

    def move(self, value):
        value = max(0.0, min(1.0, value))
        if self.kind == VOLUME:
            audio = self.audio()
            fine = self.fine_top(audio)
            if fine:
                steps = int(round(value * fine))
                if steps != int(audio.semGetFineVolume(STREAM_MUSIC)):
                    audio.semSetFineVolume(STREAM_MUSIC, steps, 0)
                value = steps / float(fine)
            else:
                top = max(1, int(audio.getStreamMaxVolume(STREAM_MUSIC)))
                steps = int(round(value * top))
                if steps != audio.getStreamVolume(STREAM_MUSIC):
                    audio.setStreamVolume(STREAM_MUSIC, steps, 0)  # plain ints: the method takes int, not Integer
                value = steps / float(top)
        elif self.kind == ALPHA:
            value = round(value * 20) / 20.0  # steps of 5%, like the slider in the settings
            if value != self.value:
                self.plugin.canvas_alpha_live = value
                self.plugin.sync_canvas_alpha()
                if getattr(self.plugin, "frame", None) is not None:
                    self.plugin.frame.push()  # the cover's alpha over the video, drawn by sculpt.Frame
                self.player.apply_cover_alpha()
        else:
            value = max(0.02, value)
            window = self.player.sheet.getWindow()
            params = window.getAttributes()
            params.screenBrightness = float(value)
            window.setAttributes(params)
            self.brightness_set = True
        self.value = value
        self.paint()

    def finish(self):
        if self.kind == ALPHA:
            from .styles import theme_set
            theme_set(self.plugin, "canvas_cover_alpha", int(round(self.value * 100)))
            self.plugin.canvas_alpha_live = None
            self.plugin._canvas_cover_alpha = None
            self.plugin.sync_canvas_alpha()
        self.hide()

    def audio(self):
        return self.player.context.getSystemService("audio")

    def reset_brightness(self):
        """The player closes: the screen goes back to its own brightness."""
        if not self.brightness_set:
            return
        self.brightness_set = False
        try:
            window = self.player.sheet.getWindow()
            params = window.getAttributes()
            params.screenBrightness = -1.0
            window.setAttributes(params)
        except Exception:
            pass

    # -- the hint over the cover: what is changing and how far, on a plate filled up to the value

    def build(self, layout):
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        back = GradientDrawable()
        back.setCornerRadius(float(_dp(HINT_H // 2)))
        fill = GradientDrawable()
        fill.setCornerRadius(float(_dp(HINT_H // 2)))
        clip = jclass("android.graphics.drawable.ClipDrawable")(fill, 3, 1)  # Gravity.LEFT, HORIZONTAL
        Drawable = jclass("android.graphics.drawable.Drawable")
        layers = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([back, clip]))
        hint = jclass("android.widget.TextView")(self.player.context)
        hint.setBackground(layers)
        hint.setGravity(17)
        hint.setTextSize(1, 14.0)
        hint.setSingleLine(True)
        hint.setPadding(_dp(16), 0, _dp(16), 0)
        hint.setAlpha(0.0)
        hint.setVisibility(4)
        hint.setImportantForAccessibility(2)  # the system speaks its own volume and brightness
        add_own_view(layout, hint)
        self.hint, self.fill, self.plates = hint, clip, (back, fill)

    def measure(self, measure):
        if self.hint is not None:
            measure(self.hint, _dp(HINT_W), _dp(HINT_H))

    def place(self, put, cover_left, cover_top, size):
        if self.hint is not None:
            put(self.hint, int(cover_left + (size - _dp(HINT_W)) / 2), int(cover_top + _dp(16)))

    def colors(self, colors):
        if self.hint is None or colors is None:
            return
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        self.plates[0].setColor(ColorUtils.setAlphaComponent(colors.background, 225))
        self.plates[1].setColor(ColorUtils.setAlphaComponent(colors.accent, 110))
        self.hint.setTextColor(colors.text)

    def show(self):
        if self.hint is None:
            return
        self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))
        self.paint()
        self.hint.setVisibility(0)
        self.hint.animate().cancel()
        self.hint.animate().alpha(1.0).setStartDelay(0).setDuration(120).start()

    def hide(self):
        if self.hint is None:
            return
        self.hint.animate().cancel()
        self.hint.animate().alpha(0.0).setStartDelay(600).setDuration(200).start()

    def paint(self):
        if self.hint is None:
            return
        name = {VOLUME: tr("Громкость"), BRIGHTNESS: tr("Яркость"), ALPHA: tr("Обложка")}[self.kind]
        self.hint.setText("%s  %d%%" % (name, int(round(self.value * 100))))
        self.fill.setLevel(int(round(self.value * 10000)))

    def dispose(self):
        self.asked.answer = None
        call("detach", self.player.coverView)
        self.reset_brightness()
        self.plugin.canvas_alpha_live = None
        self.hint = None
