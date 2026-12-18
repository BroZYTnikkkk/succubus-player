# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The mode without the Player button (P-138, setting no_player_tab, off by default): the tab bar has neither "Player"
nor a main button in its middle. The mini player opens the player across the whole screen, with no tab bar under it; the
down arrow, a drag down and Back fold it into the mini player again, over the tab it was opened from."""

import time

from android_utils import OnClickListener
from java import jclass

from .common import PANEL_ACTIVE, PANEL_SEARCH, _dp, no_player_tab
from .gestures import Ends, Updates

FOLD_MS, RISE_MS = 220, 240
TRAVEL = 0.45  # of the player's height: a drag this long folds it whole
COMMIT = 0.28  # of that way: let go past it, the player folds
FLING_PX_S = 900.0
FOLLOW = 0.55  # how much of the finger's way the player's own views go
RISE = 64.0  # dp the player comes up from, opening


class Fold:
    def __init__(self, player):
        self.player = player
        self.on = no_player_tab(player.plugin)
        self.area = False  # the touch began where the client lets a drag down close the player (SwipeAreaHook)
        self.side_trip = False  # the open tab was opened from the player itself (its Queue button): Back returns there
        self.dragging = False
        self.rising = False  # the player is coming up: the tab bar under it is still fading
        self.target = None  # the tab that comes out from behind while the player folds
        self.own, self.roots = [], []  # the views that move meanwhile
        self.shifted = {}  # view's hashCode -> (translationY set here, the shift in it)
        self.share = 0.0  # 0: the player whole, 1: folded
        self.start_y = 0.0
        self.last = (0.0, 0.0)
        self.speed = 0.0
        self.animator = None
        self.armed = False

    def read(self):
        """The setting changed, or the player was just built."""
        self.on = no_player_tab(self.player.plugin)
        if self.on and not self.armed and self.player.collapseButton is not None:
            # the client's own listener only closes the sheet; ours does the same wherever the player is not open whole
            self.armed = True
            button = self.player.collapseButton
            button.setOnClickListener(OnClickListener(lambda *a: self.arrow()))
            self.player.listeners.append(button)

    def expanded(self):
        return self.on and self.player.active_tab == PANEL_ACTIVE

    def whole(self):
        """The player is open whole and at rest: no tab bar under it (Player.hide_panel)."""
        return self.expanded() and self.target is None and not self.rising

    def home(self):
        """The tab under the folded player: the one it was opened from, else Home, else the first one."""
        dock = self.player.dock
        last = getattr(self.player.plugin, "fold_tab", None)
        for index in (last, PANEL_SEARCH):
            if index in dock:
                return index
        return dock[0]

    def moved(self, was, index, fresh):
        """Player.show_tab went from one tab to another. fresh: not a step from the player, Back does not return to it."""
        if index == PANEL_ACTIVE:
            if not self.side_trip:
                self.player.plugin.fold_tab = was
            self.side_trip = False
            self.rising = self.on
        else:
            self.side_trip = was == PANEL_ACTIVE and not fresh

    def arrow(self):
        if self.expanded():
            self.collapse()
        else:
            self.player.sheet.dismiss()

    def collapse(self):
        self.stop()
        if not self.expanded() or self.dragging:
            return
        self.take()
        self.settle(1.0, FOLD_MS)

    # -- a drag down (gestures.TabPager hands it on)

    def wants_drag(self):
        return self.expanded() and self.area and self.animator is None

    def begin(self, y):
        self.dragging = True
        self.start_y = y
        self.last = (y, time.monotonic())
        self.speed = 0.0
        self.take()

    def drag(self, y):
        now = time.monotonic()
        last_y, last_t = self.last
        if now - last_t > 0.004:
            self.speed = 0.6 * self.speed + 0.4 * (y - last_y) / (now - last_t)
            self.last = (y, now)
        way = max(1.0, self.player.layout.getHeight() * TRAVEL)
        self.place(max(0.0, min(1.0, (y - self.start_y) / way)))

    def release(self, cancelled=False):
        if not self.dragging:
            return
        self.dragging = False
        going = not cancelled and self.speed > -FLING_PX_S and (self.share > COMMIT or self.speed > FLING_PX_S)
        self.settle(1.0 if going else 0.0, FOLD_MS)

    # -- the move itself

    def take(self):
        """The tab behind is drawn, unseen yet; the player's own views are listed."""
        player = self.player
        self.target = self.home()
        player.peek(self.target)
        self.roots = player.tab_views(self.target)
        self.own = player.own_views()
        player.hide_panel()  # the bar and the mini player come out with the tab
        if player.mini is not None:
            player.mini.tab_changed(self.target)
        self.place(0.0)

    def place(self, share):
        self.share = share
        seen = 1.0 - min(1.0, share * 1.8)
        self.bar(share)
        for view in self.own:
            view.setTransitionAlpha(seen)
        self.shift(share * self.player.layout.getHeight() * TRAVEL * FOLLOW)
        for root in self.roots:
            root.setAlpha(max(0.0, (share - 0.25) / 0.75))  # the player is mostly gone by then: no double picture

    def bar(self, seen):
        for view in self.player.panel_views():
            view.setTransitionAlpha(float(seen))

    def shift(self, y):
        """The player's own views y px down, over offsets of their own (as Player.shift_tab does it sideways)."""
        for view in self.own:
            key = view.hashCode()
            now = float(view.getTranslationY())
            was = self.shifted.get(key)
            base = now - was[1] if was is not None and abs(now - was[0]) < 0.01 else now
            value = base + y
            if value != now:
                view.setTranslationY(float(value))
            if y:
                self.shifted[key] = (value, y)
            else:
                self.shifted.pop(key, None)

    def settle(self, end, duration):
        begin = self.share

        def done():
            player = self.player
            target, self.target = self.target, None
            self.shift(0.0)
            if target is not None:
                if end == 1.0 and player.active_tab == PANEL_ACTIVE:
                    self.bar(1.0)
                    player.show_tab(target, swiped=True, fresh=True)
                else:
                    for view in self.own if player.active_tab == PANEL_ACTIVE else ():
                        view.setTransitionAlpha(1.0)
                    player.end_peek(target)
                    self.rest()
            self.own, self.roots = [], []
            self.share = 0.0

        self.run(lambda t: self.place(begin + (end - begin) * t), done, max(90, duration * abs(end - begin)))

    def rise(self):
        """The player just opened whole: it comes up into its place."""
        self.stop()
        self.own = self.player.own_views()
        far = float(_dp(RISE))

        def step(t):
            seen = 0.35 + 0.65 * t  # never an empty screen between the tab and the player
            self.bar(max(0.0, 1.0 - 2.0 * t))
            for view in self.own:
                view.setTransitionAlpha(seen)
            self.shift(far * (1.0 - t))

        def done():
            self.shift(0.0)
            for view in self.own if self.player.active_tab == PANEL_ACTIVE else ():
                view.setTransitionAlpha(1.0)
            self.own = []
            self.rising = False
            self.rest()

        step(0.0)
        self.run(step, done, RISE_MS)

    def rest(self):
        """The player stands whole, or another tab took its place meanwhile: the bar goes or stays as it should."""
        player = self.player
        player.hide_panel()
        if player.mini is not None:
            player.mini.tab_changed(player.active_tab)
        self.bar(1.0)
        if self.whole() and player.mini is not None and player.mini.root is not None:
            player.mini.root.setTransitionAlpha(0.0)  # its own fade out is not to be seen again (MiniPlayer.show)

    def run(self, step, done, duration):
        animator = jclass("android.animation.ValueAnimator").ofFloat(0.0, 1.0)
        animator.setDuration(int(duration))
        animator.setInterpolator(jclass("android.view.animation.DecelerateInterpolator")(1.6))
        updates = Updates(step)
        animator.addUpdateListener(updates)
        self.animator = animator

        def end():
            if self.animator is not animator:
                return
            self.animator = None
            updates.action = None
            done()

        animator.addListener(Ends(lambda: self.player.guarded_menu(end)))
        animator.start()

    def stop(self):
        """A new touch, or another tab on its way: what still moves lands at once."""
        if self.animator is not None:
            self.animator.end()

    def dispose(self):
        self.stop()
        self.animator = None
        self.own, self.roots = [], []
