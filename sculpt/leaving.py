# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The way out to Telegram in the mode without the Player button (fold.py, P-138): a drag to the right over the player
open whole, or over the first page of the leftmost tab, takes the whole sheet along with the finger and closes it.

With the exit to the right (the default) the sheet also comes in from the right, as Telegram's own screens do, and the
arrow in the tabs' headers points left. The two settings stand under the mode's switch."""

from java import jclass
from java.lang import Float as JFloat

from .common import PANEL_ACTIVE, PANEL_QUEUE, _log, sculpt_method

EXIT_GESTURE = "exit_gesture"
EXIT_RIGHT, EXIT_DOWN = 0, 1
QUICK_EXIT = "quick_exit"  # a drag to the right over the open player too


class Leaving:
    hooked = False  # sculpt.Leave takes the sheet's touches

    def __init__(self, player):
        self.player = player
        self.close = None  # what sculpt.Leave runs once the sheet is off the screen

    def sideways(self):
        plugin = self.player.plugin
        return self.player.fold.on and int(plugin.get_setting(EXIT_GESTURE, EXIT_RIGHT) or 0) == EXIT_RIGHT

    def read(self):
        """The settings changed, or the sheet was just made: which way it comes in and closes by itself."""
        self.player.sheet.transitionFromRight(self.sideways())
        # exteraGram's blurred cover is drawn wider than the sheet: moved aside, the sheet trailed a grey strip
        provider = jclass("android.view.ViewOutlineProvider")
        layout = self.player.layout
        layout.setOutlineProvider(provider.BOUNDS if self.player.fold.on else provider.BACKGROUND)
        layout.setClipToOutline(self.player.fold.on)

    def closing(self):
        """The sheet is being closed. Dragged down by a finger it goes on down."""
        if self.sideways() and self.player.layout.getTranslationY() > 1.0:
            self.player.sheet.transitionFromRight(False)

    # -- the drag (gestures.TabPager hands it on)

    def wanted(self):
        """Whether a drag to the right takes the sheet out from where the player is now."""
        player = self.player
        fold = player.fold
        if not fold.on or not self.hooked:
            return False
        if player.active_tab == PANEL_ACTIVE:
            return fold.still() and bool(player.plugin.get_setting(QUICK_EXIT, True))
        if player.active_tab == PANEL_QUEUE or fold.returns() or not self.sideways() or player.dock_pos(player.active_tab) != 0:
            return False
        return all(len(stack.stack) <= 1 for index, stack in player.stacks() if index == player.active_tab and stack is not None)

    def begin(self, event, from_x):
        """The touch is the sheet's from here on: sculpt.Leave follows it, with no Python on a frame."""
        player = self.player
        from .library_ui import Run
        self.dispose()
        self.close = Run(self.leave)
        sculpt_method("sculpt.Leave", "begin").invoke(None, player.sheet, player.layout, player.sheet.getBackDrawable(),
                                                      JFloat(float(from_x)), event, self.close)

    def leave(self):
        sheet = self.player.sheet
        if not sheet.isDismissed():
            sheet.skipDismissAnimation()
            sheet.dismiss()

    def dispose(self):
        close, self.close = self.close, None
        if close is not None:
            close.action = None


def install(sheet_class):
    """Hooks the sheet's touches in Java for the drag; without it the arrow and Back are the way out."""
    hook = sculpt_method("sculpt.Leave", "install")
    if hook is None:
        return
    why = str(hook.invoke(None, sheet_class.getDeclaredMethod("dispatchTouchEvent", jclass("android.view.MotionEvent"))))
    Leaving.hooked = not why
    if why:
        _log("leave: not hooked (%s)" % why)
