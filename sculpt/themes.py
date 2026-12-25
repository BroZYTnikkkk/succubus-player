# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Themes: the player's look as one text file in the way of CSS (P-39, agreed with BroNik on 2026-12-24).

    @theme "Night" from spotify;
    title { size: 24sp; weight: bold; }
    cover { radius: 20dp; }

A theme grows from one of the designs (styles.py): the design's code places everything, the file gives the numbers. It
is read once, into a class that inherits the design's with the file's numbers over it, so drawing costs what it did.
FIELDS lists everything a file may say. Three places take the values: the design's class ("style"), its Look for the
tabs' screens ("look") and the look settings each design keeps for itself ("set", styles.THEMED_KEYS), with those only
Material 3 Expressive has (m3e.SETTINGS, P-262).

A file never breaks the player: what isn't understood is left out, with a note that names the line. A theme made from a
design says all of its numbers, so it stays as it is when the design changes in an update.
"""

import os
import re

from . import m3e, style_parts, styles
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
        found = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(dp|sp|px|s|%)?", text)
        if found is None:
            raise ValueError(tr("нужно число от %s до %s") % (_short(self.low), _short(self.high)))
        value = min(float(self.high), max(float(self.low), float(found.group(1))))
        return int(round(value)) if self.whole else value

    def beyond(self, text):
        """Whether read() had to bring the number into the range."""
        return not self.low <= float(re.match(r"-?[\d.]+", text).group()) <= self.high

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


class Color:
    """#rrggbb or #rgb, kept as an opaque ARGB number; auto (None): as the player has it from the cover."""

    def read(self, text):
        if text in ("auto", "cover"):
            return None
        if re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", text) is None:
            raise ValueError(tr("нужен цвет вида #ff5aa0 или auto"))
        digits = text[1:] if len(text) == 7 else "".join(letter * 2 for letter in text[1:])
        return 0xFF000000 | int(digits, 16)

    def write(self, value):
        return "auto" if value is None else "#%06x" % (int(value) & 0xFFFFFF)


class Blocks:
    """The order of the player's blocks, top to bottom: words with spaces. One left out is hidden."""
    NAMES = styles.BLOCKS

    @staticmethod
    def fit(design, names):
        """The words as this design can have them."""
        return styles.whole_order(design, names)

    def read(self, text):
        names = tuple(re.split(r"[\s,]+", text.strip(" ,\n\t")))
        for name in names:
            if name not in self.NAMES:
                raise ValueError(tr("можно: %s") % ", ".join(self.NAMES))
        return tuple(dict.fromkeys(names))

    def write(self, value):
        return " ".join(value)


class Row(Blocks):
    """The buttons in the row of tools, start to end."""
    NAMES = tuple(style_parts.TOOLS)

    @staticmethod
    def fit(design, names):
        return styles.whole_row(design, names)


