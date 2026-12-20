# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The mode without the Player button (P-138, setting no_player_tab, off by default): the tab bar has neither "Player"
nor a main button in its middle. The mini player opens the player across the whole screen, with no tab bar under it; the
down arrow, a drag down and Back fold it into the mini player again, over the tab it was opened from.

Two moves, each made by a finger or by itself, either way. The fold: the player shrinks into the mini player, its cover
and words fly to their places there (Morph.shrink), as a swipe up on the mini player grows it into the player; on its
side, or with the system's animations off, it only goes down and the tab comes out from behind it. The lift: the Queue
comes up from below over the player (a swipe up on the player, its Queue button), and goes down again into it (the
arrow, Back, a drag down by the Queue's header)."""

from android_utils import OnClickListener, run_on_ui_thread
from java import jclass

from .common import MODE_LYRICS, PANEL_ACTIVE, PANEL_QUEUE, PANEL_SEARCH, _dp, no_player_tab
from .gestures import DRAG, Ends, Updates
from .mini_player import GROW_DP

FOLD_MS, RISE_MS, LIFT_MS = 220, 240, 300
TRAVEL = 0.45  # of the player's height: a drag this long folds it whole
COMMIT = 0.28  # of that way: let go past it, the move goes on to its end
FLING_PX_S = 900.0
FOLLOW = 0.55  # how much of the finger's way the player's own views go
READY_MS = 900  # after the player opened: its own opening is over by then
RISE = 64.0  # dp the player comes up from, opening
FOLD, LIFT = "fold", "lift"


class Landing:
    """The morph's own animation, ended as the others here are."""

    def __init__(self, morph):
        self.morph = morph

    def end(self):
        self.morph.land()


class Fold:
    def __init__(self, player):
        self.player = player
        self.on = no_player_tab(player.plugin)
        self.area = False  # the touch began where the client lets a drag down close the player (SwipeAreaHook)
        self.side_trip = False  # the open tab was opened from the player itself (its Queue): Back returns there
        self.dragging = False
        self.rising = False  # the player is coming up: the tab bar under it is still fading
        self.kind = FOLD
        self.tab = None  # the tab at the other end of the move
        self.target = None  # what the move brings in: that tab, or the player when the move goes back to it
        self.own, self.roots = [], []  # the views that move meanwhile
        self.shifted = {}  # view's hashCode -> (translationY set here, the shift in it)
        self.share = 0.0  # 0: the player whole, 1: the tab
        self.shrinks = False  # the fold is drawn by the morph: the player becomes the mini player
        self.base = 0.0  # the share a finger began at
        self.start_y = 0.0
        self.last = (0.0, 0.0)
        self.speed = 0.0
        self.animator = None
        self.armed = False
        self.asked = False  # the Queue was asked for ahead once

    def read(self):
        """The setting changed, or the player was just built."""
        self.on = no_player_tab(self.player.plugin)
        if self.on and not self.armed and self.player.collapseButton is not None:
            # the client's own listener only closes the sheet; ours does the same wherever the player is not open whole
            self.armed = True
            button = self.player.collapseButton
            button.setOnClickListener(OnClickListener(lambda *a: self.arrow()))
            self.player.listeners.append(button)
            self.ready_queue(2 * READY_MS)
        elif not self.on and not self.asked:
            self.ready_queue(2 * READY_MS)  # the usual player too: its first opening read the whole queue (P-195)
        self.asked = True

    def expanded(self):
        return self.on and self.player.active_tab == PANEL_ACTIVE

    def whole(self):
        """The player is open whole and at rest: no tab bar under it (Player.hide_panel)."""
        return self.expanded() and self.target is None and not self.rising

    def over_tab(self):
        """The mini player stands where it does over a tab: one is open, or on its way in."""
        return self.player.active_tab != PANEL_ACTIVE or self.target not in (None, PANEL_ACTIVE)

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

    def returns(self):
        """The open tab was opened from the player: its arrow, Back and a drag down by its header go back there."""
        return self.on and self.side_trip and self.player.active_tab != PANEL_ACTIVE

    def arrow(self):
        if self.expanded():
            self.collapse()
        elif self.returns():
            self.back()
        else:
            self.player.sheet.dismiss()

    def collapse(self):
        self.stop()
        if self.expanded() and not self.dragging:
            self.take(self.home(), FOLD)
            self.settle(1.0, FOLD_MS)

    def raise_queue(self):
        """The player's own Queue button."""
        self.stop()
        if self.expanded() and not self.dragging:
            self.take(PANEL_QUEUE, LIFT)
            self.settle(1.0, LIFT_MS)

    def back(self):
        """From the tab that was opened from the player, down into the player."""
        self.stop()
        if self.returns() and not self.dragging:
            self.take(self.player.active_tab, LIFT)
            self.settle(0.0, LIFT_MS)

    # -- a drag up or down (gestures.TabPager hands it on)

    def wanted(self, dy, x, y, pager):
        """What a drag that began at (x, y) of the screen moves: (tab, FOLD or LIFT), or None."""
        player = self.player
        if not self.on or self.animator is not None:
            return None
        whole = player.active_tab == PANEL_ACTIVE
        if dy > 0:
            if not whole and not self.side_trip:
                return None
            if whole or not self.over_list(y, pager):
                if not self.area or pager.under(x, y) == DRAG:
                    return None
            return (self.home(), FOLD) if whole else (player.active_tab, LIFT)
        left, top, right, bottom = pager.bounds(player.layout)
        if y > bottom - player.nav_bottom():
            return None  # the system's own swipe up
        if not whole:
            mini = player.mini
            if mini is None or not mini.shown or mini.gesture in ("swipe", "menu") or player.plugin.morph.ready():
                return None
            left, top, right, bottom = pager.bounds(mini.root)
            return (player.active_tab, FOLD) if left <= x < right and top <= y < bottom else None
        if player.mode() == MODE_LYRICS:
            left, top, right, bottom = pager.bounds(player.lyricsView)
            if left <= x < right and top <= y < bottom:
                return None  # the lyrics scroll
        return (PANEL_QUEUE, LIFT) if pager.under(x, y) != DRAG else None

    def over_list(self, y, pager):
        """On the Queue's two rows of buttons over its list."""
        player = self.player
        return player.queue_visible() and player.queue_screen.list is not None and y < pager.bounds(player.queue_screen.list)[1]

    def begin(self, y, at, tab, kind):
        self.dragging = True
        self.start_y = y
        self.last = (y, at)
        self.speed = 0.0
        self.base = 0.0 if self.player.active_tab == PANEL_ACTIVE else 1.0
        self.take(tab, kind)

    def drag(self, y, now):
        """now: the event's own time, s. Events that waited for a busy frame come in one go, and by the clock the
        finger would have seemed still."""
        last_y, last_t = self.last
        if now - last_t > 0.004:
            self.speed = 0.6 * self.speed + 0.4 * (y - last_y) / (now - last_t)
            self.last = (y, now)
        way = max(1.0, float(self.player.mini.base_top) if self.shrinks else self.player.layout.getHeight() * TRAVEL)
        down = (y - self.start_y) / way
        self.place(max(0.0, min(1.0, self.base + (down if self.kind == FOLD else -down))))

    def release(self, cancelled=False):
        if not self.dragging:
            return
        self.dragging = False
        speed = self.speed if self.kind == FOLD else -self.speed  # toward the tab
        done = self.share
        if self.base:
            speed, done = -speed, 1.0 - done
        far = _dp(GROW_DP) / max(1.0, float(self.player.mini.base_top)) if self.shrinks else COMMIT
        going = not cancelled and speed > -FLING_PX_S and (done > far or speed > FLING_PX_S)
        self.settle(1.0 - self.base if going else self.base, FOLD_MS if self.kind == FOLD else LIFT_MS)

    # -- the move itself

    def take(self, tab, kind):
        """The other end of the move is drawn, unseen yet; the views that move are listed."""
        player = self.player
        whole = player.active_tab == PANEL_ACTIVE
        self.tab, self.kind = tab, kind
        self.target = tab if whole else PANEL_ACTIVE
        player.peek(self.target)
        self.roots = player.tab_views(tab)
        self.own = player.own_views()
        if whole:
            player.hide_panel()  # the bar and the mini player come out with the tab
            if player.mini is not None:
                player.mini.tab_changed(tab)
            self.shrinks = kind == FOLD and player.plugin.morph.shrink(player, player.layout, self.own,
                                                                       self.roots + player.panel_views())
            if self.shrinks:
                self.share = 0.0
                return
        self.place(0.0 if whole else 1.0)

    def place(self, share):
        self.share = share
        if self.shrinks:
            self.player.plugin.morph.hold(1.0 - share)
            return
        way = self.player.layout.getHeight() * TRAVEL
        lifted, opening = self.kind == LIFT, self.kind == FOLD and self.target == PANEL_ACTIVE
        # how soon the player goes: under the Queue at once; under a finger that opens it, it shows earlier than it
        # would go folding, and the tab leaves sooner
        seen = 1.0 - min(1.0, share * (3.0 if lifted else 1.4 if opening else 1.8))
        self.bar(share)
        for view in self.own:
            view.setTransitionAlpha(seen)
        if lifted:
            self.shift(-share * way * FOLLOW)
            below = int((1.0 - share) * way)
            for root in self.roots:
                root.setAlpha(min(1.0, share * 1.5))
                root.setTranslationY(float(below))
                # what is still below its place does not show through the tab bar and the mini player
                root.setClipBounds(jclass("android.graphics.Rect")(0, 0, root.getWidth(), max(0, root.getHeight() - below)))
            return
        self.shift(share * way * FOLLOW)
        for root in self.roots:
            start = 0.5 if opening else 0.25
            root.setAlpha(max(0.0, (share - start) / (1.0 - start)))  # the player is mostly gone by then: no double picture
        mini = self.player.mini
        if opening and mini is not None and mini.root is not None:
            mini.root.setTranslationY(float(-mini.offset - (1.0 - share) * way))  # it goes up with the finger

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
            self.shrinks = False
            tab, target, self.target = self.tab, self.target, None
            here = player.active_tab
            goal = tab if end == 1.0 else PANEL_ACTIVE
            self.shift(0.0)
            for root in self.roots:
                root.setTranslationY(0.0)
                root.setClipBounds(None)
            if target is not None:
                if goal != here and goal == target:
                    if goal != PANEL_ACTIVE:
                        self.bar(1.0)
                    player.show_tab(goal, swiped=True, fresh=self.kind == FOLD)
                else:  # let go early
                    if here == PANEL_ACTIVE:
                        for view in self.own:
                            view.setTransitionAlpha(1.0)
                    else:
                        for root in self.roots:
                            root.setAlpha(1.0)
                        if player.mini is not None and player.mini.root is not None:
                            player.mini.root.setTranslationY(float(-player.mini.offset))
                    player.end_peek(target)
                    self.rest()
            self.own, self.roots = [], []
            self.share = 0.0

        if self.shrinks:
            landing = self.animator = Landing(self.player.plugin.morph)

            def landed():
                if self.animator is landing:
                    self.animator = None
                    for root in self.roots:
                        root.setTransitionAlpha(1.0)
                    done()

            if self.player.plugin.morph.call("active"):
                self.player.plugin.morph.settle(end == 0.0, lambda: self.player.guarded_menu(landed))
            else:
                landed()
            return
        self.run(lambda t: self.place(begin + (end - begin) * t), done, max(90, duration * abs(end - begin)))

    def landed(self):
        """The player was brought in by a move: it stands in its place already."""
        self.rising = False
        self.rest()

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
        if self.whole():
            if player.mini is not None and player.mini.root is not None:
                player.mini.root.setTransitionAlpha(0.0)  # its own fade out is not to be seen again (MiniPlayer.show)
            self.ready_queue()

    def ready_queue(self, wait=READY_MS):
        """The Queue is one swipe away from the player: its screen is made and filled while the player stands still."""
        def ready():
            player = self.player
            if player.plugin.player is not player or self.dragging:
                return
            if self.whole() if self.on else player.active_tab == PANEL_ACTIVE:
                player.ready_queue()
                run_on_ui_thread(lambda: player.guarded_menu(player.ready_lyrics), READY_MS // 3)

        run_on_ui_thread(lambda: self.player.guarded_menu(ready), wait)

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
        if self.shrinks:
            self.player.plugin.morph.call("drop")
        self.player.plugin.morph.call("cool")
        self.animator = None
        self.own, self.roots = [], []
