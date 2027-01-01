"""Checks that need no phone: python tests/run.py. Each design is laid out in the mode without the Player button (P-138)
and in the usual one, upright and lying, and its buttons are looked over: none over another, none off the page, a way to
the Queue in every one. The rest: names one file takes from another that are not there, the panel of chosen songs, the
search over a list, a closed player that lets go in parts. The stubs (stubs.py) know no real sizes of text and no client: the phone is still the judge."""

import ast
import collections
import functools
import os
import sys
import threading
import traceback
import types
from unittest.mock import MagicMock, patch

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
COLORS = dict(text=-1, background=-16777216, accent=-1000, onAccent=-16777216, icon=-1, textSecondary=-7829368,
              surfaceContainer=-14540254)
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
        self.power = types.SimpleNamespace(cut_vis=False, cut_glow=False)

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
    colors = types.SimpleNamespace(**COLORS)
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
    for name in ("like", "add", "volume", "equalizer", "speedButton", "queue_tool"):
        getattr(player, name).setVisibility(4)  # as a design that keeps them in the menu left them
    player.collapseButton.layout(4 * D, 32 * D, 44 * D, 72 * D)
    player.controlsView.mh = 72 * D  # the client measures it itself where a design leaves its width alone
    style = player.style = styles.STYLES[design](player)
    style.apply()
    (style.landscape_geometry if lying else style.geometry)(h)
    def measure(view, mw, mh):
        view.mw, view.mh = int(mw), int(mh)

    def put(view, x, y):
        view.layout(int(x), int(y), int(x) + view.mw, int(y) + view.mh)

    style.measure_page(measure)
    style.measure_extras(measure)
    style.place_page(put)
    style.place_extras(put)
    return player


def shown(player):
    """The buttons a finger finds: name -> (left, top, right, bottom) in px."""
    found = {}
    for name in BUTTONS:
        view = getattr(player, name, None)
        if view is not None and view.getVisibility() == 0 and view.getWidth() > 0 and view.getHeight() > 0 and view.getRight() > 0:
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


