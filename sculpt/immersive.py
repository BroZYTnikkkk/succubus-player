# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Immersive lyrics: the buttons over the lyrics (LyricFy full screen, the save-to-file button, LyricFy's choice bar)
and the player's close button fade out after a few seconds without a touch. A tap brings them back and does nothing else: the line under the finger
is not played and the lyrics do not close. A scroll goes through as usual. Only touches run Python here; the fades
are the views' own animations."""

from java import dynamic_proxy, jarray, jclass, jint

DELAY = "immersive_delay"  # seconds before the buttons fade; 0 keeps them
DELAYS = (0, 3, 5, 10)
DEFAULT = 5
FADE_MS = 260
WAKE_MS = 700  # a touch shorter than this that did not move is a tap


class _Run(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        action = self.action
        if action is not None:
            action()


class Immersive:
    def __init__(self, player):
        self.player = player
        self.hidden = False
        self.waking = None  # (x, y, time ms) of a touch that came while the buttons were hidden
        self.slop = jclass("android.view.ViewConfiguration").get(player.context).getScaledTouchSlop()
        self.handler = jclass("android.os.Handler")(jclass("android.os.Looper").getMainLooper())
        self.timer = _Run(self.guarded_hide)
        self.where = jarray(jint)(2)

    def delay(self):
        try:
            return int(self.player.plugin.get_setting(DELAY, DEFAULT))
        except Exception:
            return DEFAULT

    def active(self):
        gestures = self.player.gestures
        return self.delay() > 0 and gestures is not None and gestures.lyrics_open()

    def views(self):
        """The buttons over the lyrics that are on screen now."""
        found = [getattr(self.player, "collapseButton", None)]  # the sheet's close arrow in the top corner
        effects = self.player.effects
        if effects is not None:
            found += [effects.full, effects.save_button]
        modules = self.player.plugin.modules
        more = modules.get("lyrics_controls") if modules is not None else None
        if more is not None:
            try:
                found += list(more())
            except Exception as e:
                self.player.plugin.report("immersive: lyrics_controls", e)
        return [v for v in found if v is not None and v.isAttachedToWindow()]

    def wakes(self, x, y):
        """Whether a touch there only brings the buttons back: on the lyrics' lines (LyricsView, under the toolbar,
        over the title) or where a faded button stands (the close arrow sits outside the lyrics)."""
        effects = self.player.effects
        view = effects.view() if effects is not None else None
        if view is None or not view.isShown():
            return False
        return any(self.inside(v, x, y) for v in [view] + self.views())

    def inside(self, view, x, y):
        view.getLocationOnScreen(self.where)
        left, top = self.where[0], self.where[1]
        return left <= x < left + view.getWidth() and top <= y < top + view.getHeight()

    # -- the timer and the fades

    def restart(self):
        """The buttons show and fade again after the delay, while the lyrics are open."""
        self.handler.removeCallbacks(self.timer)
        if self.hidden:
            self.show()
        if self.active():
            self.handler.postDelayed(self.timer, self.delay() * 1000)

    def guarded_hide(self):
        try:
            self.hide()
        except Exception as e:
            self.player.plugin.report("immersive: hide", e)

    def hide(self):
        if self.timer is None or not self.active():
            return
        views = self.views()
        if not views:
            return
        self.hidden = True
        for view in views:
            view.animate().cancel()
            view.animate().alpha(0.0).setDuration(FADE_MS).start()

    def show(self):
        self.hidden = False
        for view in self.views():
            view.animate().cancel()
            view.animate().alpha(1.0).setDuration(FADE_MS // 2).start()

    # -- touches (MusicPlayerSheet.dispatchTouchEvent, before the tab pager)

    def touch(self, event):
        action = event.getActionMasked()
        if action == 0:  # down
            self.waking = None
            if not self.active():
                return
            x, y = float(event.getRawX()), float(event.getRawY())
            if self.hidden and self.wakes(x, y):  # the dock and the play buttons keep their first tap
                self.waking = (x, y, int(event.getEventTime()))
            self.restart()
            return
        if self.waking is None:
            return
        x0, y0, t0 = self.waking
        if action == 2:  # move: past the slop it is a scroll, and the lyrics get it as usual
            if abs(event.getRawX() - x0) > self.slop or abs(event.getRawY() - y0) > self.slop:
                self.waking = None
        elif action == 1:  # up: a tap that only woke the buttons, so the views get a cancel instead
            self.waking = None
            if int(event.getEventTime()) - t0 < WAKE_MS:
                event.setAction(3)
        elif action in (3, 5):  # cancelled, or a second finger: a pinch is not a tap
            self.waking = None

    def dispose(self):
        self.handler.removeCallbacks(self.timer)
        self.timer.action = None
        if self.hidden:
            self.show()
