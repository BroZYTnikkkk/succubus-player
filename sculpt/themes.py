# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Themes: the player's look as one text file in the way of CSS (P-39, agreed with BroNik on 2026-12-24).

    @theme "Night" from spotify;
    title { size: 24sp; weight: bold; }
    cover { radius: 20dp; }

A theme grows from one of the designs (styles.py): the design's code places everything, the file gives the numbers. It
is read once, into a class that inherits the design's with the file's numbers over it, so drawing costs what it did.
FIELDS lists everything a file may say. Three places take the values: the design's class ("style"), its Look for the
tabs' screens ("look") and the look settings each design keeps for itself ("set", styles.THEMED_KEYS).

A file never breaks the player: what isn't understood is left out, with a note that names the line. A theme made from a
design says all of its numbers, so it stays as it is when the design changes in an update.
"""

import os
import re

from . import styles
from .common import _log
from .i18n import tr

MOST = 64 * 1024  # bytes: a file longer than this is no theme
NOTES = 50  # a text with more wrong places than this is something else
NAME = 40  # letters of a theme's name
BASES = {"sculpt": styles.DESIGN_SCULPT, "succubus": styles.DESIGN_SUCCUBUS, "material": styles.DESIGN_M3E, "mornye": styles.DESIGN_MORNYE,
         "spotify": styles.DESIGN_SPOTIFY, "youtube": styles.DESIGN_YTMUSIC, "apple": styles.DESIGN_APPLE}
BASE_WORDS = {design: word for word, design in BASES.items()}
_MISSING = object()


class Size:
    """A number in a range; whole: no fraction."""

    def __init__(self, low, high, unit="", whole=False):
        self.low, self.high, self.unit, self.whole = low, high, unit, whole

    def read(self, text):
        found = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(dp|sp|px|%)?", text)
        if found is None:
            raise ValueError(tr("нужно число от %s до %s") % (_short(self.low), _short(self.high)))
        value = min(float(self.high), max(float(self.low), float(found.group(1))))
        return int(round(value)) if self.whole else value

    def write(self, value):
        return _short(value) + self.unit


class Switch:
    ON, OFF = ("on", "true", "yes", "show"), ("off", "false", "no", "none", "hide")

    def read(self, text):
        if text not in self.ON + self.OFF:
            raise ValueError(tr("нужно on или off"))
        return text in self.ON

    def write(self, value):
        return "on" if value else "off"


class Words:
    """One of some words; each stands for a value."""

    def __init__(self, **values):
        self.values = {word.replace("_", "-").strip("-"): value for word, value in values.items()}

    def read(self, text):
        if text not in self.values:
            raise ValueError(tr("можно: %s") % ", ".join(self.values))
        return self.values[text]

    def write(self, value):
        return next((word for word, own in self.values.items() if own == value), None)


def _short(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


def _same(*words):
    return Words(**{word: word for word in words})


class Field:
    def __init__(self, place, attr, kind, born=None, skip=()):
        self.place, self.attr, self.kind, self.born = place, attr, kind, born
        self.skip = skip  # the designs that have no use for it


_M3E = (styles.DESIGN_M3E,)
_BACK = Words(by_design=0, glow=1, blur=2, vivid=3, frost=4, liquid=5, coloros=6, gradient=7, muted=8, live=9)
_SEEK = Words(by_design=-1, wave=0, line=1, dot=2, capsule=3, beads=4, dashes=5, pulse=6, comet=7, cover=8, time=9, bars=10, one_ui=11)
_PLAY = Words(by_design=0, extera=1, circle=2, square=3, cube=4, pill=5, flower=6, orbit=7, glass=8, neon=9, icon=10, morph=11,
              remote=12, sun=13, clover=14)
_FROM = Words(cover=True, telegram=False)  # where an area's colors come from
_SP, _DP = "sp", "dp"

# selector -> property -> Field. The order is the file's.
FIELDS = {
    "page": {
        "margin": Field("style", "margin", Size(8, 48, _DP), skip=_M3E),
        "align": Field("style", "centered", Words(center=True, start=False), skip=_M3E),
    },
    "title": {
        "size": Field("style", "title_sp", Size(14, 24, _SP)),  # its line is 28 dp high: fit_line lets no more in
        "weight": Field("style", "title_bold", Words(bold=True, normal=False)),
    },
    "author": {"size": Field("style", "artist_sp", Size(11, 24, _SP))},
    "cover": {
        "radius": Field("set", "cover_radius_dp", Size(0, 60, _DP, True), skip=_M3E),
        "shadow": Field("style", "cover_shadow", Switch()),
        "quality": Field("set", "quality_pill", Words(none=0, under=1, corner=2), 1),
    },
    "background": {
        "style": Field("set", "backdrop", _BACK, 0),
        "blur": Field("set", "blur_strength", Size(0, 100, "%", True), 50),
        "shade": Field("style", "shade", Switch()),
        "under-tabs": Field("set", "glow_under_tabs", Switch(), True),
    },
    "colors": {
        "own": Field("set", "cover_colors_custom", Switch(), False),  # off: all areas as the client's switch says
        "background": Field("set", "cover_col_backdrop", _FROM, True),
        "controls": Field("set", "cover_col_controls", _FROM, True),
        "tabs": Field("set", "cover_col_tabs", _FROM, True),
        "mini": Field("set", "cover_col_mini", _FROM, True),
        "bars": Field("set", "cover_col_vis", _FROM, True),
    },
    "seek": {
        "style": Field("set", "seek_style", _SEEK, -1),
        "one-ui": Field("set", "oneui_wave", Words(v6=0, v7=1, v8_5=2, v9=3), 3),
        "time": Field("set", "time_left", Words(left=True, total=False), False),
        "beat": Field("set", "seek_beat", Switch(), True),
    },
    "play": {
        "style": Field("set", "play_style", _PLAY, 0),
        "glow": Field("set", "play_glow", Switch(), False),
        "motion": Field("set", "play_motion", Switch(), True),
        "beat": Field("set", "play_beat", Switch(), True),
    },
    "bars": {
        "above": Field("set", "vis_top", Switch(), True),
        "below": Field("set", "vis_bottom", Switch(), True),
        "shape": Field("set", "vis_style", Words(square=0, round=1), 0),
        "color": Field("set", "vis_color_mode", Words(layers=0, smooth=1, single=2), 0),
        "height": Field("set", "vis_height_dp", Size(24, 120, _DP, True), 64),
        "count": Field("set", "vis_bars", Size(16, 96, "", True), 48),
        "fixed": Field("set", "vis_exact", Switch(), False),  # on: not scaled down with a smaller cover
        "with-lyrics": Field("set", "lyrics_vis", Words(above_title=0, top=1, off=2), 0),
    },
    "lyrics": {"align": Field("set", "lyrics_align", Words(start=0, center=1, end=2), 0)},
    "corners": {"scale": Field("style", "shape_scale", Size(0, 2))},
    "tabs": {
        "labels": Field("style", "tab_labels", Switch(), skip=_M3E),
        "marker": Field("style", "tab_marker", _same("line", "pill", "none", "floor"), skip=_M3E),
    },
    "header": {
        "size": Field("look", "big_sp", Size(18, 44, _SP)),
        "heavy": Field("look", "big_heavy", Switch()),
        "inner-size": Field("look", "title_sp", Size(14, 32, _SP)),
        "section-size": Field("look", "section_sp", Size(11, 24, _SP)),
        "preview-size": Field("look", "preview_sp", Size(12, 32, _SP)),
    },
    "row": {
        "height": Field("look", "row_h", Size(48, 96, _DP, True)),
        "cover": Field("look", "row_cover", Size(32, 72, _DP, True)),
        "radius": Field("look", "row_radius", Size(0, 36, _DP, True)),
        "padding": Field("look", "row_pad", Size(4, 32, _DP, True)),
        "gap": Field("look", "row_gap", Size(4, 28, _DP, True)),
        "title-size": Field("look", "row_title_sp", Size(12, 22, _SP)),
        "title-weight": Field("look", "row_title_bold", Words(bold=True, normal=False)),
        "author-size": Field("look", "row_sub_sp", Size(10, 18, _SP)),
        "divider": Field("look", "divider", Switch()),
    },
    "tile": {
        "size": Field("look", "tile_size", Size(88, 180, _DP, True)),
        "radius": Field("look", "tile_radius", Size(0, 60, _DP, True)),
        "gap": Field("look", "tile_gap", Size(4, 28, _DP, True)),
        "title-size": Field("look", "tile_title_sp", Size(11, 20, _SP)),
    },
    "card": {"radius": Field("look", "card_radius", Size(0, 36, _DP, True))},
    "field": {
        "height": Field("look", "field_h", Size(36, 64, _DP, True)),
        "radius": Field("look", "field_radius", Size(0, 32, _DP, True)),
    },
    "chip": {
        "height": Field("look", "chip_h", Size(28, 52, _DP, True)),
        "radius": Field("look", "chip_radius", Size(0, 26, _DP, True)),
        "chosen": Field("look", "chip_on", _same("tint", "accent", "inverse")),
    },
    "button": {"radius": Field("look", "button_radius", Size(0, 26, _DP, True))},
    "queue": {
        "cover": Field("look", "queue_cover", Size(36, 72, _DP, True)),
        "radius": Field("look", "queue_radius", Size(0, 36, _DP, True)),
        "current": Field("look", "queue_current", _same("plate", "tonal", "accent", "band", "card")),
        "divider": Field("look", "queue_divider", Switch()),
    },
    "mini": {
        "height": Field("look", "mini_h", Size(48, 80, _DP, True), skip=_M3E),
        "side": Field("look", "mini_side", Size(0, 40, _DP, True), skip=_M3E),
        "radius": Field("look", "mini_radius", Size(0, 40, _DP, True), skip=_M3E),
        "cover": Field("look", "mini_cover", Size(28, 60, _DP, True), skip=_M3E),
        "cover-radius": Field("look", "mini_cover_radius", Size(0, 30, _DP, True), skip=_M3E),
    },
}
BY_SETTING = {field.attr: (selector, name) for selector, names in FIELDS.items() for name, field in names.items() if field.place == "set"}


class Theme:
    def __init__(self, name, base, values=None, notes=None, text=None):
        self.name = name
        self.base = base  # the design's number
        self.values = values if values is not None else {}  # (selector, property) -> value
        self.notes = notes if notes is not None else []  # (line, what is wrong there)
        self.text = text
        self.id = None  # its file's name, for a theme of the person's
        self.more = {}  # look settings a file has no word for, until the player closes
        self._class = None

    def style(self):
        """The design's class with this theme's numbers over it."""
        if self._class is None:
            own, look = {"theme": self}, {}
            for (selector, name), value in self.values.items():
                field = FIELDS[selector][name]
                if field.place == "style":
                    own[field.attr] = value
                elif field.place == "look":
                    look[field.attr] = value
            base = styles.STYLES[self.base]
            if look:
                own["look"] = type(base.look.__name__, (base.look,), look)
            self._class = type(base.__name__, (base,), own)
        return self._class

    def setting(self, key, fallback=None):
        where = BY_SETTING.get(key)
        return self.values.get(where, fallback) if where is not None else self.more.get(key, fallback)

    def has_setting(self, key):
        return BY_SETTING.get(key) in self.values or key in self.more

    def put_setting(self, key, value):
        """A look setting changed on a settings screen: it goes into the theme, and into its text."""
        where = BY_SETTING.get(key)
        field = FIELDS[where[0]][where[1]] if where is not None else None
        word = field.kind.write(value) if field is not None else None
        if word is None:
            self.more[key] = value
            return False
        self.values[where] = field.kind.read(word)
        self.text = change(self.text or write(self), where[0], where[1], word)
        return True


# -- the text

_BLANK = re.compile(r"[^\n]")
_HEAD = re.compile(r'@theme\s+"([^"\n]*)"\s+from\s+([\w-]+)\s*;')
_BRACE = re.compile(r"[{}]")


def _blocks(bare, at=0):
    """(where the selector's name is, the name, what stands before it, where the body is, the body, whether it is closed)
    of every block. One way through the text: it may be anything somebody pasted."""
    while True:
        opened = bare.find("{", at)
        if opened < 0:
            return
        before = bare[at:opened].rstrip()
        cut = max(before.rfind(mark) for mark in "\n;}") + 1
        name = before[cut:].strip()
        end = _BRACE.search(bare, opened + 1)
        stop = end.start() if end is not None else len(bare)
        closed = end is not None and end.group() == "}"
        yield at + len(before) - len(name), name.lower(), before[:cut].strip(" \n\t;}"), opened + 1, bare[opened + 1:stop], closed
        at = stop + 1 if closed else stop


def _bare(text):
    """The text with its comments blanked out, every letter in its place."""
    return re.sub(r"/\*.*?(\*/|\Z)", lambda found: _BLANK.sub(" ", found.group()), text, flags=re.S)


def clean_name(name):
    return re.sub(r'[\x00-\x1f"\s]+', " ", str(name or "")).strip()[:NAME].strip()


def read(text):
    """The theme a text says. It never fails: Theme.notes tells what was left out."""
    text = str(text or "")[:MOST].replace("\r\n", "\n")
    bare, notes, values = _bare(text), [], {}

    def note(at, words):
        if len(notes) < NOTES:
            notes.append((bare.count("\n", 0, at) + 1, words))

    head = _HEAD.search(bare)
    name, base = "", styles.DESIGN_SCULPT
    if head is None:
        note(0, tr("нет строки @theme \"Название\" from дизайн; взят Sculpt"))
    else:
        name = clean_name(head.group(1))
        if head.group(2).lower() in BASES:
            base = BASES[head.group(2).lower()]
        else:
            note(head.start(2), tr("дизайна «%s» нет, взят Sculpt. Есть: %s") % (head.group(2), ", ".join(BASES)))
        bare = bare[:head.start()] + _BLANK.sub(" ", head.group()) + bare[head.end():]
    for at, selector, junk, start, body, closed in _blocks(bare):
        if junk:
            note(max(0, bare.rfind(junk, 0, at)), tr("непонятно: %s") % junk.split()[0][:40])
        if not closed:
            note(at, tr("блок «%s» не закрыт скобкой }") % selector)
        names = FIELDS.get(selector)
        if names is None:
            note(at, tr("блока «%s» нет") % selector[:40])
            continue
        for line in body.split(";"):
            here, start = start + len(line) - len(line.lstrip()), start + len(line) + 1
            if not line.strip():
                continue
            prop, colon, value = (part.strip().lower() for part in line.partition(":"))
            field = names.get(prop)
            if not colon or field is None:
                note(here, tr("свойства «%s» в «%s» нет") % (prop.split("\n")[0][:40], selector))
                continue
            try:
                values[selector, prop] = field.kind.read(value)
            except ValueError as e:
                note(here, "%s: %s" % (prop, e))
    if bare.strip() and "{" not in bare:
        note(0, tr("в тексте нет ни одного блока"))
    return Theme(name or tr("Без названия"), base, values, sorted(notes), text)


def write(theme):
    """The theme as text, all that it says, in the order of FIELDS."""
    lines = ['@theme "%s" from %s;' % (clean_name(theme.name), BASE_WORDS[theme.base])]
    for selector, names in FIELDS.items():
        said = [(name, names[name].kind.write(theme.values[selector, name])) for name in names if (selector, name) in theme.values]
        said = ["    %s: %s;" % pair for pair in said if pair[1] is not None]
        if said:
            lines += ["", selector + " {"] + said + ["}"]
    return "\n".join(lines) + "\n"


def change(text, selector, name, word):
    """The text with one value put in, the rest of it as the person wrote it."""
    bare = _bare(text)
    head = _HEAD.search(bare)
    skip = head.end() if head is not None else 0
    for _, own, _, begin, body, _ in reversed(list(_blocks(bare, skip))):
        if own != selector:
            continue
        said = list(re.finditer(r"(?:^|;)\s*%s\s*:([^;]*)" % re.escape(name), body, re.I))
        if said:
            start, value = begin + said[-1].start(1), said[-1].group(1)
            tail = value[len(value.rstrip()):]
            return text[:start] + " " + word + tail + text[start + len(value):]
        body = body.rstrip()
        at = begin + len(body)
        return text[:at] + ("" if not body or body.endswith(";") else ";") + "\n    %s: %s;" % (name, word) + text[at:]
    return text.rstrip() + "\n\n%s {\n    %s: %s;\n}\n" % (selector, name, word)


def rename(text, name, base):
    line = '@theme "%s" from %s;' % (clean_name(name), BASE_WORDS[base])
    head = _HEAD.search(_bare(text))
    return line + "\n" + text if head is None else text[:head.start()] + line + text[head.end():]


def of_design(design, name, chosen=None):
    """A design as a theme that says all of its numbers. chosen(key): the person's own choice of a look setting, or None."""
    style, values = styles.STYLES[design], {}
    for selector, names in FIELDS.items():
        for prop, field in names.items():
            if design in field.skip:
                continue
            if field.place == "set":
                value = chosen(field.attr) if chosen is not None else None
                value = styles.theme_default(design, field.attr, field.born) if value is None else value
            else:
                value = getattr(style if field.place == "style" else style.look, field.attr, None)
            word = field.kind.write(value) if isinstance(value, (bool, int, float, str)) else None
            if word is not None:
                values[selector, prop] = field.kind.read(word)
    theme = Theme(clean_name(name), design, values)
    theme.text = write(theme)
    return theme


# -- the person's themes, one file each

CHOSEN = "player_theme"  # the setting: the file's name of the theme in use, "" for a design as it is


class Store:
    def __init__(self, folder):
        self.folder = folder

    def path(self, name):
        if not re.fullmatch(r"[0-9a-z]{1,16}", str(name)):
            raise ValueError("theme id")
        return os.path.join(self.folder, name + ".css")

    def ids(self):
        try:
            names = [name[:-4] for name in os.listdir(self.folder) if re.fullmatch(r"[0-9a-z]{1,16}\.css", name)]
        except OSError:
            return []
        return sorted(names, key=lambda name: (len(name), name))

    def load(self, name):
        try:
            with open(self.path(name), encoding="utf-8", errors="replace") as f:
                theme = read(f.read(MOST))
        except (OSError, ValueError) as e:
            _log("theme %s: %s" % (name, type(e).__name__))
            return None
        theme.id = name
        return theme

    def save(self, theme):
        os.makedirs(self.folder, exist_ok=True)
        if theme.id is None:
            used = self.ids()
            theme.id = next(str(n) for n in range(1, len(used) + 2) if str(n) not in used)
        path = self.path(theme.id)
        with open(path + ".new", "w", encoding="utf-8", newline="\n") as f:
            f.write(theme.text or write(theme))
        os.replace(path + ".new", path)
        return theme.id

    def delete(self, name):
        try:
            os.remove(self.path(name))
        except OSError as e:
            _log("theme %s stays: %s" % (name, type(e).__name__))


def store(plugin):
    from .storage import data_dir
    return Store(os.path.join(data_dir(), "themes"))


def start(plugin):
    """The chosen theme, read once as the plugin starts, and after a backup came back."""
    name = str(plugin.get_setting(CHOSEN, "") or "")
    styles.active_theme = store(plugin).load(name) if name else None


def use(plugin, name):
    """The theme with this id draws the player from now on; "": the design as it is."""
    theme = store(plugin).load(name) if name else None
    plugin.set_setting(CHOSEN, name if theme is not None else "")
    if theme is not None:
        plugin.set_setting("player_design", theme.base)
    styles.active_theme = theme
    plugin.settings_changed()
    return theme


def put(plugin, key, value):
    """A look setting changed while a theme is in use: the theme keeps it, the design stays as it was."""
    theme = styles.active_theme
    if theme.put_setting(key, value):
        try:
            store(plugin).save(theme)
        except OSError as e:
            _log("theme %s not saved: %s" % (theme.id, type(e).__name__))


def leave(plugin):
    """The design as it is, before something else sets the look (a preset, another design)."""
    styles.active_theme = None
    if plugin.get_setting(CHOSEN, ""):
        plugin.set_setting(CHOSEN, "")


def sync(plugin):
    """Another design was picked than the theme's own: the design as it is."""
    theme = styles.active_theme
    if theme is not None and int(plugin.get_setting("player_design", theme.base)) != theme.base:
        leave(plugin)


def _chosen(plugin, design):
    """What the person chose for this design, by the setting's name; None: nothing."""
    from .common import VIS_BARS, VIS_HEIGHT_DP
    old = {"vis_height_dp": ("vis_height", VIS_HEIGHT_DP), "vis_bars": ("vis_density", VIS_BARS)}  # a choice of three, before the sliders

    def chosen(key):
        value = styles.theme_get(plugin, key, None, design=design)
        if value is None and key in old:
            index = styles.theme_get(plugin, old[key][0], None, design=design)
            value = old[key][1][index] if index in (0, 1, 2) else None
        elif value is None and key.startswith("cover_col_"):
            from .theme_colors import use_cover
            value = use_cover(plugin, key[len("cover_col_"):])
        return value

    return chosen


def copy_current(plugin, name):
    """What is on the screen now, as a new theme of the person's: the design with the look settings chosen for it."""
    design = styles.design_of(plugin)
    if styles.active_theme is not None:
        source = styles.active_theme
        theme = Theme(clean_name(name), source.base, dict(source.values), text=rename(source.text, name, source.base))
    else:
        theme = of_design(design, name, _chosen(plugin, design))
    return store(plugin).save(theme)