def defined(tree):
    """The names a module has at its top, whatever block they stand in."""
    found = set()

    def walk(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                found.add(node.name)
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found.update((a.asname or a.name).split(".")[0] for a in node.names)
            found.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
            for part in ("body", "orelse", "finalbody"):
                walk(getattr(node, part, None) or [])
            for handler in getattr(node, "handlers", ()):
                walk(handler.body)

    walk(tree.body)
    found.update(name for node in ast.walk(tree) if isinstance(node, ast.Global) for name in node.names)
    return found


def check_names():
    """An import inside a function fails only when it runs: the panel of chosen songs took a number of the mini player
    that was gone, and choosing songs did nothing in two betas (BroNik 2026-12-22)."""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sculpt")
    trees = {}
    for name in os.listdir(root):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as file:
                trees[name[:-3]] = ast.parse(file.read())
    have = {name: defined(tree) for name, tree in trees.items()}
    bad = []
    for name, tree in trees.items():
        modules = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level != 1:
                continue
            for each in node.names:
                if node.module is None and each.name in have:
                    modules[each.asname or each.name] = each.name
                elif node.module in have and each.name not in have[node.module]:
                    bad.append("%s.py:%d: %s.py has no %s" % (name, node.lineno, node.module, each.name))
        own = {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
        own |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules:
                other = modules[node.value.id]
                if node.value.id not in own and node.attr not in have[other] and not node.attr.startswith("__"):
                    bad.append("%s.py:%d: %s.py has no %s" % (name, node.lineno, other, node.attr))
    return bad


def check_chosen():
    """Songs are chosen: their panel is made, gets a size and a place, and goes with the last of them."""
    from sculpt import selection
    bad = []
    for design in sorted(styles.STYLES):
        for lying in (False, True):
            where = "design %d %s" % (design, "lying" if lying else "upright")
            player = page(design, *((780, 360) if lying else (360, 780)), fold=False, remote=False, lying=lying)
            player.active_tab, player.mini, player.choosing_changed = common.PANEL_LIBRARY, None, lambda: None
            chosen = selection.Selection(player)
            chosen.build(MagicMock())
            marked = []
            chosen.watch(types.SimpleNamespace(selection_changed=lambda: marked.append(len(chosen.items))))
            chosen.toggle({"path": "/a.mp3", "title": "A", "artist": "B", "duration": 60})
            size, place = [], []
            width = player.content_span()[1]
            chosen.measure(lambda view, w, h: size.append((int(w), int(h))), width)
            chosen.place(lambda view, x, y: place.append((int(x), int(y))), 0, player.panel_top)
            if marked != [1] or not chosen.panel or not chosen.panel.shown:
                bad.append(where + ": no panel for a chosen song")
                continue
            if not size or not place or size[0][0] < 200 * D or size[0][1] < 108 * D:
                bad.append("%s: the panel is %s at %s" % (where, size, place))
            elif place[0][0] < 0 or place[0][0] + size[0][0] > width or place[0][1] + size[0][1] > player.panel_top:
                bad.append("%s: the panel is off the page, %s at %s of %d" % (where, size, place, width))
            chosen.toggle({"path": "/a.mp3"})
            if chosen.panel.shown:
                bad.append(where + ": the panel stayed with nothing chosen")
    return bad


def check_queue_tab():
    """While songs are chosen the tab bar has the Queue's tab, and the Queue has the tab bar; after it both are as before."""
    from sculpt import fold, player as player_file
    bad = []
    QUEUE, ACTIVE, LIBRARY, SETTINGS = common.PANEL_QUEUE, common.PANEL_ACTIVE, common.PANEL_LIBRARY, common.PANEL_SETTINGS

    def want(what, got, right):
        if got != right:
            bad.append("%s: %r, not %r" % (what, got, right))

    waiting = []
    kept, player_file.run_on_ui_thread = player_file.run_on_ui_thread, lambda run, delay=0: waiting.append(run)
    try:
        for design in sorted(styles.STYLES):
            for on, tabs in ((True, "0,1,2,3,6"), (True, "1,6"), (False, "1,2,3,6"), (False, "0,1,2,3,6")):
                where = "design %d, tabs %s%s" % (design, tabs, ", no Player button" if on else "")
                looks_like = page(design, 360, 780, fold=on, remote=False)
                player = player_file.Player.__new__(player_file.Player)
                player.__dict__.update(looks_like.__dict__)
                player.plugin.get_setting = lambda key, default=None, tabs=tabs, on=on: {
                    "dock_tabs": tabs, "no_player_tab": on, "dock_downloads": True}.get(key, default)
                player.selection = types.SimpleNamespace(active=lambda: chosen, root=lambda: None)
                player.plugin.player, chosen = player, False
                player.style, player.mini, player.dock_turn = styles.STYLES[design](player), None, 0
                player.dock_leaves = player.dock_falls = False
                player.tabs, player.labels = [FakeView() for _ in common.PANEL_TABS], [FakeView() for _ in common.PANEL_TABS]
                player.badges, player.main_tab, player.layout, player.indicator, player.divider = {}, None, FakeView(), None, None
                player.hide_panel = player.floor_light = player._sync_m3e_dock_pill = lambda *a, **more: None
                player.guarded_menu = lambda run: run()
                player.content_span, player.fold = lambda: (0, int(360 * D)), fold.Fold.__new__(fold.Fold)
                player.fold.__dict__.update(player=player, on=on, trail=[], rising=False, target=None, tell=lambda: None)
                plain = player.dock = player.dock_now()
                for opened in (LIBRARY, QUEUE):
                    at = "%s, tab %d open" % (where, opened)
                    player.active_tab, chosen, player.fold.trail = opened, True, [LIBRARY] if on and opened == QUEUE else []
                    want(at + ": the bar", not player.fold.whole(), not on or opened != QUEUE)
                    player.choosing_changed()
                    want(at + ": tabs with songs chosen", player.dock, plain if QUEUE in plain else [QUEUE] + plain)
                    want(at + ": the bar with songs chosen", player.fold.whole(), False)
                    want(at + ": the tab a fold leads to", player.fold.home() == QUEUE, False)
                    chosen = False
                    player.choosing_changed()
                    if QUEUE not in plain:
                        want(at + ": the tab leaves first", player.dock[0], QUEUE)
                        chosen = True
                        player.choosing_changed()  # chosen again on its way out: it stays
                        for run in waiting:
                            run()
                        want(at + ": tabs, chosen again", player.dock[0], QUEUE)
                        chosen = False
                        player.choosing_changed()
                    for run in waiting:
                        run()
                    waiting.clear()
                    want(at + ": tabs after it", player.dock, plain)
                    want(at + ": the bar after it", not player.fold.whole(), not on or opened != QUEUE)
    finally:
        player_file.run_on_ui_thread = kept
    return bad


def check_search():
    """The search over a list: what it leaves, what it says, and that it goes away where there is nothing to look for."""
    from sculpt import ext_ui, hidden_ui, library_ui, looks, playlists_ui, sources_ui
    bad = []
    # M3E puts rows together by the real classes of views: not here
    ext_ui.ExtScreen._m3e_auto_segment_soon = ext_ui.ExtScreen.m3e_segment_body = lambda self, *a, **more: None

    def want(what, got, right):
        if got != right:
            bad.append("%s: %r, not %r" % (what, got, right))

    songs = [{"path": "/%d.mp3" % i, "title": "t%d" % i, "artist": "a"} for i in range(3)]
    groups = {"artists": [dict(name=n, tracks=songs) for n in ("Molchat Doma", "Кино", "Ada")],
              "albums": [dict(name=n, artist=a, tracks=songs) for n, a in (("Ночь", "Кино"), ("Kino Eye", "X"), ("Z", "Y"))],
              "genres": [dict(name=n, tracks=songs) for n in ("Rock", "Post-rock", "Jazz")]}
    many = [{"id": str(i), "name": "List %d" % i, "title": "Chat %d" % i, "artist": "", "path": "/%d" % i, "present": False,
             "dialog": i} for i in range(9)]
    for look in [page(design, 360, 780, False, False).style.look for design in sorted(styles.STYLES)]:
        looks.use(look)
        owner = MagicMock()
        owner.look = look
        owner.color = lambda role: -1
        owner.text_view = lambda *a: FakeView()
        owner.data.groups = lambda: groups
        owner.plugin.get_setting = lambda key, default=None: default
        owner.plugin.report = lambda where, e: bad.append("%s: %r" % (where, e)) if where != "mix picture" else None
        owner.screen_width = lambda: 720
        owner.context.getResources().getDisplayMetrics().density = 2.0
        owner.colors = types.SimpleNamespace(**COLORS)
        for kind, query, left in (("artists", " кин", ["Кино"]), ("albums", "КИН", ["Ночь"]), ("genres", "rock", ["Rock", "Post-rock"])):
            screen = library_ui.GroupsScreen(owner, kind, kind)
            want("all " + kind, screen.count(), 3)
            screen.filter_changed(query)
            want("%s for %r" % (kind, query), [item["name"] for item in screen.items], left)
            opened = []
            owner.open_group = lambda of, item: opened.append(item["name"])
            owner.player.selection.active = lambda: False
            screen.row_clicked(0, None)
            want("opened from the search", opened, left[:1])
            screen.filter_changed("zzz")
            want("nothing found", (screen.count(), screen.empty.getVisibility(), "zzz" in screen.empty.getText()), (0, 0, True))
            screen.filter_changed("")
            want("the search cleared", (screen.count(), screen.empty.getText()), (3, screen.empty_text))
            screen.colors_changed()
            screen.dispose()
            want("let go", screen.filter_watcher, None)
        none = dict(groups, artists=[])
        owner.data.groups = lambda: none
        want("no search in an empty library", library_ui.GroupsScreen(owner, "artists", "").filter_box.getVisibility(), 8)
        owner.plugin.playlists.items = many
        drawn = []
        owner.plugin.playlists.tracks = lambda key: drawn.append("List " + key) or []
        owner.plugin.sources.items = many
        owner.plugin.sources.total = lambda: 0
        owner.plugin.music.hidden_entries = lambda: many
        shown = playlists_ui.PlaylistsRoot(owner), sources_ui.SourcesScreen(owner), hidden_ui.HiddenSongsScreen(owner)
        for screen in shown:
            name = type(screen).__name__
            want(name + " has a search", screen.filter_box.getVisibility(), 0)
            drawn.clear()
            if hasattr(screen, "item_row"):
                screen.item_row = lambda body, title, *a, **more: drawn.append(title) if title.startswith("Chat") else None
            screen.filter_query = " 7"
            screen.filter_refresh()
            found = [item["title"] for item in getattr(screen, "items", ())] or drawn
            want(name, sorted(set(found)), ["List 7" if name == "PlaylistsRoot" else "Chat 7"])
            screen.filter_query = "zzz"
            screen.filter_refresh()
            screen.dispose()
        del many[7:]
        for screen in (playlists_ui.PlaylistsRoot(owner), sources_ui.SourcesScreen(owner), hidden_ui.HiddenSongsScreen(owner)):
            want(type(screen).__name__ + " is short", screen.filter_box.getVisibility(), 8)
        many += [dict(many[0], id=str(i), name="List %d" % i, title="Chat %d" % i, dialog=i) for i in (7, 8)]
    return bad


def check_closed():
    """A closed player lets go part by part: every part runs once, one that fails keeps none of the rest."""
    from sculpt import player as player_module, plugin as plugin_module
    bad = []

    def closed():
        player = MagicMock()
        player.parting = None
        player.STACK_KINDS = player_module.Player.STACK_KINDS
        player.listeners = [MagicMock()]
        gone = {name: getattr(player, name) for _, name, _ in player.STACK_KINDS}
        gone.update((name, getattr(player, name)) for name in ("queue_screen", "peeks", "swipes", "quality", "effects", "immersive", "fold",
                                                               "gestures", "mini", "selection", "backdrop"))
        for name in ("_let_go_now", "_let_go_buttons", "_let_go_queue", "_let_go_stack", "_let_go_views", "_let_go_rest", "let_go", "dispose"):
            setattr(player, name, types.MethodType(getattr(player_module.Player, name), player))
        errors = []
        player.plugin.report = lambda where, e: errors.append(repr(e))
        return player, gone, errors

    player, gone, errors = closed()
    parts = 1
    while player.let_go():
        parts += 1
    player.dispose()
    late = [name for name, part in gone.items() if part.dispose.call_count != 1]
    if late or errors or parts != 5 + len(player.STACK_KINDS):
        bad.append("in %d parts, not let go once: %s, errors: %s" % (parts, late, errors))
    player, gone, errors = closed()
    player.let_go()
    gone["library"].dispose.side_effect = ValueError("test")
    player.dispose()
    late = [name for name, part in gone.items() if part.dispose.call_count != 1]
    if late or len(errors) != 1:
        bad.append("after an error, not let go: %s, errors: %s" % (late, errors))
    # the plugin's side: the sheet closes, and another one opens before the last parts are gone
    player, gone, errors = closed()
    plugin = types.SimpleNamespace(player=player, closed_player=None)
    for name in ("close_player", "let_go", "finish_closing"):
        setattr(plugin, name, types.MethodType(getattr(plugin_module.SculptPlayerPlugin, name), plugin))
    layout = types.SimpleNamespace(hashCode=lambda: 5)
    player.layout_id = 5
    player.sheet.isDismissed = lambda: False
    plugin.close_player(layout)
    if plugin.player is not player:
        bad.append("a sheet that is not closed lost its player")
    player.sheet.isDismissed = lambda: True
    plugin.close_player(layout)
    if plugin.player is not None or plugin.closed_player is not player or gone["library"].dispose.call_count:
        bad.append("the closing took all of it apart at once, or none")
    plugin.finish_closing()
    plugin.let_go(player)
    late = [name for name, part in gone.items() if part.dispose.call_count != 1]
    if late or plugin.closed_player is not None or errors:
        bad.append("another player opened: not let go %s, errors %s" % (late, errors))
    return bad


def check_layers():
    """Material 3: the bar lies over a tab's screen made ahead of its opening, which then comes without a layout."""
    from sculpt import player as player_module
    children = []

    class View:
        def __init__(self, name):
            self.name = name
            children.append(self)

        def bringToFront(self):
            children.remove(self)
            children.append(self)

        def getVisibility(self):
            return 0

        def getTranslationZ(self):
            return 0.0

    bad = []
    for visible, made in [(visible, made) for visible in (True, False) for made in (["screen"], ["queue"], ["screen", "queue"])]:
        del children[:]
        player = MagicMock()
        player.layout.indexOfChild = lambda view: children.index(view) if view in children else -1
        player.lyricsView, player.m3e_scrim, player.m3e_dock_bg = View("lyrics"), View("scrim"), View("dock")
        player.tabs, player.labels, player.badges = [View("tab")], [View("label")], {}
        player.m3e_lyrics, player.m3e_dock_glass_holder, player.selection = None, None, None
        player.mini = types.SimpleNamespace(root=View("mini"))
        # made last, so on top: how ensure_stack() and ready_queue() leave them
        screens = {name: types.SimpleNamespace(root=View(name), visible=visible) for name in made}
        player.queue_screen = screens.get("queue")
        player.stacks = lambda: [(3, screens.get("screen")), (2, None)]
        with patch.object(player_module.notices, "snackbar_view", lambda player: None):
            player_module.Player._raise_m3e_dock_chrome(player)
        order = [view.name for view in children]
        if order != ["lyrics"] + made + ["scrim", "dock", "tab", "label", "mini"]:
            bad.append("%s visible %s: %s" % (made, visible, order))
    return bad


def check_song_came():
    """A song that comes to a player open on a tab with none brings the mini player, where one may stand."""
    from sculpt import hooks, mini_player
    from sculpt.common import PANEL_ACTIVE, PANEL_QUEUE
    bad = []

    def card(tab, message="song", choosing=False, popup=None, target=None, shown=False, disposed=False):
        mini = MagicMock()
        mini.shown, mini.disposed, mini._m3e_active, mini.over_lyrics = shown, disposed, False, False
        mini.player.active_tab, mini.player.fold.target, mini.player.fold.on = tab, target, True
        mini.plugin.popup.cover = popup
        mini.message = lambda: message
        mini.choosing = lambda: choosing
        mini.enabled = lambda: True
        for name in ("song_came", "tab_changed", "over_queue"):
            setattr(mini, name, types.MethodType(getattr(mini_player.MiniPlayer, name), mini))
        mini.song_came()
        return [call.args[0] for call in mini.show.call_args_list]

    look = types.SimpleNamespace(queue_mini=False)
    with patch.object(mini_player, "current_look", lambda: look), patch.object(mini_player, "run_on_ui_thread", lambda *a: None):
        for name, got, want in (("over a tab", card(3), [True]), ("still no song", card(3, message=None), [False]),
                                ("songs chosen", card(3, choosing=True), [False]), ("the popup", card(3, popup=1), [False]),
                                ("over the whole Queue", card(PANEL_QUEUE), [False]), ("in a fold", card(3, target=1), []),
                                ("there already", card(3, shown=True), []), ("let go", card(3, disposed=True), [])):
            if got != want:
                bad.append("%s: %s, not %s" % (name, got, want))
    for tab, calls in ((3, 1), (PANEL_ACTIVE, 0)):
        plugin = MagicMock()
        plugin.player.active_tab = tab
        with patch.object(hooks, "recheck_colors", lambda plugin: None), patch.object(hooks, "want_neighbor_covers", lambda *a: None):
            hook = hooks.BindHook(plugin, "bindMessage")
            hook.fail = lambda e: bad.append(repr(e))
            hook.after_hooked_method(MagicMock())
        if plugin.player.mini.song_came.call_count != calls:
            bad.append("a song bound on tab %d: told %d times" % (tab, plugin.player.mini.song_came.call_count))
    return bad


def check_hidden():
    """A tab that goes is left INVISIBLE: GONE has Android lay the whole player out at every change of tab (P-215)."""
    from sculpt import library_ui, queue_ui
    bad = []
    for kind in (library_ui.LibraryView, queue_ui.QueueScreen):
        screen = MagicMock()
        screen.stack = []
        kind.hide(screen)
        asked = [call.args for call in screen.root.setVisibility.call_args_list]
        if asked != [(4,)] or screen.visible is not False:
            bad.append("%s: %s" % (kind.__name__, asked))
    return bad


def check_let_go():
    """A closed player leaves nothing with Java that leads back to it: one such listener kept it all in memory."""
    import re
    from sculpt import cover_swipes, gestures, mini_player
    from sculpt import player as player_module
    bad = []
    asked = object.__new__(gestures.Asked)
    asked.answer, asked.report = print, print
    asked.let_go()
    if any(value is print for value in vars(asked).values()):
        bad.append("Asked keeps %s" % vars(asked))
    for module in (cover_swipes, gestures, mini_player):
        with open(module.__file__, encoding="utf-8") as f:
            text = f.read()
        if text.count(" = Asked(") != text.count("self.asked.let_go()"):
            bad.append("%s does not let its Asked go" % module.__name__)
    view = MagicMock()
    player = MagicMock(listeners=[view], speed_long_listener=None, text_tab_listeners=[1], _m3e_tray_touch={0: 1})
    with patch.object(player_module, "notices", MagicMock()), patch.dict(sys.modules, {"sculpt.words": MagicMock()}):
        player_module.Player._let_go_buttons(player)
    kept = [name for name in ("text_tab_listeners", "m3e_top_right_listener", "_m3e_tray_touch", "repeat_listener",
                              "time_listener", "repeat_long_listener", "shuffle_long_listener") if getattr(player, name)]
    if kept or view.setOnClickListener.call_args_list != [((None,),)]:
        bad.append("still kept: %s" % kept)
    # a view with a listener of ours is told to the player, or lets it go by itself
    with open(os.path.join(os.path.dirname(player_module.__file__), "styles.py"), encoding="utf-8") as f:
        text = f.read()
    for match in re.finditer(r"(\w+)\.setOnClickListener\((?!None)", text):
        if "listeners.append(%s)" % match.group(1) not in text:
            bad.append("styles.py: %s.setOnClickListener is never taken off" % match.group(1))
    return bad


def check_look():
    """Opening tabs scans the library after the tab has come, and not again within LOOK_SECONDS."""
    from sculpt import music
    kind = next(c for c in vars(music).values() if isinstance(c, type) and "look" in vars(c))
    bad, posted, now = [], [], [100.0]
    owner = types.SimpleNamespace(loaded=False, look_posted=False, looked=None, scans=0, scanning=False, quiet=False)

    def scan():
        owner.scans += 1
        owner.looked = now[0]

    owner.scan = scan
    owner._look = lambda: kind._look(owner)
    with patch.object(music, "run_on_ui_thread", lambda run, ms=0: posted.append(run)), \
            patch.object(music, "time", types.SimpleNamespace(monotonic=lambda: now[0])):
        def look(step=0.0):
            now[0] += step
            kind.look(owner)
            return owner.scans, len(posted)

        if look() != (1, 0):
            bad.append("the first look, with nothing loaded, does not scan at once")
        owner.loaded = True
        if look(1.0) != (1, 0):
            bad.append("scanned again a second later")
        if look(music.LOOK_SECONDS) != (1, 1) or look(0.1) != (1, 1):
            bad.append("a late look is not posted once: %s scans, %s posted" % (owner.scans, len(posted)))
        with patch("sculpt.gestures.touch", lambda name: 300):
            posted.pop()()
        if owner.scans != 1 or len(posted) != 1:
            bad.append("scanned right after a touch")
        with patch("sculpt.gestures.touch", lambda name: 5000):
            posted.pop()()
        if owner.scans != 2 or owner.look_posted or look(1.0) != (2, 0):
            bad.append("the posted look: %s scans" % owner.scans)
    # a scan that found nothing new tells the open tab alone, unless something else asked for it
    for quiet, waiting, want in ((True, (), "open"), (False, (), "all"), (True, (lambda: None,), "all")):
        told = []
        done = types.SimpleNamespace(loaded=True, quiet=quiet, rescan=False, plugin=None,
                                     _notify=lambda: told.append("all"), _tell_open=lambda: told.append("open"))
        kind._finished(done, waiting)
        if told != [want] or done.quiet:
            bad.append("after a scan, quiet %s, %d waiting: %s told" % (quiet, len(waiting), told))
    return bad


def check_ahead():
    """The panel's tabs are made one at a time, only while nobody touches the player, and each of them once."""
    from sculpt import ahead
    from sculpt.common import MODE_LYRICS, MODE_PLAYER
    bad, posted, made, quiet, plays, building = [], [], [], [5000], [False], []
    fold = types.SimpleNamespace(on=True, rising=False, target=None, ready_picture=lambda: None)
    stacks = {2: None, 3: types.SimpleNamespace(stack=["screen"]), 5: None, 6: types.SimpleNamespace(stack=[])}
    player = types.SimpleNamespace(
        dock=[0, 1, 5, 2, 3, 6], active_tab=3, fold=fold, keyboard_hid=False, mini=None, mode=lambda: MODE_PLAYER,
        stacks=lambda: list(stacks.items()), selection=MagicMock(), _is_m3e=lambda: False, guarded_menu=lambda run: run(),
        ready_queue=lambda: made.append(0), lift_over_tabs=lambda: None,
        ready_tab=lambda index, seconds=None, done=None: (made.append(index), building.append(done)))
    player.plugin = types.SimpleNamespace(player=player)
    one = ahead.Ahead(player)

    def go(rounds=1):
        """What was posted so far runs, and so on; answers what was made meanwhile."""
        del made[:]
        for _ in range(rounds):
            due, posted[:] = list(posted), []
            for run in due:
                run()
            while building and not slow:
                building.pop()()
        return list(made)

    slow = []

    with patch.object(ahead, "run_on_ui_thread", lambda run, ms=0: posted.append(run)), \
            patch.object(ahead, "touch", lambda name: quiet[0]), patch.object(ahead, "_playing", lambda: plays[0]):
        one.soon()
        if made or go() != [0] or go() != [5]:
            bad.append("not one tab at a time")
        for name, target, value, usual in (("a touch", quiet, 0, 5000), ("the keyboard", "keyboard_hid", True, False)):
            if isinstance(target, str):
                setattr(player, target, value)
            else:
                target[0] = value
            if go(3):
                bad.append("made under %s" % name)
            if isinstance(target, str):
                setattr(player, target, usual)
            else:
                target[0] = usual
        fold.target = 1
        if go(3):
            bad.append("made while the player folds")
        fold.target, player.active_tab, player.mode, plays[0] = None, 1, lambda: MODE_LYRICS, True
        if go(3):
            bad.append("made while the words run")
        plays[0] = False
        if go(4) != [2, 6] or go(4) or posted:
            bad.append("the rest of the panel: %s, %s still posted" % (made, len(posted)))
        one.made.clear()
        slow.append(True)
        one.soon()
        if go(4) != [0, 5]:
            bad.append("the next tab does not wait for the one being built: %s" % made)
        del slow[:]
        go(6)
        one.made.clear()
        one.soon()
        player.plugin.player = None
        if go(3) or posted:
            bad.append("made in a closed player")
        player.plugin.player = player
        one.soon()
        one.soon()
        if len(go()) != 1:
            bad.append("two rounds at once")
    return bad


def check_steady():
    """A pass over the player reads each of Material 3's settings once; the next one sees what changed between them."""
    from sculpt import m3e
    asked, stored = [], {"m3e_dock_labels": True}

    class Plugin:
        def get_setting(self, key, default=None):
            asked.append(key)
            return stored.get(key, default)

    plugin, bad = Plugin(), []

    @m3e.steady
    def once():
        return m3e.cfg(plugin)["m3e_dock_labels"]

    @m3e.steady
    def whole():
        return [once() for _ in range(3)] + [m3e.cfg(plugin).dock_labels]

    if whole() != [True] * 4 or asked != ["m3e_dock_labels"]:
        bad.append("in one pass: %s" % asked)
    stored["m3e_dock_labels"] = False
    if whole() != [False] * 4 or m3e.cfg(plugin)["m3e_dock_labels"] is not False:
        bad.append("a change between passes is not seen")
    stored["m3e_dock_labels"] = True
    if m3e.cfg(plugin)["m3e_dock_labels"] is not True:
        bad.append("outside a pass an old value is given")
    return bad


def check_spread():
    """Work in pieces: a frame takes only what fits, a tab waits for the finger, one that fails does not stop the rest."""
    from sculpt import spread
    bad, clock, frames, reports, painting, quiet, done = [], [0.0], [], [], [False], [5000], []
    plugin = types.SimpleNamespace(report=lambda where, error: reports.append(where),
                                   frame=types.SimpleNamespace(painting=lambda: painting[0]))

    def work(name, ms):
        def run():
            clock[0] += ms / 1000.0
            done.append(name)
        return run

    def tab(name, count, ms, fails=False):
        for i in range(count):
            work("%s%d" % (name, i), ms)()
            yield
            if fails:
                raise ValueError(name)

    looks, calls = [], []

    class Steps:
        """sculpt.Steps, word for word."""
        left, posted, watched, framed = 0, False, False, 0.0

        def go(self, _, work, left):
            self.work, self.left = work, int(left)
            self.next()

        def next(self):
            if self.left and not self.posted:
                self.posted = True
                frames.append(self)
            if self.left == 1 and not self.watched:
                self.watched = True
                looks.append(self.look)

        def ask(self, why):
            calls.append(why)
            self.left = self.work.applyAsInt(why)

        def frame(self):
            self.posted, self.framed = False, clock[0]
            if self.left == 1 or self.left == 2 and quiet[0] >= 250:
                self.ask(1)
            self.next()

        def look(self):
            self.watched = False
            if self.left == 1 and clock[0] - self.framed >= 1:
                self.ask(0)
            self.next()

    def frame():
        """One frame; what was done in it."""
        del done[:]
        due, frames[:] = list(frames), []
        for each in due:
            each.frame()
        return list(done)

    steps = Steps()
    with patch.object(spread, "sculpt_method", lambda *_: types.SimpleNamespace(invoke=steps.go)), \
            patch.object(spread, "touch", lambda name: quiet[0]), \
            patch.object(spread.time, "perf_counter", lambda: clock[0]):
        one = spread.Spread(plugin)
        one.later("a", work("a", 1))
        one.later("b", work("b", 9))
        one.later("c", work("c", 1))
        one.later("a", work("a again", 1))
        one.slowly(tab("t", 3, 3), lambda: done.append("t done"))
        one.slowly(tab("bad", 2, 1, True), lambda: done.append("bad done"))
        if done or len(frames) != 1:
            bad.append("not left for the next frame, or asked for twice")
        painting[0] = True
        if frame():
            bad.append("in a frame that paints the player's colors")
        painting[0] = False
        if [frame(), frame()] != [["a again", "b"], ["c", "t0"]]:
            bad.append("the pieces of a frame: %s" % done)
        quiet[0] = 10
        del calls[:]
        if frame() or frame() or calls:
            bad.append("a tab under the finger: %s, Python called %d times" % (done, len(calls)))
        one.later("d", work("d", 1))
        if frame() != ["d"]:
            bad.append("a new song's piece waits for the finger")
        quiet[0] = 5000
        if frame() != ["t1", "t2"]:
            bad.append("a tab goes on: %s" % done)
        if frame() != ["t done", "bad0", "bad done"] or reports != ["slowly"]:
            bad.append("the end of a tab, and one that fails: %s %s" % (done, reports))
        if frames:
            bad.append("asks for frames with nothing to do")
        one.later("e", lambda: 1 / 0)
        one.later("f", work("f", 1))
        one.slowly(tab("u", 2, 9))
        one.finish()
        if done[-3:] != ["f", "u0", "u1"] or reports[1:] != ["later: e"]:
            bad.append("all at once: %s %s" % (done, reports))
        # the screen is off: no frames
        frame()
        del looks[:], done[:]
        steps.watched = False
        one.later("h", work("h", 1))
        one.later("i", work("i", 1))
        one.slowly(tab("w", 1, 1))
        looks.pop()()
        if done or len(looks) != 1:
            bad.append("the frame is only late: %s, %d looks" % (done, len(looks)))
        clock[0] += 1.1
        looks.pop()()
        if done != ["h", "i"] or looks:
            bad.append("with the screen off: %s, %d looks" % (done, len(looks)))
        one.later("j", work("j", 1))
        clock[0] += 1.1
        looks.pop()()
        if done != ["h", "i", "j"] or frame() != ["w0"]:
            bad.append("a second song with the screen off: %s" % done)
        one.later("g", work("g", 1))
        one.slowly(tab("v", 2, 9))
        one.drop()
        if frame() or frame():
            bad.append("after the unload: %s" % done)
        rests = []
        with patch.object(spread.time, "sleep", rests.append):
            def items():
                for i in range(6):
                    clock[0] += 0.0004
                    yield i
            if list(spread.gently(items())) != list(range(6)) or len(rests) != 2:
                bad.append("a thread beside the screen: %d rests" % len(rests))
            if list(spread.gently(items(), lambda: True)) != list(range(6)) or len(rests) != 2:
                bad.append("rests although someone waits")

    def parts():
        yield
        yield
        return "made"
    if spread.run(parts()) != "made":
        bad.append("at once: not what the parts give")
    return bad


def check_reading():
    """A song's tags are there once the client's own thread has gone past them, and an error in one does not hang it."""
    from sculpt import preload
    bad, asked, queue = [], [], []

    def ask(song):
        asked.append(song)
        if song == "broken":
            raise ValueError(song)
        queue.append(types.SimpleNamespace(run=lambda: asked.append("read " + song)))

    for songs, last in ((["a", "b"], ["a", "b", "read a", "read b"]), (["broken", "b"], ["broken"])):
        del asked[:]
        reading = preload.Reading(types.SimpleNamespace(preload=ask), types.SimpleNamespace(postRunnable=queue.append), songs)
        queue.append(reading)
        while queue:
            if reading.done:
                bad.append("%s: done before its songs" % songs)
            queue.pop(0).run()
        if asked != last or not reading.done:
            bad.append("%s: %s, done %s" % (songs, asked, reading.done))
    return bad


def check_read_once():
    """One piece of work asks the client for a setting once, sees what it writes itself, and the next one asks again."""
    bad, asked, stored = [], [], {"player_design": 2}

    class Plugin:
        def get_setting(self, key, default=None):
            asked.append(key)
            return stored.get(key, default)

        def set_setting(self, key, value, *_, **__):
            stored[key] = value

    plugin = Plugin()
    key = styles.theme_key(2, "play_glow")
    usual = styles.theme_get(plugin, "play_glow", 1)
    del asked[:]
    with styles.ReadOnce():
        with styles.ReadOnce():
            got = [styles.theme_get(plugin, "play_glow", 1) for _ in range(4)]
        got += [styles.theme_get(plugin, "play_glow", 1), usual]
        if got != [usual] * 6 or sorted(asked) != sorted(["player_design", key]):
            bad.append("asked for %s, got %s" % (asked, got))
        styles.theme_set(plugin, "play_glow", 0)
        if styles.theme_get(plugin, "play_glow", 1) != 0:
            bad.append("what it wrote itself is not seen")
        stored[key] = 3
    if styles.theme_get(plugin, "play_glow", 1) != 3:
        bad.append("the next piece of work sees the old value")
    stored["player_design"] = 0
    if styles.design_of(plugin) != 0:
        bad.append("the design is the old one")
    return bad


def check_standing_threads():
    """run_on_work hands a job over without a call of Java, in order, keeps no job behind, and ends after the last one."""
    import time
    import weakref
    import java
    bad, done, calls, threads = [], [], [], []

    class Thread:
        def __init__(self, runnable, name):
            self.real = threading.Thread(target=runnable.run, daemon=True)
            threads.append((name, self.real))

        def start(self):
            self.real.start()

    class Job:
        def __call__(self):
            done.append("last")

    def java_class(name):
        calls.append(name)
        return Thread if name == "java.lang.Thread" else object

    with patch.object(common, "jclass", java_class), patch.object(java, "dynamic_proxy", lambda *kinds: object), \
            patch.object(common, "_log", lambda text: done.append(text)), patch.object(common, "_hands", {}):
        common.run_on_work(lambda: done.append(0))
        common.run_on_work(lambda: done.append("other"), "sculptOther")
        threads[1][1].join(0.1)
        done.remove("other")
        del calls[:]
        common.run_on_work(lambda: {}["no"])
        for n in range(1, 50):
            common.run_on_work(lambda n=n: done.append(n))
        job = Job()
        kept = weakref.ref(job)
        common.run_on_work(job)
        del job
        end = time.time() + 5
        while (len(done) < 52 or kept() is not None) and time.time() < end:
            time.sleep(0.005)
        if kept() is not None:
            bad.append("the thread keeps its last job")
        if done != [0, "sculptWork: 'no'"] + list(range(1, 50)) + ["last"]:
            bad.append("not in order: %s" % done[:6])
        if calls:
            bad.append("handing a job over calls Java: %s" % sorted(set(calls)))
        common.run_on_work(lambda: done.append("saved"))
        common.stop_work()
        for name, thread in threads:
            thread.join(5)
            if thread.is_alive():
                bad.append("%s does not end" % name)
        if done[-1] != "saved" or len(threads) != 2 or common._hands:
            bad.append("the last save is lost, or a thread too many: %d" % len(threads))
    return bad


def check_module_owner():
    """Every file of a module says whose code it is, from its first line on, late imports too: Quanta's permission guard
    took a download for a plugin named after the service (P-247)."""
    import tempfile
    from sculpt.modules import host
    bad, before = [], list(sys.meta_path)
    with tempfile.TemporaryDirectory() as folder:
        os.makedirs(os.path.join(folder, "ext"))
        for name, text in (("ext/__init__.py", "SEEN = __id__\n"), ("ext/deep.py", "from . import SEEN\nMINE = __id__\n"),
                           ("late.py", "MINE = __id__\n"),
                           ("entry.py", "from .ext import deep\ndef late():\n    from . import late\n    return late.MINE\n"),
                           ("module.json", '{"id": "try_me", "version": "1", "entry": "entry.py"}')):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)
        made = object.__new__(host.ModuleHost)
        made.lock, made.loaded, made.listeners, made.provided = threading.RLock(), {}, [], {}
        made.log, made.plugin = (lambda text: None), MagicMock()
        made.folder = lambda module_id: folder
        made.manifest = lambda module_id: {"id": "try_me", "version": "1", "entry": "entry.py"}
        record = made.load("try_me")
        if record.error:
            return ["the module did not load: %s" % record.error]
        deep = sys.modules["succubus_mod_try_me.ext.deep"]
        if {record.entry["__id__"], deep.MINE, deep.SEEN, record.entry["late"]()} != {"succubus_player"}:
            bad.append("a file does not know whose it is")
        sys.modules.pop("colorsys", None)
        import colorsys
        if hasattr(colorsys, "__id__"):
            bad.append("a foreign module is marked")
        made.unload_all()
        if sys.meta_path != before or [n for n in sys.modules if n.startswith("succubus_mod_try_me")]:
            bad.append("something stays after the unload")
    return bad


def check_no_cover_left():
    """The card over other apps and the mini player: a song without a cover takes the last one's away, picture and colors,
    and one found online later still comes (P-251)."""
    from sculpt import mini_player, popup
    bad, asked = [], []
    covers = MagicMock()
    known = {"has.mp3": (True, "/kept/has.jpg"), "none.mp3": (True, None), "new.mp3": (False, None)}
    covers.cached = lambda path: known[path]
    for kind in (popup.Popup, mini_player.MiniPlayer):
        card = object.__new__(kind)
        card.plugin, card.cover, card._cover_wanted, card.clock = MagicMock(), MagicMock(), None, None
        card.plugin.music.covers = covers
        state = lambda: (card.cover.getImageReceiver().clearImage.call_count, card.cover.invalidate.call_count, card.cover.setImage.call_count)
        del asked[:]
        with patch.object(popup, "_invoke", lambda name, *args: asked.append(name)):
            seen = []
            for path in ("has.mp3", "none.mp3", "new.mp3"):
                card.cover_wanted = None
                card.bind_cover(MagicMock(), path)
                seen.append(state() + (card.cover_awaited(path),))
            if seen != [(0, 0, 1, False), (1, 1, 1, True), (2, 2, 1, True)]:
                bad.append("%s: %s" % (kind.__name__, seen))
            chat = MagicMock()
            chat.getDocument().thumbs.isEmpty.return_value = True
            with patch("sculpt.hooks.audio_file", lambda message: None):
                card.bind_cover(chat, None)
            if state() != (3, 3, 1) or card.cover_awaited("new.mp3"):
                bad.append("%s, a chat's song: %s" % (kind.__name__, state()))
        if asked != (["noCover"] * 2 if kind is popup.Popup else []):
            bad.append("%s asked Java for %s" % (kind.__name__, asked))
    return bad


def check_swipe_on_clear_cover():
    """A swipe in the cover's place is the cover's also when a Canvas is seen through it: no cover, or hidden by the setting
    (P-251). Another clear view still lets the finger through, and so does the cover where the player gave none to look for."""
    from sculpt import gestures
    bad = []
    look = object.__new__(gestures.TabPager)
    look.skip = None
    look.bounds, look.passes, look.on_cover = (lambda view: (0, 0, 100, 100)), (lambda *args: False), (lambda *args: True)
    look.sideways = lambda view: False

    def view(alpha, visible=0, children=()):
        made = MagicMock()
        made.equals = lambda other: other is made
        made.getAlpha.return_value, made.getTransitionAlpha.return_value, made.getVisibility.return_value = alpha, 1.0, visible
        made.getChildCount.return_value, made.getChildAt = len(children), lambda i: children[i]
        made.isClickable.return_value = made.isLongClickable.return_value = False
        return made

    group = MagicMock()
    group.isInstance = lambda one: one.getChildCount() > 0
    for name, alpha, visible, known, right in (("solid", 1.0, 0, True, gestures.DRAG), ("clear", 0.0, 0, True, gestures.DRAG),
                                               ("gone", 0.0, 8, True, None), ("not looked for", 0.0, 0, False, None)):
        cover = view(alpha, visible)
        with patch.object(gestures, "fenced", lambda one: None):
            got = look.scan(view(1.0, children=(cover,)), 50, 50, group, (), cover if known else None, "handle")
        if got != right:
            bad.append("%s: %r, not %r" % (name, got, right))
    return bad


def check_waiting_checks():
    """A download that waits for its service's check: one message a run of the queue, none for what was there before, the
    mark after a restart, and every waiting song again once the check is passed (P-248)."""
    from sculpt import checks, notices
    bad, said, kept, clicks = [], [], {}, []
    item = lambda n, service="deezer", status="failed", kind="verification_required", added=None: {
        "id": n, "title": "Song %s" % n, "service": service, "status": status, "error_type": kind, "added": added or __import__("time").time() + 5}
    plugin = MagicMock()
    plugin.get_setting = lambda key, default=None: kept.get(key, default)
    plugin.set_setting = lambda key, value: kept.__setitem__(key, value)
    plugin.player = None
    source, retried = types.SimpleNamespace(listeners=[], queue=None, manager=None), []
    source.active_count = lambda: sum(1 for i in source.queue.items if i["status"] in ("queued", "running"))
    source.work = lambda task, done=None, failed=None: task(None)
    source.downloads = lambda: source.queue
    source.verify_service = lambda service, say, then: clicks.append(service) or then()
    queue = types.SimpleNamespace(lock=threading.Lock(), items=[], retry=retried.append)
    plugin.extensions = source
    show, notices.show_notice = notices.show_notice, lambda plugin, text, **more: said.append((text, more))
    try:
        kept[checks.KEPT] = "deezer"
        watch = checks.CheckWatch(plugin)
        if watch.needed():
            bad.append("the mark stands without the module")
        watch.attach()
        watch.attach()
        if len(source.listeners) != 1 or not watch.needed():
            bad.append("after a restart: %d listeners, mark %s" % (len(source.listeners), watch.needed()))
        source.queue = queue
        queue.items = [item("old", added=1.0), item("new", status="running", kind="")]
        source.listeners[0]()
        if said:
            bad.append("an old download is told of")
        queue.items[1] = item("new")
        queue.items.append(item("next", status="queued", kind=""))
        source.listeners[0]()
        queue.items[2] = item("next")
        source.listeners[0]()
        source.listeners[0]()
        if len(said) != 1 or "Song new" not in said[0][0]:
            bad.append("an album asks %d times" % len(said))
        queue.items += [item("a", "qobuz"), item("b", "qobuz"), item("c", kind="timeout")]
        source.listeners[0]()
        if len(said) != 2 or "2" not in said[-1][0] or kept[checks.KEPT] != "deezer,qobuz":
            bad.append("two songs at once: %r, kept %r" % (said[1:], kept[checks.KEPT]))
        said[0][1]["action"]()
        if clicks != ["deezer"] or retried != ["old", "new", "next"]:
            bad.append("the button: %r, %r" % (clicks, retried))
        queue.items.append(item("open"))
        screen = types.SimpleNamespace(needs_check=lambda item: True)
        plugin.player = types.SimpleNamespace(stacks=lambda: ((7, types.SimpleNamespace(visible=True, stack=[screen])), (3, None)))
        source.listeners[0]()
        if len(said) != 2:
            bad.append("told over the open Downloads")
        queue.items = []
        source.listeners[0]()
        if watch.needed() or kept[checks.KEPT]:
            bad.append("the mark stays")
        plugin.extensions = None
        watch.attach()
        if source.listeners:
            bad.append("it listens to a module that is gone")
    finally:
        notices.show_notice = show
    return bad


def check_covers_thread():
    """All the covers are read by one thread; only one that hangs is replaced, and let go."""
    from sculpt import music
    bad, made = [], []

    class Thread:
        def __init__(self):
            self.jobs, self.gone = [], False
            made.append(self)

        def postRunnable(self, job):
            self.jobs.append(job)

        def recycle(self):
            self.gone = True

    covers = object.__new__(music.CoverCache)
    covers.lock, covers.extracting = threading.Lock(), threading.Lock()
    covers.wanted, covers.queued, covers.listeners = collections.deque(), set(), []
    covers.thread, covers.working, covers.beat, covers.on_extracted = None, False, 0.0, None
    covers.cached, covers.known, posts, heard = lambda path: (True, None), {"kept": "a.jpg"}, [], []
    with patch.object(music.CoverCache, "_thread", staticmethod(Thread)), \
            patch.object(music, "_Runnable", lambda run: posts.append(1) or run):
        for song in range(5):
            covers.warm(["%d a" % song, "%d b" % song])
            while made[-1].jobs:
                made[-1].jobs.pop(0)()
        if len(made) != 1 or covers.working or covers.queued:
            bad.append("%d threads for five songs" % len(made))
        # a scan asks for the whole library: a few calls from Java, not one for each song (P-230)
        del posts[:]
        covers.listeners.append(heard.append)
        covers.warm(["kept"] + ["song %d" % n for n in range(1144)])
        while made[-1].jobs:
            made[-1].jobs.pop(0)()
        if len(posts) > 60 or len(heard) != 1144 or covers.working or covers.queued:
            bad.append("a library of kept covers: %d posts, %d of 1144 told of" % (len(posts), len(heard)))
        covers.warm(["kept"])
        if covers.working or made[-1].jobs:
            bad.append("a known cover is queued again")
        # one that has to be read is alone in its step
        del posts[:]
        covers.cached, covers._extract = lambda path: (False, None), lambda path: None
        covers.warm(["new a", "new b"], first=True)
        made[-1].jobs.pop(0)()
        if len(covers.wanted) != 1 or len(posts) != 2:
            bad.append("two covers read in one step")
        while made[-1].jobs:
            made[-1].jobs.pop(0)()
        covers.cached = lambda path: (True, None)
        covers.warm(["hangs"])
        covers.beat -= music.STEP_HANG + 1
        covers.warm(["next"])
        if len(made) != 2 or not made[0].gone or covers.thread is not made[1] or made[1].gone:
            bad.append("a thread that hangs is not replaced")
    return bad


def check_own_calls():
    """self.something() that no class of ours has fails only when it runs: a second song from a chat did, for nine betas
    (P-222). Names are looked for in the whole package: parts of a class may stand in other files."""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sculpt")
    client = {"hook_method", "unhook_method", "hook_all_methods", "hook_all_constructors", "add_menu_item", "remove_menu_item",
              "get_setting", "set_setting"}  # BasePlugin's
    have, calls = set(client), []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(root, name), encoding="utf-8") as file:
            tree = ast.parse(file.read())
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.arg)):
                have.add(getattr(node, "name", None) or getattr(node, "arg", None))
            elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store):
                have.add(node.id if isinstance(node, ast.Name) else node.attr)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                calls.append((name, node.lineno, node.func.attr))
    return ["%s:%d: nothing has %s()" % call for call in calls if call[2] not in have]