def _short(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


def _same(*words):
    return Words(**{word: word for word in words})


class Field:
    def __init__(self, place, attr, kind, born=None, skip=(), others=None):
        self.place, self.attr, self.kind, self.born = place, attr, kind, born
        self.skip = skip  # the designs that have no use for it
        self.others = born if others is None else others  # what it is born with in a design that is not Material 3


_M3E = (styles.DESIGN_M3E,)
_OTHERS = tuple(design for design in styles.STYLES if design != styles.DESIGN_M3E)


def _m3(key, kind, others=None, skip=()):
    """A setting that came with Material 3 Expressive (m3e.SETTINGS); any theme may have it (P-243)."""
    return Field("set", key, kind, m3e.DEFAULTS[key], skip, others)


_BACK = Words(by_design=0, glow=1, blur=2, vivid=3, frost=4, liquid=5, coloros=6, gradient=7, muted=8, live=9)
_SEEK = Words(by_design=-1, wave=0, line=1, dot=2, capsule=3, beads=4, dashes=5, pulse=6, comet=7, cover=8, time=9, bars=10, one_ui=11)
_PLAY = Words(by_design=0, extera=1, circle=2, square=3, cube=4, pill=5, flower=6, orbit=7, glass=8, neon=9, icon=10, morph=11,
              remote=12, sun=13, clover=14)
_FROM = Words(auto=None, cover=True, telegram=False)  # where an area's colors come from; auto: as the client's switch says
OWN_COLORS = ("accent", "background", "text")
_AREAS = {"background": "cover_col_backdrop", "controls": "cover_col_controls", "tabs": "cover_col_tabs", "mini": "cover_col_mini",
          "bars": "cover_col_vis"}
_PAUSED = ("cover", "pause-size")
_WAS = {("cover", "shrink"): ("pause-size", {"on": "0.92", "off": "1"})}  # a word of before the last release -> what stands for it
_GONE = {("colors", name) for name in ("own", "controls", "tabs", "mini", "bars")}  # words of the first day: read without a note
_SP, _DP = "sp", "dp"

# selector -> property -> Field. The order is the file's.
FIELDS = {
    "page": {
        "blocks": Field("style", "blocks", Blocks()),
        "bottom": Field("style", "under", Size(0, 48, _DP)),
        "cover-gap": Field("style", "cover_gap", Size(0, 60, _DP)),
        "title-gap": Field("style", "over_title", Size(0, 60, _DP)),
        "tools-gap": Field("style", "over_tools", Size(0, 60, _DP)),
        "seek-gap": Field("style", "over_seek", Size(12, 60, _DP)),
        "play-gap": Field("style", "over_play", Size(0, 60, _DP)),
        "volume-gap": Field("style", "over_volume", Size(0, 60, _DP)),
        "words-gap": Field("style", "over_words", Size(0, 60, _DP)),
        "margin": Field("style", "margin", Size(8, 48, _DP), skip=_M3E),
        "align": Field("style", "centered", Words(center=True, start=False), skip=_M3E),
        "now-playing": Field("style", "now_playing", Switch(), skip=_M3E),  # "Сейчас играет" over the list's name
        "handle": Field("style", "handle_only", Switch()),  # the short line to drag the player by, in place of the header's words
        "corner-button": _m3("m3e_top_right", Words(none=-1, queue=0, lyrics=1, like=2, equalizer=3, info=4), others=-1),
    },
    "title": {
        "size": Field("style", "title_sp", Size(14, 36, _SP)),
        "weight": Field("style", "title_bold", Words(bold=True, normal=False)),
        "align": _m3("m3e_title_align", Words(start=0, center=1), skip=_OTHERS),
        "album": Field("style", "shows_album", Switch()),
        "more-disc": Field("style", "more_disc", Switch(), skip=_M3E),  # the ⋯ in a faint disc
    },
    "author": {"size": Field("style", "artist_sp", Size(11, 24, _SP))},
    "cover": {
        "carousel": Field("set", "cover_carousel", Switch(), False),  # the neighbors' covers beside this one (P-243)
        "radius": Field("set", "cover_radius_dp", Size(0, 60, _DP, True)),
        "shadow": Field("style", "cover_shadow", Switch()),
        "quality": Field("set", "quality_pill", Words(none=0, under=1, corner=2, times=3), 1),
        "pause-size": Field("style", "pause_scale", Size(0.6, 1)),  # what a paused song's cover shrinks to
        "pause-shadow": Field("style", "shadow_pause", Switch()),  # its shadow goes meanwhile
    },
    "tools": {
        "buttons": Field("style", "row", Row()),
        "names": Field("style", "named", Switch()),
        "plate": Field("style", "plate", _same("none", "pills", "joined")),
    },
    "background": {
        "style": Field("set", "backdrop", _BACK, 0),
        "blur": Field("set", "blur_strength", Size(0, 100, "%", True), 50),
        "shade": Field("style", "shade", Switch()),
        "under-tabs": Field("set", "glow_under_tabs", Switch(), True),
        "cover-glow": _m3("m3e_cover_glow", Switch()),
    },
    "colors": {name: Field("color", name, Color()) for name in OWN_COLORS},  # theme_colors.dress
    "colors-from": {name: Field("set", key, _FROM) for name, key in _AREAS.items()},
    "seek": {
        "style": Field("set", "seek_style", _SEEK, -1),
        "line": _m3("m3e_seek_style", Words(wave=0, thin=1, capsule=2), skip=_OTHERS),  # what "by-design" is
        "one-ui": Field("set", "oneui_wave", Words(v6=0, v7=1, v8_5=2, v9=3), 3),
        "time": Field("set", "time_left", Words(left=True, total=False), False),
        "beat": Field("set", "seek_beat", Switch(), True),
    },
    "play": {
        "style": Field("set", "play_style", _PLAY, 0),
        "skips": Field("style", "transport", _same("plain", "big", "material")),  # what is on its sides, and "by-design" itself
        "shape": _m3("m3e_play_shape", Words(square=0, capsule=1, cookie=2)),  # what "by-design" is
        "glow": Field("set", "play_glow", Switch(), False),
        "motion": Field("set", "play_motion", Switch(), True),
        "beat": Field("set", "play_beat", Switch(), True),
        "morph": _m3("m3e_morph", Switch()),
        "springs": _m3("m3e_springs", Switch()),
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
    "lyrics": {
        "align": Field("set", "lyrics_align", Words(start=0, center=1, end=2), 0),
        "soft-edges": Field("style", "soft_edges", Switch()),
        "backdrop": Field("style", "lyrics_backdrop", Switch()),
        "lines": Field("style", "lines", _same("own", "material")),
        "size": _m3("m3e_lyrics_size", Size(18, 28, _SP, True)),
        "sweep": _m3("m3e_lyrics_sweep", Switch()),
        "blur": _m3("m3e_lyrics_blur", Switch()),
        "screen": Field("style", "screen", _same("own", "material")),  # Material 3's covers the player; it needs its bar
        "alone": _m3("m3e_lyrics_immersive", Switch()),
        "alone-after": _m3("m3e_immersive_delay", Size(2, 12, "s", True)),
        "instrumental": _m3("m3e_inst_style", Words(shape=0, dots=1)),
    },
    "corners": {"scale": Field("style", "shape_scale", Size(0, 2))},
    "tabs": {
        "bar": Field("style", "bar", _same("own", "material")),  # the tab bar with the mini player over it
        "labels": Field("style", "tab_labels", Switch()),
        "marker": Field("style", "tab_marker", _same("line", "pill", "none", "floor")),
        "dock": _m3("m3e_dock_style", Words(floating=0, attached=1)),
        "compact": _m3("m3e_dock_compact", Switch()),
        "names": _m3("m3e_dock_labels", Switch()),
        "glass": _m3("m3e_dock_glass", Switch()),
    },
    "lists": {"from": Field("style", "lists", Words(**BASES))},  # whose lists, tiles and fields the tabs have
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
        "list": _m3("m3e_list_style", Words(segments=0, flat=1)),
        "compact": _m3("m3e_compact_rows", Switch()),
    },
    "tile": {
        "size": Field("look", "tile_size", Size(88, 180, _DP, True)),
        "radius": Field("look", "tile_radius", Size(0, 60, _DP, True)),
        "gap": Field("look", "tile_gap", Size(4, 28, _DP, True)),
        "title-size": Field("look", "tile_title_sp", Size(11, 20, _SP)),
        "carousel": _m3("m3e_show_carousel", Switch()),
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
        "height": Field("look", "mini_h", Size(48, 80, _DP, True)),
        "side": Field("look", "mini_side", Size(0, 40, _DP, True)),
        "radius": Field("look", "mini_radius", Size(0, 40, _DP, True)),
        "cover": Field("look", "mini_cover", Size(28, 60, _DP, True)),
        "cover-radius": Field("look", "mini_cover_radius", Size(0, 30, _DP, True)),
    },
}
GAPS = {"cover_gap": "cover", "under": None}  # a gap's attribute -> the block it stands over
GAPS.update(("over_" + name, name) for name in Blocks.NAMES if name != "cover")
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
            own = {"theme": self}
            for (selector, name), value in self.values.items():
                field = FIELDS[selector][name]
                if field.place == "style":
                    own[field.attr] = value
            base = styles.STYLES[self.base]
            own["look"] = self.look()
            self._class = type(base.__name__, (base,), own)
        return self._class

    def look(self):
        """The Look of the design the lists are from, with this theme's numbers over it."""
        base = styles.STYLES[self.values.get(("lists", "from"), self.base)].look
        numbers = {FIELDS[s][n].attr: v for (s, n), v in self.values.items() if FIELDS[s][n].place == "look"}
        own = styles.STYLES[self.base].look
        if own.queue_order_pills and not base.queue_order_pills:
            numbers["queue_order_pills"] = True  # this design has shuffle and repeat only over its Queue
        return type(base.__name__, (base,), numbers) if numbers else base

    def put(self, selector, name, value):
        """One value changed in the editor: in the numbers the player is drawn with now, and in the text."""
        field = FIELDS[selector][name]
        self.values[selector, name] = value
        self.text = change(self.text or write(self), selector, name, field.kind.write(value))
        if field.place == "style":
            setattr(self.style(), field.attr, value)
        if (selector, name) == ("lists", "from"):
            self.put_look(value)  # the numbers of its rows and tiles come with it, or they would be the old one's
        if field.place == "look" or (selector, name) == ("lists", "from"):
            self.style().look = self.look()  # a new Look: a tab is built again when its look is another one (LibraryView.beginning)

    def put_look(self, design):
        """The numbers of the lists as this design has them."""
        look = styles.STYLES[design].look
        for block, names in FIELDS.items():
            for prop, one in names.items():
                word = one.kind.write(getattr(look, one.attr)) if one.place == "look" else None
                if word is not None:
                    self.values[block, prop] = one.kind.read(word)
                    self.text = change(self.text or write(self), block, prop, word)

    def colors(self):
        """The person's own colors, by OWN_COLORS; {}: all from the cover."""
        found = {name: self.values.get(("colors", name)) for name in OWN_COLORS}
        return {name: value for name, value in found.items() if value is not None}

    def setting(self, key, fallback=None):
        if key == "cover_colors_custom":
            return any(self.values.get(("colors-from", name)) is not None for name in _AREAS)
        if key == "m3e_cover_scale" and _PAUSED in self.values:  # Material 3's switch for what is a size here
            return self.values[_PAUSED] < 1
        where = BY_SETTING.get(key)
        return self.values.get(where, fallback) if where is not None else self.more.get(key, fallback)

    def has_setting(self, key):
        return key == "cover_colors_custom" or key == "m3e_cover_scale" and _PAUSED in self.values or BY_SETTING.get(key) in self.values or key in self.more

    def put_setting(self, key, value):
        """A look setting changed on a settings screen: it goes into the theme, and into its text."""
        if key == "cover_colors_custom":
            for name in _AREAS if not value else ():
                self.put("colors-from", name, None)
            return True
        if key == "m3e_cover_scale":
            self.put(*_PAUSED, 0.92 if value else 1.0)
            return True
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


def is_theme(text):
    """Whether a text is a theme at all: a .css from somewhere else has no such first line."""
    return _HEAD.search(_bare(str(text or "")[:MOST].replace("\r\n", "\n"))) is not None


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
            if (selector, prop) in _WAS and value in _WAS[selector, prop][1]:
                prop, value = _WAS[selector, prop][0], _WAS[selector, prop][1][value]
            field = names.get(prop)
            if field is None and (selector, prop) in _GONE:
                continue
            if not colon or field is None:
                note(here, tr("свойства «%s» в «%s» нет") % (prop.split("\n")[0][:40], selector))
                continue
            try:
                values[selector, prop] = field.kind.read(value)
                if isinstance(field.kind, Size) and field.kind.beyond(value):
                    note(here, "%s: %s" % (prop, tr("число от %s до %s, взято %s") % (
                        _short(field.kind.low), _short(field.kind.high), field.kind.write(values[selector, prop]))))
                elif isinstance(field.kind, Blocks):
                    said, values[selector, prop] = values[selector, prop], field.kind.fit(base, values[selector, prop])
                    extra = [name for name in said if name not in values[selector, prop]]
                    back = [name for name in values[selector, prop] if name not in said]
                    if extra:
                        note(here, "%s: %s" % (prop, tr("в этом дизайне нет: %s") % ", ".join(extra)))
                    if back:
                        note(here, "%s: %s" % (prop, tr("нельзя убрать: %s") % ", ".join(back)))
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


def _takes_none(kind):
    return isinstance(kind, Color) or isinstance(kind, Words) and None in kind.values.values()


def in_times(style, where):
    """Where a design has the quality pill, in a theme's words: some have "under" between the times (Words of cover.quality)."""
    return 3 if where == 1 and (style.inline_quality_pill or style.material) else where


def of_design(design, name, chosen=None):
    """A design as a theme that says all of its numbers. chosen(key): the person's own choice of a look setting, or None."""
    style, values = styles.STYLES[design], {}
    for selector, names in FIELDS.items():
        for prop, field in names.items():
            if design in field.skip:
                continue
            if field.place == "color":
                value = None
            elif field.place == "set":
                value = chosen(field.attr) if chosen is not None else None
                if value is None:
                    value = styles.theme_default(design, field.attr, field.born if style.material else field.others)
                if prop == "quality":
                    value = in_times(style, value)
            else:
                value = getattr(style if field.place == "style" else style.look, field.attr, None)
                if field.attr == "pause_scale" and style.material and chosen is not None and chosen("m3e_cover_scale") is False:
                    value = 1.0
            word = field.kind.write(value) if isinstance(value, (bool, int, float, str, tuple)) or value is None and _takes_none(field.kind) else None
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

    def find(self, theme):
        """The file's name of the very same theme, None when it is not here."""
        for name in self.ids():
            own = self.load(name)
            if own is not None and own.text.strip() == theme.text.strip():
                return name
        return None

    def add(self, theme):
        """A theme from a file, a chat or a backup joins the person's own: none is replaced, the same one is not doubled."""
        name = self.find(theme)
        if name is None:
            theme.id = None
            name = self.save(theme)
        return name

    def delete(self, name):
        try:
            os.remove(self.path(name))
        except OSError as e:
            _log("theme %s stays: %s" % (name, type(e).__name__))


def store(plugin):
    from .storage import data_dir
    return Store(os.path.join(data_dir(), "themes"))


def read_file(path):
    """The theme in a file, None when the file is something else."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        text = f.read(MOST)
    return read(text) if is_theme(text) else None


def to_file(theme, folder):
    """The theme as a file to send, called as the theme is. Each time in a folder of its own: a sent message keeps the
    path, and the next version of the theme must not change what it shows. Yesterday's are cleared away."""
    import shutil
    import time
    root, now = os.path.join(folder, "themes_sent"), time.time()
    os.makedirs(root, exist_ok=True)
    for name in os.listdir(root):
        old = os.path.join(root, name)
        if os.path.getmtime(old) < now - 24 * 3600:
            shutil.rmtree(old, ignore_errors=True)
    own = os.path.join(root, "%d" % (now * 1000))
    os.makedirs(own, exist_ok=True)
    path = os.path.join(own, (re.sub(r'[\\/:*?"<>|\s]+', " ", theme.name).strip(" .") or "theme") + ".css")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(theme.text or write(theme))
    return path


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
        if design == styles.DESIGN_M3E and m3e.said(plugin, key) is not None:
            return m3e.said(plugin, key)
        value = styles.theme_get(plugin, key, None, design=design)
        if value is None and key in old:
            index = styles.theme_get(plugin, old[key][0], None, design=design)
            value = old[key][1][index] if index in (0, 1, 2) else None
        elif key.startswith("cover_col_") and not styles.theme_get(plugin, "cover_colors_custom", False, design=design):
            value = None  # chosen once, and not in use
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
