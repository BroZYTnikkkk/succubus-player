# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Work on the UI thread in pieces of a few ms, some in each frame, so that nothing on the screen stops for it: what of
a new song may come a few frames later (P-220), and the tabs made ahead of their opening (P-221). A tab's screen is a
generator that yields wherever it can be left for the next frame."""

import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass

from .common import _log
from .gestures import touch

FRAME_S = 0.004  # what a frame has for them: a piece begun within it is the last one
DARK_MS = 1000  # no frame came for so long, the screen is off: a new song's pieces are done without one
QUIET_MS = 250  # a tab waits while a finger is on the screen, and this long after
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


class Spread(dynamic_proxy(jclass("android.view.Choreographer$FrameCallback"))):
    """UI thread only."""

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin
        self.pieces = {}  # name -> what to do; the same name again: only the later one, in the earlier one's turn
        self.slow = []  # (parts, done): generators, one after another, after all the pieces
        self.posted = False
        self.framed = 0.0  # when the last frame came
        self.watched = False

    def later(self, name, work):
        self.pieces[name] = work
        if not self.posted:
            self.post()
        self.watch()

    def watch(self):
        if self.pieces and not self.watched:
            self.watched = True
            run_on_ui_thread(self.look, DARK_MS)

    def look(self):
        self.watched = False
        if time.perf_counter() - self.framed >= DARK_MS / 1000.0:
            while self.pieces:
                self.one()
        self.watch()

    def slowly(self, parts, done=None):
        """The parts of a generator over as many frames as they take, then done()."""
        self.slow.append((parts, done))
        if not self.posted:
            self.post()

    def step(self):
        parts, done = self.slow[0]
        try:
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

    def held(self):
        quiet = touch("quiet")
        return quiet is not None and int(quiet) < QUIET_MS

    def post(self):
        try:
            jclass("android.view.Choreographer").getInstance().postFrameCallback(self)
            self.posted = True
        except Exception as e:
            _log("spread: %s" % type(e).__name__)
            self.finish()

    def doFrame(self, _):
        self.posted = False
        started = self.framed = time.perf_counter()
        if not self.plugin.frame.painting():  # else a part of the player's new colors comes in this frame already
            while self.pieces and time.perf_counter() - started < FRAME_S:
                self.one()
            if self.slow and not self.pieces and not self.held():
                while self.slow and time.perf_counter() - started < FRAME_S:
                    self.step()
        if self.pieces or self.slow:
            self.post()

    def one(self):
        name = next(iter(self.pieces))
        try:
            self.pieces.pop(name)()
        except Exception as e:
            self.plugin.report("later: " + name, e)

    def finish(self):
        """All that is left, now."""
        while self.pieces:
            self.one()
        while self.slow:
            self.step()

    def drop(self):
        self.pieces.clear()
        self.slow.clear()