def check_guest():
    """A chat's music is a guest until it is listened to long enough: another song picked in the same chat goes on
    counting its seconds, and does not start a new guest (P-222)."""
    from sculpt import queues
    bad = []
    playing = MagicMock()
    playing.getDialogId.return_value, playing.getId.return_value = -5, 1
    plugin = MagicMock()
    plugin.get_setting = lambda key, default=None: default
    plugin.music._load.return_value = {}
    store = queues.QueueStore(plugin)
    store.chat_key, store.chat_title = lambda message: "chat", lambda message: "Chat"
    store.from_profile, store.changed = lambda message: False, lambda: None
    store.entries, store.active = [{"key": "own", "kind": "library", "paths": ["a"]}], "own"
    controller = MagicMock()
    controller.getInstance.return_value.getPlayingMessageObject.return_value = playing
    controller.getInstance.return_value.isMessagePaused.return_value = False
    later = []
    with patch.object(queues, "jclass", lambda name: controller), patch.object(queues, "local_path", lambda message: None), \
            patch.object(queues, "run_on_ui_thread", lambda run, delay=0: later.append(run)), \
            patch.object(queues.time, "monotonic", lambda: clock[0]):
        clock = [0.0]
        store.after_playlist()
        if not store.guest_on() or store.guest_back != "own":
            bad.append("a chat's first song is no guest")
        song, step = 1, queues.GUEST_STEP_MS / 1000.0
        while store.guest_on() and clock[0] < 10 * queues.GUEST_SECONDS:
            clock[0] += step
            later.pop()()
            if store.guest_total() > queues.GUEST_SECONDS / 2.0 and song == 1:
                song, half = 2, store.guest_total()
                playing.getId.return_value = 2
                store.after_playlist()
                if not store.guest_on() or store.guest_back != "own" or store.guest_total() < half:
                    bad.append("another song of the chat: guest %s, back to %s, %s s" % (
                        store.guest_on(), store.guest_back, store.guest_total()))
        if song != 2 or store.guest_on() or clock[0] > 2 * queues.GUEST_SECONDS + 4 * step:
            bad.append("the chat did not become a queue by its songs' common time: %s s" % clock[0])
    return bad


def check_unheard():
    """The fades on pause and play are moved by a timer, with Telegram off the screen too: a song played from the
    headphones never stays at the silence its fade begins with (P-228, P-231). A pause fades outside as well, but never
    after the headphones were pulled out, and the client's own flag is put back at once."""
    from sculpt import transitions
    bad = []

    class Animator:
        """The client's audioVolumeAnimator: only the timer moves it here, as no frame comes."""
        def __init__(self): self.started = True
        def equals(self, other): return other is self
        def isStarted(self): return self.started
        isRunning = isStarted
        def end(self): self.started = False

    def player(screen, paused, unplugged=False, broken=False):
        client = {"audioVolume": 1.0, "audioVolumeAnimator": None, "audioPlayer": None, "isResumed": screen}
        fields = MagicMock()
        fields.get = fields.float = lambda obj, key: client[key]
        fields.set = lambda obj, key, value: client.__setitem__(key, bool(value))
        fields.set_float = lambda obj, key, value: client.__setitem__(key, value)
        made = transitions.Transitions(MagicMock(media_fields=fields, get_setting=lambda key, default=None: default))
        made.launch_fields = fields
        controller = MagicMock()
        controller.getInstance.return_value.isMessagePaused.return_value = paused
        song = controller.getInstance.return_value.getPlayingMessageObject.return_value
        song.getDuration.return_value, song.audioProgress = 200.0, 0.5
        moved = []
        java = {"run": MagicMock(invoke=lambda none, animator, ms, start: moved.append((animator, int(ms), start))),
                "unplugged": MagicMock(invoke=lambda none: unplugged)}
        return made, client, moved, controller, lambda cls, name: None if broken else java[name]

    def number(value):
        return value

    for screen in (True, False):
        name = "on the screen" if screen else "off the screen"
        for broken in (False, True):
            made, client, moved, controller, java = player(screen, True, broken=broken)
            with patch.object(transitions, "jclass", lambda name: controller), patch.object(transitions, "JInteger", number), \
                    patch.object(transitions, "JBoolean", number), patch.object(transitions, "JFloat", number), \
                    patch.object(transitions, "sculpt_method", java):
                made.before_resume()
                if client["audioVolume"] != 0.0:
                    bad.append("%s: a play does not begin at silence" % name)
                animator = client["audioVolumeAnimator"] = Animator()
                made.pause_fade(None, False)
                if moved != ([] if broken else [(animator, 1000, -1.0)]) or animator.started == broken:
                    bad.append("%s, broken DEX %s: the play is not brought up: %s" % (name, broken, moved))
                del moved[:]
                animator = client["audioVolumeAnimator"] = Animator()
                made.after_play()
                if moved != ([] if broken else [(animator, 300, -1.0)]) or animator.started == broken:
                    bad.append("%s, broken DEX %s: a new song is not brought up: %s" % (name, broken, moved))
        for why, fades, ms in (("by hand", True, 1000), ("unplugged", False, None), ("a call", True, 500)):
            made, client, moved, controller, java = player(screen, False, why == "unplugged")
            made.focus_changed(-2 if why == "a call" else 1)
            with patch.object(transitions, "jclass", lambda name: controller), patch.object(transitions, "JInteger", number), \
                    patch.object(transitions, "JBoolean", number), patch.object(transitions, "JFloat", number), \
                    patch.object(transitions, "sculpt_method", java):
                client["audioVolume"] = 0.4  # a fade, or the sleep timer's last minute, is on its way
                made.before_pause()
                if not made.holds_volume():
                    bad.append("%s: a pause jumps to full volume first" % name)
                if client["isResumed"] != fades:
                    bad.append("%s, a pause (%s): the client is told %s" % (name, why, client["isResumed"]))
                if fades:
                    client["audioVolumeAnimator"] = Animator()
                made.after_pause()
                if client["isResumed"] != screen:
                    bad.append("%s, a pause (%s): the client's flag is lost" % (name, why))
                made.pause_fade(None, True)
                if made.pausing or [m[1:] for m in moved] != ([(ms, 0.4)] if fades else []):
                    bad.append("%s, a pause (%s): %s" % (name, why, moved))
    return bad


def check_stop_in_a_mix():
    """The plugin updated in the middle of a change of songs: the players are let go on the UI thread (they refuse any
    other, and the song played on until Telegram was restarted), and the old code starts nothing after that (P-261)."""
    from sculpt import transitions
    bad = []
    for switched in (False, True):
        when = "after the switch" if switched else "before the switch"
        ui, calls, posted = [], [], []
        controller = MagicMock()
        client = controller.getInstance.return_value
        client.isMessagePaused.return_value = False
        method = lambda cls, name: MagicMock(invoke=lambda none, *args: calls.append(name) or "ok")
        made = transitions.Transitions(MagicMock(song_ended=False, get_setting=lambda key, default=None: default))
        made.mode = lambda: transitions.MIX_AUTOMIX
        made.skip_seconds = lambda: 3.0
        lead = None if switched else MagicMock(old="old", key="next")
        made.lead = lead
        with patch.object(transitions, "on_ui", ui.append), patch.object(transitions, "sculpt_method", method), \
                patch.object(transitions, "jclass", lambda name: controller), \
                patch.object(transitions, "run_on_ui_thread", lambda action, ms=0: posted.append(action)):
            made.stop()
            if calls or len(ui) != 1:
                bad.append("%s: the players are let go on the thread of the update: %s" % (when, calls))
            made.song_started()  # a song change caught between the stop and the UI thread's turn
            made._check(made.token)
            if lead is not None:
                made._switch(lead)
            made.before_play(MagicMock())
            if calls or posted or client.playNextMessage.called:
                bad.append("%s: the stopped plugin goes on: %s, %d posted" % (when, calls, len(posted)))
            for action in ui:
                action()
            if calls != ["stopAll"] or made.lead is not None:
                bad.append("%s: the players are not let go: %s" % (when, calls))
            made.song_started()
            if posted:
                bad.append("%s: a new check after the stop" % when)
    return bad


