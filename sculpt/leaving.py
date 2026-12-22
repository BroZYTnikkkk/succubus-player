# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The way out to Telegram in the mode without the Player button (fold.py, P-138): a drag to the right over the player
open whole, or over the first page of the leftmost tab, takes the whole sheet along with the finger and closes it.

With the exit to the right (the default) the sheet also comes in from the right, as Telegram's own screens do, and the
arrow in the tabs' headers points left. The two settings stand under the mode's switch."""

import time

from java import jarray, jclass, jint

from .common import PANEL_ACTIVE, PANEL_QUEUE

EXIT_GESTURE = "exit_gesture"
EXIT_RIGHT, EXIT_DOWN = 0, 1
QUICK_EXIT = "quick_exit"  # a drag to the right over the open player too
OUT_MS = 220
COMMIT_SHARE = 0.3  # of the width, as for a page (gestures.py)
FLING_PX_S = 1100.0


class Leaving:
    def __init__(self, player):
        self.player = player
        self.dragging = False
        self.gone = False  # let go far enough: the sheet is on its way out
        self.offset = 0.0
        self.width = 1.0
        self.dark = 0  # the dim over Telegram behind the sheet
        self.last = (0.0, 0.0)
        self.speed = 0.0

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
        if not fold.on:
            return False
        if player.active_tab == PANEL_ACTIVE:
            return fold.still() and bool(player.plugin.get_setting(QUICK_EXIT, True))
        if player.active_tab == PANEL_QUEUE or fold.returns() or not self.sideways() or player.dock_pos(player.active_tab) != 0:
            return False
        return all(len(stack.stack) <= 1 for index, stack in player.stacks() if index == player.active_tab and stack is not None)

    def begin(self, x):
        self.dragging = True
        self.width = float(max(1, self.player.layout.getWidth()))
        self.dark = int(self.player.sheet.getBackDrawable().getAlpha())
        self.last = (x, time.monotonic())
        self.speed = 0.0

    def follow(self, offset, x):
        now = time.monotonic()
        last_x, last_t = self.last
        if now - last_t > 0.004:
            self.speed = 0.6 * self.speed + 0.4 * (x - last_x) / (now - last_t)
            self.last = (x, now)
        self.place(max(0.0, offset))

    def place(self, offset):
        self.offset = offset
        self.player.layout.setTranslationX(offset)
        self.player.sheet.getBackDrawable().setAlpha(int(self.dark * (1.0 - min(1.0, offset / self.width))))

    def release(self, cancelled=False):
        self.dragging = False
        going = (not cancelled and (self.offset > self.width * COMMIT_SHARE or self.speed > FLING_PX_S)
                 and self.speed > -FLING_PX_S)
        self.gone = going
        end = self.width if going else 0.0
        duration = int(max(90, OUT_MS * min(1.0, abs(end - self.offset) / self.width)))
        from .library_ui import Run
        slow = jclass("android.view.animation.DecelerateInterpolator")(1.6)
        move = self.player.layout.animate().translationX(end).setDuration(duration).setInterpolator(slow)
        if going:
            move.withEndAction(Run(self.leave))
        move.start()
        dim = jclass("android.animation.ObjectAnimator").ofInt(
            self.player.sheet.getBackDrawable(), "alpha", jarray(jint)([0 if going else self.dark]))
        dim.setDuration(duration)
        dim.start()

    def leave(self):
        sheet = self.player.sheet
        if not sheet.isDismissed():
            sheet.skipDismissAnimation()
            sheet.dismiss()

    def stop(self):
        """A new touch while the sheet comes back: it is back at once."""
        if self.offset and not self.gone:
            self.player.layout.animate().cancel()
            self.place(0.0)
