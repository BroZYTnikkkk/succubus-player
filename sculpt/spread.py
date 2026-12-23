# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Work on the UI thread in pieces of a few ms, some in each frame, so that nothing on the screen stops for it: what of
a new song may come a few frames later (P-220), and the tabs made ahead of their opening (P-221). A tab's screen is a
generator that yields wherever it can be left for the next frame."""

import time

from java import dynamic_proxy, jclass
from java.lang import Integer as JInteger

from .common import _log, sculpt_method
from .gestures import touch
from .styles import ReadOnce

FRAME_S = 0.004  # what a frame has for them: a piece begun within it is the last one
QUIET_MS = 250  # a tab waits while a finger is on the screen, and this long after (sculpt.Steps has it too)
WORK_S, REST_S = 0.001, 0.002  # gently(): so much work, then such a rest


def run(parts):
    """All the parts at once; gives what the generator returns."""
    while True:
        try:
            next(parts)
        except StopIteration as e:
            return e.value


def gently(items, hurry=None):
    """The items for a thread beside the UI thread, with rests in between. The UI thread lets Python go at every call into
    Java and has to wait for it again: 0.2 s of a thread's work without rests stood on the screen for as long (P-221).
    hurry(): someone waits for the result, no rests."""
    started = time.perf_counter()
    for item in items:
        yield item
        if time.perf_counter() - started > WORK_S:
            if hurry is None or not hurry():
                time.sleep(REST_S)
            started = time.perf_counter()


class Spread(dynamic_proxy(jclass("java.util.function.IntUnaryOperator"))):
    """UI thread only. The frames themselves are counted in Java (sculpt.Steps), which calls this when one has work."""

    DARK, FRAME = range(2)  # Steps: why it calls
    NONE, PIECES, TABS = range(3)  # Steps: what is left; tabs wait while a finger is on the screen

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin
        self.pieces = {}  # name -> what to do; the same name again: only the later one, in the earlier one's turn
        self.slow = []  # (parts, done): generators, one after another, after all the pieces
        self.told = self.NONE  # what Java knows to be left
        self.busy = False  # Java is asking: it gets the answer when the frame's work is done

    def later(self, name, work):
        self.pieces[name] = work
        self.tell()

    def slowly(self, parts, done=None):
        """The parts of a generator over as many frames as they take, then done()."""
        self.slow.append((parts, done))
        self.tell()

    def step(self):
        parts, done = self.slow[0]
        try:
            with ReadOnce():
                next(parts)
            return
        except StopIteration:
            pass
        except Exception as e:
            self.plugin.report("slowly", e)
        self.slow.pop(0)
        if done is not None:
            try:
                done()
            except Exception as e:
                self.plugin.report("slowly done", e)

    def left(self):
        return self.PIECES if self.pieces else self.TABS if self.slow else self.NONE

    def tell(self):
        left = self.left()
        if self.busy or left == self.told:
            return
        try:
            go = sculpt_method("sculpt.Steps", "go")
            if go is not None:
                go.invoke(None, self, JInteger(left))
                self.told = left
                return
        except Exception as e:
            _log("spread: %s" % type(e).__name__)
        self.finish()

    def applyAsInt(self, why):
        self.busy = True
        try:
            if why == self.DARK:
                while self.pieces:
                    self.one()
            elif not self.plugin.frame.painting():  # else a part of the player's new colors comes in this frame already
                started = time.perf_counter()
                waited = bool(self.pieces)  # Java knows about the finger, but called for the pieces whatever it does
                while self.pieces and time.perf_counter() - started < FRAME_S:
                    self.one()
                if self.slow and not self.pieces and not (waited and self.held()):
                    while self.slow and time.perf_counter() - started < FRAME_S:
                        self.step()
        except Exception as e:
            self.plugin.report("steps", e)
        finally:
            self.busy = False
            self.told = self.left()
        return self.told

    def held(self):
        quiet = touch("quiet")
        return quiet is not None and int(quiet) < QUIET_MS

    def one(self):
        name = next(iter(self.pieces))
        try:
            with ReadOnce():
                self.pieces.pop(name)()
        except Exception as e:
            self.plugin.report("later: " + name, e)

    def finish(self):
        """All that is left, now."""
        self.busy, asked = True, self.busy
        try:
            while self.pieces:
                self.one()
            while self.slow:
                self.step()
        finally:
            self.busy = asked

    def drop(self):
        self.pieces.clear()
        self.slow.clear()
        self.tell()
