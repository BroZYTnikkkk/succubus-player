# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The panel's tabs made before they are opened, one after another, while nobody touches the player (P-217). Built under
the press that opens it, a tab held the screen for 60 to 370 ms, and that after every opening of the player."""

from android_utils import run_on_ui_thread

from .common import MODE_LYRICS, PANEL_ACTIVE, PANEL_DOWNLOADS, PANEL_QUEUE
from .gestures import touch

OVER_TAB_MS = 900  # after a tab opened: it has come by then
OVER_PLAYER_MS = 2900  # the player open whole has the tab under it, the Queue and the lyrics made first (fold.py)
NEXT_MS = 400  # from one tab to the next
QUIET_MS = 1200  # since the last touch: a list thrown by it may still be on its way
LATER_MS = 700  # not now: looked at again
LYRICS_MS = 3000  # the same while the words run with the song: a stop of theirs is seen, so they are left alone
WHOLE = (PANEL_DOWNLOADS,)  # a module's screen: made at once and not in parts, a stop of ~0.1 s
KEPT_S = 30  # opened within this time, a tab made ahead is not filled once more


def _playing():
    from .load_meter import _playing as playing
    return playing()


class Ahead:
    def __init__(self, player):
        self.player = player
        self.turn = 0  # the last soon(): only that one goes on
        self.made = set()  # tabs looked after once: one that fails is not tried again

    def soon(self):
        """The player or a tab has just opened, or the panel got another tab."""
        self.turn += 1
        self.wait(self.turn, OVER_PLAYER_MS if self.player.active_tab == PANEL_ACTIVE else OVER_TAB_MS)

    def wait(self, turn, ms):
        run_on_ui_thread(lambda: self.step(turn), ms)

    def step(self, turn):
        player = self.player
        if turn != self.turn or player.plugin.player is not player:
            return
        index = self.next()
        if index is None:
            return
        busy = self.busy(index)
        if busy:
            self.wait(turn, busy)
            return
        self.made.add(index)

        def done():
            self.raise_up(index)
            self.wait(turn, NEXT_MS)
        player.guarded_menu(lambda: self.make(index, done))

    def next(self):
        """The first tab of the panel that has no screen yet; what is made at once comes last."""
        built = {panel for panel, stack in self.player.stacks() if stack is not None and stack.stack}
        left = [index for index in self.player.dock if index != PANEL_ACTIVE and index != self.player.active_tab
                and index not in self.made and index not in built]
        return min(left, key=lambda index: index in WHOLE, default=None)

    def busy(self, index):
        """ms to wait while a stop of the screen would be felt, else 0."""
        player, fold = self.player, self.player.fold
        quiet = touch("quiet")
        if quiet is not None and int(quiet) < QUIET_MS or player.keyboard_hid:
            return LATER_MS
        if fold.on and (fold.rising or fold.target is not None):
            return LATER_MS
        if player.active_tab == PANEL_ACTIVE and _playing() and (player.mode() == MODE_LYRICS or index in WHOLE):
            return LYRICS_MS
        return 0

    def make(self, index, done):
        if index == PANEL_QUEUE:
            self.player.ready_queue()
            done()
        else:
            self.player.ready_tab(index, KEPT_S, done)

    def raise_up(self, index):
        player, mini = self.player, self.player.mini
        if player.plugin.player is not player:
            return
        if mini is not None and (mini.shown or mini.readied):
            mini.pad_screens(ahead=not mini.shown, only=index)
        player.lift_over_tabs()
        run_on_ui_thread(lambda: player.guarded_menu(player.fold.ready_picture), NEXT_MS // 2)