def check_reports():
    """Reports go only from a dev build, with a server, with the switch on and after the listener was told; they hold the
    code's place of an error, never what the listener has; what could not be sent goes with the next one (P-232)."""
    import http.server
    import json
    import time
    from sculpt import devmode, telemetry
    bad, got, codes = [], [], [500, 200]

    class Server(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(codes.pop(0))
            self.end_headers()

        def log_message(self, *args): pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=lambda: server.serve_forever(0.05), daemon=True).start()
    address = "http://127.0.0.1:%d/client_log" % server.server_port

    def fail(kind, text):
        try:
            raise kind(text)
        except kind as e:
            return e

    def plugin(**settings):
        return MagicMock(_reporter=None, player=None, get_setting=lambda key, default=None: settings.get(key, default),
                         set_setting=settings.__setitem__), settings

    def wait(what):
        end = time.time() + 5
        while not what() and time.time() < end:
            time.sleep(0.01)
        return what()

    with patch.object(telemetry, "run_on_ui_thread", lambda run, delay=0: None), \
            patch.object(devmode, "info_text", lambda plugin: "Succubus Player\nClient x"), \
            patch.object(telemetry, "SERVER", address), patch.object(telemetry, "VERSION", "1.0.0.dev7"):
        for name, version, where, settings in (("a beta", "1.0.0-beta.1", address, {"telemetry_told": True}),
                                               ("no server", "1.0.0.dev7", "", {"telemetry_told": True}),
                                               ("switched off", "1.0.0.dev7", address, {"telemetry_told": True, "telemetry": False}),
                                               ("not told yet", "1.0.0.dev7", address, {})):
            with patch.object(telemetry, "VERSION", version), patch.object(telemetry, "SERVER", where):
                fake, kept = plugin(**settings)
                telemetry.failed(fake, "hook", fail(TypeError, "x"))
                made = telemetry.reporter(fake)
                made.add("anything")
                made.send()
                if telemetry.active(fake) or made.sending or made.errors or "telemetry_id" in kept:
                    bad.append("%s: something is gathered or sent" % name)
        fake, kept = plugin()
        telemetry.answer(fake, True)
        made = telemetry.reporter(fake)
        telemetry.failed(fake, "hook", fail(ValueError, "/storage/Music/Secret song.mp3"))
        telemetry.failed(fake, "hook", fail(TypeError, "int is not callable"))
        for turn in (1, 2):
            made.sent_at = None
            made.send()
            if not wait(lambda: len(got) == turn and not made.sending):
                bad.append("report %d did not arrive" % turn)
        if len(got) == 2:
            text = json.dumps(got[1], ensure_ascii=False)
            if "Secret" in json.dumps(got) or "/storage" in text:
                bad.append("a song's name is in the report")
            if "ValueError at run.py:" not in text or "int is not callable" not in text or len(got[1]["lines"]) != 3:
                bad.append("the errors are not in the report: %s" % text)
            if got[1]["lines"][1:] != got[0]["lines"][1:] or kept["telemetry_id"] not in got[1]["device"]:
                bad.append("a report that failed is not sent again")
            if made.lines or "Client x" not in made.last:
                bad.append("a sent report is kept, or the listener cannot see it")
        made.add("soon")
        made.send()
        if made.sending:
            bad.append("two reports in a row")
        long = " ".join("word%d" % i for i in range(300))
        cut = telemetry.pieces(long)
        if max(map(len, cut)) > 500 or " ".join(cut).replace(" ... ", " ") != long or telemetry.pieces("a") != ["a"]:
            bad.append("a long line: %s" % [len(part) for part in cut])
        made.lines, made.sent_at = [(0, "x")] * 150, None
        codes.append(200)
        made.send()
        if not wait(lambda: len(got) == 3 and not made.sending) or len(got[2]["lines"]) != 100:
            bad.append("more lines than the server takes")
        telemetry.answer(fake, False)
        if made.lines or telemetry.active(fake):
            bad.append("switched off, it still holds lines")
        telemetry.answer(fake, True)
        telemetry.stopped(fake)
        made.add("late")
        made.sent_at = None
        made.send()
        if made.sending:
            bad.append("an unloaded plugin sends")
    server.shutdown()
    return bad


def check_busy_threads():
    """The report names who was busy beside the UI thread: Python's threads by their code, never by an address (P-235)."""
    import os
    from sculpt import load_meter
    label, stop, meter = load_meter._thread_label, threading.Event(), load_meter.Profiler(MagicMock())
    bad = ["%s: %s" % (name, label(name, None)) for name, want in
           (("OkHttp https://host/secret", "OkHttp"), ("RenderThread", "RenderThread"), ("pool-3-thread-1", "pool"),
            ("DefaultDispatch", "DefaultDispatch")) if label(name, None) != want]
    thread = threading.Thread(target=stop.wait, daemon=True)
    thread.start()
    text = "%d|300|name\n%d|50|m.messenger.web\n77|100|ExoPlayer:Playb\n" % (thread.native_id, os.getpid())
    meter.clock = 100
    meter.note_threads(text, None)
    meter.note_threads(text, 5.0)
    meter.note_threads(text, 60.0)
    stop.set()
    if [(who, round(share)) for who, share in meter.busiest(3)] != [("Python threading.wait", 60), ("ExoPlayer", 20)]:
        bad.append("the shares: %s" % meter.busiest(3))
    return bad


def check_themes():
    """A theme (themes.py): every design survives the way into a text and back, a broken text breaks nothing and names
    its lines, one value changes without the rest of the text, and a design stays as it was while a theme is on."""
    import tempfile
    import time
    from sculpt import looks, styles, themes
    bad = []
    for design in styles.STYLES:
        theme = themes.of_design(design, "T")
        again = themes.read(theme.text)
        if again.base != design or again.values != theme.values or again.notes or themes.write(again) != theme.text:
            bad.append("%s: not the same after the text: %s" % (themes.BASE_WORDS[design], again.notes[:3]))
        own, drawn = styles.STYLES[design], again.style()
        for (selector, name), value in again.values.items():
            field = themes.FIELDS[selector][name]
            if field.place in ("set", "color"):
                continue
            was, now = ((own, drawn) if field.place == "style" else (own.look, drawn.look))
            if getattr(was, field.attr) != getattr(now, field.attr):
                bad.append("%s: %s %s is %r, was %r" % (own.__name__, selector, name, getattr(now, field.attr), getattr(was, field.attr)))
        if drawn.key != own.key or drawn.look.key != own.look.key or not issubclass(drawn, own):
            bad.append("%s: the theme is not of its design" % own.__name__)
    for selector, names in themes.FIELDS.items():  # the attributes are really there
        for name, field in names.items():
            if field.place == "set" and field.attr not in styles.THEMED_KEYS and field.attr not in m3e.SETTINGS_BY_KEY or field.place == "look" and not hasattr(looks.Look, field.attr) \
                    or field.place == "style" and not hasattr(styles.ClassicStyle, field.attr):
                bad.append("%s %s: there is no %s" % (selector, name, field.attr))
    text = '/* mine { */\n@theme "A \\ B" from Spotify;\ntitle { size: 99sp; weight: fat }\nwindow { x: 1; }\n' \
           'cover { radius: 12; /* round: 3; */ colour: red;\n  shadow: off }\nrow { height: 60dp'
    theme = themes.read(text)
    if (theme.base, theme.name) != (styles.DESIGN_SPOTIFY, "A \\ B") or [line for line, _ in theme.notes] != [3, 3, 4, 5, 7] or theme.values != {
            ("title", "size"): 36.0, ("cover", "radius"): 12, ("cover", "shadow"): False, ("row", "height"): 60}:
        bad.append("a broken text: %s %s %s" % (theme.name, theme.values, theme.notes))
    started = time.monotonic()
    for junk in ("a " * 40000, "}" * 70000, "{" * 70000, ";" * 70000, "title {" * 9000, "/*" * 40000, "", "{", "}{", "@theme", '@theme "x" from y;', "a" * 200000, "/*", "title { size", None, "{{{{}}}}", ";;;:::"):
        themes.read(junk).style()
    if time.monotonic() - started > 3.0:
        bad.append("a pasted text holds the player for %.1f s" % (time.monotonic() - started))
    changed = themes.change(text, "cover", "radius", "20dp")
    if changed != text.replace("radius: 12;", "radius: 20dp;"):
        bad.append("one value changed more: %r" % changed)
    for more in (themes.change(text, "title", "weight", "bold"), themes.change("x", "queue", "cover", "40dp"),
                 themes.change(themes.change(text, "cover", "quality", "none"), "cover", "quality", "corner")):
        got = themes.read(more)
        if not {("title", "weight"): True, ("queue", "cover"): 40, ("cover", "quality"): 2}.items() & got.values.items():
            bad.append("a value put in is not read: %r" % more)
    # in use: the settings screens write into the theme, the design keeps its own
    settings = {"player_design": styles.DESIGN_SPOTIFY, "d4_vis_top": False}
    plugin = MagicMock()
    plugin.get_setting = lambda key, fallback=None: settings.get(key, fallback)
    plugin.set_setting = settings.__setitem__
    with tempfile.TemporaryDirectory() as folder, patch.object(themes, "store", lambda plugin: themes.Store(folder)):
        try:
            name = themes.copy_current(plugin, 'My "own"')
            themes.use(plugin, name)
            if styles.theme_get(plugin, "vis_top", True) is not False or styles.active_theme.name != "My own":
                bad.append("the copy is not what was on the screen")
            styles.theme_set(plugin, "cover_radius_dp", 33)
            if styles.theme_get(plugin, "cover_radius_dp") != 33 or not styles.theme_has(plugin, "cover_radius_dp") or "d4_cover_radius_dp" in settings:
                bad.append("a setting changed with a theme on: %s" % settings)
            if themes.store(plugin).load(name).values["cover", "radius"] != 33 or styles.theme_get(plugin, "cover_radius_dp", design=styles.DESIGN_APPLE) != 10:
                bad.append("the theme's file did not take the change, or another design did")
            if not issubclass(styles.style_of(plugin), styles.SpotifyStyle) or styles.style_of(plugin) is styles.SpotifyStyle:
                bad.append("the player is not drawn by the theme")
            settings["player_design"] = styles.DESIGN_APPLE
            themes.sync(plugin)
            if styles.active_theme is not None or settings[themes.CHOSEN] or styles.style_of(plugin) is not styles.AppleMusicStyle:
                bad.append("another design is picked and the theme stays")
            if themes.use(plugin, "99") is not None or themes.store(plugin).load("../x") is not None:
                bad.append("a theme that is not there is in use")
        finally:
            styles.active_theme = None
    return bad


def check_theme_editor():
    """The editor (themes_edit.py) has a name and a control for everything a theme may say, and nothing is in two parts;
    a value put in by it is drawn at once and is the same after the text; own colors are read and laid over the song's."""
    from types import SimpleNamespace
    from sculpt import styles, texts, theme_colors, themes, themes_edit as editor
    bad = []
    blocks = [block for part in editor.PARTS for block in part[3]]
    if sorted(blocks) != sorted(themes.FIELDS):
        bad.append("parts and blocks: %s" % sorted(set(blocks) ^ set(themes.FIELDS)))
    for block, props in themes.FIELDS.items():
        for prop, field in props.items():
            try:
                name = editor.NAMES.get((block, prop)) or editor.NAMES[prop]
                words = editor.words_of(block, prop) if isinstance(field.kind, themes.Words) else []
                step = editor.step_of(field.kind) if isinstance(field.kind, themes.Size) else 1
            except KeyError as e:
                bad.append("%s %s has no name: %s" % (block, prop, e))
                continue
            if name not in texts.EN or len({label for _, label in words}) != len(words) or not step > 0:
                bad.append("%s %s: %s %s" % (block, prop, name, words))
    for design in styles.STYLES:  # every value that a control can give goes into the text and back
        theme = themes.of_design(design, "T")
        for part in editor.PARTS:
            for block, prop, field in editor.fields_of(part[0], design):
                kind = field.kind
                for value in ([kind.low, kind.high] if isinstance(kind, themes.Size) else [True, False] if isinstance(kind, themes.Switch)
                              else [("volume", "queue", "more") if design == styles.DESIGN_M3E else ("volume", "queue")] if isinstance(kind, themes.Row)
                              else [styles.STYLES[design].blocks[::-1], styles.BLOCKS] if isinstance(kind, themes.Blocks)
                              else [0xFF12AB9F, None] if isinstance(kind, themes.Color) else list(kind.values.values())):
                    value = int(value) if getattr(kind, "whole", False) else value
                    theme.put(block, prop, value)
                    again = themes.read(theme.text)
                    if again.values != theme.values or again.notes:
                        bad.append("%s %s = %r is lost in the text: %s" % (block, prop, value, again.notes))
                    drawn = theme.style()
                    if field.place in ("style", "look") and getattr(drawn if field.place == "style" else drawn.look, field.attr) != value:
                        bad.append("%s %s = %r is not drawn" % (block, prop, value))
    theme = themes.read('@theme "A" from apple; colors { accent: #F0A; background: #101014; text: #zz; own: off }\ncolors-from { tabs: telegram }')
    if theme.colors() != {"accent": 0xFFFF00AA, "background": 0xFF101014} or [line for line, _ in theme.notes] != [1] \
            or theme.setting("cover_col_tabs", True) is not False or theme.setting("cover_colors_custom") is not True:
        bad.append("own colors: %s %s" % (theme.colors(), theme.notes))
    plain = SimpleNamespace(accent=1)
    if theme_colors.dress(plain) is not plain:
        bad.append("colors are changed with no theme in use")
    theme.put_setting("cover_colors_custom", False)
    if theme.setting("cover_colors_custom") or theme.setting("cover_col_tabs", None) is not None:
        bad.append("the areas' own sources stay when they are turned off")
    return bad


def check_material_player():
    """The real player style, including the extra measure and placement passes."""
    bad = []
    def measure(view, width, height):
        view.mw, view.mh = int(width), int(height)

    def put(view, x, y):
        view.layout(x, y, x + view.mw, y + view.mh)

    for w, h in ((320, 568), (392, 844), (640, 360), (844, 392)):
        lying = w > h
        for fold in (True, False):
            for remote in (True, False):
                for align in (m3e.ALIGN_LEFT, m3e.ALIGN_CENTER):
                    p = page(styles.DESIGN_M3E, w, h, fold, remote, lying, m3e_title_align=align)
                    if not lying:
                        # A long source label may initially occupy the entire client header.
                        for line in (p.headerTitle, p.headerSubtitle):
                            measure(line, w * D, 18 * D)
                            put(line, 0, 32 * D)
                        p.style.measure_page(measure)
                        p.style.measure_extras(measure)
                        p.style.place_page(put)
                    spots = shown(p)
                    label = "%dx%d fold=%s remote=%s align=%s" % (w, h, fold, remote, align)
                    if ("remote_button" in spots) != remote:
                        bad.append(label + " incorrect remote visibility")
                    for name in ("collapseButton", "m3e_top_right_btn", "lyricsButton", "remote_button"):
                        if name == "remote_button" and not remote:
                            continue
                        x, y, r, b = spots[name]
                        if r - x != 48 * D or b - y != 48 * D:
                            bad.append(label + " small target " + name)
                    flip = lying and not fold
                    if (p.collapseButton.l > p.m3e_top_right_btn.l) != flip:
                        bad.append(label + " collapse on wrong side")
                    if lying and (p.headerTitle.vis == 0 or p.headerSubtitle.vis == 0):
                        bad.append(label + " header still visible")
                    if not lying:
                        limit = (p.remote_button if remote else p.m3e_top_right_btn).l
                        for line in (p.headerTitle, p.headerSubtitle):
                            if line.l < p.collapseButton.r or line.r > limit or line.r <= line.l:
                                bad.append(label + " header overlaps actions")
                    if p.lyricsButton.l - max(p.titleView.r, p.artistView.r) < 4 * D:
                        bad.append(label + " text reaches lyrics")
                    if align == m3e.ALIGN_CENTER and p.titleView.l + p.titleView.r != sum(p.style.edges()[:2]):
                        bad.append(label + " unbalanced title")
                    if p.controlsView.l != p.seekBar.l or p.controlsView.r != p.seekBar.r:
                        bad.append(label + " inconsistent page margins")
    return bad


def check_material_contrast():
    """The lyrics progress and settings sliders put primary right next to surface_highest."""
    from sculpt import theme_colors
    bad = []
    ramp = ("surface", "surface_low", "surface_mid", "surface_high", "surface_highest")
    pairs = [(fg, bg, ratio) for fg, ratio in (("primary", 3), ("on_surface", 4.5), ("on_surface_var", 4.5))
             for bg in ramp]
    pairs += [("on_" + bg, bg, 4.5) for bg in ("primary", "primary_container", "secondary_container")]
    pairs.append(("on_primary_container_var", "primary_container", 4.5))
    samples = [(0x303030, 0x888888), (0x595959, 0xf8f8f8), (0x7663ad, 0x5d72d1),
               (0xfffcfa, 0xf3bf99), (0x000000, 0xffffff), (0xffffff, 0x000000), (0xe0e0e0, 0x404040)]
    with patch.object(theme_colors, "palette", return_value=None):
        for bg, accent in samples:
            pal = m3e.tonal_palette(dict(background=bg, accent=accent))
            for fg, surface, required in pairs:
                ratio = m3e.contrast_ratio(pal[fg], pal[surface])
                if ratio < required:
                    bad.append("%06x/%06x: %s on %s %.4f < %s" % (bg, accent, fg, surface, ratio, required))
    return bad


