"""Checks that need no phone: python tests/run.py. Each design is laid out in the mode without the Player button (P-138)
and in the usual one, upright and lying, and its buttons are looked over: none over another, none off the page, a way to
the Queue in every one. The stubs (stubs.py) know no real sizes of text and no client: the phone is still the judge."""

import os
import sys
import traceback
import types
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stubs  # noqa: E402
from stubs import FakeMethod, FakeView  # noqa: E402

stubs.install_mocks()

from sculpt import common, m3e, styles  # noqa: E402

D = 2  # the stubs' density
UPRIGHT = ((360, 640), (360, 780), (412, 915), (540, 1170))
LYING = ((780, 360), (915, 412), (1170, 540))
VIEWS = ("titleView", "artistView", "album", "moreButton", "like", "add", "speedButton", "volume", "equalizer",
         "remote_button", "queue_tool", "lyricsButton", "queueButton", "profileButton", "collapseButton", "headerTitle",
         "headerSubtitle", "seekBar", "timeView", "durationView", "controlsView", "shuffleButton", "repeatButton",
         "lyricsView", "coverView")
BUTTONS = ("moreButton", "like", "add", "speedButton", "volume", "equalizer", "remote_button", "queue_tool",
           "lyricsButton", "shuffleButton", "repeatButton", "collapseButton", "m3e_top_right_btn")

styles.sculpt_method = lambda cls, name: FakeMethod(name)


class Fields:
    def __init__(self, store):
        self.store = store

    def get(self, obj, key):
        return self.store.get(key)

    def int(self, obj, key):
        return int(self.store.get(key, 0))

    def float(self, obj, key):
        return float(self.store.get(key, 0.0))

    def bool(self, obj, key):
        return bool(self.store.get(key, False))

    def set_int(self, obj, key, value):
        self.store[key] = int(value)

    def set_float(self, obj, key, value):
        self.store[key] = float(value)


class Plugin:
    """Settings in a dict, and Downloads there or not."""

    def __init__(self, downloads=True, **settings):
        self.settings = settings
        self.modules = types.SimpleNamespace(get=lambda key: object() if downloads and key == "downloads_root" else None)
        self.power = types.SimpleNamespace(cut_vis=False)

    def get_setting(self, key, default=None):
        return self.settings.get(key, default)

    def set_setting(self, key, value):
        self.settings[key] = value

    def sheet_method(self, name):
        return FakeMethod(name)

    def report(self, where, error):
        raise AssertionError("%s: %r" % (where, error)) from error


