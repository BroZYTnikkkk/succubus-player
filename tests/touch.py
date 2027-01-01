"""The player's gestures without a phone: python tests/touch.py. The real sculpt.Touch, CoverTouch and MiniTouch run on the
computer's own Java over stand-ins for Android (tests/java), the real Python side answers them, and a finger's moves are
played to both. Needs a JDK (SCULPT_JDK, as build_dex.py does)."""

import glob
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import types
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stubs  # noqa: E402

stubs.install_mocks()
java = sys.modules["java"]
java.jarray = lambda kind: (lambda items: [0] * items if isinstance(items, int) else list(items))

from sculpt import cover_swipes, fold, gestures, mini_player  # noqa: E402
from sculpt.common import MODE_LYRICS, PANEL_ACTIVE, PANEL_QUEUE  # noqa: E402

JDK = os.environ.get("SCULPT_JDK", r"C:\apktools\jdk21-extract\jdk-21.0.13+9")
W, H, SLOP = 1080, 2340, 16
DOWN, UP, MOVE, CANCEL, SECOND = 0, 1, 2, 3, 5
LIBRARY, HOME, PLAYLISTS, SETTINGS = 2, 3, 4, 6
FRAME = 8  # ms between two moves
REAL = ("Touch", "CoverTouch", "MiniTouch", "Pace", "Flicker", "NoCover", "Slots", "Spring1D", "M3eMotion", "Slide", "TransportLayout", "WaveMotion")