def check_queue_header():
    from sculpt import queue_ui
    bad = []
    for density in (0.75, 1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 2.625, 2.75, 3, 3.25, 3.5, 4):
        def dp(value):
            return int(value * density + 0.5)

        ideal = dp(48), dp(2), dp(8)
        buttons = 5 * dp(48)
        row = buttons + 4 * dp(2) + 2 * dp(8)
        for width in range(row + 2):
            got = queue_ui._header_metrics(width, dp)
            side, gap, edge = got
            if not width or width >= row:
                ok = got == ideal
            else:
                ok = (all(type(v) is int and v >= 0 for v in got) and 5 * side + 4 * gap + 2 * edge <= width
                      and side == min(dp(48), width // 5) and gap <= dp(2) and edge <= dp(8)
                      and (edge == 0 or gap == dp(2)))
            if not ok:
                bad.append("header %s at %s px, density %s" % (got, width, density))
                break

    class Container(FakeView):
        def addView(self, child, params):
            child.setLayoutParams(params)
            super().addView(child)

    screen = queue_ui.QueueScreen.__new__(queue_ui.QueueScreen)
    screen._m3e_header_mode = None
    screen._m3e_morph_attached = False
    for name in ("head bar search_icon search_clear search search_row collapse m3e_spacer play_button sort_button "
                 "more_button close m3e_title_box picker picker_text chevron holder order_row counts_box "
                 "position_text length_text").split():
        setattr(screen, name, Container())
    for material, pills in ((True, False), (False, True), (True, False), (False, False)):
        screen.look = types.SimpleNamespace(queue_order_pills=pills)
        screen._sync_m3e_header(material)
        sizes = screen.search_icon.lp.width, screen.search_clear.lp.width, screen.picker.lp.height
        expected = (22, 48, 48) if material else (32, 36, 48 if pills else 56)
        if sizes != tuple(queue_ui._dp(v) for v in expected):
            bad.append("queue header mode %s kept wrong sizes %s" % (screen._m3e_header_mode, sizes))
        if material:
            for width in (220, 240, 320):
                screen._fit_header(queue_ui._dp(width))
                if any(v.lp.width != queue_ui._dp(min(48, width // 5)) for v in screen.head.children if v is not screen.m3e_spacer):
                    bad.append("queue buttons did not adapt to %s dp" % width)
    return bad


def check_material_controls():
    from sculpt import ext_ui, library_ui, looks, mini_player
    bad = []
    owner = types.SimpleNamespace(context=None, colors=COLORS)
    on_change = []
    with patch.object(ext_ui, "sculpt_method", return_value=None), patch.object(m3e, "sculpt_method", return_value=None):
        for rtl in (False, True):
            with patch.object(FakeView, "getLayoutDirection", return_value=int(rtl)):
                track, flip = ext_ui.make_m3e_switch(owner, False, on_change.append, "Switch")
                thumb = track.getChildAt(0)
                off, on = (24, 4) if rtl else (4, 24)
                if thumb.tx != D * off:
                    bad.append("wrong initial switch position")
                flip.onClick(track)
                if not ext_ui.is_switch_checked(track) or thumb.tx != D * on:
                    bad.append("switch tap did not move the thumb")
                ext_ui.set_switch_checked(track, False, animate=False)
                if ext_ui.is_switch_checked(track) or thumb.tx != D * off:
                    bad.append("cannot reset switch")
                ext_ui.release_m3e_switch(track)
        if on_change != [True, True]:
            bad.append("switch action called by programmatic change")
        tile = FakeView()
        holder = {"frame": tile, "image": FakeView()}
        for compact, side in ((True, 44), (False, 52)):
            library_ui._m3e_art(holder, looks.ExpressiveLook, compact)
            if tile.lp.width != D * side or tile.lp.height != D * side:
                bad.append("recycled row kept the old cover size")
        finished = []
        m3e.move(tile, y=24, alpha=0, done=library_ui.Run(lambda: finished.append(True)))
        if tile.ty != 24 or tile.alpha != 0 or finished != [True]:
            bad.append("motion without a DEX did not finish")
    mini = mini_player.MiniPlayer.__new__(mini_player.MiniPlayer)
    mini.slider, mini.runs, mini._m3e_active, mini.disposed = FakeView(), [], True, False
    mini.plugin = types.SimpleNamespace(power=types.SimpleNamespace(cut_motion=False))
    mini.root, mini.card, mini.m3e_ring_wrap = FakeView(), FakeView(), FakeView()
    mini.shown, mini.readied, mini.offset = True, False, 20
    mini._hide_m3e_glass = mini._sync_m3e_glass = lambda: None
    with patch.object(m3e, "sculpt_method", return_value=None):
        for keyboard, immersive in ((True, False), (False, True), (False, False)):
            mini.immersive_hidden = immersive
            mini.keyboard_changed(keyboard)
            visible = not (keyboard or immersive)
            if (mini.root.vis == 0) != visible or mini.card.enabled != visible or mini.m3e_ring_wrap.enabled != visible:
                bad.append("keyboard left the mini player or its controls in the wrong state")
    method = FakeMethod()
    with patch.object(mini_player, "sculpt_method", return_value=method) as find:
        mini.slide(60, 0, 180, 0, None, speed=-150)
        if find.call_args.args != ("sculpt.Slide", "spring") or method.calls[-1][1][5].floatValue() != -150 or mini.runs:
            bad.append("swipe return lost speed or retained a callback")
        mini._m3e_active = False
        mini.slide(60, 0, 180, 0, None)
        if find.call_args.args != ("sculpt.Slide", "run"):
            bad.append("other designs got the M3E swipe")
    return bad


def check_material_theme():
    """Material 3's own settings in a theme that grows from it (P-262): the copy takes them as chosen, the theme's word holds
    over the settings, a change goes into the theme and not into the design, a theme without the word leaves it to them."""
    import tempfile
    from sculpt import themes, themes_edit as editor
    bad = []
    said = {field.attr for names in themes.FIELDS.values() for field in names.values()}
    missing = [key for key in m3e.SETTINGS_BY_KEY if m3e.COMMON.get(key, (key,))[0] not in said and key != "m3e_cover_scale"]  # pause-size
    if missing:
        bad.append("a theme has no word for %s" % missing)
    chosen = {"m3e_cover_style": m3e.COVER_SINGLE, "m3e_cover_radius": 20, "m3e_quality_pill": False, "m3e_lyrics_align": m3e.ALIGN_CENTER,
              "m3e_play_shape": m3e.PLAY_COOKIE, "m3e_dock_compact": True, "m3e_immersive_delay": 7}
    settings = dict(chosen, player_design=styles.DESIGN_M3E)
    plugin = MagicMock()
    plugin.get_setting = lambda key, fallback=None: settings.get(key, fallback)
    plugin.set_setting = settings.__setitem__

    def want(what, got, right):
        if got != right:
            bad.append("%s: %r, not %r" % (what, got, right))

    with tempfile.TemporaryDirectory() as folder, patch.object(themes, "store", lambda plugin: themes.Store(folder)):
        try:
            name = themes.copy_current(plugin, "M")
            settings.update({key: spec["default"] for key, spec in m3e.SETTINGS_BY_KEY.items()})
            before = dict(settings)
            theme = themes.use(plugin, name)
            want("the copy's notes", theme.notes, [])
            for key, value in chosen.items():
                want("the copy, " + key, m3e.get(plugin, key), value)
            want("the cover's corners", styles.theme_get(plugin, "cover_radius_dp"), 20)
            for spec in m3e.SETTINGS:  # every value goes into the theme's text and comes back
                key = spec["key"]
                for value in ((False, True) if spec["kind"] == "bool" else range(spec["count"]) if spec["kind"] == "choice" else (spec["min"], spec["max"])):
                    m3e.put(plugin, key, value)
                    want(key, m3e.get(plugin, key), value)
                    styles.active_theme = themes.store(plugin).load(name)
                    want(key + " from the file", m3e.get(plugin, key), value)
            kept = {key: value for key, value in settings.items() if key.startswith("m3e_")}
            want("the design's own settings", kept, {key: value for key, value in before.items() if key.startswith("m3e_")})
            styles.active_theme = themes.read('@theme "Old" from material; title { size: 20sp }')
            settings["m3e_cover_style"], settings["m3e_cover_radius"] = m3e.COVER_SINGLE, 16
            want("a theme without the word", (m3e.get(plugin, "m3e_cover_style"), m3e.get(plugin, "m3e_cover_radius")), (m3e.COVER_SINGLE, 16))
            want("what its controls show", (editor.value_now(plugin, styles.active_theme, "cover", "carousel"),
                                            editor.value_now(plugin, styles.active_theme, "cover", "radius")), (False, 16))
            styles.active_theme = themes.read('@theme "Other" from apple; cover { radius: 5 }')
            settings["m3e_dock_compact"] = settings["m3e_cover_glow"] = True
            want("a theme of another design", [m3e.get(plugin, key) for key in ("m3e_cover_radius", "m3e_dock_compact", "m3e_cover_glow")],
                 [5, False, False])  # its own word, else as Material 3 comes: not what was chosen for the design itself
        finally:
            styles.active_theme = None
    return bad


def check_carousel():
    """The covers beside the big one (P-243) are there when a theme of any design says so, and in Material 3 as it is chosen;
    the big cover gives them room, stays in the middle and stays where it was; without them nothing moves."""
    from sculpt import player as player_module, themes
    bad = []
    for design in styles.STYLES:
        for on in (True, False):
            theme = themes.of_design(design, "T")
            theme.put("cover", "carousel", on)
            for width, height, lying in ((360, 780, False), (412, 915, False), (800, 1200, False), (780, 360, True)):
                try:
                    styles.active_theme = theme
                    player = themed_page(theme, width, height, False, True, lying=lying)
                    where = "%s %dx%d %s: " % (themes.BASE_WORDS[design], width, height, on)
                    if player_module.Player._sides(player) is not on:
                        bad.append(where + "the theme's word is not heard")
                    lay = player.plugin.layout_fields.store
                    was = lay["coverLeft"], lay["coverTop"], lay["coverSize"]
                    if not on:
                        continue
                    shrink = player_module.Player._apply_m3e_carousel_geometry(player)
                finally:
                    styles.active_theme = None
                left, top, size = lay["coverLeft"], lay["coverTop"], lay["coverSize"]
                span = (0, width * D) if not lying else (lay["stageLeft"], lay["stageLeft"] + lay["stageWidth"])
                beside = min(left - span[0], span[1] - left - size)
                if beside < 32 * D or abs((left - span[0]) - (span[1] - left - size)) > 2:
                    bad.append(where + "%d dp beside the cover" % (beside // D))
                if size > was[2] + 1 or top < was[1] - 1 or top + size > was[1] + was[2] + 1 or not 0.3 < shrink <= 1.0 or size < 90 * D:
                    bad.append(where + "the cover went from %s to %s" % (was, (left, top, size)))
        if player_module.Player._sides(page(design, 412, 915, False, True)) is not (design == styles.DESIGN_M3E):
            bad.append("%s: the design as it is" % styles.STYLES[design].__name__)
    return bad


def check_part_settings():
    """The player's settings in the theme editor (part_settings.py) are those of the settings' screens: the same names,
    choices and values unless chosen; the editor draws every part of every design; "undo" takes a change of them back."""
    import contextlib
    from sculpt import kit, lyrics_next, part_settings, settings_ui, texts, themes, themes_edit as editor
    bad, seen = [], {}
    config = MagicMock()
    config.getLyricsProgress.return_value = 1
    settings = {"dev_mode": True, "player_design": styles.DESIGN_SPOTIFY}
    plugin = MagicMock()
    plugin.get_setting = lambda key, fallback=None: settings.get(key, fallback)
    plugin.set_setting = settings.__setitem__
    plugin.report = lambda where, e: bad.append("%s: %s" % (where, "".join(traceback.format_exception(e))))

    def record(screen):
        """What a settings screen shows: key -> (name, the value unless chosen, labels, values)."""
        def toggle(self, key, title, hint, default=True):
            seen[key] = title, default, None, None

        def choice(self, key, title, labels, default, values=None, **more):
            seen[key] = title, default, list(labels), list(values) if values is not None else list(range(len(labels)))

        def native(self, getter, setter, title, hint, event, **more):
            seen[getter[3:]] = title, event, None, None
        quiet = lambda self, *a, **more: MagicMock()  # noqa: E731
        made = type("Recorded", (screen,), {"toggle": toggle, "choice": choice, "native": native, "note": quiet, "section": quiet,
                                            "item_row": lambda self, *a, **more: (MagicMock(),) * 3, "switch": quiet, "linked": quiet,
                                            "clear_body": quiet, "spotify": quiet, "click": quiet, "icon_button": quiet})
        one = object.__new__(made)
        one.plugin, one.owner, one.look, one.body, one.sliders = plugin, MagicMock(), MagicMock(), MagicMock(), []
        one.show()

    def slider(screen, container, title, low, high, step, value, label, done, live=None, link=None):
        seen[link] = title, value, [low, high, step], None

    with patch.object(settings_ui, "_segment_m3e_body", lambda screen: None), patch.object(kit, "slider_row", slider), \
            patch.object(settings_ui.devmode, "is_on", lambda plugin: True):
        for screen in (settings_ui.LookScreen, settings_ui.CoverScreen, settings_ui.VisScreen, settings_ui.CanvasScreen, settings_ui.LyricsScreen,
                       settings_ui.MiniScreen, settings_ui.DockScreen):
            record(screen)
    own = {"mini_player", lyrics_next.AHEAD_KEY, "lyrics_progress"}  # rows these screens make by hand
    themed = {field.attr for names in themes.FIELDS.values() for field in names.values()}
    parts = {part[0] for part in editor.PARTS}
    for part, groups in part_settings._rows().items():
        if part not in parts:
            bad.append("there is no part %s" % part)
        for name, rows in groups:
            for row in rows:
                if row.key in themed or row.key in styles.THEMED_KEYS:
                    bad.append("%s is the theme's already" % row.key)
                labels = list(getattr(row, "labels", ()))
                for words in [name, row.title, row.hint] + labels:
                    if words and words not in texts.EN and not words.startswith("Через "):
                        bad.append("not translated: %s" % words)
                if row.key in own:
                    continue
                if row.key not in seen:
                    bad.append("no settings screen has %s" % row.key)
                    continue
                title, born, choices, values = seen[row.key]
                mine = (row.title, row.event if isinstance(row, part_settings.Client) else row.read(plugin),
                        [row.low, row.high, row.step] if isinstance(row, part_settings.Slide) else labels or None,
                        list(row.values) if isinstance(row, part_settings.Pick) else None)
                if mine != (title, born, choices, values):
                    bad.append("%s: %s, in the settings %s" % (row.key, mine, (title, born, choices, values)))

    # the editor itself: every part of every design, and a change with its way back
    player = MagicMock()
    player.plugin = plugin
    owner = MagicMock()
    owner.plugin, owner.player = plugin, player
    owner.color = lambda role: -1
    owner.text_view = lambda *a: FakeView()
    owner.colors = types.SimpleNamespace(**COLORS)
    store = MagicMock()
    with contextlib.ExitStack() as more:
        more.enter_context(patch.object(themes, "store", lambda plugin: store))
        more.enter_context(patch.object(part_settings, "jclass", lambda name: config))
        more.enter_context(patch.object(m3e, "apply_java", lambda *a, **k: True))
        try:
            for design in styles.STYLES:
                settings["player_design"] = design
                styles.active_theme = themes.of_design(design, "T")
                owner.look = styles.STYLES[design].look
                window = editor.ThemeEditor(player)
                window.dialog, window.paint, window.place_soon, window.fill_page = MagicMock(), lambda: None, lambda ms: None, lambda: None
                drawn = []
                screen = editor.EditorScreen(owner, window)
                window.screen = screen
                for name in ("add", "add_own_row"):
                    kept = getattr(screen, name)
                    setattr(screen, name, lambda *a, kept=kept: (drawn.append(a), kept(*a)))
                for part in editor.PARTS:
                    drawn.clear()
                    window.part = part[0]
                    screen.show_look()
                    if not drawn and editor.fields_of(part[0], design):
                        bad.append("%s %s: nothing is shown" % (themes.BASE_WORDS[design], part[0]))
                    for _, rows in part_settings.groups_of(plugin, part[0]):
                        for row in rows:
                            was = row.read(plugin)
                            other = next(v for v in row.values if v != was) if isinstance(row, part_settings.Pick) else \
                                row.low if isinstance(row, part_settings.Slide) else not was
                            if isinstance(row, (part_settings.Client, part_settings.LineFill)):
                                continue  # the client's own: only a mock is behind them here
                            window.set_own(row, other)
                            if row.read(plugin) != other or len(window.history) != 1:
                                bad.append("%s: a change is not kept: %r, not %r, %d steps" % (row.key, row.read(plugin), other, len(window.history)))
                            window.undo()
                            if row.read(plugin) != was or window.history:
                                bad.append("%s: undo leaves %r, was %r" % (row.key, row.read(plugin), was))
                # a change of the theme between two of the player's: each step back takes its own
                text, tap = styles.active_theme.text, part_settings.groups_of(plugin, "cover")[0][1][0]
                window.set_own(tap, 3)
                window.done("title", "size", 30.0)
                window.set_own(tap, 2)
                steps = []
                for _ in range(3):
                    window.undo()
                    steps.append((tap.read(plugin), styles.active_theme.text == text))
                if steps != [(3, False), (3, True), (1, True)]:
                    bad.append("the steps back: %s" % steps)
                screen.dispose()
        finally:
            styles.active_theme = None
    return bad


def themed_page(theme, *args, **settings):
    with patch.dict(styles.STYLES, {theme.base: theme.style()}):
        return page(theme.base, *args, **settings)


PAGE_VIEWS = ("titleView", "artistView", "like", "add", "speedButton", "seekBar", "timeView", "durationView", "controlsView",
              "shuffleButton", "repeatButton", "lyricsButton")


def pieces_clear(bad, where, player, width, height, when):
    """Nothing a finger or an eye finds on the page stands over another, or off the page."""
    pieces = {name: getattr(player, name) for name in shown(player)}
    pieces.update({name: getattr(player, name, None) for name in ("volume_line", "mornye_handle", "titleView", "seekBar", "controlsView")})
    pieces.update({"the word " + name: view for name, view in (getattr(player, "text_tabs", None) or {}).items()})
    pieces.update({"the name of " + name: view for name, view in (getattr(player, "tool_labels", None) or {}).items()})
    spots = []
    for name, view in pieces.items():
        if view is not None and view.getVisibility() == 0 and view.getAlpha() > 0.05 and min(view.getWidth(), view.getHeight()) > 0 and view.getRight() > 0:
            left, top, right, bottom = view.getLeft() + view.tx, view.getTop() + view.ty, view.getRight() + view.tx, view.getBottom() + view.ty
            if name == "controlsView":  # the client's box is from edge to edge: play and the skips are in the middle of it
                middle, half = (left + right) / 2, min((right - left) / 2, 120 * D)
                left, right = middle - half, middle + half
            elif name == "seekBar":
                top, bottom = top + 38 * D, bottom - 10 * D  # its line, with the room its thumb needs
            spots.append((name, (left, top, right, bottom)))
    for i, (one, a) in enumerate(spots):
        if one in BUTTONS and (a[0] < 0 or a[1] < 0 or a[2] > width * D or a[3] > height * D):
            bad.append(where + "%s: %s off the page" % (when, one))
        for other, b in spots[i + 1:]:
            if "titleView" in (one, other) and {one, other} & set(BUTTONS):
                continue  # its box is wider than its words
            if one.startswith("the name of ") and other.startswith("the name of ") and not player.style.own_row():
                continue  # so are Succubus's own names' boxes
            slack = 9 * D if "the name of " in one + other else D  # an icon's box is larger than the icon
            if min(a[2], b[2]) - max(a[0], b[0]) > D and min(a[3], b[3]) - max(a[1], b[1]) > slack:
                bad.append(where + "%s: %s over %s" % (when, one, other))


def blocks_stand(bad, theme, width, height, fold, remote=True, said=""):
    """The page of a theme: each block where the order says, no button, word or name over another, with the lyrics open too."""
    from sculpt import themes
    player = themed_page(theme, width, height, fold, remote)
    style, lay = player.style, player.plugin.layout_fields.store
    order, where = style.order(), "%s %dx%d fold=%s remote=%s %s%s: " % (
        themes.BASE_WORDS[theme.base], width, height, fold, remote, said, " ".join(style.order()))
    cover = lay["coverTop"], lay["coverTop"] + lay["coverSize"]
    spans = [cover if name == "cover" else style.span(name) for name in order]
    for i, (one, two) in enumerate(zip(spans, spans[1:])):
        if one[1] > two[0] + D:
            bad.append(where + "%s runs into %s by %d dp" % (order[i], order[i + 1], (one[1] - two[0]) // D))
    if spans[0][0] < lay["contentTop"] + 56 * D or spans[-1][1] > player.page_floor:
        bad.append(where + "the blocks leave the page: %s" % spans)
    if lay["coverSize"] < 95 * D:
        bad.append(where + "the cover is %d dp" % (lay["coverSize"] // D))

    touch = functools.partial(pieces_clear, bad, where, player, width, height)
    touch("cover")
    lost = [name for name in (styles.TOOLS[word][0] for word in style.row_words()) if "tools" in order and style.own_row() and name not in shown(player)]
    if lost:
        bad.append(where + "the row has no %s" % lost)
    hidden = [name for name in style.ROW + tuple(styles.TOOLS[word][0] for word in style.row) if "tools" not in order and name in shown(player)]
    if hidden:
        bad.append(where + "a hidden row shows %s" % hidden)
    if style.takes("screen"):  # these lyrics have a screen of their own; what the theme took out stays out on the way there and back
        for progress in (0.3, 1.0, 0.3, 0.0):
            player.plugin.sheet_fields.store["modeProgress"] = progress
            style.lyrics_layout(progress)
            tray = getattr(player, "m3e_tray", None)
            if tray is not None and tray.getVisibility() == 0 and style.own_row() and style.plate == "none":
                bad.append(where + "the plates are back with the lyrics %d%% open" % (progress * 100))
        return
    for name in PAGE_VIEWS:
        view = getattr(player, name)
        view.setTranslationY(0.0)
        view.setAlpha(1.0)
    player.plugin.sheet_fields.store["modeProgress"] = 1.0
    style.recenter(1.0)
    style.lyrics_layout(1.0)
    touch("lyrics")
    if style.own_row() and "tools" in order:  # the row goes as a whole or stays as a whole: no name or plate without its button
        seen = {name: view.getVisibility() == 0 and view.getAlpha() > 0.05 for name, view in
                [(name, getattr(player, name)) for name in (styles.TOOLS[word][0] for word in style.row_words()) if name != "lyricsButton"]
                + [("the name of " + name, view) for name, view in (getattr(player, "tool_labels", None) or {}).items() if name in dict(style.names_now())]
                + ([("the plates", player.m3e_tray)] if style.plate != "none" else [])}
        if len(set(seen.values())) > 1:
            bad.append(where + "with the lyrics open a part of the row is left: %s" % seen)
    text = lay["stageTop"], lay["stageBottom"] + style.lyrics_more
    for name in order:
        if name == "cover" or name in style.FADES:
            continue
        top, bottom = style.span(name)
        drop = style.drop(name) * D
        if min(bottom + drop, text[1]) - max(top + drop, text[0]) > D:
            bad.append(where + "the lyrics %s lie on %s %s" % (text, name, (top + drop, bottom + drop)))
    if text[1] - text[0] < 80 * D:
        bad.append(where + "%d dp for the lyrics" % ((text[1] - text[0]) // D))
    back = player.lyricsButton
    if not style.text_tabs_shown() and (back.getWidth() == 0 or back.getAlpha() < 0.9 or back.getVisibility() != 0):
        bad.append(where + "no way back from the lyrics")


def check_blocks():
    """The blocks of the page in any order a theme may give (P-242): each stands where the order says, over nothing, on the
    page; the cover keeps a place; with the lyrics open what stays is clear of them, and there is a way back."""
    import itertools
    from sculpt import themes, themes_edit as editor
    bad = []

    look = functools.partial(blocks_stand, bad)
    for design, style in styles.STYLES.items():
        rest = [name for name in style.blocks if name != "cover"]
        orders = [style.blocks] + list(itertools.permutations(style.blocks))[::7 if len(rest) < 5 else 41]
        for gone in (("tools",), ("volume",), ("words",), ("tools", "volume")):
            orders += [order for order in (tuple(name for name in orders[i] if name not in gone) for i in (0, 3, 8, 12))]
        for i, wanted in enumerate(orders):
            order = styles.whole_order(design, wanted)
            if styles.whole_order(design, order) != order or set(style.KEPT) - set(order):
                bad.append("%s: %s is not whole: %s" % (themes.BASE_WORDS[design], wanted, order))
            theme = themes.of_design(design, "T")
            theme.put("page", "blocks", order)
            if i % 3 == 1:
                theme.put("title", "size", 36.0)
            look(theme, *((360, 780), (412, 915))[i % 2], i % 4 < 2)
        theme = themes.of_design(design, "T")  # gaps as large as they go: they give way to the cover
        for name, field in themes.FIELDS["page"].items():
            if field.attr in themes.GAPS and design not in field.skip:
                theme.put("page", name, field.kind.high)
        look(theme, 360, 780, True)
        lying = themed_page(theme, 915, 412, True, True, lying=True)
        for name in style.ROW:
            if name in shown(page(design, 915, 412, True, True, lying=True)) and name not in shown(lying):
                bad.append("%s lying down: no %s" % (themes.BASE_WORDS[design], name))
        # hidden buttons are in the ⋯
        theme = themes.of_design(design, "T")
        theme.put("page", "blocks", styles.whole_order(design, [name for name in style.blocks if name != "tools"]))
        player = themed_page(theme, 412, 915, True, True)
        there = shown(player)
        for word, key in styles.IN_MENU.items():
            button = styles.TOOLS[word][0]
            if button in shown(page(design, 412, 915, True, True)) and button not in there and key not in player.style.tools_in_menu():
                bad.append("%s without its tools: %s is nowhere" % (themes.BASE_WORDS[design], button))
        if set(editor.BLOCKS) != set(themes.Blocks.NAMES) or not set(style.blocks) <= set(editor.BLOCKS):
            bad.append("the editor's blocks: %s" % sorted(editor.BLOCKS))
    order = styles.STYLES[styles.DESIGN_SUCCUBUS].blocks
    works = [name for name, field in themes.FIELDS["page"].items() if field.attr in themes.GAPS and editor.gap_works(field.attr, order)]
    if works != ["bottom", "cover-gap", "tools-gap", "seek-gap", "play-gap"]:
        bad.append("gaps that do something in Succubus: %s" % works)
    theme = themes.read('@theme "x" from succubus;\npage { blocks: title cover volume title; }\npage { blocks: a b }')
    if theme.values["page", "blocks"] != ("title", "cover", "seek", "play", "volume") or [line for line, _ in theme.notes] != [2, 3]:
        bad.append("a written order: %s %s" % (theme.values, theme.notes))
    return bad


def check_every_detail():
    """Whatever one design has, a theme made from any other may have (P-243): each detail alone and all of them at once stand
    clear of the rest, upright and lying, with the bar and without, and the lyrics open over them. What a theme took out of
    the row is in the ⋯; a theme that says what the design has is the design to the pixel."""
    from sculpt import themes
    bad = []
    rows = (("lyrics",), ("like", "add"), ("shuffle", "like", "lyrics", "repeat", "queue"),
            ("like", "add", "lyrics", "queue", "speed", "volume", "equalizer"), ("volume", "repeat", "shuffle", "speed", "add"))
    details = [{("page", "blocks"): ("cover", "title", "tools", "seek", "play", "volume", "words")},
               {("page", "blocks"): ("cover", "title", "seek", "play", "volume", "tools", "words")},
               {("page", "handle"): True}, {("page", "handle"): False}, {("page", "now-playing"): True}, {("title", "album"): True}, {("title", "album"): False},
               {("title", "more-disc"): True}, {("background", "cover-glow"): True}, {("play", "skips"): "material"}, {("play", "skips"): "big"},
               {("play", "skips"): "plain"}, {("tabs", "bar"): "own"}, {("lyrics", "screen"): "own"},
               {("tabs", "bar"): "material", ("lyrics", "screen"): "material", ("lyrics", "lines"): "material"}]
    details += [{("page", "corner-button"): button} for button in range(5)]
    details += [{("tools", "buttons"): row, ("tools", "names"): bool(i % 2), ("tools", "plate"): plate}
                for i, row in enumerate(rows) for plate in ("none", "pills", "joined")]
    details += [{("page", "blocks"): ("cover", "title", "seek", "play", "volume", "tools"), ("tools", "buttons"): row, ("tools", "plate"): "joined"}
                for row in (("shuffle", "like", "repeat"), ("speed", "equalizer"))]  # neither a word nor a button for the lyrics
    details += [{("tools", "names"): on} for on in (True, False)] + [{("tools", "plate"): plate} for plate in ("none", "pills", "joined")]
    every = {}
    for detail in details[:1] + [{("tools", "buttons"): rows[3], ("tools", "names"): True, ("tools", "plate"): "pills"}, {("page", "corner-button"): 2},
                                 {("title", "album"): True}, {("title", "size"): 36.0}]:
        every.update(detail)
    details += [every, {**every, ("page", "handle"): True}]

    def geometry(player):
        views = [(name, getattr(player, name)) for name in VIEWS]
        views += [(name, getattr(player, name, None)) for name in ("volume_line", "mornye_handle", "m3e_top_right_btn", "m3e_tray")]
        views += sorted((getattr(player, "text_tabs", None) or {}).items()) + sorted((getattr(player, "tool_labels", None) or {}).items())
        return [(name, view.getVisibility(), view.getLeft(), view.getTop(), view.getRight(), view.getBottom()) for name, view in views if view is not None]

    player = page(styles.DESIGN_M3E, 412, 915, True, True)  # from Material 3 straight to a page with the disc under the ⋯
    player.plugin.sheet_fields.store["moreBackground"] = "client's"
    player._m3e_saved_bgs, player.more_disc_on = {"moreButton": "an older disc"}, True
    with patch.object(player.moreButton, "setBackground", create=True) as background:
        player.style.m3e_cleanup()
    if player.more_disc_on or [call.args for call in background.call_args_list] != [("client's",)]:
        bad.append("the ⋯ keeps what Material 3 left: %s %s" % (player.more_disc_on, background.call_args_list))

    theme = themes.of_design(styles.DESIGN_SPOTIFY, "T")  # the heart went into the row: the plus takes its place by the title
    before = themed_page(theme, 412, 915, True, True)
    theme.put("tools", "buttons", ("like", "lyrics"))
    after = themed_page(theme, 412, 915, True, True)
    if after.add.getRight() != before.like.getRight():
        bad.append("a gap by the title where the heart was: %s, not %s" % (after.add.getRight(), before.like.getRight()))

    for design in styles.STYLES:
        word = themes.BASE_WORDS[design]
        for case in ((360, 780, True, True), (412, 915, False, True), (412, 915, True, False)):
            for lying in (False, True):
                size = (case[1], case[0]) if lying else case[:2]
                one, two = (geometry(player) for player in (page(design, *size, *case[2:], lying=lying),
                                                           themed_page(themes.of_design(design, "T"), *size, *case[2:], lying=lying)))
                if one != two:
                    bad.append("%s %s: a copy of the design is not the design: %s" % (word, case, sorted(set(two) ^ set(one))[:4]))
        for index, detail in enumerate(details):
            theme = themes.of_design(design, "T")
            for (block, prop), value in detail.items():
                field = themes.FIELDS[block][prop]
                if design in field.skip:
                    continue
                if isinstance(field.kind, themes.Row):
                    value = styles.whole_row(design, value)
                theme.put(block, prop, value)
            said = ", ".join("%s %s=%s" % (block, prop, value) for (block, prop), value in detail.items()) + " | "
            for width, height, fold, remote in ((360, 780, True, True), (412, 915, False, True), (360, 640, False, False)):
                if (width, height) == (360, 640) and "volume" in theme.style().blocks and "words" in theme.style().blocks:
                    continue  # more than so low a screen has room for
                try:
                    blocks_stand(bad, theme, width, height, fold, remote, said)
                except Exception:
                    bad.append("%s %s: %s" % (word, said, traceback.format_exc()[-700:]))
            lying = themed_page(theme, 915, 412, True, True, lying=True)
            pieces_clear(bad, "%s lying %s" % (word, said), lying, 915, 412, "cover")
            player = themed_page(theme, 412, 915, True, True)
            there, menu = shown(player), player.style.tools_in_menu()
            for tool, key in styles.IN_MENU.items():
                button = styles.TOOLS[tool][0]
                word_there = tool in ("queue", "lyrics") and player.style.text_tabs_shown()
                word_there = word_there or tool == "queue" and player.style.m3e_top_right_action() == 0  # in the corner
                if button in shown(page(design, 412, 915, True, True)) and button not in there and key not in menu and not word_there:
                    bad.append("%s %s: %s is nowhere" % (word, said, tool))
                if button in there and key in menu and not (design == styles.DESIGN_M3E and tool == "lyrics"):
                    bad.append("%s %s: %s is on the page and in the menu" % (word, said, tool))
    return bad


def check_dragged_parts():
    """The theme editor's cards (P-263): every block and every button of the tools' row can be taken in every design, in
    the order they stand in; let go on another place the theme has the new order, one step to undo; what a finger cannot
    take keeps its place."""
    from sculpt import themes, themes_edit as editor
    bad = []
    for whole, names, order, result in ((("a", "b", "c", "d"), ("a", "c", "d"), ("d", "a", "c"), ("d", "b", "a", "c")), (("a", "b"), ("a", "b"), ("b", "a"), ("b", "a"))):
        if editor.moved_in(whole, names, order) != result:
            bad.append("moved in %s: %s" % (whole, editor.moved_in(whole, names, order)))

    def boxed(view, width=None):
        return None if view is None or view.getVisibility() != 0 or not view.getWidth() else \
            tuple(float(v) for v in (view.getLeft(), view.getTop(), view.getRight(), view.getBottom()))

    for design in styles.STYLES:
        word = themes.BASE_WORDS[design]
        for plate in (None, "joined"):
            theme = themes.of_design(design, "T")
            if plate:
                theme.put("tools", "plate", plate)
            player = themed_page(theme, 412, 915, True, True)
            window = editor.ThemeEditor.__new__(editor.ThemeEditor)
            window.player, window.plugin, window.page, window.stage, window.part = player, player.plugin, editor.ON_PLAYER, "stage", "cover"
            window.box = boxed
            window.plugin.morph = types.SimpleNamespace(place=lambda player: (60.0, 200.0, 900.0, 900.0))
            blocks, tools = window.cards()
            if [name for name, _ in blocks] != list(player.style.blocks) or [name for name, _ in tools] != list(player.style.row):
                bad.append("%s %s: what can be dragged: %s | %s" % (word, plate, [n for n, _ in blocks], [n for n, _ in tools]))
                continue
            for some, first in ((blocks, 1), (tools, 0)):
                for (one, a), (other, b) in zip(some, some[1:]):
                    if one != "cover" and b[first] < a[first + 2] - 1:  # the cover's box is made up here
                        bad.append("%s %s: %s lies over %s" % (word, plate, one, other))
            screen = window.screen = MagicMock()
            window.history, window.before, window.marked, window.dragged = [], None, None, (tuple(n for n, _ in blocks), tuple(n for n, _ in tools))
            window.whole, window.place_soon = lambda field=None: None, lambda ms: screen.soon(ms)
            for across, field in ((0, ("page", "blocks")), (1, ("tools", "buttons"))):
                names = window.dragged[across]
                turned = [len(names) - 1] + list(range(len(names) - 1))
                for order, steps in ((list(range(len(names))), 0), (turned, 1)):
                    window.history, before = [], theme.text
                    with patch.object(styles, "active_theme", theme), patch.object(themes, "store", MagicMock()), \
                            patch.object(editor, "sculpt_method", lambda *a: MagicMock(invoke=lambda *b: [across, turned[0]] + order)):
                        window.dropped()
                    got = tuple(theme.values[field])
                    if got != tuple(names[at] for at in order) or len(window.history) != steps or steps and window.history != [before]:
                        bad.append("%s %s: dropped %s: %s, %d steps" % (word, field, order, got, len(window.history)))
            if window.part != "tools":
                bad.append("%s: the part open after a drag: %s" % (word, window.part))
            player.landscape = True
            if window.cards() != ([], []):
                bad.append("%s: dragged while lying" % word)
    return bad


def check_background_redraw():
    """Another design's background is drawn at once: a still page has nobody else to ask for a frame. The same one asks for none."""
    from sculpt import frame
    bad = []
    player = MagicMock(viewer_open=False, panel_hidden=False, landing=False, player_shift=0.0, landscape=False)
    player.backdrop.strength, player.backdrop.failed, player.backdrop.glass = 1.0, False, False
    player.style.cover_shadow = player.style.shade = False
    plugin = MagicMock(player=player)
    plugin.cover_radius_px.return_value, plugin.density.return_value = 8.0, 3.0
    link = frame.FrameLink.__new__(frame.FrameLink)
    link.plugin, link.sent = plugin, None
    link.method = MagicMock()
    for name in ("_push2", "_push_box", "_push_peek", "_push_pane"):
        setattr(link, name, lambda *args: None)
    for kind, shade, asked in ((4, False, 0), (4, False, 0), (1, False, 1), (1, False, 1), (1, True, 2)):
        player.backdrop.kind.return_value, player.style.shade = kind, shade
        link._push(player, False)
        if player.layout.postInvalidate.call_count != asked:
            bad.append("background %s, shade %s: %d redraws, not %d" % (kind, shade, player.layout.postInvalidate.call_count, asked))
    return bad


def check_album_line():
    """The album's line stays empty for a single, whose album is the song's name again."""
    from sculpt.common import album_repeats
    same = (("D.VASTATION! (feat. $CORPIO!)", "D.VASTATION!"), ("Numb", "numb"), ("Song", "Song - Single"), ("Song", "Song (Single)"),
            ("Песня", "Песня - Сингл"), ("Song ft. Other", "Song - EP"), ("!!!", "!!!"))
    other = (("Numb", "Meteora"), ("Numb", ""), ("Numb", None), ("Song 2", "Song"), ("???", "!!!"), (None, "Album"), ("One", "One More Light"))
    return ["%s / %s: taken for a repeat: %s" % (title, album, got) for pairs, want in ((same, True), (other, False))
            for title, album in pairs for got in [album_repeats(title, album)] if got != want]


def check_unread_tags():
    """A song whose tags the client's reader gives up on: the other reader's answer, with the words the file holds; what
    was read stays, and a file nobody can read stays unread (P-238)."""
    from sculpt import hooks, tags
    bad = []

    def info(failed=False, cover="C", title="T", lyrics=None):
        return types.SimpleNamespace(failed=failed, getCover=lambda: cover, getTitle=lambda: title, getLyrics=lambda: lyrics)

    def run(first, other):
        param = types.SimpleNamespace(args=[MagicMock()], result=first)
        param.getResult = lambda: param.result
        param.setResult = lambda value: setattr(param, "result", value)
        made, plugin = [], MagicMock()
        utils = types.SimpleNamespace(set_private_field=lambda o, name, value: setattr(o, name, value))
        with patch.object(hooks, "jclass", lambda name: lambda f: made.append(name) or other), \
                patch.object(tags, "raw_lyrics", lambda path: "words"), patch.dict(sys.modules, {"hook_utils": utils}):
            hooks.TagsHook(plugin, "audioTags").after_hooked_method(param)
        if plugin.report.called:
            bad.append("failed: %s" % (plugin.report.call_args,))
        return param.result, made

    if run("read", info()) != ("read", []):
        bad.append("tags that were read are read again")
    other = info()
    if run(None, other)[0] is not other or getattr(other, "lyrics", None) != "words":
        bad.append("the other reader's answer is not taken, or has no words")
    other = info(lyrics="own")
    if run(None, other)[0] is not other or hasattr(other, "lyrics"):
        bad.append("words that were read are replaced")
    if run(None, info(cover=None))[0] is None:
        bad.append("a song with a title and no cover is dropped")
    if run(None, info(failed=True))[0] is not None or run(None, info(cover=None, title=None))[0] is not None:
        bad.append("a file nobody can read has an answer")
    return bad


def check_session_page():
    """The page of a service's check: the grant it gives through its channel, or shows as a link, ends the check once; a
    link of another check, and a clipboard with something else in it, end nothing (mornye_search, P-249)."""
    import importlib
    import json
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modules", "mornye_search")
    package = types.ModuleType("mornye_page")
    package.__path__ = [folder]
    sys.modules["mornye_page"] = package
    bad, done, told, clip = [], [], [], [""]
    try:
        importlib.import_module("mornye_page.player")._root["name"] = "sculpt"
        page = importlib.import_module("mornye_page.verify")
        pending = {"auth_url": "https://api.host/v2/challenge?id=1", "callback": "mornye://session-grant?state=S1", "state": "S1"}
        link = "mornye://session-grant?cb_version=v2grant&state=%s&grant=%s"

        def made():
            del done[:]
            one = page.Verification(MagicMock(), "deezer", pending, done.append)
            one.toast = lambda activity, text: told.append(text)
            one.view, one.handler, one.heard = MagicMock(), MagicMock(), object()
            return one

        one = made()
        one.view.getUrl.return_value = "https://api.host/v2/challenge?id=1"
        one.tick()
        one.view.getUrl.return_value = "https://elsewhere.host/"
        one.tick()
        if one.view.evaluateJavascript.call_count != 1 or one.handler.postDelayed.call_count != 2:
            bad.append("listens %d times in %d ticks" % (one.view.evaluateJavascript.call_count, one.handler.postDelayed.call_count))
        for value in (None, "null", '""', "broken", json.dumps(link % ("S2", "gr_other")), json.dumps(link % ("S1", "gr_1")), json.dumps(link % ("S1", "gr_1"))):
            one.answered(value)
        if done != ["gr_1"]:
            bad.append("through the channel: %r" % done)
        activity = MagicMock()
        activity.getSystemService.return_value.getPrimaryClip.return_value.getItemCount.return_value = 1
        activity.getSystemService.return_value.getPrimaryClip.return_value.getItemAt.return_value.coerceToText = lambda _: clip[0]
        launch, page.jclass = page.jclass, lambda name: types.SimpleNamespace(instance=activity)
        try:
            one = made()
            for clip[0] in ("hello", link % ("S2", "gr_other"), " " + link % ("S1", "gr_2") + "\n"):
                one.paste()
        finally:
            page.jclass = launch
        if done != ["gr_2"] or len(told) != 2 or told[0] == told[1]:
            bad.append("pasted: %r, told %r" % (done, told))
    finally:
        for name in [n for n in sys.modules if n.startswith("mornye_page")]:
            sys.modules.pop(name)
    return bad


def mornye_part(package, name):
    """A file of the module's engine under a package name of its own; the caller drops it from sys.modules."""
    import importlib
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modules", "mornye_search")
    for path, folder in ((package, root), (package + ".ext", os.path.join(root, "ext"))):
        if path not in sys.modules:
            sys.modules[path] = types.ModuleType(path)
            sys.modules[path].__path__ = [folder]
    importlib.import_module(package + ".player")._root["name"] = "sculpt"
    sys.modules[package + ".ext.platform_android"] = types.SimpleNamespace(PLATFORM=MagicMock())
    return importlib.import_module("%s.ext.%s" % (package, name))


def check_extension_jobs():
    """Ten extensions stay loaded: the page alone waits on the bridge and gets a worker's start before its job, a
    worker holds no request of its own, and a retired one is started anew (mornye_search, P-250)."""
    bad, seen = [], []
    try:
        runtime = mornye_part("mornye_jobs", "ext_runtime")
        if "next?" in runtime.WORKER_JS or "nativeFetch" in runtime.WORKER_JS:
            bad.append("a worker waits for its jobs on a request of its own")
        rt = runtime.JsRuntime(MagicMock(runtime_settings=lambda ext: {}))
        rt.start = lambda: None

        def page():
            while not rt.closed:
                for command in rt.on_ctl():
                    seen.append((command["op"], command["key"]))
                    if command["op"] == "job":
                        rt.on_result({"id": command["job"]["id"], "v": command["key"]})
        threading.Thread(target=page, daemon=True).start()
        for n in range(10):
            if rt.call("e%d" % n, "main", {"op": "function", "m": "x", "a": []}, 3) != "e%d/main" % n:
                bad.append("extension %d: another one's answer" % n)
        if seen != [(op, "e%d/main" % n) for n in range(10) for op in ("spawn", "job", "job")]:
            bad.append("the page got %s" % seen)
        del seen[:]
        rt.unload("e3")
        rt.call("e3", "main", {"op": "function", "m": "x", "a": []}, 3)
        rt.call("e4", "main", {"op": "function", "m": "x", "a": []}, 3)
        if seen != [("kill", "e3/main"), ("spawn", "e3/main"), ("job", "e3/main"), ("job", "e3/main"), ("job", "e4/main")]:
            bad.append("after a reload the page got %s" % seen)
        rt.closed = True
        rt.ctl.put({"op": "kill", "key": ""})  # lets the page go
    finally:
        for name in [n for n in sys.modules if n.startswith("mornye_jobs")]:
            sys.modules.pop(name)
    return bad


def check_download_again():
    """A download tried again keeps the picked service and quality; once the check it stopped at is passed, that service
    goes first; other services that want a check are passed over (mornye_search, P-250)."""
    import shutil
    import tempfile
    bad, runs, passed, folder = [], [], [], tempfile.mkdtemp()
    ran = threading.Semaphore(0)
    try:
        downloads = mornye_part("mornye_again", "downloads")

        class Planner:
            def __init__(self, *args):
                pass

            def run(self, request, ctx):
                runs.append((request["service"], request["quality"], request.get("skip_checks")))
                return {"success": False, "service": "qobuz", "error_type": "verification_required", "error": "x"}

        manager = MagicMock(root=folder)
        manager.sessions.client.side_effect = lambda manifest, api: MagicMock(status=lambda: {"authenticated": bool(passed)})
        with patch.object(downloads, "DownloadPlanner", Planner), patch.object(downloads, "request_for", lambda m, track, service, quality: {
                "service": service or "own", "quality": quality or "usual", "track_name": "", "artist_name": "", "cover_url": ""}):
            queue = downloads.DownloadQueue(manager, lambda: folder, on_done=lambda item, result: ran.release())
            item = queue.add({"name": "x"}, "tidal", "HI_RES")
            if not ran.acquire(timeout=3):
                bad.append("the download did not start")
            queue.retry(item["id"])
            ran.acquire(timeout=3)
            passed.append(True)
            queue.retry(item["id"])
            ran.acquire(timeout=3)
        if runs != [("tidal", "HI_RES", True), ("tidal", "HI_RES", True), ("qobuz", "HI_RES", True)]:
            bad.append("asked for %s" % runs)
        if any(k in queue.snapshot()[0] for k in ("picked", "asked", "track")):
            bad.append("the list on the screen got %s" % sorted(queue.snapshot()[0]))
    finally:
        for name in [n for n in sys.modules if n.startswith("mornye_again")]:
            sys.modules.pop(name)
        shutil.rmtree(folder, ignore_errors=True)
    return bad


def check_search_ahead():
    """An extension's search: the second one asks for all its addresses at once, a different address goes the usual way,
    and an extension whose addresses never come true is left alone (mornye_search, P-237)."""
    import importlib.util
    import time
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modules", "mornye_search", "ext", "ahead.py")
    spec = importlib.util.spec_from_file_location("mornye_ahead", path)
    ahead = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ahead)
    bad, asked = [], []

    def ask(args):
        asked.append(args[0])
        time.sleep(0.1)
        return {"error": "down"} if "broken" in args[0] else {"body": args[0]}

    def search(store, query, addresses):
        """What an extension does: one address after another; (seconds, the answers)."""
        started, one = time.time(), store.begin(("x", None), query, ask)
        got = []
        for address in addresses:
            args = (address, "GET", None, {"A": "1"}, True, "UA", False)
            got.append((one.answer(args, 5) or ask(args)).get("body"))
        store.end(one)
        return time.time() - started, got

    def addresses(words):
        return ["https://api.host/search/%s?q=%s" % (kind, words) for kind in ("track", "album", "artist", "list")]

    store = ahead.Ahead()
    slow, _ = search(store, "a b", addresses("a%20b"))
    fast, got = search(store, "c & d", addresses("c%20%26%20d"))
    if slow < 0.35 or fast > 0.25 or got != addresses("c%20%26%20d") or len(asked) != 8:
        bad.append("the second search: %.2f s after %.2f s, %d requests, %s" % (fast, slow, len(asked), got))
    _, got = search(store, "e", addresses("e")[:3] + ["https://api.host/other?q=e"])
    if got[3] != "https://api.host/other?q=e":
        bad.append("another address: %s" % got)
    if ahead.template("https://api.host/v1/x?q=y", "api") or ahead.template("https://api.host/song?q=song", "song"):
        bad.append("words that are something else in the address are taken for the query")
    store, count = ahead.Ahead(), []
    for turn in range(6):
        del asked[:]
        search(store, "word%d" % turn, ["https://api.host/s?q=word%d&t=%d" % (turn, turn)])
        count.append(len(asked))
    if count != [1, 2, 2, 1, 1, 1]:
        bad.append("addresses that never come true: %s requests" % count)
    return bad


def check_hitch_names():
    """The load report names Python's garbage collection as such, not by the line it caught the UI thread in (P-229)."""
    import threading
    from sculpt import load_meter
    bad, runs, clock = [], [5], [100.0]
    with patch.object(load_meter.gc, "get_stats", lambda: [{}, {}, {"collections": runs[0]}]), \
            patch.object(load_meter.time, "monotonic", lambda: clock[0]):
        namer = load_meter.Namer(threading.get_ident())
        if "garbage" in namer.call():
            bad.append("no collection ran, yet it is blamed")
        runs[0] += 1
        namer.look()  # the meter's own thread woke up first
        clock[0] += 0.05
        if "garbage" not in namer.call():
            bad.append("the collection is not named")
        clock[0] += 1.0
        if "garbage" in namer.call():
            bad.append("a collection long past is blamed")
    return bad


def check_line():
    """A line of text stays whole in its box with any font, and moves only where it was cut (P-223)."""
    bad = []

    class Label:
        """What Android does with one line: its baseline stands under the font's top, or its ascent without padding."""

        def __init__(self, font, size, bottom=0):
            self.font, self.size, self.spare, self.pad = font, size, True, [0, 0, 0, bottom]

        def getPaint(self): return self
        def getTextSize(self): return self.size
        def getFontMetricsInt(self):
            top, ascent, descent = (int(round(part * self.size)) for part in self.font)
            return types.SimpleNamespace(top=-top, ascent=-ascent, descent=descent)
        def setTextSize(self, unit, size): self.size = size
        def setIncludeFontPadding(self, on): self.spare = on
        def setFallbackLineSpacing(self, on): pass
        def getPaddingLeft(self): return self.pad[0]
        def getPaddingTop(self): return self.pad[1]
        def getPaddingRight(self): return self.pad[2]
        def getPaddingBottom(self): return self.pad[3]
        def setPadding(self, *pad): self.pad = list(pad)
        def ends(self):
            metrics = self.getFontMetricsInt()
            return self.pad[1] - (metrics.top if self.spare else metrics.ascent) + metrics.descent

    fonts = {"usual": (1.056, 0.928, 0.244), "round": (1.2, 0.881, 0.234), "tall": (1.9, 1.3, 0.6)}  # top, ascent, descent
    for name, font in fonts.items():
        for size, slot, bottom in ((60, 84, 0), (69, 84, 0), (48, 84, 3), (42, 66, 0), (63, 66, 0), (33, 42, 0)):
            label = Label(font, size, bottom)
            before = label.ends()
            for _ in range(2):  # the design is put on again: the size first, then this
                label.setTextSize(1, size)
                common.fit_line(label, slot)
                if label.ends() > slot - bottom:
                    bad.append("%s %s in %s: the line ends at %s" % (name, size, slot, label.ends()))
            if before <= slot - bottom and (label.ends() != before or label.size != size):
                bad.append("%s %s in %s: a line that fits moved from %s to %s" % (name, size, slot, before, label.ends()))
            if name != "tall" and size != 63 and label.size != size:
                bad.append("%s %s in %s: smaller letters for nothing" % (name, size, slot))
    return bad


def check_song_menus():
    """The ⋯ of a song: what is done often in sight, the rest behind "More", nothing lost, the way to delete a song of
    the phone in the lists' menus but not in the player's, and a row of the inner page closes the menu (P-224, P-225)."""
    from sculpt import library_ui, preview, sheets, song_info, song_menu, tags
    from sculpt import player as player_module
    bad = []

    class Menu:
        def __init__(self, root=None):
            self.root, self.rows, self.pages, self.closed, self.opened = root or self, [], [], 0, None

        def add(self, icon, text, run): self.rows.append([text, run, None])
        def addView(self, view): self.rows.append([view, None, None])
        def addGap(self): pass
        def getLast(self):
            row = self.rows[-1]
            return types.SimpleNamespace(setRightIcon=lambda icon: None, setColors=lambda *c: row.__setitem__(2, c))
        def makeSwipeback(self):
            self.pages.append(Menu(self))
            return self.pages[-1]
        def openSwipeback(self, page): self.opened = page
        def closeSwipeback(self): self.opened = None
        def dismiss(self): self.closed += 1

    def names(menu): return [row[0] for row in menu.rows]

    often = {
        "library": ["HEAD", "Играть следующей", "В конец очереди", "В плейлист", "Отправить в чат…", "Ещё", "Удалить навсегда"],
        "queue": ["HEAD", "Играть после текущей", "Убрать из этой очереди", "Добавить в очередь", "В плейлист",
                  "Остановиться после этой песни", "Отправить в чат…", "Ещё", "Удалить навсегда"],
        "player": ["HEAD", "Отправить в чат…", "Таймер сна", "Попап-плеер", "Ещё", "Настройки плеера и плагины"],
        "queue, a chat's": ["HEAD", "Играть после текущей", "Убрать из этой очереди", "В медиатеку", "Остановиться после этой песни",
                            "Отправить в чат…", "Ещё"],
        "player, a chat's": ["HEAD", "Сохранить в…", "Показать в чате", "Таймер сна", "Попап-плеер", "Ещё", "Настройки плеера и плагины"],
    }
    rare = {
        "library": ["Информация о песне", "Предпросмотр", "Изменить теги", "Похожие", "Скрыть песню"],
        "queue": ["Информация о песне", "Предпросмотр", "Изменить теги", "Поделиться", "Похожие", "Скрыть песню"],
        "player": ["Информация о песне", "Изменить теги", "Поделиться", "Похожие", "Скрыть песню"],
        "queue, a chat's": ["Информация о песне", "Поделиться", "Похожие"],
        "player, a chat's": ["Информация о песне", "Сохранить в музыку", "Не брать эту песню", "Похожие"],
    }
    asked, questions = [], []

    def confirm(context, title, text, button, action, danger=False, **more):
        questions.append(title if danger else None)
        action()

    for name in often:
        menu = Menu()
        plugin = MagicMock(stop_after=None)
        plugin.sheet_menu = lambda *a: menu
        plugin.music.is_hidden.return_value, plugin.music.by_path = False, {"a": {"path": "a"}}
        plugin.extensions.is_listened.return_value = False
        plugin.queues.entries = [{"kind": "library", "key": "other", "title": "Other"}]
        plugin.playlists.items = [{"id": 1, "name": "Mine"}]
        plugin.sleep_timer.minutes_left.return_value, plugin.sleep_timer.mode = None, ""
        plugin.sleep_timer.at_song_end.return_value, plugin.popup.cover = False, None
        plugin.tg_library.has.return_value, plugin.sources.has.return_value = True, True
        player = MagicMock(plugin=plugin, menu_runs=[])
        player.start_menu = lambda: (lambda action: action)
        player.run_later = lambda action: action
        player.style.menu_tools = ()
        player.add_playlist_item = lambda m, path=None, message=None: player_module.Player.add_playlist_item(player, m, path, message)
        chat = name.endswith("chat's")
        track = {"path": "a", "title": "Song", "artist": "Author", "album": ""}
        row = types.SimpleNamespace(path=None if chat else "a", message=MagicMock(), title="Song", artist="Author", album="", seconds=1)
        row.message.getDialogId.return_value = row.message.getId.return_value = 5
        with patch.object(song_menu.SongMenu, "header", lambda self: "HEAD"), patch.object(tags, "ask_delete", lambda p, paths, say: asked.append(paths)), \
                patch.object(preview, "can_preview", lambda path: path is not None), patch.object(song_menu.SongMenu, "file", lambda self: self.row.path), \
                patch.object(song_info, "SongInfo", MagicMock()), patch.object(sheets, "confirm", confirm):
            if name == "library":
                view = MagicMock(plugin=plugin, player=player, data=plugin.music)
                view.make_menu = lambda anchor: menu
                view.delete_song = lambda t: library_ui.LibraryView.delete_song(view, t)
                view.menu_action = lambda m, action, *a: (m.dismiss(), action(*a))
                library_ui.LibraryView.song_menu(view, None, track)
            elif name.startswith("queue"):
                song_menu.SongMenu(MagicMock(player=player, plugin=plugin, shown_key="shown"), row, None).show()
            else:
                made = object.__new__(song_menu.PlayerSongMenu)
                song_menu.SongMenu.__init__(made, MagicMock(player=player, plugin=plugin), row, None)
                with patch.object(song_menu.PlayerSongMenu, "stock", lambda self, *a: None):
                    made.show()
            more = next((r for r in menu.rows if r[0] == "Ещё"), None)
            if more is not None:
                more[1]()
            page = menu.opened
            if names(menu) != often[name]:
                bad.append("%s: %s" % (name, names(menu)))
            if page is None or names(page) != ["Назад"] + rare[name]:
                bad.append("%s, More: %s" % (name, page and names(page)))
                continue
            page.rows[1][1]()
            if menu.closed != 1:
                bad.append("%s: a row of More does not close the menu" % name)
            if name in ("library", "queue"):
                last = next(r for r in menu.rows if r[0] == "Удалить навсегда")
                last[1]()
                if asked != [["a"]] or last[2] is None or questions != ["Удалить «Song»?"]:
                    bad.append("%s: delete asked %s, in red: %s, questions: %s" % (name, asked, last[2], questions))
                del asked[:], questions[:]
    # Android's answer: a yes has the library look at the phone again, a no does nothing
    plugin, java = MagicMock(), MagicMock()
    java.instance, java.SDK_INT = MagicMock(), 34
    java.return_value.size.return_value = 1
    with patch.object(tags, "jclass", lambda name: java), patch.object(tags, "jarray", lambda kind: list), \
            patch.object(tags, "_ctx", MagicMock()), patch.object(tags, "listen", lambda plugin: True):
        for answer, scans in ((0, 0), (-1, 1)):
            sent = tags.ask_delete(plugin, ["a"], lambda text: bad.append("delete: said %s" % text))
            tags._pending.pop(tags.DELETE_REQUEST)(answer, None)
            if not sent or plugin.music.scan.call_count != scans:
                bad.append("delete answered %s: %s scans" % (answer, plugin.music.scan.call_count))
    if java.instance.startIntentSenderForResult.call_args[0][1] != tags.DELETE_REQUEST:
        bad.append("delete is asked under another number")
    return bad


def lyricfy(name):
    """A file of LyricFy's search, loaded without the module's entry (which wants the phone)."""
    import importlib
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modules", "lyricfy")
    if folder not in sys.path:
        sys.path.append(folder)
    return importlib.import_module("lyricfy_py." + name)


def check_lyrics_search():
    """LyricFy's search (P-252): a text timed for another length waits for one that fits and never beats it, the server
    is asked again while it still looks, the ISRC comes from the song's own tags, wide brackets are backing vocals."""
    search, model, text = lyricfy("search"), lyricfy("model"), lyricfy("text")
    voices, filetags = lyricfy("voices"), lyricfy("filetags")
    bad = []

    def song(kind, length=0.0):
        word = [(1.0, 1.5, 0, 3), (1.5, 2.0, 4, 7)] if kind == "words" else []
        made = model.Song([model.Line(1.0, "one two", word, 3.0)], kind != "plain", title="Song", artist="Artist")
        made.length = length
        return made

    def race(answers, tier=None, server=()):
        """answers: {service: (seconds, song)}. The winner's service, or ask_again's after a text of this tier."""
        said = list(server)

        def service(name):
            def ask(track, *rest):
                import time
                if name == "server" and said:
                    more, found = said.pop(0)
                    rest[1]["more"] = more
                    return found
                time.sleep(answers[name][0])
                return answers[name][1]
            return ask

        services = {name: service(name) for name in answers}
        with patch.object(search, "SERVICES", services), patch.object(search, "OTHER_LENGTH_WAIT", 0.5), \
                patch.object(search, "SERVER_AGAIN", (0.05, 0.05, 0.05)), \
                patch.object(search, "server", services.get("server")):
            one = search.Race(text.Track("Song", "Artist", 200), list(answers), 0.0)
            found = one.run()
            if tier is not None:
                again = one.ask_again(tier)
                return again and (again[0], search._tier(again[1])), len(said)
            return found and found[0]

    for name, answers, winner in (
            ("words of a remix over lines that fit", {"a": (0, song("words", 260)), "b": (0.2, song("lines", 201))}, "b"),
            ("a remix when nobody has better", {"a": (0, song("words", 260)), "b": (0.1, None)}, "a"),
            ("a remix waits for ever", {"a": (0, song("words", 260)), "b": (3, song("words", 200))}, "a"),
            ("plain text over a remix's times", {"a": (0, song("lines", 211)), "b": (0, song("plain"))}, "a"),
            ("a length nobody knows", {"a": (0, song("words")), "b": (0.3, song("words", 200))}, "a")):
        got = race(answers)
        if got != winner:
            bad.append("%s: %s, not %s" % (name, got, winner))
    for name, tier, server, expected in (
            ("the server finds words later", 1, [(True, song("lines")), (True, song("lines")), (False, song("words"))], (("server", 2), 0)),
            ("the server has nothing more", 1, [(True, None), (False, None), (False, song("words"))], (None, 1)),
            ("the server had finished", 1, [(False, song("lines")), (False, song("words"))], (None, 1)),
            ("words are shown already", 2, [(True, song("lines")), (False, song("words"))], (None, 1))):
        got = race({"server": (0, None)}, tier, server)
        if got != expected:
            bad.append("%s: %s, not %s" % (name, got, expected))

    for one, other, same in (("Скриптонит", "Scriptonite", True), ("Макс Корж", "Max Korzh", True), ("Каста", "Basta", False)):
        if (text.artist_match(one, other) >= 0.5) != same:
            bad.append("%s and %s: %s" % (one, other, text.artist_match(one, other)))
    # the code in the tags: believed by the length, or when Deezer names the same one; else passed over
    ttml = {name: model.to_ttml(song("words", length)) for name, length in (("fits", 200.0), ("far", 260.0), ("none", 0.0))}
    for name, tagged, deezer, expected in (("the tags' code fits", "fits", [], "words"), ("another recording's code", "far", [], None),
                                           ("no length, Deezer says the same", "none", ["USUG11904206"], "words"),
                                           ("no length, nobody confirms", "none", [], None),
                                           ("another recording's code, Deezer says the same", "far", ["USUG11904206"], None)):
        answer = lambda url, **k: types.SimpleNamespace(status_code=200 if "USUG" in url else 404, text=ttml[tagged], json=dict)  # noqa: E731
        track = text.Track("Song", "Artist", 200)
        track.isrc = "USUG11904206"
        with patch.object(search, "get", answer), patch.object(search, "_isrcs", lambda t: [{"isrc": i, "title": "Song", "artist": "Artist"} for i in deezer]):
            got = search.binilyrics(track)
        if (got and "words") != expected:
            bad.append("%s: %s" % (name, got))

    kept = model.parse_ttml(model.to_ttml(song("words", 201.5)))
    if abs(kept.length - 201.5) > 0.01 or not kept.words:
        bad.append("the length is lost in the cache: %s" % kept.length)

    class Frame:
        text = ["us-ug1-19-04206"]

    for name, tags, expected in (("MP3", {"TIT2": Frame(), "TSRC": Frame()}, "USUG11904206"),
                                 ("FLAC", {"title": ["x"], "isrc": ["USUG11904206"]}, "USUG11904206"),
                                 ("M4A", {"----:com.apple.iTunes:ISRC": [b"USUG11904206"]}, "USUG11904206"),
                                 ("not a code", {"isrc": ["unknown"]}, ""), ("no tags", None, "")):
        mutagen = MagicMock()
        mutagen.File.return_value.tags = tags
        with patch.dict(sys.modules, {"mutagen": mutagen}):
            got = filetags.isrc_in("song")
        if got != expected:
            bad.append("ISRC in %s: %r" % (name, got))

    line = model.Line(1.0, "你好（世界）", [(1.0, 1.5, 0, 2), (1.5, 2.0, 2, 6)], 3.0)
    made = voices.apply(model.Song([line], True))
    if [(one.text, one.bg) for one in made.lines] != [("你好", False), ("(世界)", True)]:
        bad.append("wide brackets: %s" % [(one.text, one.bg) for one in made.lines])
    return bad


def check_saved_source():
    """P-187: a saved text says which service gave it. One edited anywhere, or without the line, is the listener's own
    and is never replaced; a service's own steps back for a better one LyricFy has, and only then."""
    import importlib
    import tempfile
    from sculpt import lyrics_more, lyrics_save
    model, cache, text = lyricfy("model"), lyricfy("cache"), lyricfy("text")
    bad = []
    plain, lrc = "One\n\nTwo [x2]\nThree", "[00:01.00]One two\n[00:03.00]Three\n"
    words = "[00:01.00]<00:01.00>One <00:02.00>two<00:03.00>\n"
    for name, body, tier in (("plain", plain, 0), ("lines", lrc, 1), ("words", words, 2)):
        saved = lyrics_save.with_source(body, "lrc.red")
        for how, kept, expected in (("as written", saved, ("lrc.red", tier)), ("a tag's line ends", saved.replace("\n", "\r\n") + "\r\n", ("lrc.red", tier)),
                                    ("one letter changed", saved.replace("One", "Ono"), None), ("a line added", saved + "\nmore", None),
                                    ("no mark", body, None), ("the mark over another text", saved.split("\n")[0] + "\nOther", None), ("empty", "", None)):
            got = lyrics_save.source_of(kept)
            if got != expected:
                bad.append("%s, %s: %s, not %s" % (name, how, got, expected))
        shown = model.parse_any(saved, "")
        if shown is None or "Succubus" in shown.plain() or shown.plain() != model.parse_any(body, "").plain():
            bad.append("%s: LyricFy shows the mark" % name)
    if lyrics_save.with_source(lrc, "") != lrc:
        bad.append("a text of nobody knows whom is marked")

    # the tags' text is passed over only when the module says it has a better one
    for name, tags_text, said, expected in (("a better one", lyrics_save.with_source(lrc, "KuGou"), True, True),
                                            ("nothing better", lyrics_save.with_source(lrc, "KuGou"), False, False),
                                            ("edited", lyrics_save.with_source(lrc, "KuGou").replace("One", "Uno"), True, False),
                                            ("the listener's own", lrc, True, False)):
        java = MagicMock()
        java.forMessage.return_value.duration.return_value = 200
        java.getPlayingAudioInfo.return_value.getLyrics.return_value = tags_text
        upgrade = object.__new__(lyrics_more.Upgrade)
        upgrade.forced, upgrade.ready, upgrade.key_of = set(), lambda: True, lambda query: "key"
        upgrade.plugin = MagicMock()
        upgrade.plugin.modules.get = lambda what: {"lyrics_chosen": lambda *a: False, "lyrics_better": lambda *a: said}.get(what)
        param = MagicMock()
        with patch.object(lyrics_more, "jclass", lambda what: java):
            upgrade.skip_tags(param)
        if bool(param.setResult.call_count) != expected:
            bad.append("the tags, %s: %s" % (name, "passed over" if param.setResult.call_count else "shown"))

    # what LyricFy answers, from the head of its cache's file
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.append(root)
    entry = importlib.import_module("modules.lyricfy.succubus")
    track = text.Track("Song", "Artist", 200)
    with tempfile.TemporaryDirectory() as folder:
        for name, kind, length, tier, expected in (("words over lines", "words", 201, 1, True), ("words of a remix", "words", 260, 1, False),
                                                   ("lines over lines", "lines", 200, 1, False), ("lines over plain", "lines", 0, 0, True),
                                                   ("the file has words", "words", 200, 2, False), ("nothing kept", None, 0, 0, False)):
            shelf = cache.Cache(os.path.join(folder, name))
            if kind:
                timed = [(1.0, 1.5, 0, 3), (1.5, 2.0, 4, 7)] if kind == "words" else []
                song = model.Song([model.Line(1.0, "one two", timed, 3.0)], True, title="Song", artist="Artist")
                song.length = float(length)
                shelf.put(track.cache_key, song)
            looked = []
            one = object.__new__(entry.LyricFy)
            one.cache, one.closed, one.setting, one.maybe_upgrade_cache = shelf, False, lambda key: True, lambda *a: looked.append(a)
            got = one.better_than_saved("Song", "Artist", 200, tier)
            for thread in threading.enumerate():
                if thread.name == "lyricfy-saved":
                    thread.join(2)
            if got != expected or bool(looked) != (not expected and tier < 2):
                bad.append("%s: %s, looked for %s" % (name, got, len(looked)))
    return bad


def check_theme_sharing():
    """A theme goes to somebody and comes back the same (P-244): as a file, and in a backup, where the theme in use is
    found again whatever its number is on this phone, and none of the person's own is replaced or doubled."""
    import json
    import shutil
    import tempfile
    import zipfile
    from sculpt import backup, devmode, plugin as plugin_module, styles, themes, themes_ui
    bad = []
    apps = {}
    kept = types.ModuleType("plugin_settings")
    kept.get_all_settings = lambda name: dict(apps.get(name) or {})
    kept.set_all_settings = lambda name, values: apps.__setitem__(name, dict(values))
    plugin = MagicMock()
    plugin.modules = None
    mine = lambda: apps.setdefault(backup.PLUGIN_ID, {})
    plugin.get_setting = lambda key, fallback=None: mine().get(key, fallback)
    plugin.set_setting = lambda key, value: mine().__setitem__(key, value)
    ours = lambda name: themes.of_design(styles.DESIGN_SPOTIFY, name)
    with tempfile.TemporaryDirectory() as root:
        place = [os.path.join(root, "one")]
        copies = []

        def published(temp, name):
            copies.append(os.path.join(root, "%d-%s" % (len(copies), name)))
            shutil.copyfile(temp, copies[-1])
            return {"display_path": name, "uri": None, "path": copies[-1]}

        def phone(name):
            place[0] = os.path.join(root, name)
            os.makedirs(place[0], exist_ok=True)
            apps.clear()
            return themes.Store(os.path.join(place[0], "themes"))

        with patch.dict(sys.modules, {"plugin_settings": kept}), patch.object(themes, "store", lambda plugin: themes.Store(os.path.join(place[0], "themes"))), \
                patch.object(backup, "data_dir", lambda: place[0]), patch.object(backup, "cache_dir", lambda: root), patch.object(backup, "_publish_zip", published):
            store = phone("one")
            theme = ours('Ночь: "1/2"?')
            path = themes.to_file(theme, root)
            back = themes.read_file(path)
            if back is None or back.text != theme.text or os.path.basename(path) != "Ночь 1 2.css":
                bad.append("the file is not the theme: %s" % path)
            if themes.to_file(ours(' .. /'), root) == path or os.path.dirname(themes.to_file(ours("../../x"), root)).count("themes_sent") != 1:
                bad.append("a theme's name leads out of its folder")
            other = os.path.join(root, "site.css")
            for text in ("body { color: red }", "", "/* @theme \"A\" from sculpt; */ a { b: c }"):
                with open(other, "w", encoding="utf-8") as f:
                    f.write(text)
                if themes.read_file(other) is not None:
                    bad.append("another .css is taken for a theme: %r" % text)
            with open(other, "wb") as f:
                f.write(b"\xef\xbb\xbf" + theme.text.replace("\n", "\r\n").encode("utf-8"))
            if themes.read_file(other).text != theme.text:
                bad.append("the way of a Windows editor changed the theme")
            # a tap in a chat: a theme opens its sheet, everything else goes on to the client
            with patch.object(themes_ui, "open_theme_sheet") as sheet:
                tapped = lambda where: plugin_module.SculptPlayerPlugin.ask_theme(plugin, where, MagicMock())
                for on, where, taken in ((False, path, False), (True, path, True)):
                    with patch.object(devmode, "feature", lambda plugin, name, on=on: on):
                        if tapped(where) is not taken or sheet.called is not taken:
                            bad.append("a tap on a theme's file with the switch %s" % on)
                sheet.reset_mock()
                with open(other, "w", encoding="utf-8") as f:
                    f.write("a { b: c }")
                with patch.object(devmode, "feature", lambda plugin, name: True):
                    if tapped(other) is not False or sheet.called:
                        bad.append("a tap on another .css is taken")
            # the copy: the second of two themes is in use here, and there is another one under its number there
            first, second = store.add(ours("A")), store.add(ours("B"))
            if store.add(themes.read(themes.of_design(styles.DESIGN_SPOTIFY, "B").text)) != second or len(store.ids()) != 2:
                bad.append("the same theme is there twice")
            mine().update({"player_design": styles.DESIGN_SPOTIFY, themes.CHOSEN: second, "queue_end": 1})
            made = backup.create(plugin, [backup.PART_LOOK, backup.PART_PLAYER])
            info = backup.inspect(copies[-1])
            if info["counts"].get("themes") != 2 or made["counts"].get("themes") != 2 or backup.current_summary(plugin)["counts"]["themes"] != 2:
                bad.append("the copy does not say how many themes are in it: %s" % info["counts"])
            old = copies[-1] + ".old.zip"  # as beta.18 made them: no themes, the number among the player's settings
            with zipfile.ZipFile(copies[-1]) as whole, zipfile.ZipFile(old, "w") as less:
                for name in whole.namelist():
                    if name.startswith("themes/"):
                        continue
                    data = json.loads(whole.read(name))
                    if name == "settings/look.json":
                        del data[themes.CHOSEN]
                    if name == "settings/player.json":
                        data[themes.CHOSEN] = second
                    less.writestr(name, json.dumps(data))
            good = copies[-1]
            for name, parts, chosen in (("two", [backup.PART_LOOK], "B"), ("three", [backup.PART_PLAYER], "D"), ("four", [backup.PART_LOOK, backup.PART_PLAYER], None)):
                store = phone(name)
                store.add(ours("C"))
                own = store.add(ours("D"))
                mine().update({"player_design": styles.DESIGN_SPOTIFY, themes.CHOSEN: own})
                source = old if name == "four" else good
                for _ in range(2):  # the second time nothing is doubled
                    result = backup.restore(source, parts, plugin)
                now = [store.load(one).name for one in store.ids()]
                if now != (["C", "D", "A", "B"] if name == "two" else ["C", "D"]):
                    bad.append("%s: the themes are %s" % (name, now))
                used = store.load(mine().get(themes.CHOSEN)) if mine().get(themes.CHOSEN) else None
                if (used.name if used is not None else None) != chosen:
                    bad.append("%s: in use is %s" % (name, used and used.name))
                styles.active_theme = store.load(own)
                try:
                    with patch.object(devmode, "feature", lambda plugin, name: True):
                        backup.apply_restored(plugin, result)
                    if (styles.active_theme.name if styles.active_theme is not None else None) != chosen:
                        bad.append("%s: the player is drawn by %s" % (name, styles.active_theme and styles.active_theme.name))
                finally:
                    styles.active_theme = None
            # a copy somebody made by hand
            wrong = os.path.join(root, "wrong.zip")
            with zipfile.ZipFile(good) as whole, zipfile.ZipFile(wrong, "w") as more:
                for name in whole.namelist():
                    more.writestr(name, whole.read(name))
                more.writestr("themes/9.css", "body { color: red }")
                more.writestr("themes/x/7.css", theme.text)
                more.writestr("themes/8.css", theme.text + " " * (5 * themes.MOST))
            if backup.inspect(wrong)["counts"]["themes"] != 2:
                bad.append("what is no theme is counted in a copy")
    return bad


def main():
    failed = 0
    for check in (check_names, check_dock, check_buttons, check_queue_way, check_corner, check_chosen, check_queue_tab, check_search, check_closed,
                  check_layers, check_song_came, check_hidden, check_let_go, check_look, check_ahead, check_steady,
                  check_material_player, check_material_contrast, check_queue_header, check_material_controls,
                  check_spread, check_reading, check_read_once, check_standing_threads, check_module_owner, check_no_cover_left, check_swipe_on_clear_cover, check_waiting_checks, check_covers_thread, check_own_calls, check_guest, check_line, check_song_menus,
                  check_unheard, check_stop_in_a_mix, check_reports, check_busy_threads, check_search_ahead, check_session_page, check_extension_jobs, check_download_again, check_themes, check_theme_editor, check_material_theme, check_carousel, check_part_settings, check_blocks, check_album_line, check_unread_tags, check_hitch_names, check_lyrics_search, check_saved_source, check_every_detail, check_dragged_parts, check_background_redraw, check_theme_sharing):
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