def page(design, width, height, fold, remote, lying=False, **settings):
    """The design's page laid out at width x height dp; the player it stands in."""
    w, h = width * D, height * D
    plugin = Plugin(player_design=design, no_player_tab=fold, **settings)
    layout = {"contentTop": 24 * D, "contentLeft": 0, "contentWidth": w, "paneLeft": 0, "paneWidth": w,
              "keyboardLayout": False}
    if lying:
        layout.update(stageLeft=0, stageWidth=w // 2, paneLeft=w // 2, paneWidth=w - w // 2)
    colors = types.SimpleNamespace(text=-1, background=-16777216, accent=-1000, icon=-1, textSecondary=-7829368)
    plugin.layout_fields = Fields(layout)
    plugin.sheet_fields = Fields({"colors": colors, "modeProgress": 0.0})
    bar = 60 * D
    player = types.SimpleNamespace(
        plugin=plugin, context=MagicMock(), layout=FakeView(), sheet=object(), landscape=lying, land=None,
        page_floor=h - (8 * D if fold else bar), panel_top=h - bar, panel_h=bar, dock_side="bottom",
        fold=types.SimpleNamespace(on=fold), listeners=[], add_own=lambda view: None, content_span=lambda: (0, w),
        visualizer=None, quality=None, nav_bottom=lambda: 0, bars_under_lyrics=lambda: False, mode=lambda: 0,
        tab_pressed=lambda index: None)
    for name in VIEWS:
        setattr(player, name, FakeView())
    player.remote_button.setVisibility(0 if remote else 8)
    player.collapseButton.layout(4 * D, 32 * D, 44 * D, 72 * D)
    style = player.style = styles.STYLES[design](player)
    style.apply()
    (style.landscape_geometry if lying else style.geometry)(h)
    style.measure_page(lambda view, mw, mh: (setattr(view, "mw", int(mw)), setattr(view, "mh", int(mh))))
    style.place_page(lambda view, x, y: view.layout(int(x), int(y), int(x) + view.mw, int(y) + view.mh))
    return player


def shown(player):
    """The buttons a finger finds: name -> (left, top, right, bottom) in px."""
    found = {}
    for name in BUTTONS:
        view = getattr(player, name, None)
        if view is not None and view.getVisibility() == 0 and view.getWidth() > 0 and view.getHeight() > 0:
            found[name] = (view.getLeft(), view.getTop(), view.getRight(), view.getBottom())
    return found


def cases():
    for design, cls in styles.STYLES.items():
        for lying, sizes in ((False, UPRIGHT), (True, LYING)):
            for width, height in sizes:
                for fold in (True, False):
                    for remote in (True, False):
                        yield (cls.__name__, "%dx%d" % (width, height), "fold" if fold else "usual",
                               "remote" if remote else "-"), (design, width, height, fold, remote, lying)


def check_buttons():
    """No button over another, none off the page."""
    bad = []
    for name, case in cases():
        spots = sorted(shown(page(*case)).items())
        width, height = case[1] * D, case[2] * D
        for i, (one, a) in enumerate(spots):
            if a[0] < 0 or a[1] < 0 or a[2] > width or a[3] > height:
                bad.append("%s: %s off the page %s" % (" ".join(name), one, [v // D for v in a]))
            for other, b in spots[i + 1:]:
                over = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                if min(over) > D:  # a dp of rounding is no overlap
                    bad.append("%s: %s over %s by %dx%d dp" % (" ".join(name), one, other, over[0] // D, over[1] // D))
    return bad


def check_queue_way():
    """Without the tab bar every design has its own button or word for the Queue."""
    bad = []
    for name, case in cases():
        if not case[3]:
            continue
        player = page(*case)
        words = [key for key, _ in player.style.text_tabs] if player.style.text_tabs_shown() else []
        if not ("queue_tool" in shown(player) or "queue" in words or getattr(player, "m3e_top_right_btn", None) is not None):
            bad.append(" ".join(name) + ": no way to the Queue")
    for action in range(5):  # Material 3 Expressive: what the corner button does is the owner's choice
        for fold in (True, False):
            tools = page(styles.DESIGN_M3E, 412, 915, fold, True, m3e_top_right=action).style.menu_tools
            if ("queue" in tools) != (fold and action != m3e.TOP_QUEUE):
                bad.append("M3E corner %d fold=%s: the menu has %s" % (action, fold, tools))
    return bad


def check_corner():
    """Sculpt, Succubus and YouTube Music lying down: the Queue in the header's corner, their tool row as it was."""
    bad = []
    for name, case in cases():
        if name[0] not in ("SculptStyle", "SuccubusStyle", "YouTubeMusicStyle") or not case[3]:
            continue
        there, usual = shown(page(*case)), shown(page(case[0], case[1], case[2], False, *case[4:]))
        if "queue_tool" in there and there["queue_tool"][1] != there["collapseButton"][1] and not case[5]:
            bad.append(" ".join(name) + ": the Queue is not in the header")
        for tool in ("like", "add", "speedButton", "volume", "equalizer", "lyricsButton"):
            if tool in usual and (tool not in there or usual[tool][::2] != there[tool][::2]):
                bad.append("%s: %s moved with the Queue button" % (" ".join(name), tool))
    return bad


def check_dock():
    """The tabs of the panel: without the Player button neither it nor the Queue, and never an empty panel."""
    bad = []
    player, queue, settings = common.PANEL_ACTIVE, common.PANEL_QUEUE, common.PANEL_SETTINGS
    for downloads in (True, False):
        for saved in (None, "0,1,2,3,4,5,6,7", "0,1", "1,7", "7,6,3,2,0,1", "3"):
            for fold in (True, False):
                plugin = Plugin(downloads, no_player_tab=fold, dock_downloads=True)
                if saved:
                    plugin.settings["dock_tabs"] = saved
                order = common.dock_order(plugin)
                where = "dock %s downloads=%s fold=%s: %s" % (saved, downloads, fold, order)
                if settings not in order or len(set(order)) != len(order):
                    bad.append(where)
                if fold and (player in order or queue in order):
                    bad.append(where + " has the player or the queue")
                if not fold and player not in order:
                    bad.append(where + " lost the player")
    usual = common.dock_order(Plugin(True, no_player_tab=True))
    if len(usual) != 4:
        bad.append("four tabs expected with Downloads: %s" % usual)
    return bad


def main():
    failed = 0
    for check in (check_dock, check_buttons, check_queue_way, check_corner):
        try:
            bad = check()
        except Exception:
            bad = [traceback.format_exc()]
        print("%s %s" % ("FAIL" if bad else "ok  ", check.__name__))
        for line in bad[:40]:
            print("     " + line)
        if len(bad) > 40:
            print("     ... and %d more" % (len(bad) - 40))
        failed += bool(bad)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
