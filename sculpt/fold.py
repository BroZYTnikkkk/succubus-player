# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The mode without the Player button (P-138, setting no_player_tab, off by default): the tab bar has neither "Player"
nor "Queue" nor a main button in its middle. The mini player opens the player across the whole screen, with no tab bar
under it; the down arrow, a drag down and Back fold it into the mini player again, over the tab it was opened from.

Two moves, each made by a finger or by itself, either way. The fold: the player shrinks into the mini player, its cover
and words fly to their places there (Morph.shrink), as a swipe up on the mini player grows it into the player; on its
side, or with the system's animations off, it only goes down and the tab comes out from behind it. The lift: the Queue
comes up from below over the player (a swipe up on the player, its Queue button) or over a tab (the mini player's menu),
whole as the player is, and goes down again to where it was opened from (the arrow, Back, a drag down by its header).

What moves and where a move ends is decided here; the finger and every frame are sculpt.Touch's (P-208)."""

import time

from android_utils import OnClickListener, run_on_ui_thread
from java import jarray, jfloat
from java.lang import Float as JFloat, Integer as JInteger

from .common import MODE_LYRICS, PANEL_ACTIVE, PANEL_QUEUE, PANEL_SEARCH, _dp, no_player_tab
from .gestures import DRAG, touch, views
from .mini_player import GROW_DP

RISE_MS = 240
SECOND_TAP_S = 0.7  # a second tap of the Queue button lands on the Queue that has just come up
TRAVEL = 0.45  # of the player's height: a drag this long folds it whole
COMMIT = 0.28  # of that way: let go past it, the move goes on to its end
REACH = 0.95  # of the room under the finger: a player taken by its lower half is small by the time the room ends (P-255)
GAIN = 2.4  # but it goes at most so many times faster than the finger
READY_MS = 900  # after the player opened: its own opening is over by then
TAB_READY_MS = 250  # after the player stands: the tab under it is made ready first, a swipe back may come soon
RISE = 64.0  # dp the player comes up from, opening
FOLD, LIFT = "fold", "lift"
WHOLE = (PANEL_ACTIVE, PANEL_QUEUE)  # what is open across the whole screen, with no tab bar


class Fold:
    def __init__(self, player):
        self.player = player
        self.on = no_player_tab(player.plugin)
        self.trail = []  # where Back returns to from the open tab, last first: the player, and a tab under the Queue
        self.rising = False  # the player is coming up: the tab bar under it is still fading
        self.kind = FOLD
        self.tab = None  # the tab at the other end of the move
        self.under = PANEL_ACTIVE  # what it moves over: the player, or the tab the Queue was opened from
        self.target = None  # what the move brings in: that tab, or the player when the move goes back to it
        self.own, self.roots = [], []  # the views that move meanwhile
        self.shrinks = False  # the fold is drawn by the morph: the player becomes the mini player
        self.armed = False
        self.asked = False  # the Queue was asked for ahead once
        self.waits = 0  # the last ready_tab() asked for: only that one is done
        self.pressed_at = 0.0  # when the Queue's button was pressed (Player.tab_pressed)

    def read(self):
        """The setting changed, or the player was just built."""
        self.on = no_player_tab(self.player.plugin)
        if self.on and not self.armed and self.player.collapseButton is not None:
            # the client's own listener only closes the sheet; ours does the same wherever the player is not open whole
            self.armed = True
            button = self.player.collapseButton
            button.setOnClickListener(OnClickListener(lambda *a: self.arrow()))
            self.player.listeners.append(button)
            self.ready_tab(READY_MS)
            self.ready_queue(2 * READY_MS)
        elif not self.on and not self.asked:
            self.ready_queue(2 * READY_MS)  # the usual player too: its first opening read the whole queue (P-195)
        self.asked = True
        self.tell()

    def tell(self):
        """The open tab or the mode changed: sculpt.Touch answers most touches from this without asking."""
        mini = self.player.mini
        touch("state", JInteger((1 if self.on else 0) | (2 if self.player.active_tab == PANEL_ACTIVE else 0)
                                | (4 if self.returns() else 0)), mini.root if mini is not None else None)

    @staticmethod
    def dragging():
        """A finger holds a move of ours."""
        return bool(touch("dragging"))

    def expanded(self):
        return self.on and self.player.active_tab == PANEL_ACTIVE

    def whole(self):
        """The player or the Queue is open whole, or one takes the other's place: no tab bar (Player.hide_panel)."""
        return self.alone(self.player.active_tab) and not self.rising and (self.target is None or self.alone(self.target))

    def alone(self, index):
        """The tab has no tab bar in this mode."""
        return self.on and index in WHOLE and not (index == PANEL_QUEUE and self.docked())

    def docked(self):
        """Songs are chosen: the Queue is a tab like the others meanwhile (Player.choosing_changed)."""
        return self.on and PANEL_QUEUE in self.player.dock

    def still(self):
        """The player is open whole and at rest."""
        return self.expanded() and self.target is None and not self.rising

    def over_tab(self):
        """The mini player stands where it does over a tab with the tab bar: one is open, or on its way in."""
        return not self.alone(self.player.active_tab) or self.target is not None and not self.alone(self.target)

    def home(self):
        """The tab under the folded player: the one it was opened from, else Home, else the first one."""
        dock = self.player.dock
        last = getattr(self.player.plugin, "fold_tab", None)
        for index in (last, PANEL_SEARCH):
            if index in dock and index != PANEL_QUEUE:
                return index
        return next((index for index in dock if index != PANEL_QUEUE), PANEL_SEARCH)

    def moved(self, was, index, fresh):
        """Player.show_tab went from one tab to another. fresh: not a step from the player, Back does not return to it."""
        if index == PANEL_ACTIVE:
            tabs = [tab for tab in self.trail if tab != PANEL_ACTIVE] or ([] if self.trail else [was])
            if tabs:
                self.player.plugin.fold_tab = tabs[-1]
            self.trail = []
            self.rising = self.on
        elif fresh:
            self.trail = []
        elif was == PANEL_QUEUE and self.trail and self.trail[-1] == index:
            self.trail.pop()  # the Queue went down to the tab it was opened over, which may have its own way back
        elif was == PANEL_ACTIVE:
            self.trail = [PANEL_ACTIVE]
        elif self.on and index == PANEL_QUEUE:
            self.trail.append(was)
        else:
            self.trail = []
        self.tell()

    def returns(self):
        """The open tab was opened from the player, or the Queue from a tab: its arrow, Back and a drag down by its
        header go back there. The Queue always has a way back: it is not in the tab bar."""
        active = self.player.active_tab
        return self.on and active != PANEL_ACTIVE and (bool(self.trail) or active == PANEL_QUEUE)

    def origin(self):
        return self.trail[-1] if self.trail else PANEL_ACTIVE

    def arrow(self):
        if self.expanded():
            self.collapse()
        elif self.returns():
            self.back()
        else:
            self.player.sheet.dismiss()

    def collapse(self):
        self.stop()
        if self.expanded() and not self.dragging():
            self.take(self.home(), FOLD)
            self.settle(1.0)

    def raise_queue(self):
        """The player's own Queue button, or the mini player's menu over a tab."""
        self.stop()
        if self.on and self.player.active_tab != PANEL_QUEUE and not self.dragging():
            if self.docked() and self.player.active_tab != PANEL_ACTIVE:
                self.player.show_tab(PANEL_QUEUE)  # from one tab to another, the bar stays
                return
            self.take(PANEL_QUEUE, LIFT)
            self.settle(1.0)

    def queue_pressed(self):
        self.pressed_at = time.monotonic()

    def second_tap(self):
        """The Queue's cross stands where the Queue button was: a double tap on the button must not remove the queue."""
        return time.monotonic() - self.pressed_at < SECOND_TAP_S

    def back(self):
        """Down to where the open tab was opened from: the player, or the tab under the Queue."""
        self.stop()
        if self.returns() and not self.dragging():
            if self.beside():
                self.player.show_tab(self.origin())
                return
            self.take(self.player.active_tab, LIFT)
            self.settle(0.0)

    def beside(self):
        """The Queue is open as a tab beside the one it was opened from: it does not go down to it."""
        return self.player.active_tab == PANEL_QUEUE and self.docked() and self.origin() != PANEL_ACTIVE

    # -- a drag up or down (sculpt.Touch asks where it begins)

    def wanted(self, dy, x, y, pager):
        """What a drag that began at (x, y) of the screen moves: (tab, FOLD or LIFT), or None."""
        player = self.player
        if not self.on:
            return None
        whole = player.active_tab == PANEL_ACTIVE
        if dy > 0:
            if not whole and (not self.returns() or self.beside()):
                return None
            if whole or not self.over_list(y, pager):
                if not (self.by_lyrics(x, y, pager) if whole and player.mode() == MODE_LYRICS else touch("area")):
                    return None
                if pager.under(x, y) == DRAG:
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
        if player.mode() == MODE_LYRICS and self.on_text(x, y, pager):
            return None  # the lyrics scroll
        return (PANEL_QUEUE, LIFT) if pager.under(x, y) != DRAG else None

    def on_text(self, x, y, pager):
        left, top, right, bottom = pager.bounds(self.player.lyricsView)
        return left <= x < right and top <= y < bottom

    def by_lyrics(self, x, y, pager):
        """With the lyrics open: beside the text, on the header, the title or the buttons (P-255). The client looks for its
        seek line where it is without the lyrics, which is where our title stands then, and let no drag begin there."""
        view = self.player.lyricsView
        if view is None or not pager.shown(view):
            return touch("area")  # Material 3 Expressive's own lyrics
        return not self.on_text(x, y, pager)

    def over_list(self, y, pager):
        """On the Queue's two rows of buttons over its list."""
        player = self.player
        return player.queue_visible() and player.queue_screen.list is not None and y < pager.bounds(player.queue_screen.list)[1]

    def upright(self, pager, event):
        """Whether the drag that begins is a move of ours; it is then on its way."""
        x, y = pager.began()
        move = self.wanted(float(event.getRawY()) - y, x, y, pager)
        if move is None:
            return False
        touch("cancel")
        self.take(*move, finger=y)
        return True

    # -- the move itself

    def take(self, tab, kind, finger=None):
        """The other end of the move is drawn, unseen yet; the views that move are listed. finger: where on the screen it
        went down."""
        player = self.player
        coming = player.active_tab != tab  # the tab comes, or it goes away from over what is under it
        self.tab, self.kind = tab, kind
        self.under = PANEL_ACTIVE if kind == FOLD else player.active_tab if coming else self.origin()
        self.target = tab if coming else self.under
        player.peek(self.target)
        self.roots = player.tab_views(tab)
        self.own = player.tab_views(self.under)
        if coming == (self.under == PANEL_ACTIVE):
            player.hide_panel()  # the bar and the mini player come out with the tab, or with the one under the Queue
            if player.mini is not None:
                player.mini.tab_changed(self.target)
        lifted, over_player = kind == LIFT, self.under == PANEL_ACTIVE
        self.shrinks = (coming and not lifted
                        and player.plugin.morph.shrink(player, player.layout, self.own, self.roots + player.panel_views()))
        mini = player.mini
        way, far = player.layout.getHeight() * TRAVEL, COMMIT
        if self.shrinks:
            way = max(1.0, float(mini.base_top))
            if finger is not None:
                way = min(way, max(way / GAIN, (player.layout.getHeight() - finger) * REACH))
            far = _dp(GROW_DP) / way
        how = ((1 if lifted else 0) | (2 if not lifted and self.target == PANEL_ACTIVE else 0) | (4 if over_player else 0)
               | (8 if self.shrinks else 0))
        touch("fold", views(self.own), views(self.roots), views(player.panel_views()),
              mini.root if mini is not None else None, JInteger(how),
              jarray(jfloat)([0.0 if coming else 1.0, way, far, float(mini.offset) if mini is not None else 0.0]))

    def bar(self, seen):
        for view in self.player.panel_views():
            view.setTransitionAlpha(float(seen))

    @staticmethod
    def settle(end):
        """The rest of the way by itself: 1, the tab; 0, what the move goes over."""
        touch("settle", JFloat(end))

    def folded(self, tab):
        """The move is over, its views stand in their places. tab: on the tab's side."""
        player = self.player
        self.shrinks = False
        target, self.target = self.target, None
        here, under = player.active_tab, self.under
        goal = self.tab if tab else under
        if target is not None:
            if goal != here and goal == target:
                if not self.alone(goal):
                    self.bar(1.0)
                player.show_tab(goal, swiped=True, fresh=self.kind == FOLD)
                if goal == PANEL_QUEUE:
                    self.rest()
            else:  # let go early
                if here == under:
                    for view in self.own:
                        view.setTransitionAlpha(1.0)
                else:
                    for root in self.roots:
                        root.setAlpha(1.0)
                    if player.mini is not None and player.mini.root is not None:
                        player.mini.root.setTranslationY(float(-player.mini.offset))
                player.end_peek(target)
                self.rest()
            if under != PANEL_ACTIVE:
                for view in self.own:  # a tab's screen: it is hidden now, or whole again
                    view.setTransitionAlpha(1.0)
        self.own, self.roots = [], []
        self.under = PANEL_ACTIVE

    def landed(self):
        """The player was brought in by a move: it stands in its place already."""
        self.rising = False
        self.rest()

    def rise(self):
        """The player just opened whole: it comes up into its place."""
        self.own = self.player.own_views()
        touch("rise", views(self.own), views(self.player.panel_views()), JFloat(float(_dp(RISE))), JInteger(RISE_MS))

    def risen(self):
        for view in self.own if self.player.active_tab == PANEL_ACTIVE else ():
            view.setTransitionAlpha(1.0)
        self.own = []
        self.rising = False
        self.rest()

    def rest(self):
        """The player or the Queue stands whole, or another tab took its place meanwhile: the bar goes or stays as it
        should."""
        player = self.player
        player.hide_panel()
        if player.mini is not None:
            player.mini.tab_changed(player.active_tab)
        self.bar(1.0)
        if self.whole() and player.mini is not None and player.mini.root is not None and not player.mini.shown:
            player.mini.root.setTransitionAlpha(0.0)  # its own fade out is not to be seen again (MiniPlayer.show)
        if self.still():
            self.ready_tab()
            self.ready_queue()

    def ready_tab(self, wait=TAB_READY_MS):
        """The tab under the player is one swipe away: it, its picture and its mini player are made while the player stands
        still. Made under the finger they held the swipe's first frame for up to 0.24 s (P-212)."""
        self.waits += 1
        turn = self.waits

        def waited():
            player = self.player
            return turn == self.waits and player.plugin.player is player and self.still() and not self.dragging()

        spread = self.player.plugin.spread

        def tab():
            if waited():
                self.player.ready_tab(self.home(), done=lambda: spread.later("mini", mini))

        def mini():
            if waited():
                card = self.player.mini
                spread.slowly(card.readying() if card is not None else iter(()),
                              lambda: spread.later("picture", self.ready_picture))

        run_on_ui_thread(lambda: self.player.guarded_menu(tab), wait)

    def ready_queue(self, wait=READY_MS):
        """The Queue is one swipe away from the player: its screen is made and filled while the player stands still."""
        def ready():
            player = self.player
            if player.plugin.player is not player or self.dragging():
                return
            if self.still() if self.on else player.active_tab == PANEL_ACTIVE:
                player.ready_queue()
                run_on_ui_thread(lambda: player.guarded_menu(player.ready_lyrics), READY_MS // 3)
                if self.on:
                    run_on_ui_thread(lambda: player.guarded_menu(self.ready_picture), READY_MS // 2)

        run_on_ui_thread(lambda: self.player.guarded_menu(ready), wait)

    def ready_picture(self):
        """Again after the Queue is made: the player's layout has more views then."""
        player = self.player
        if player.plugin.player is player and self.still() and not self.dragging():
            if player.mini is not None and player.mini.readied:
                player.mini.to_front()
            player.plugin.morph.ready_shrink(player)

    @staticmethod
    def stop():
        """Another tab on its way: what still moves lands at once."""
        touch("land")

    def dispose(self):
        touch("detach", self.player.sheet)
        if self.shrinks:
            self.player.plugin.morph.call("drop")
        self.player.plugin.morph.cool()
        self.own, self.roots = [], []