class Rig:
    """The Java side: one line there, one back; meanwhile it may ask, and gets its answer."""

    def __init__(self, classes):
        self.process = subprocess.Popen([os.path.join(JDK, "bin", "java"), "-cp", classes, "sculpt.Rig"], text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.answer = None  # who is asked: whoever was given to an attach last
        self.notes = []
        self.asked = []
        ready = self.process.stdout.readline().strip()
        if ready != "ready":
            raise RuntimeError("the hooks did not go in: %s" % ready)

    def send(self, line):
        try:
            self.process.stdin.write(line + "\n")
            self.process.stdin.flush()
        except OSError:
            pass  # it has stopped: why is read below
        while True:
            said = self.process.stdout.readline()
            if not said:
                raise RuntimeError("Java stopped at %r: %s" % (line, self.process.stderr.read()[-3000:]))
            kind, _, rest = said.strip().partition(" ")
            if kind == "done":
                return rest
            if kind == "note":
                self.notes.append(rest)
            elif kind == "ask":
                words = rest.split(" ")
                self.asked.append(int(words[0]))
                event = Event(self, *words[2:]) if len(words) > 2 else None
                message = types.SimpleNamespace(what=int(words[0]), arg1=int(words[1]), obj=event)
                yes = self.answer.handleMessage(message) if self.answer is not None else False
                self.process.stdin.write("answer %d\n" % (1 if yes else 0))
                self.process.stdin.flush()

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass  # it stopped by itself: send has said why
        self.process.wait(10)


class Event:
    def __init__(self, rig, action, x, y, time):
        self.rig, self.action, self.x, self.y, self.time = rig, int(action), float(x), float(y), int(time)

    def getActionMasked(self): return self.action
    def getRawX(self): return self.x
    def getRawY(self): return self.y
    def getEventTime(self): return self.time

    def setAction(self, action):
        self.action = action
        self.rig.send("act %d" % action)


def word(value, typed=False):
    """typed: an argument of a call by reflection, where a bare number is not what the method takes."""
    if value is None:
        return "n:"
    if isinstance(value, View):
        return "v:" + value.name
    if isinstance(value, list):
        if value and not isinstance(value[0], View):
            return "F:" + ",".join(repr(float(v)) for v in value)
        return "V:" + ",".join(v.name for v in value)
    if value == "sheet":
        return "s:"
    if isinstance(value, gestures.Asked):
        return "p:"
    kind = type(value).__name__
    if kind in ("FakeInt", "FakeFloat", "FakeBool"):
        return {"FakeInt": "i:%d", "FakeFloat": "f:%r", "FakeBool": "b:%d"}[kind] % value._v
    if typed:
        raise TypeError("a bare %r goes to Java" % (value,))
    return "b:%d" % value if isinstance(value, bool) else ("i:%d" if isinstance(value, int) else "f:%r") % value


class View:
    def __init__(self, rig, name, x, y, w, h, kind="view"):
        self.rig, self.name = rig, name
        rig.send("view %s %s %s %s %d %d" % (name, kind, x, y, w, h))

    def getLocationOnScreen(self, at):
        at[0], at[1] = int(self.getX()), int(self.getY())

    def __getattr__(self, method):
        if method.startswith("_"):
            raise AttributeError(method)

        def call(*args):
            said = self.rig.send(" ".join(["do", self.name, method] + [word(a) for a in args]))
            if method in ("getWidth", "getHeight"):
                return int(said)
            return said == "true" if said in ("true", "false") else float(said) if method.startswith("get") else None
        return call


class Method:
    def __init__(self, rig, cls, name):
        self.rig, self.cls, self.name = rig, cls, name

    def invoke(self, target, *args):
        if self.name == "attach":
            self.rig.answer = args[-1]
        said = self.rig.send(" ".join(["call", self.cls, self.name] + [word(a, True) for a in args]))
        if self.name in ("began", "went"):
            return [float(v) for v in said.split(",")]
        return {"true": True, "false": False, "null": None}.get(said) if said in ("true", "false", "null") else float(said)


class Morph:
    def __init__(self, rig, works):
        self.rig, self.works = rig, works

    def ready(self):
        return self.works

    def shrink(self, player, root, own, coming):
        if self.works and player.mini is not None:
            self.call("shrink")
            for view in own:
                view.setTransitionAlpha(0.0)
            for view in coming:
                view.setTransitionAlpha(1.0)
        return self.works

    def call(self, name):
        if name in ("shrink", "drop"):
            self.rig.send("call sculpt.Morph " + name)


class Player:
    """The player's tabs and their views, as much as the gestures ask of them."""

    def __init__(self, world, on, morph=False, dock=None):
        self.log = []
        self.errors = []
        world.players.append(self)
        rig = world.rig
        made = world.view
        self.sheet, self.context = "sheet", None
        self.layout = made("layout", 0, 0, W, H, "group")
        self.coverView = made("cover", 90, 300, 900, 900)
        self.lyricsView = made("words", 0, 300, W, 1500)
        self.own = [self.coverView, made("title", 90, 1300, 500, 60), made("buttons", 0, 1700, W, 200)]
        self.own[1].setTranslationX(30.0)  # with the lyrics open the names stand aside by themselves
        self.own[1].setTranslationY(-12.0)
        self.roots = {i: made("tab%d" % i, 0, 0, W, H) for i in (PANEL_QUEUE, LIBRARY, HOME, PLAYLISTS, SETTINGS)}
        self.bar, self.indicator = made("bar", 0, 2180, W, 160), made("line", 0, 2330, 200, 6)
        self.dock = dock or ([LIBRARY, HOME, PLAYLISTS, SETTINGS] if on
                             else [PANEL_QUEUE, LIBRARY, PANEL_ACTIVE, HOME, SETTINGS])
        self.active_tab = PANEL_ACTIVE
        self.open = set()
        self.now = 0
        self.collapseButton = None
        self.landscape = False
        self.visual = None
        self.plugin = types.SimpleNamespace(player=self, spread=types.SimpleNamespace(
                                                later=lambda name, work: work(), slowly=lambda parts, done: (list(parts), done())),
                                            get_setting=lambda key, default=None: {"no_player_tab": on}.get(key, default),
                                            report=self.report, morph=morph and Morph(rig, True) or Morph(rig, False))
        self.mini = types.SimpleNamespace(root=made("mini", 30, 2000, 1020, 150), base_top=2000, offset=40.0, shown=True,
                                          gesture=None, tab_changed=lambda index: None)
        self.queue_screen = types.SimpleNamespace(list=None)
        self.listeners = []
        self.leaving = types.SimpleNamespace(wanted=lambda: False, begin=lambda event, x: self.log.append("leave"))
        self.immersive = None
        self.fold = world.fold(self)
        self.fold.read()
        self.gestures = world.pager(self)
        self.gestures.under = lambda x, y: self.zone(x, y)
        self.zone = lambda x, y: None

    def report(self, where, error):
        self.errors.append("%s: %s" % (where, "".join(traceback.format_exception(error))))

    def own_views(self): return list(self.own)
    def panel_views(self): return [self.bar, self.indicator]
    def dock_pos(self, index): return self.dock.index(index) if index in self.dock else -1

    def dock_neighbor(self, index, side):
        pos = self.dock_pos(index)
        return self.dock[pos + side] if pos >= 0 and 0 <= pos + side < len(self.dock) else None

    def tab_views(self, index): return self.own_views() if index == PANEL_ACTIVE else [self.roots[index]]
    def tab_frame(self): return 0, W, 0, 0
    def mode(self): return self.now
    def nav_bottom(self): return 40
    def library_visible(self): return bool(self.open - {PANEL_QUEUE})
    def queue_visible(self): return PANEL_QUEUE in self.open
    def ready_queue(self): pass
    def ready_tab(self, index, seconds=None, done=None): done and done()
    def ready_lyrics(self): pass
    def set_mode(self, mode): self.log.append("mode %d" % mode)
    def hide_panel(self): self.log.append("panel %s" % ("hidden" if self.fold.whole() else "shown"))
    def marker(self): return self.indicator, None, [216.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    def guarded_menu(self, action):
        action()

    def peek(self, index):
        self.log.append("peek %d" % index)
        if index == PANEL_ACTIVE:
            for view in self.own:
                view.setTransitionAlpha(1.0)
        else:
            self.open.add(index)
            self.roots[index].setAlpha(1.0)

    def end_peek(self, index):
        self.log.append("end %d" % index)
        if index == PANEL_ACTIVE:
            for view in self.own:
                view.setTransitionAlpha(0.0)
        else:
            self.open.discard(index)

    def show_tab(self, index, swiped=False, fresh=False):
        self.fold.stop()
        if index == self.active_tab:
            return
        self.log.append("tab %d%s%s" % (index, " swiped" if swiped else "", " fresh" if fresh else ""))
        was, self.active_tab = self.active_tab, index
        self.fold.moved(was, index, fresh)
        self.open = set() if index == PANEL_ACTIVE else {index}
        if index != PANEL_ACTIVE:
            self.roots[index].setAlpha(1.0)
        for view in self.own:
            view.setTransitionAlpha(1.0 if index == PANEL_ACTIVE else 0.0)
        self.hide_panel()
        if self.fold.expanded():
            self.fold.landed() if swiped else self.fold.rise()


class World:
    """A player over the real Java."""

    def __init__(self, rig):
        self.rig = rig
        self.time = 1000
        self.players = []
        gestures.sculpt_method = lambda cls, name: Method(rig, cls, name) if cls == "sculpt.Touch" else None
        gestures.jclass = lambda name: MagicMock(**{"get.return_value.getScaledTouchSlop.return_value": SLOP})
        self.fold, self.pager = fold.Fold, gestures.TabPager

    def view(self, *args):
        return View(self.rig, *args)

    def mode(self, player, mode):
        player.now = mode
        self.rig.send("sheet %d" % mode)

    def touch(self, action, x, y, wait=FRAME):
        self.time += wait
        took, _, left = self.rig.send("event %d %s %s %d" % (action, x, y, self.time)).partition(" ")
        return took == "1", int(left)

    def over(self, name, action, x, y, wait=FRAME):
        """A touch of one view: the cover's by its own coordinates, the card's by the screen's."""
        self.time += wait
        return self.rig.send("over %s %d %s %s %d" % (name, action, x, y, self.time)) == "1"

    def tick(self, ms):
        self.time += ms
        return int(self.rig.send("tick %d" % ms))

    def area(self, x, y, client=True):
        return self.rig.send("area %s %s %d" % (x, y, client)) == "true"

    def dump(self):
        """What every view looks like: name -> (x, y, alpha, seen, clip); shift, morph, light."""
        out = {}
        for part in self.rig.send("dump").split(";"):
            name, _, value = part.partition("=")
            out[name] = tuple(v if v == "-" or "x" in v else round(float(v), 2) + 0.0 for v in value.split(","))
        return out


def drag(world, start, end, steps, each=None, hold=0, last=UP):
    """A finger from start to end in so many moves, then up. each: called after every event."""
    took = []
    points = [start] + [(start[0] + (end[0] - start[0]) * i / steps, start[1] + (end[1] - start[1]) * i / steps)
                        for i in range(1, steps + 1)]
    for i, (x, y) in enumerate(points):
        took.append(world.touch(MOVE if i else DOWN, x, y)[0])
        if each:
            each()
    if last is not None:
        took.append(world.touch(last, end[0], end[1], hold or FRAME)[0])
        if each:
            each()
    return took


def rest(world, each=None):
    for _ in range(80):
        running = world.tick(FRAME)
        if each:
            each()
        if not running:
            return
    raise AssertionError("still moving")


# -- the checks: each gets a fresh player and says what is wrong

def want(bad, what, got, wanted):
    if got != wanted:
        bad.append("%s: %r, not %r" % (what, got, wanted))


def at_rest(bad, world, player, shift=True):
    look = world.dump()
    want(bad, "title stands aside by itself", look["title"][:2], (30.0, -12.0))
    want(bad, "cover in its place", look["cover"][:2], (0.0, 0.0))
    for index in player.roots:
        want(bad, "tab%d in its place" % index, look["tab%d" % index][:2] + look["tab%d" % index][4:5], (0.0, 0.0, "-"))
    want(bad, "shift", look["shift"], (0.0,))
    want(bad, "line", look["line"][:2], (0.0, 0.0))
    want(bad, "the player is seen", look["cover"][3], 1.0 if player.active_tab == PANEL_ACTIVE else 0.0)
    want(bad, "morph is gone", look["morph"], ("-",))
    want(bad, "no target left", player.fold.target, None)


def check_page(world, bad):
    player = Player(world, False)
    drag(world, (800, 1500), (300, 1510), 20, last=None)
    look = world.dump()
    want(bad, "the player under the finger", look["cover"][0], -500.0)
    want(bad, "its title too", look["title"][0], -470.0)
    want(bad, "Home beside it", look["tab%d" % HOME][0], -500.0 + W)
    want(bad, "the visualizer", look["shift"], (-500.0,))
    want(bad, "the line", look["line"][0], 100.0)
    world.touch(UP, 300, 1510)
    rest(world)
    want(bad, "log", player.log, ["peek 3", "tab 3 swiped", "panel shown"])
    want(bad, "tab", player.active_tab, HOME)
    at_rest(bad, world, player)
    want(bad, "asked", world.rig.asked, [gestures.SIDE, gestures.PAGED])
    # back again, by a short fling
    drag(world, (300, 1500), (480, 1500), 6)
    rest(world)
    want(bad, "flung back", player.active_tab, PANEL_ACTIVE)
    at_rest(bad, world, player)


def check_page_let_go(world, bad):
    player = Player(world, False)
    drag(world, (800, 1500), (650, 1500), 20, hold=400)
    rest(world)
    want(bad, "stays", player.log, ["peek 3", "end 3"])
    at_rest(bad, world, player)
    # the finger turns back over where it began: the other tab comes
    drag(world, (500, 1500), (380, 1500), 10, last=None)
    for x in (420, 480, 520, 700, 1000):
        world.touch(MOVE, x, 1500)
    look = world.dump()
    want(bad, "the first tab went", look["tab3"][0], 0.0)
    want(bad, "the other comes", look["tab2"][0], 500.0 - W)
    world.touch(UP, 1000, 1500)
    rest(world)
    want(bad, "to it", player.log[2:], ["peek 3", "end 3", "peek 2", "tab 2 swiped", "panel shown"])
    at_rest(bad, world, player)


def check_edge(world, bad):
    player = Player(world, False)
    player.show_tab(SETTINGS)
    player.log.clear()
    drag(world, (800, 900), (400, 900), 10, last=None)
    want(bad, "a quarter of the way", world.dump()["tab6"][0], -100.0)
    world.touch(UP, 400, 900)
    rest(world)
    want(bad, "stays", (player.log, player.active_tab), ([], SETTINGS))
    at_rest(bad, world, player)


def check_not_ours(world, bad):
    """A scroll, a drag of the seek bar, a tap: the views get all of it, and Python is hardly asked."""
    player = Player(world, False)
    want(bad, "a scroll", any(drag(world, (500, 1500), (520, 900), 15)), False)
    want(bad, "a tap", any(drag(world, (500, 1500), (503, 1501), 2)), False)
    want(bad, "asked about them", world.rig.asked, [])
    player.zone = lambda x, y: gestures.DRAG
    want(bad, "the seek bar", any(drag(world, (300, 1500), (800, 1500), 15)), False)
    want(bad, "asked once", world.rig.asked, [gestures.SIDE])
    want(bad, "nothing moved", player.log, [])
    at_rest(bad, world, player)


def check_second_finger(world, bad):
    player = Player(world, False)
    drag(world, (800, 1500), (200, 1500), 20, last=None)
    world.touch(SECOND, 200, 1500)
    want(bad, "the rest is swallowed", [world.touch(MOVE, 100, 1500)[0], world.touch(UP, 100, 1500)[0]], [True, True])
    rest(world)
    want(bad, "goes back", player.log, ["peek 3", "end 3"])
    want(bad, "the next touch is free", world.touch(DOWN, 500, 1500)[0], False)
    world.touch(UP, 500, 1500)
    at_rest(bad, world, player)


def check_caught(world, bad):
    """A new touch while a tab settles: it lands at once."""
    player = Player(world, False)
    drag(world, (800, 1500), (300, 1500), 20)
    world.tick(16)
    world.touch(DOWN, 500, 1500)
    want(bad, "landed", player.active_tab, HOME)
    at_rest(bad, world, player)
    for x in (480, 440, 300, 100):
        world.touch(MOVE, x, 1500)
    world.touch(UP, 100, 1500)
    rest(world)
    want(bad, "and paged on", player.active_tab, SETTINGS)
    at_rest(bad, world, player)


def check_fold(world, bad, morph=False):
    player = Player(world, True, morph)
    want(bad, "the client does not drag it away", world.area(500, 100), False)
    drag(world, (500, 300), (520, 1000), 20, last=None)
    look = world.dump()
    if morph:
        want(bad, "the morph follows", 0.6 < look["morph"][0] < 0.7, True)
    else:
        want(bad, "the player goes down", look["cover"][1] > 300, True)
        want(bad, "and out of sight", look["cover"][3] < 0.1, True)
        want(bad, "over its own place", look["title"][1], round(look["cover"][1] - 12, 2))
    world.touch(UP, 520, 1000)
    rest(world)
    want(bad, "folded to Home", player.active_tab, HOME)
    want(bad, "log", player.log[-2:], ["tab 3 swiped fresh", "panel shown"])
    at_rest(bad, world, player)
    # the mini player pulled up opens it again
    if morph:
        player.plugin.morph.works = False  # the mini player's own touch has the morph then
    player.mini.gesture = "lift"
    drag(world, (500, 2050), (500, 1300), 20, last=None)
    look = world.dump()
    want(bad, "the mini player goes up with it", look["mini"][1] < -300, True)
    world.touch(UP, 500, 1300)
    rest(world)
    want(bad, "open whole", player.active_tab, PANEL_ACTIVE)
    want(bad, "the bar is back in sight for later", world.dump()["bar"][3], 1.0)
    at_rest(bad, world, player)


def check_fold_morph(world, bad):
    check_fold(world, bad, True)


def check_fold_let_go(world, bad):
    for morph in (False, True):
        player = Player(world, True, morph)
        world.area(500, 100)
        drag(world, (500, 300), (500, 420), 20, hold=300)
        rest(world)
        want(bad, "stays open", (player.active_tab, player.log[-2:]), (PANEL_ACTIVE, ["end 3", "panel hidden"]))
        at_rest(bad, world, player)
        # caught on the way back
        drag(world, (500, 300), (500, 900), 20)
        world.tick(16)
        world.touch(DOWN, 500, 900)
        want(bad, "landed", player.active_tab, HOME)
        at_rest(bad, world, player)
        world.touch(UP, 500, 900)
        world.rig.send("call sculpt.Touch detach s:")


def check_fold_not_ours(world, bad):
    """In the mode without the Player button a list's scroll asks nothing; on the cover the drag is the volume's."""
    player = Player(world, True)
    player.show_tab(HOME, fresh=True)
    world.rig.asked.clear()
    want(bad, "a scroll", any(drag(world, (500, 1500), (520, 900), 15) + drag(world, (500, 900), (520, 1500), 15)), False)
    want(bad, "asked", world.rig.asked, [])
    player.show_tab(PANEL_ACTIVE)
    rest(world)
    want(bad, "the cover is not to be dragged by", world.area(500, 700), False)
    want(bad, "so no fold", any(drag(world, (500, 700), (500, 1500), 15)), False)
    want(bad, "still open", player.active_tab, PANEL_ACTIVE)
    at_rest(bad, world, player)


def check_queue(world, bad):
    player = Player(world, True)
    drag(world, (500, 1500), (500, 1000), 20, last=None)
    look = world.dump()
    want(bad, "the Queue comes up", 0 < look["tab0"][1] < H * 0.45, True)
    want(bad, "cut at the bar", look["tab0"][4] != "-", True)
    want(bad, "the player leaves", look["cover"][3], 0.0)
    world.touch(UP, 500, 1000)
    rest(world)
    want(bad, "the Queue", (player.active_tab, player.fold.trail), (PANEL_QUEUE, [PANEL_ACTIVE]))
    at_rest(bad, world, player)
    # down again by its header
    world.rig.send("header 200")
    want(bad, "the header is ours", world.area(500, 100), False)
    drag(world, (500, 100), (500, 900), 20)
    rest(world)
    want(bad, "the player again", player.active_tab, PANEL_ACTIVE)
    at_rest(bad, world, player)
    # from a tab, by the mini player's menu, and back by the arrow
    player.show_tab(HOME, fresh=True)
    player.fold.raise_queue()
    rest(world)
    want(bad, "over the tab", (player.active_tab, player.fold.trail), (PANEL_QUEUE, [HOME]))
    player.fold.back()
    rest(world)
    want(bad, "back on it", player.active_tab, HOME)
    want(bad, "its bar", world.dump()["bar"][3], 1.0)
    want(bad, "in sight", world.dump()["tab3"][2:4], (1.0, 1.0))


def check_buttons(world, bad):
    """The arrow folds, a tab pressed on the way lands the move, the player opened by itself rises."""
    player = Player(world, True)
    player.fold.arrow()
    world.tick(40)
    player.show_tab(LIBRARY)
    want(bad, "the press wins", player.active_tab, LIBRARY)
    rest(world)
    at_rest(bad, world, player)
    player.show_tab(PANEL_ACTIVE)
    want(bad, "comes from below", world.dump()["cover"][1] > 0, True)
    want(bad, "rising", player.fold.rising, True)
    rest(world)
    want(bad, "stands", (player.fold.rising, player.fold.still()), (False, True))
    at_rest(bad, world, player)


def check_closed(world, bad):
    """The sheet closes in the middle of a move: nothing stays shifted for the next player."""
    for stop in (0, 1):
        player = Player(world, False)
        drag(world, (800, 1500), (300, 1500), 20, last=UP if stop else None)
        world.tick(16)
        player.gestures.dispose()
        look = world.dump()
        want(bad, "shift", look["shift"], (0.0,))
        want(bad, "cover", look["cover"][0], 0.0)
        want(bad, "no word of it", player.log, ["peek 3"])
        want(bad, "touches pass", any(drag(world, (800, 1500), (300, 1500), 10)), False)
        want(bad, "nothing runs", world.tick(8), 0)


def check_lyrics(world, bad):
    player = Player(world, False)
    world.mode(player, MODE_LYRICS)
    drag(world, (500, 900), (502, 901), 1)
    want(bad, "a tap beside the lines closes them", player.log, ["mode 0"])
    player.zone = lambda x, y: gestures.OWN
    drag(world, (500, 900), (502, 901), 1)
    want(bad, "a tap on a line does not", player.log, ["mode 0"])
    # the hidden buttons: a tap only brings them back, a scroll is a scroll
    asked = []

    class Hidden:
        waking = None

        def touch(self, event):
            asked.append(event.getActionMasked())
            if event.getActionMasked() == DOWN:
                self.waking = event.getRawY()
            elif event.getActionMasked() == MOVE and abs(event.getRawY() - self.waking) > SLOP:
                self.waking = None
            elif event.getActionMasked() == UP:
                self.waking = None
                event.setAction(CANCEL)
            return self.waking is not None

    player.immersive = Hidden()
    world.touch(DOWN, 500, 900)
    want(bad, "the views get a cancel", world.touch(UP, 500, 900), (False, CANCEL))
    asked.clear()
    drag(world, (500, 1500), (500, 700), 30)
    want(bad, "moves asked about", asked, [DOWN, MOVE])


def check_leave(world, bad):
    player = Player(world, True)
    player.leaving.wanted = lambda: True
    want(bad, "sculpt.Leave has it", drag(world, (200, 1500), (300, 1500), 4, last=None)[1:3], [True, False])
    want(bad, "handed over once", player.log, ["leave"])
    want(bad, "the views let go", [n for n in world.rig.notes if n.startswith("touch")], ["touch layout 3"])


def check_error(world, bad):
    """Python fails where a page begins: the finger is let go of, the next touch works."""
    player = Player(world, False)
    peek, player.peek = player.peek, lambda index: 1 / 0
    drag(world, (800, 1500), (300, 1500), 20)
    want(bad, "said once", len(player.errors), 1)
    player.errors.clear()
    player.peek = peek
    at_rest(bad, world, player)
    drag(world, (800, 1500), (300, 1500), 20)
    rest(world)
    want(bad, "pages again", player.active_tab, HOME)


def swipe(world, name, start, end, steps, last=UP, hold=0):
    took = [world.over(name, DOWN, *start)]
    for i in range(1, steps + 1):
        took.append(world.over(name, MOVE, start[0] + (end[0] - start[0]) * i / steps, start[1] + (end[1] - start[1]) * i / steps))
    if last is not None:
        took.append(world.over(name, last, end[0], end[1], hold or FRAME))
    return took


def check_quiet(world, bad):
    """How long nobody has touched the player: what takes long is done in such a moment (ahead.py, Music.look)."""
    Player(world, True)

    def quiet():
        return int(gestures.touch("quiet"))

    drag(world, (500, 1000), (500, 900), 3, last=None)
    world.tick(400)
    if quiet() != 0:
        bad.append("a finger that rests on the screen reads as none: %d" % quiet())
    world.touch(UP, 500, 900)
    world.tick(700)
    if not 650 <= quiet() <= 750:
        bad.append("700 ms after a touch: %d" % quiet())
    world.touch(DOWN, 500, 1000)
    world.tick(5000)
    if quiet() < 3000:
        bad.append("a touch whose end went elsewhere holds for ever")


def check_cover(world, bad):
    """The cover: a swipe to another song is left to it, up and down sets a value, a tap, a press and the pill are told."""
    player = Player(world, False)
    said = []
    cover_swipes.sculpt_method = lambda cls, name: Method(world.rig, cls, name)
    cover_swipes.jclass = gestures.jclass
    swipes = cover_swipes.CoverSwipes.__new__(cover_swipes.CoverSwipes)
    swipes.plugin, swipes.player = player.plugin, player
    player.plugin.canvas_in_cover = False
    player.plugin.swipe_hook = types.SimpleNamespace(land=lambda: said.append("land"))
    player.canvas_amount = lambda: 0.0
    player.landing = 1
    player.quality = types.SimpleNamespace(view=world.view("pill", 400, 1150, 200, 40), tapped=lambda: said.append("pill"))
    player.taps = types.SimpleNamespace(cover_tapped=lambda: said.append("tap"), cover_pressed=lambda: said.append("press"))
    swipes.asked = gestures.Asked(swipes.answer, lambda e: player.report("cover", e))
    swipes.read = lambda: 0.5
    swipes.show = lambda: said.append("show %d" % swipes.kind)
    swipes.move = lambda value: said.append(round(value, 3))
    swipes.finish = lambda: said.append("end")
    swipes.listen()
    world.rig.asked.clear()

    want(bad, "a swipe to another song", any(swipe(world, "cover", (600, 400), (100, 420), 20)), False)
    want(bad, "python is not asked", world.rig.asked, [])
    want(bad, "the chat behind holds still", [n for n in world.rig.notes if n.startswith("behind")], ["behind 1500"])
    took = swipe(world, "cover", (600, 700), (605, 317), 20)
    want(bad, "taken once it is clear", (took[0], took[1], took[2:]), (False, True, [True] * 20))
    want(bad, "the volume", (said[0], said[-2], said[-1]), ("show 0", 0.976, "end"))
    want(bad, "the cover let go", world.rig.notes[-1], "touch cover 3")
    said.clear()
    swipe(world, "cover", (200, 400), (200, 500), 4)
    want(bad, "the brightness, down", (said[0], said[-2] < 0.5), ("show 1", True))
    said.clear()
    want(bad, "a tap", (any(swipe(world, "cover", (300, 300), (302, 301), 1)), said), (False, ["tap"]))
    said.clear()
    world.over("cover", DOWN, 300, 300)
    world.tick(600)
    world.over("cover", UP, 300, 300)
    want(bad, "a long press", said, ["press"])
    said.clear()
    want(bad, "the pill under it", (swipe(world, "cover", (400, 870), (402, 871), 1), said), ([True] * 3, ["pill"]))
    said.clear()
    want(bad, "a drag from the pill is nothing", (swipe(world, "cover", (400, 870), (300, 700), 5), said), ([True] * 7, []))
    world.rig.send("call sculpt.CoverTouch landing b:1")
    swipe(world, "cover", (600, 400), (100, 420), 5)
    want(bad, "the flying song starts", said, ["land"])
    world.rig.send("call sculpt.CoverTouch landing b:0")
    said.clear()
    player.show_tab(HOME)
    swipe(world, "cover", (300, 300), (302, 301), 1)
    swipe(world, "cover", (600, 700), (605, 317), 20)
    want(bad, "nothing of it under a tab", said, [])


def check_mini(world, bad):
    """The mini player: a tap, a press, a swipe to a song and back, a pull up, each design's way."""
    player = Player(world, False)
    said = []
    mini_player.sculpt_method = lambda cls, name: Method(world.rig, cls, name) if cls == "sculpt.MiniTouch" else None
    mini = mini_player.MiniPlayer.__new__(mini_player.MiniPlayer)
    mini.player, mini.plugin, mini.disposed, mini.shown, mini._m3e_active, mini.offset = player, player.plugin, False, True, False, 40.0
    mini.card, mini.root = world.view("card", 30, 2000, 1000, 150), world.view("cards", 30, 1900, 1000, 250)
    mini.slider, left, right = (world.view(name, 0, 0, 700, 100) for name in ("song", "left", "right"))
    mini.lift_kind = lambda: mini.kind
    mini.message = lambda: "song"
    mini.open_player = lambda: said.append("open")
    mini.grown = None
    mini.release_swipe = lambda dx, speed: said.append((round(dx), round(speed)))
    player.plugin.morph.settle = lambda going, done: said.append("grown %s" % going)
    menu = types.ModuleType("sculpt.song_menu")
    menu.MiniSongMenu = lambda player, message: types.SimpleNamespace(show=lambda: said.append("menu"))
    sys.modules["sculpt.song_menu"] = menu
    mini.asked = gestures.Asked(mini.answer, lambda e: player.report("mini", e))
    mini.touch("attach", mini.card, mini.root, mini.slider, left, right, mini.asked)
    mini.sliding = False
    world.rig.asked.clear()

    def look(name):
        return world.dump()[name]

    swipe(world, "card", (500, 2050), (503, 2050), 1)
    want(bad, "a tap", said, ["open"])
    said.clear()
    world.over("card", DOWN, 500, 2050)
    want(bad, "a finger is on it", mini.gesture, "tap")
    world.tick(460)
    want(bad, "a long press", (said, mini.gesture), (["menu"], "menu"))
    world.over("card", UP, 500, 2050)
    want(bad, "and no tap after it", said, ["menu"])
    said.clear()
    world.rig.asked.clear()
    swipe(world, "card", (500, 2050), (150, 2060), 10, last=None)
    want(bad, "the song goes with the finger", look("song")[:3], (-350.0, 0.0, 0.6))
    world.over("card", UP, 150, 2060)
    want(bad, "how it ended", said, [(-350, -4375)])
    want(bad, "asked", world.rig.asked, [1, 6])
    said.clear()
    swipe(world, "card", (500, 2050), (150, 2060), 10, last=CANCEL)
    want(bad, "taken away", said, [(0, 0)])
    said.clear()
    mini._m3e_active = True
    swipe(world, "card", (500, 2050), (560, 2050), 10, last=None)
    song = look("song")
    want(bad, "M3E's swipe", (song[0], song[2], song[5]), (46.8, 0.91, 0.99))
    want(bad, "its arrow", (look("left")[2], look("right")[2]), (0.43, 0.0))
    world.over("card", UP, 560, 2050)
    world.over("card", DOWN, 500, 2050)
    want(bad, "a new touch has the song whole", look("song"), (0.0, 0.0, 1.0, 1.0, "-", 1.0))
    world.over("card", CANCEL, 500, 2050)
    said.clear()
    mini.kind = "lift"
    swipe(world, "card", (500, 2050), (500, 2010), 10, last=None)
    want(bad, "lifted by half", look("cards")[1], -60.0)
    world.over("card", UP, 500, 2010, 500)
    want(bad, "spring at rest", world.rig.send("frames 120"), "0")
    want(bad, "and back", (said, look("cards")[1]), ([], -40.0))
    swipe(world, "card", (500, 2050), (500, 1900), 10)
    want(bad, "far enough opens", said, ["open"])
    said.clear()
    mini.kind = "grow"
    world.rig.notes.clear()
    swipe(world, "card", (500, 2050), (500, 1900), 10)
    want(bad, "it grows with the finger", [n for n in world.rig.notes if n.startswith("grow")][-1], "grow -150.0")
    want(bad, "and opens", said, ["grown True"])
    swipe(world, "card", (500, 2050), (500, 2000), 10, hold=500)
    want(bad, "or not", said[1:], ["grown False"])
    said.clear()
    mini.kind = "held"
    swipe(world, "card", (500, 2050), (500, 1900), 10, last=None)
    want(bad, "held for the fold", mini.gesture, "held")
    world.over("card", CANCEL, 500, 1900)
    want(bad, "let go", (mini.gesture, said), (None, []))
    mini.sliding = True
    world.rig.asked.clear()
    swipe(world, "card", (500, 2050), (150, 2060), 10)
    want(bad, "a song still slides", (said, world.rig.asked), ([], []))


def check_m3e_motion(world, bad):
    want(bad, "switches, fades and swipes", world.rig.send("motion"), "ok")


def check_pace(world, bad):
    """What draws itself does it evenly: 60 or 30 a second as asked, on every screen, each wait as long as the last one."""
    from sculpt import graphics
    for hz, least, frames, waits in ((60, graphics.SLOW_MS, 30, 2), (90, graphics.SLOW_MS, 30, 3), (120, graphics.SLOW_MS, 30, 4),
                                     (60, 10, 60, 1), (120, 10, 60, 2), (60, 0, 60, 1), (120, 0, 120, 1)):
        want(bad, "%d Hz, every %d ms" % (hz, least), world.rig.send("pace %d %d" % (hz, least)),
             "%d %d %d" % (frames, waits, waits))


def check_slots(world, bad):
    """The cards of the theme editor (sculpt.Slots, P-263): one goes with the finger and sticks to the nearest place, the
    others make way; blocks of any height keep the gaps between the places. "1" first: the nearest place changed, or
    something still moves."""
    say = lambda line: world.rig.send("slots " + line)  # noqa: E731
    new = "new 0 400 410 60 480 40 540 100"  # a cover, a title, a line, buttons: 10, 10 and 20 between them
    say(new)
    say("take 3")
    want(bad, "a little up: its own place", say("at 520"), "0 0123 0 410 480 520")
    want(bad, "over half of the line", say("at 505"), "1 0132 0 410 480 505")
    want(bad, "a finger that trembles there", say("at 511"), "0 0132 0 410 480 511")
    want(bad, "well back", say("at 518"), "1 0123 0 410 480 518")
    want(bad, "to the top at once", say("at 90"), "1 3012 0 410 480 90")
    want(bad, "past the end it is slower", say("at -100"), "0 3012 0 410 480 -25")
    want(bad, "the others make way, it stays in the hand", say("run 1"), "0 3012 110 520 600 -25")
    say("let 0 1")
    want(bad, "let go, it goes to its place", say("run 1"), "0 3012 110 520 600 0")
    want(bad, "found where it stands now", (say("under 50"), say("under 105"), say("under 610")), ("3", "-1", "2"))
    for keep, last in ((1, "0 1230 240 0 70 120"), (0, "0 0123 0 410 480 540")):
        say(new)
        say("take 0")
        say("at 900")
        say("let 0 %d" % keep)
        moving = say("run 0.05")
        if moving[0] != "1":
            bad.append("at its place in a twentieth of a second: %s" % moving)
        want(bad, "the cover dragged down, kept %d" % keep, say("run 1.5"), last)
    say(new)
    say("take 1")
    say("at 500")
    say("let 3000 1")
    say("run 0.05")
    say("take 1")  # caught on its way: it stays where it is until the finger moves
    caught = int(say("run 0.5").split()[3])
    if not 500 < caught < 700:
        bad.append("a card caught on its way is at %s" % caught)
    say("new 0 50 60 50 120 50")
    say("take 0")
    want(bad, "buttons in a row", (say("at 40"), say("at 95")), ("1 102 40 60 120", "1 120 95 60 120"))


def check_flashes(world, bad):
    """The flash guard (sculpt.Flicker, P-234) stops what flashes three times within a second, in most of the picture; not
    slower flashes, a small light, cuts, or bright things that move. "flicker <video> <hz>": the second it stopped, or -1."""
    for video, hz, least, most in (("strobe", 4, 0.5, 1.0), ("strobe", 10, 0.2, 0.4), ("red", 5, 0.4, 0.8), ("strobe", 2, -1, -1),
                                   ("corner", 10, -1, -1), ("moving", 4, -1, -1), ("faint", 10, -1, -1), ("fade", 1, -1, -1)):
        at = float(world.rig.send("flicker %s %d" % (video, hz)))
        if not least <= at <= most:
            bad.append("%s, %d a second: stopped at %s" % (video, hz, at))


def check_no_cover(world, bad):
    """Over a Canvas video the grey tile of a song without a picture goes away (sculpt.NoCover, P-251): not while its cover
    may still come, and never by a jump, also when a swipe ends and the next place becomes this one. "nocover <place>
    <empty> <next place> <empty> <way> <ms>..." gives the share after each step."""
    ask = lambda steps: [float(x) for x in world.rig.send("nocover " + " ".join("%d %d %d %d %s %d" % s for s in steps)).split()]
    still = lambda place, empty, frames: [(place, empty, -1, 0, 0, 16)] * frames
    swipe = lambda here, empty, there, next_empty, frames=60: [(here, empty, there, next_empty, i / frames, 16) for i in range(1, frames + 1)]
    for name, steps, end, most in (
            ("a cover", still(0, 0, 40), 0, 0),
            ("a cover read in time", still(0, 1, 20) + still(0, 0, 20), 0, 0),
            ("none at all", still(0, 1, 50), 1, 1),
            ("found after all", still(0, 1, 50) + still(0, 0, 20), 0, 1),
            ("swiped to one without", still(0, 0, 5) + swipe(0, 0, 1, 1) + still(1, 1, 5), 1, 1),
            ("swiped to one whose cover comes", still(0, 0, 5) + swipe(0, 0, 1, 1, 15) + still(1, 0, 5), 0, 0),
            ("swiped away from it", still(0, 1, 50) + swipe(0, 1, 1, 0) + still(1, 0, 5), 0, 1),
            ("two without", still(0, 1, 50) + swipe(0, 1, 1, 1) + still(1, 1, 5), 1, 1)):
        got = ask(steps)
        jump = max(abs(x - y) for x, y in zip(got, got[1:]))
        if abs(got[-1] - end) > 0.01 or max(got) > most + 0.01 or jump > 0.1:
            bad.append("%s: ends at %.2f, at most %.2f, a jump of %.2f" % (name, got[-1], max(got), jump))
    opened = ask(still(0, 1, 50) + [(0, 0, -1, 0, 0, 900)])
    want(bad, "another opening, with a cover", opened[-1], 0.0)


CHECKS = [value for name, value in list(globals().items()) if name.startswith("check_")]


def build(folder):
    """The stand-ins and the real class, compiled together."""
    javac = os.path.join(JDK, "bin", "javac")
    sources = glob.glob(os.path.join(HERE, "java", "**", "*.java"), recursive=True)
    sources += [os.path.join(os.path.dirname(HERE), "java", "src", "sculpt", name + ".java") for name in REAL]
    done = subprocess.run([javac, "-nowarn", "-encoding", "UTF-8", "-d", folder] + sources, capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stdout + done.stderr)


def one(check, folder):
    """One check with a Java of its own: (its name, what is wrong)."""
    bad = []
    rig = Rig(folder)
    try:
        world = World(rig)
        check(world, bad)
        bad += [error for player in world.players for error in player.errors]
    except Exception:
        bad.append(traceback.format_exc())
    finally:
        rig.close()
    return check.__name__, bad + [n for n in rig.notes if n.startswith("log")]


def main():
    folder = tempfile.mkdtemp(prefix="sculpt_touch_")
    failed = 0
    try:
        build(folder)
        with ProcessPoolExecutor(4) as pool:
            for name, bad in pool.map(one, CHECKS, [folder] * len(CHECKS)):
                print("%s %s" % ("FAIL" if bad else "ok  ", name))
                for line in bad[:12]:
                    print("     " + line)
                failed += bool(bad)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
