# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The theme editor (P-241, agreed with BroNik on 2026-12-24): the player itself, made smaller, on top; a tap on its
cover, title or button puts that part's sliders and colors below it, and the theme's text is on the second tab.

A window of its own over the player's (sculpt.Stage draws the plate with a window in it), so the player's gestures do
not get the taps. While a slider moves only what it changes is drawn again (ThemeEditor.lightly); when the finger lets
go the whole player takes the theme, the theme goes into its file, and "undo" gets one step.

Under the theme's own controls stand the player's settings of the same part (P-262, part_settings.py): what a tap on the
cover does, Canvas, where the lyrics come from."""

import colorsys
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Float as JFloat, Integer as JInteger, Long as JLong

from . import m3e, part_settings, style_parts, styles, themes
from .common import (COLORS, MODE_LYRICS, MODE_PLAYER, PANEL_ACTIVE, PANEL_LIBRARY, PANEL_QUEUE, PANEL_SEARCH, PANEL_SETTINGS,
                     PANEL_STACKS, PLAY_STYLES, SEEK_STYLES, VIS_COLORS, VIS_STYLES, _dp, _log, fenced_scroll, sculpt_method)
from .ext_ui import ExtScreen
from .i18n import tr

LIGHT_S = 0.05  # a moving slider draws the player again this often at most
CODE_MS = 700  # the text is read this long after the last letter
STEPS = 60  # as many changes can be taken back
STAGE = 0.47  # of the screen's height is the small player's
ON_PLAYER, ON_LYRICS, ON_HOME, ON_SONGS, ON_QUEUE = range(5)  # what the small player shows with a part

# (part, its name, the page it is seen on, the blocks of the theme's text it is made of)
PARTS = (
    ("cover", "Обложка", ON_PLAYER, ("cover",)),
    ("page", "Расположение", ON_PLAYER, ("page",)),
    ("title", "Название", ON_PLAYER, ("title",)),
    ("author", "Автор", ON_PLAYER, ("author",)),
    ("tools", "Ряд кнопок", ON_PLAYER, ("tools",)),
    ("background", "Фон", ON_PLAYER, ("background",)),
    ("colors", "Цвета", ON_PLAYER, ("colors", "colors-from")),
    ("seek", "Полоска", ON_PLAYER, ("seek",)),
    ("play", "Кнопка плея", ON_PLAYER, ("play",)),
    ("bars", "Визуализатор", ON_PLAYER, ("bars",)),
    ("lyrics", "Текст песни", ON_LYRICS, ("lyrics",)),
    ("tabs", "Нижняя панель", ON_HOME, ("tabs",)),
    ("lists", "Вид списков", ON_HOME, ("lists",)),
    ("header", "Заголовки", ON_HOME, ("header",)),
    ("tile", "Плитки", ON_HOME, ("tile",)),
    ("field", "Поле поиска", ON_HOME, ("field",)),
    ("mini", "Мини-плеер", ON_HOME, ("mini",)),
    ("row", "Строки песен", ON_SONGS, ("row",)),
    ("button", "Кнопки и карточки", ON_SONGS, ("button", "chip", "card", "corners")),
    ("queue", "Очередь", ON_QUEUE, ("queue",)),
)
# the player's blocks (P-242) by name; a tap on one that is no part of its own opens "Расположение"
BLOCKS = {"cover": "Обложка", "title": "Название и автор", "tools": "Ряд инструментов", "seek": "Полоска и время", "play": "Плей и перемотка",
          "volume": "Громкость", "words": "Далее и Текст"}
PLAIN = ("volume", "words")
PART = {part[0]: part for part in PARTS}
BLOCK_PART = {block: part[0] for part in PARTS for block in part[3]}

# what a property is called: by (block, property), else by the property alone
NAMES = {
    ("page", "blocks"): "Порядок блоков", ("page", "bottom"): "Отступ снизу", ("page", "cover-gap"): "Отступ у обложки",
    ("page", "title-gap"): "Отступ над названием", ("page", "tools-gap"): "Отступ над инструментами", ("page", "seek-gap"): "Отступ над полоской",
    ("page", "play-gap"): "Отступ над кнопками", ("page", "volume-gap"): "Отступ над громкостью", ("page", "words-gap"): "Отступ над словами внизу",
    ("page", "margin"): "Отступ от краёв", ("page", "align"): "Выравнивание", ("corners", "scale"): "Скругление кнопок и плашек",
    ("cover", "quality"): "Качество песни", ("cover", "shadow"): "Тень", ("background", "style"): "Вид фона",
    ("background", "blur"): "Сила размытия", ("background", "shade"): "Затемнение снизу", ("background", "under-tabs"): "Свечение под вкладками",
    ("colors", "accent"): "Главный цвет", ("colors", "background"): "Цвет фона", ("colors", "text"): "Цвет текста",
    ("colors-from", "background"): "Откуда цвет: фон", ("colors-from", "controls"): "Откуда цвет: кнопки", ("colors-from", "tabs"): "Откуда цвет: вкладки",
    ("colors-from", "mini"): "Откуда цвет: мини-плеер", ("colors-from", "bars"): "Откуда цвет: визуализатор",
    ("seek", "style"): "Вид полоски", ("seek", "one-ui"): "Версия One UI", ("seek", "time"): "Время справа", ("seek", "beat"): "Двигается в такт",
    ("play", "style"): "Вид кнопки", ("play", "glow"): "Свечение", ("play", "motion"): "Меняет форму", ("play", "beat"): "Пульсирует в такт",
    ("bars", "above"): "Над обложкой", ("bars", "below"): "Под обложкой", ("bars", "shape"): "Форма столбиков", ("bars", "color"): "Цвет столбиков",
    ("bars", "count"): "Количество столбиков", ("bars", "fixed"): "Не уменьшать вместе с обложкой", ("bars", "with-lyrics"): "Когда открыт текст",
    ("tabs", "labels"): "Подписи под значками", ("tabs", "marker"): "Отметка открытой вкладки",
    ("header", "size"): "Размер главного заголовка", ("header", "heavy"): "Жирный заголовок", ("header", "inner-size"): "Размер на внутренних экранах",
    ("header", "section-size"): "Размер разделов", ("header", "preview-size"): "Размер подборок",
    ("row", "cover"): "Обложка в строке", ("queue", "cover"): "Обложка в строке", ("mini", "cover"): "Размер обложки",
    ("mini", "cover-radius"): "Скругление обложки", ("mini", "side"): "Отступ по бокам", ("queue", "current"): "Играющая песня",
    ("chip", "chosen"): "Выбранный фильтр", ("chip", "height"): "Высота фильтров", ("chip", "radius"): "Скругление фильтров",
    ("card", "radius"): "Скругление карточек", ("button", "radius"): "Скругление кнопок",
    ("page", "corner-button"): "Кнопка справа сверху", ("cover", "carousel"): "Карусель обложек", ("cover", "pause-size"): "Размер на паузе",
    ("cover", "pause-shadow"): "Тень тает на паузе", ("page", "now-playing"): "«Сейчас играет» сверху",
    ("page", "handle"): "Ручка вместо шапки", ("title", "album"): "Альбом под автором", ("title", "more-disc"): "Круг под ⋯",
    ("tools", "buttons"): "Кнопки в ряду", ("tools", "names"): "Подписи под кнопками", ("tools", "plate"): "Подложка под кнопками",
    ("play", "skips"): "Плей и перемотка", ("lyrics", "soft-edges"): "Мягкие края текста", ("lyrics", "backdrop"): "Обложка за текстом",
    ("lyrics", "lines"): "Строки текста", ("lyrics", "screen"): "Экран текста", ("tabs", "bar"): "Панель и мини-плеер",
    ("lists", "from"): "Списки, плитки и поля из дизайна",
    ("background", "cover-glow"): "Свечение от обложки", ("seek", "line"): "Полоска Material 3", ("play", "shape"): "Форма кнопки Play",
    ("play", "morph"): "Кнопки меняют форму", ("play", "springs"): "Пружинные движения", ("lyrics", "size"): "Размер шрифта текста",
    ("lyrics", "sweep"): "Пословная заливка", ("lyrics", "blur"): "Размытие неактивных строк", ("lyrics", "alone"): "Прятать всё, кроме текста",
    ("lyrics", "alone-after"): "Скрытие через", ("lyrics", "instrumental"): "Экран инструментала", ("tabs", "dock"): "Расположение дока",
    ("tabs", "compact"): "Компактный док", ("tabs", "names"): "Подписи вкладок дока", ("tabs", "glass"): "Живое стекло дока",
    ("row", "list"): "Стиль списков", ("row", "compact"): "Компактные строки", ("tile", "carousel"): "Карусель альбомов",
    "size": "Размер", "weight": "Толщина", "radius": "Скругление", "height": "Высота", "align": "Выравнивание", "padding": "Отступ по бокам",
    "gap": "Промежуток", "title-size": "Размер названия", "title-weight": "Толщина названия", "author-size": "Размер автора", "divider": "Линия между строками",
}
_ALIGN = {"start": "Слева", "center": "По центру", "end": "Справа"}
_WEIGHT = {"normal": "Обычная", "bold": "Жирная"}
_FROM = {"auto": "Как в плеере", "cover": "С обложки", "telegram": "Из темы Telegram"}
# what a word is called: by (block, property), else by the property alone
WORDS = {
    "align": _ALIGN, "weight": _WEIGHT, "title-weight": _WEIGHT,
    ("cover", "quality"): {"none": "Не показывать", "under": "Под обложкой", "corner": "В углу обложки", "times": "Между временем"},
    ("tools", "plate"): {"none": "Нет", "pills": "У каждой своя", "joined": "Группа Material 3"},
    ("play", "skips"): {"plain": "Обычные", "big": "Большие, без фона", "material": "Material 3"},
    ("lyrics", "lines"): {"own": "Обычные", "material": "Material 3"},
    ("lyrics", "screen"): {"own": "Обычный", "material": "Material 3"},
    ("tabs", "bar"): {"own": "Обычные", "material": "Material 3"},
    ("lists", "from"): {themes.BASE_WORDS[design]: label for design, label in styles.DESIGN_CHOICES},
    ("page", "corner-button"): {"none": "Нет", "queue": "Очередь", "lyrics": "Текст", "like": "Лайк", "equalizer": "Эквалайзер", "info": "О треке"},
    ("seek", "line"): {"wave": "Волна M3E", "thin": "Тонкая", "capsule": "Капсула"},
    ("play", "shape"): {"square": "Квадрат 20dp", "capsule": "Капсула", "cookie": "Cookie 12"},
    ("lyrics", "instrumental"): {"shape": "Фигура M3E", "dots": "Точки"},
    ("tabs", "dock"): {"floating": "Плавающий", "attached": "Прижатый"},
    ("row", "list"): {"segments": "Сегменты M3E", "flat": "Плоский"},
    ("background", "style"): dict(zip(themes._BACK.values, styles.BACKDROP_LABELS)),
    ("seek", "style"): dict(zip(themes._SEEK.values, SEEK_STYLES)),
    ("seek", "one-ui"): {"v6": "One UI 6", "v7": "One UI 7", "v8-5": "One UI 8.5", "v9": "One UI 9"},
    ("seek", "time"): {"left": "Сколько осталось", "total": "Вся длина"},
    ("play", "style"): {themes._PLAY.write(value): label for label, value in PLAY_STYLES},
    ("bars", "shape"): dict(zip(("square", "round"), VIS_STYLES)),
    ("bars", "color"): dict(zip(("layers", "smooth", "single"), VIS_COLORS)),
    ("bars", "with-lyrics"): {"above-title": "Над названием", "top": "Сверху", "off": "Выключен"},
    ("tabs", "marker"): {"line": "Полоска", "pill": "Таблетка", "none": "Нет", "floor": "Свет снизу"},
    ("chip", "chosen"): {"tint": "Подкрашен", "accent": "Главный цвет", "inverse": "Цвет текста"},
    ("queue", "current"): {"plate": "Плашка", "tonal": "Мягкий цвет", "accent": "Главный цвет", "band": "Полоса", "card": "Карточка"},
}
# choices a design has no use for: Material 3 has the quality between the times, and its corner always has a button
NOT_IN = {styles.DESIGN_M3E: {("cover", "quality"): ("under",), ("page", "corner-button"): ("none",)}}


def _material(block, prop):
    """Works while this word says Material 3."""
    return lambda say: say(block, prop) == themes.FIELDS[block][prop].kind.read("material")


def _own(block, prop):
    material = _material(block, prop)
    return lambda say: not material(say)


_BAR, _LINES, _LISTS, _SKIPS = _material("tabs", "bar"), _material("lyrics", "lines"), _material("lists", "from"), _material("play", "skips")


def _SCREEN(say):
    return _BAR(say) and _material("lyrics", "screen")(say)


def _springy(say):
    """Something of Material 3's moves in this theme."""
    return any(has(say) for has in (_BAR, _LISTS, _SKIPS)) or say("tools", "plate") != "none"


def _row_there(say):
    return "tools" in say("page", "blocks")


# a property -> whether it does something with the others as they are; say(block, property): the theme's value now
WORKS = {
    ("page", "now-playing"): lambda say: not say("page", "handle"),
    ("cover", "pause-shadow"): lambda say: say("cover", "shadow"),
    ("tools", "buttons"): _row_there, ("tools", "names"): _row_there, ("tools", "plate"): _row_there,
    ("seek", "one-ui"): lambda say: say("seek", "style") == themes._SEEK.values["one-ui"],
    ("seek", "line"): lambda say: say("seek", "style") == themes._SEEK.values["by-design"],
    ("play", "shape"): lambda say: _SKIPS(say) and say("play", "style") == themes._PLAY.values["by-design"],
    ("play", "morph"): _springy, ("play", "springs"): _springy,
    ("lyrics", "size"): _LINES, ("lyrics", "sweep"): _LINES, ("lyrics", "blur"): _LINES,
    ("lyrics", "soft-edges"): lambda say: not _SCREEN(say), ("lyrics", "backdrop"): lambda say: not _SCREEN(say),
    ("lyrics", "alone"): _SCREEN, ("lyrics", "instrumental"): _SCREEN,
    ("lyrics", "alone-after"): lambda say: _SCREEN(say) and say("lyrics", "alone"),
    ("tabs", "labels"): _own("tabs", "bar"), ("tabs", "marker"): _own("tabs", "bar"),
    ("tabs", "dock"): _BAR, ("tabs", "glass"): _BAR,
    ("tabs", "compact"): lambda say: _BAR(say) and say("tabs", "dock") == 0,
    ("tabs", "names"): lambda say: _BAR(say) and (say("tabs", "dock") != 0 or not say("tabs", "compact")),
    ("row", "list"): _LISTS, ("row", "compact"): _LISTS, ("tile", "carousel"): _LISTS,
}
WORKS.update({("mini", prop): _own("tabs", "bar") for prop in themes.FIELDS["mini"]})
LEADS = (("lyrics", "alone"), ("tabs", "compact"), ("page", "handle"), ("cover", "shadow"))  # switches other controls come and go with
SWATCHES = (0xFF5AA0, 0xFF6B57, 0xFFB03A, 0xF4E04D, 0x69D36E, 0x35C9B4, 0x4AA8FF, 0x7B7CFF, 0xB26BFF, 0xFFFFFF, 0x9AA0A6, 0x16131A)


def name_of(block, prop):
    return tr(NAMES.get((block, prop)) or NAMES[prop])


def words_of(block, prop, base=None):
    """(the file's word, what it is called) of every choice this design has."""
    called = WORDS.get((block, prop)) or (_FROM if block == "colors-from" else WORDS[prop])
    without = NOT_IN.get(base, {}).get((block, prop), ())
    return [(word, tr(called[word])) for word in themes.FIELDS[block][prop].kind.values if word not in without]


def value_now(plugin, theme, block, prop):
    """What the player is drawn with: the theme's own value, or what it leaves to its design and to the settings."""
    field = themes.FIELDS[block][prop]
    if (block, prop) in theme.values:
        return theme.values[block, prop]
    if field.place == "set":
        style = styles.STYLES[theme.base]
        said = m3e.said(plugin, field.attr) if style.material else None
        if said is None:
            said = styles.theme_default(theme.base, field.attr, field.born if style.material else field.others)
        return themes.in_times(style, said) if prop == "quality" else said
    if field.place in ("style", "look"):
        style = theme.style()
        return getattr(style if field.place == "style" else style.look, field.attr, None)
    return field.born


def step_of(kind):
    if kind.unit == "%":
        return 5.0
    if kind.high <= 3:
        return 0.05
    return 1.0 if kind.whole or kind.unit == "dp" else 0.5


def fields_of(part, base):
    """(block, property, field) of a part, those this design has a use for."""
    return [(block, prop, field) for block in PART[part][3] for prop, field in themes.FIELDS[block].items() if base not in field.skip]


def gap_works(attr, order):
    """Whether a gap does something with this order: the first block next to the cover stands by the cover's own gap, and
    the topmost by the header."""
    over = themes.GAPS.get(attr)
    if over is None or over == "cover":
        return True
    at = order.index(over) if over in order else 0
    return at > 0 and order[at - 1] != "cover"


def moved_in(whole, names, order):
    """The whole order after some of its names changed places among themselves: the rest, not on the page, keep theirs."""
    left = iter(order)
    return tuple(next(left) if name in names else name for name in whole)


class _Run(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        action = self.action
        if action is not None:
            action()


class _Insets(dynamic_proxy(jclass("android.view.View$OnApplyWindowInsetsListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onApplyWindowInsets(self, view, insets):
        if self.action is not None:
            self.action(int(insets.getSystemWindowInsetTop()), int(insets.getSystemWindowInsetBottom()))
        return insets


class ThemeEditor:
    """The window: the small player, the panel under it, back and undo beside it."""

    def __init__(self, player, made=False, back=False):
        self.player, self.plugin = player, player.plugin
        self.made = made  # the copy was made for this editing: with nothing changed it goes again
        self.back = back
        self.born = styles.active_theme.text
        self.theme_id = styles.active_theme.id
        self.history = []
        self.before = None  # the text before the slider that moves now
        self.light_at = 0.0
        self.page = ON_PLAYER
        self.part = "cover"
        self.marked = None  # the block framed while "Расположение" is open: the one tapped or moved
        self.screen = self.stage = self.panel = self.root = self.dialog = self.insets = self.keys = None
        self.runs = []
        self.boxes = []
        self.dragged = ((), ())  # what a finger can drag on the small player: the blocks' names, the words of the tools' buttons
        self.options = None  # settings_ui.sheet_options, once a setting of the client's is changed
        self.edges = (0, 0)  # the status bar and what is at the bottom: the navigation bar or the keyboard
        self.scale = 0.0
        self.closing = self.coloring = False
        self.colored = None

    @property
    def theme(self):
        return styles.active_theme

    # -- the window

    def show(self):
        from .song_info import Dismissed
        from .tag_ui import BackKey
        player, context = self.player, self.player.context
        if player.mode() != MODE_PLAYER:
            player.set_mode(MODE_PLAYER)
        player.show_tab(PANEL_ACTIVE)
        owner = player.ensure_stack(PANEL_LIBRARY, self.plugin.sheet_fields.get(player.sheet, "colors"))
        FrameLayout = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        self.root = FrameLayout(context)
        tapped, dropped = _Run(lambda: self.guarded(self.tapped)), _Run(lambda: self.guarded(self.dropped))
        self.runs += [tapped, dropped]
        self.screen = EditorScreen(owner, self)
        self.stage = FrameLayout(context)  # the plate hangs itself in it: Python never holds a view of its own DEX
        sculpt_method("sculpt.Stage", "attach").invoke(None, self.stage, JInteger(self.solid()), JInteger(owner.color("accent")), tapped, dropped)
        self.root.addView(self.stage, Params(-1, -1))
        self.panel = FrameLayout(context)
        self.panel.setClickable(True)
        self.panel.addView(self.screen.view, Params(-1, -1))
        self.root.addView(self.panel, Params(-1, 0, 80))  # at the bottom
        self.back_button, self.undo_button = self.screen.ways
        self.root.addView(self.back_button, Params(_dp(48), _dp(48), 48 | 3))
        self.root.addView(self.undo_button, Params(_dp(48), _dp(48), 48 | 5))
        self.insets = _Insets(self.insets_are)
        self.root.setOnApplyWindowInsetsListener(self.insets)
        dialog = jclass("android.app.Dialog")(context, 16973840)  # Theme_Translucent_NoTitleBar
        dialog.setContentView(self.root)
        dialog.setOnDismissListener(Dismissed(self.release))
        self.keys = BackKey(lambda: self.guarded(self.back_pressed))
        dialog.setOnKeyListener(self.keys)
        window = dialog.getWindow()
        window.setBackgroundDrawable(jclass("android.graphics.drawable.ColorDrawable")(0))
        window.setLayout(-1, -1)
        window.clearFlags(2)  # FLAG_DIM_BEHIND
        window.addFlags(0x100 | 0x10000 | -0x80000000)  # LAYOUT_IN_SCREEN, LAYOUT_INSET_DECOR, DRAWS_SYSTEM_BAR_BACKGROUNDS
        window.setStatusBarColor(0)
        window.setNavigationBarColor(0)
        window.setSoftInputMode(16)  # ADJUST_RESIZE: the keyboard comes as an inset
        window.setWindowAnimations(0)
        self.dialog = dialog
        player.theme_editor = self
        self.panel.setVisibility(4)
        self.paint()
        dialog.show()
        self.root.post(self.run(self.arrive))

    def run(self, action):
        made = _Run(lambda: self.dialog is not None and self.guarded(action))
        self.runs.append(made)
        return made

    def guarded(self, action, *args):
        try:
            action(*args)
        except Exception as e:
            self.plugin.report("theme editor", e)

    def solid(self):
        owner = self.screen.owner
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        solid = ColorUtils.setAlphaComponent(owner.color("background"), 255)
        # a little off the player's own background, or the small player has no edges
        return int(ColorUtils.blendARGB(solid, ColorUtils.setAlphaComponent(owner.color("text"), 255), jfloat(0.07)))

    def paint(self):
        """The plate and the panel in the player's colors of now."""
        owner = self.screen.owner
        sculpt_method("sculpt.Stage", "colors").invoke(None, self.stage, JInteger(self.solid()), JInteger(owner.color("accent")))
        shape = jclass("android.graphics.drawable.GradientDrawable")()
        shape.setColor(jint(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("background"), 255)))
        r = float(_dp(24))
        shape.setCornerRadii(jarray(jfloat)([r, r, r, r, 0.0, 0.0, 0.0, 0.0]))
        self.panel.setBackground(shape)
        self.undo_button.setAlpha(1.0 if self.history else 0.35)
        light = jclass("androidx.core.graphics.ColorUtils").calculateLuminance(jint(self.solid())) > 0.5
        bars = 0x400 | 0x200 | 0x100 | (0x2000 | 0x10 if light else 0)  # dark icons in the system's bars on a light plate
        decor = self.dialog.getWindow().getDecorView()
        if decor.getSystemUiVisibility() != bars:
            decor.setSystemUiVisibility(bars)

    def colors_came(self, owner):
        """The player's colors changed (a new song, a color of the theme): it fires on every frame of their way there,
        and the panel follows a few times a second."""
        if self.screen is None or owner is not self.screen.owner or self.coloring:
            return
        self.coloring = True
        run_on_ui_thread(self.recolor, 120)

    def recolor(self):
        self.coloring = False
        if self.dialog is None or self.closing:
            return
        colors = tuple(self.screen.owner.color(role) for role in ("accent", "background", "text", "tonal"))
        if colors == self.colored:
            return
        self.colored = colors
        self.guarded(self.screen.retint)
        self.guarded(self.paint)
        run_on_ui_thread(lambda: self.dialog is not None and not self.closing and colors == self.colored and self.guarded(self.repaint_rows), 400)

    def repaint_rows(self):
        """Sliders and plates keep the colors they were made with: the rows again, never under a finger."""
        if self.before is None and self.screen.tab == 0:
            self.screen.show_look_kept()

    def insets_are(self, top, bottom):
        if self.root.getResources().getConfiguration().orientation == 2:  # turned on its side: there is no room for both
            self.root.post(self.run(self.dismiss))
            return
        if (top, bottom) == self.edges:
            return
        self.edges = (top, bottom)
        if self.scale:
            self.root.post(self.run(self.place_panel))

    def arrive(self):
        self.scale = 1.0
        layout = self.player.layout
        width, height = self.root.getWidth(), self.root.getHeight()
        if width > height:  # turned meanwhile
            self.dialog.dismiss()
            return
        self.place_panel()
        self.panel.setTranslationY(float(height))
        self.panel.setVisibility(0)
        tall = (height - self.edges[0]) * STAGE
        self.scale = tall / float(layout.getHeight())
        left = (width - layout.getWidth() * self.scale) / 2.0
        self.fit(self.scale, left, float(self.edges[0] + _dp(4)), _dp(18), 360, self.arrived)

    def fit(self, scale, left, top, radius, ms, done):
        run = self.run(done)
        sculpt_method("sculpt.Stage", "fit").invoke(None, self.stage, self.player.layout, self.panel, JFloat(scale), JFloat(left), JFloat(top),
                                                   JFloat(float(radius)), JLong(ms), run)

    def arrived(self):
        self.place_parts()
        sculpt_method("sculpt.Stage", "hint").invoke(None, self.stage)

    def typing(self):
        return self.edges[1] > _dp(160)

    def place_panel(self):
        """Under the small player; with the keyboard open it takes the whole height, the text needs it."""
        height, (top, bottom) = self.root.getHeight(), self.edges
        tall = height - top - _dp(4) if self.typing() else height - int(top + _dp(14) + (height - top) * STAGE)
        lp = self.panel.getLayoutParams()
        if lp.height != tall:
            lp.height = tall
            self.panel.setLayoutParams(lp)
        self.panel.setPadding(0, 0, 0, bottom)
        side, above = (_dp(44), 0) if self.typing() else (_dp(16), _dp(12))  # between back and undo, up there
        self.screen.top.setPadding(side, above, side, _dp(4))
        self.root.post(self.run(lambda: self.screen.repaint_tabs(self.screen.tab)))  # its pill has the old width
        for button in (self.back_button, self.undo_button):
            at = button.getLayoutParams()
            if at.topMargin != top + _dp(4):
                at.topMargin = top + _dp(4)
                at.leftMargin = at.rightMargin = _dp(8)
                button.setLayoutParams(at)

    # -- the parts on the small player

    def box(self, view, width=None):
        """A view's place in the player, px of the player at its own size."""
        if view is None or view.getVisibility() != 0 or view.getWidth() == 0:
            return None
        at, base = jarray(jint)([0, 0]), jarray(jint)([0, 0])
        view.getLocationInWindow(at)
        self.player.layout.getLocationInWindow(base)
        scale = float(self.player.layout.getScaleX())
        left, top = (at[0] - base[0]) / scale, (at[1] - base[1]) / scale
        return left, top, left + (width or view.getWidth()), top + view.getHeight()

    def rects(self):
        """[(part, its box)] of the page shown; the first wins where two lie over each other."""
        player, layout = self.player, self.player.layout
        width, found = layout.getWidth(), []
        dock = None if player.panel_hidden else tuple(float(v) for v in player.dock_box())
        if dock is not None:
            found.append(("tabs", dock))
        if self.page in (ON_PLAYER, ON_LYRICS):
            for part, switcher in (("title", player.titleView), ("author", player.artistView)):
                label = switcher.getTextView()
                box = self.box(label)
                if box is not None and label.getText() is not None:
                    text = min(float(label.getWidth()), float(label.getPaint().measureText(str(label.getText()))))
                    found.append((part, (box[0], box[1], box[0] + max(text, float(_dp(40))), box[3])))
            controls = self.box(player.controlsView)
            if controls is not None:
                middle, half = (controls[0] + controls[2]) / 2.0, _dp(36)
                found.append(("play", (middle - half, controls[1], middle + half, controls[3])))
            line = self.box(player.seekBar)
            if line is not None:
                found.append(("seek", (line[0], line[1] + _dp(38), line[2], line[3])))
            found += [(name, self.block_box(name)) for name in ("tools",) + PLAIN]
            if self.page == ON_LYRICS:
                found.append(("lyrics", self.box(player.lyricsView)))
            else:
                cover = self.plugin.morph.place(player)
                if cover is not None:
                    left, top, side = cover[:3]
                    tall = _dp(44)
                    found += [("cover", (left, top, left + side, top + side)), ("bars", (left, top - tall, left + side, top)),
                              ("bars", (left, top + side, left + side, top + side + tall))]
            return [(part, box) for part, box in found if box is not None]
        mini = player.mini
        if mini is not None and mini.shown:
            found.append(("mini", self.box(mini.card)))
        if self.page == ON_QUEUE:
            found.append(("queue", (0.0, 0.0, float(width), float(layout.getHeight()))))
        else:
            top = float(self.plugin.layout_fields.int(layout, "contentTop"))
            found.append(("header", (0.0, top, float(width), top + _dp(60))))
            if self.page == ON_HOME:
                found.append(("field", (0.0, top + _dp(60), float(width), top + _dp(116))))
            found.append(("tile" if self.page == ON_HOME else "row", (0.0, top + _dp(116), float(width), float(layout.getHeight()))))
        return [(part, box) for part, box in found if box is not None]

    def block_box(self, name):
        """A whole block's box: from edge to edge of the text, as high as the block is."""
        style = self.player.style
        if name == "cover":
            cover = self.plugin.morph.place(self.player)
            return None if cover is None else (cover[0], cover[1], cover[0] + cover[2], cover[1] + cover[2])
        span = style.span(name)
        if span is None:
            return None
        left, right, _ = style.edges()
        return left - _dp(6), span[0], right + _dp(6), span[1]

    def place_parts(self):
        """The boxes a tap is told by, what can be dragged, and the frame on the part chosen."""
        if not self.place_cards():
            return self.place_soon(300)  # a finger holds a card now: the boxes have to stay with it
        self.boxes = self.rects()
        flat = [float(v) for _, box in self.boxes for v in box]
        sculpt_method("sculpt.Stage", "parts").invoke(None, self.stage, jarray(jfloat)(flat))
        box = next((box for part, box in self.boxes if part == self.part), None)
        if self.part in ("tile", "row", "queue", "lyrics"):
            box = None  # nearly the whole page: the frame would only cut it
        elif self.part == "page" and self.marked is not None:
            box = self.block_box(self.marked)
        sculpt_method("sculpt.Stage", "pick").invoke(None, self.stage, *(JFloat(float(v)) for v in (box or (0, 0, 0, 0))))

    def cards(self):
        """([(block, its box)], [(word, its button's box)]) of what may change places on the page shown (P-263)."""
        player, style = self.player, self.player.style
        if self.page != ON_PLAYER or player.landscape or player.mode() != MODE_PLAYER:
            return [], []  # lying down the page has the design's own order
        blocks = [(name, box) for name, box in ((name, self.block_box(name)) for name in style.order()) if box is not None]
        span, middles = style.span("tools"), []
        for word in style.row_words() if span is not None else ():
            box = self.box(getattr(player, style_parts.TOOLS[word][0], None))
            if word in style.row and box is not None:  # the way to the Queue without a tab bar comes and goes by itself
                middles.append((word, (box[0] + box[2]) / 2.0))
        middles.sort(key=lambda found: found[1])
        if len(middles) < 2:
            return blocks, []
        half = min(other[1] - one[1] for one, other in zip(middles, middles[1:])) / 2.0 - _dp(3)
        return blocks, [(word, (middle - half, span[0], middle + half, span[1])) for word, middle in middles] if half > 0 else []

    def place_cards(self):
        """The boxes of what can be dragged. False while one is: they are cut from the player as it was."""
        found = self.cards()
        flat = [jarray(jfloat)([float(v) for _, box in some for v in box]) for some in found]
        if not sculpt_method("sculpt.Stage", "cards").invoke(None, self.stage, *flat, self.player.sheet.getWindow()):
            return False
        self.dragged = tuple(tuple(name for name, _ in some) for some in found)
        return True

    def dropped(self):
        """A card was let go on another place: the theme gets the new order, and the part that holds it opens."""
        said = [int(v) for v in sculpt_method("sculpt.Stage", "dropped").invoke(None, self.stage)]
        names = self.dragged[said[0]] if said else ()
        if len(said) != len(names) + 2 or not names:
            return self.place_soon(0)
        style, held = self.theme.style(), names[said[1]]
        whole = style.row if said[0] else style.blocks
        moved = moved_in(whole, names, [names[at] for at in said[2:]])
        if set(names) - set(whole) or moved == tuple(whole):
            return self.place_soon(0)  # "undo" was quicker than the card
        other, self.part = self.part != ("tools" if said[0] else "page"), "tools" if said[0] else "page"
        if said[0]:
            self.reorder_tools(moved)
        else:
            self.reorder(held, moved)
        if other:
            self.screen.to_top()

    def tapped(self):
        index = int(sculpt_method("sculpt.Stage", "tapped").invoke(None, self.stage))
        if 0 <= index < len(self.boxes):
            part = self.boxes[index][0]
        else:
            part = {ON_PLAYER: "background", ON_LYRICS: "lyrics", ON_HOME: "tile", ON_SONGS: "row", ON_QUEUE: "queue"}[self.page]
        self.choose(part)

    def choose(self, part):
        """A part tapped on the player or in the strip: its page comes up, its settings stand below."""
        self.marked = part if part in PLAIN else None
        part = "page" if part in PLAIN else part
        other, self.part = part != self.part, part
        page = PART[part][2]
        if page != self.page and not (part in ("title", "author", "tools", "seek", "play") and self.page == ON_LYRICS):
            self.turn_to(page)
        self.screen.show_look()
        if other:
            self.screen.to_top()
        self.place_soon(60)

    def turn_to(self, page):
        player, was, self.page = self.player, self.page, page
        if was == ON_LYRICS:
            player.set_mode(MODE_PLAYER)
        if page in (ON_PLAYER, ON_LYRICS):
            player.show_tab(PANEL_ACTIVE)
            if page == ON_LYRICS:
                player.set_mode(MODE_LYRICS)
        elif page == ON_QUEUE:
            player.show_tab(PANEL_QUEUE)
        elif page == ON_HOME:
            player.show_tab(PANEL_SEARCH)
        else:
            player.show_tab(PANEL_LIBRARY)
            if player.library is not None and len(player.library.stack) < 2:
                player.library.open_all()
        self.place_soon(500)

    def place_soon(self, ms):
        run_on_ui_thread(lambda: self.dialog is not None and not self.closing and self.guarded(self.place_parts), ms)

    # -- a change

    def live(self, block, prop, value):
        """A slider under a moving finger."""
        now = time.monotonic()
        if self.before is None:
            self.before = self.theme.text
        if now - self.light_at < LIGHT_S:
            return
        self.theme.put(block, prop, value)
        self.lightly(themes.FIELDS[block][prop])
        self.light_at = time.monotonic()

    def lightly(self, field):
        """Only what this number changes, for the time a slider moves."""
        plugin, player = self.plugin, self.player
        if field.place == "style" and field.attr in ("margin", "title_sp", "artist_sp"):
            player.style.apply()
            player.layout.requestLayout()
        elif field.attr in themes.GAPS:
            player.layout.requestLayout()
        elif field.place == "color":
            plugin.dress_colors(player)
            colors = plugin.sheet_fields.get(player.sheet, "colors")
            plugin.sheet_method("applyColors", jclass(COLORS)).invoke(player.sheet, colors)
        elif field.attr == "cover_radius_dp":
            plugin.invalidate_visual_cache()
            player.visualizer.settings = None
            player._paint_m3e_carousel()  # the covers beside it have the same corners
            player.coverView.invalidate()
            player.layout.invalidate()
        elif field.attr.startswith("vis_"):
            player.visualizer.settings = None
            player.layout.invalidate()
        elif field.attr == "m3e_lyrics_size" and player.effects is not None:
            player.effects.sync_m3e(force=True)
        elif field.attr == "pause_scale":
            plugin.frame.push()

    def done(self, block, prop, value):
        """A change that stays."""
        field = themes.FIELDS[block][prop]
        before, self.before = self.before or self.theme.text, None
        self.theme.put(block, prop, value)
        if field.attr == "cover_carousel":
            self.theme.put("bars", "fixed", False)  # another cover: the bars are scaled to it again
        elif (block, prop) == ("lyrics", "screen") and value == "material":
            self.theme.put("tabs", "bar", "material")  # its mini player stands under these lyrics
        elif (block, prop) == ("tabs", "bar") and value == "own" and self.theme.style().screen == "material":
            self.theme.put("lyrics", "screen", "own")
        elif (block, prop) == ("background", "cover-glow") and value and self.player.backdrop is not None:
            from .styles import BACKDROP_GLOW
            if self.player.backdrop.kind() != BACKDROP_GLOW:
                self.theme.put("background", "style", BACKDROP_GLOW)  # the only one it is drawn over
        self.keep(before)
        self.whole(field)

    def set_own(self, row, value):
        """A setting of the player's own (part_settings.py): it holds in every design, and "undo" takes it back too."""
        was = row.read(self.plugin)
        if value == was:
            return
        self.put_own(row, value)
        self.history = (self.history + [lambda: self.put_own(row, was)])[-STEPS:]
        self.paint()

    def put_own(self, row, value):
        row.write(self, value)
        if self.page not in (ON_PLAYER, ON_LYRICS):
            self.fill_page()
        self.place_soon(80)

    def tell(self, event):
        """The client's sheet hears that a setting of the client's changed."""
        from .settings_ui import sheet_options, tell_sheet
        if self.options is None:
            self.options = sheet_options(self.plugin, self.player.sheet)
        tell_sheet(self.options, event)

    def reorder(self, name, order):
        """The blocks in another order, or one of them hidden or back."""
        whole = styles.whole_order(self.theme.base, order)
        if whole == tuple(self.theme.style().blocks):
            self.screen.say(tr("Без этого блока не открыть текст песни."))
        else:
            self.done("page", "blocks", whole)
        self.marked = name if name in whole else None
        self.screen.show_look_kept()

    def reorder_tools(self, row):
        """The buttons of the tools' row in another order, or one of them taken out or put in."""
        if len(row) > style_parts.MOST_TOOLS:
            self.screen.say(tr("В ряду помещается не больше %d кнопок.") % style_parts.MOST_TOOLS)
        elif not row:
            self.screen.say(tr("Одна кнопка остаётся. Весь ряд прячется в «Расположении»."))
        else:
            self.done("tools", "buttons", styles.whole_row(self.theme.base, row))
        self.screen.show_look_kept()

    def keep(self, before):
        """The text before a change goes to "undo", the one after it into the file."""
        if before != self.theme.text:
            self.history = (self.history + [before])[-STEPS:]
        themes.store(self.plugin).save(self.theme)

    def whole(self, field=None):
        """The whole player takes the theme. field: the only one that changed."""
        if self.player.borrows():
            m3e.apply_java(self.plugin, force=True)
        self.plugin.settings_changed()
        if (field is None or field.place == "look" or field.attr.startswith("m3e_") or field.attr in ("lists", "bar", "tab_labels")) and self.page not in (ON_PLAYER, ON_LYRICS):
            self.fill_page()
        self.paint()
        self.place_soon(80)

    def fill_page(self):
        """The tab shown is built again, with the look's new numbers."""
        player = self.player
        if self.page == ON_QUEUE:
            if player.queue_screen is not None:
                player.queue_screen.hide()
                player.queue_screen.show()
            return
        stack = next((stack for panel, stack in player.stacks() if panel == player.active_tab and panel in PANEL_STACKS), None)
        if stack is not None:
            stack.hide()
            stack.show()
            stack.root.animate().cancel()
            stack.root.setAlpha(1.0)
            if self.page == ON_SONGS and len(stack.stack) < 2:
                stack.open_all()

    def read(self, text, keep=True):
        """The theme as this text says it, from the code tab, "undo" or "as in the design"."""
        before, theme = self.theme.text, themes.read(text)
        theme.id = self.theme.id
        if theme.base != self.theme.base:
            self.plugin.set_setting("player_design", theme.base)
        styles.active_theme = theme
        if keep:
            self.keep(before)
        else:
            themes.store(self.plugin).save(theme)
        self.whole()
        return theme

    def undo(self):
        if not self.history:
            self.screen.say(tr("Отменять нечего."))
            return
        last = self.history.pop()
        if callable(last):
            last()
            self.paint()
        else:
            self.read(last, keep=False)
        self.screen.refill()

    def restore(self, part):
        """The part as the design has it."""
        whole = themes.of_design(self.theme.base, self.theme.name)
        text = self.theme.text
        fields = fields_of(part, self.theme.base)
        if part == "lists":  # its rows and tiles come with it
            fields += [(block, prop, field) for block, names in themes.FIELDS.items() for prop, field in names.items() if field.place == "look"]
        else:
            whole.put_look(self.theme.style().lists)
        for block, prop, field in fields:
            if (block, prop) in whole.values and self.theme.values.get((block, prop), self) != whole.values[block, prop]:
                text = themes.change(text, block, prop, field.kind.write(whole.values[block, prop]))
        if text != self.theme.text:
            self.read(text)
        self.screen.show_look()

    # -- the way out

    def back_pressed(self):
        if self.typing():
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.screen.field or self.root)
        else:
            self.close()

    def close(self):
        if self.closing or self.dialog is None:
            return
        self.closing = True
        self.screen.finish_code()
        jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.root)
        self.drop_unchanged()
        if self.back:
            if self.page == ON_LYRICS:
                self.player.set_mode(MODE_PLAYER)
            self.player.show_tab(PANEL_SETTINGS)
            self.player.settings.open_link("themes", "")
        elif self.page != ON_PLAYER:
            self.turn_to(ON_PLAYER)
        sculpt_method("sculpt.Stage", "pick").invoke(None, self.stage, *(JFloat(0.0),) * 4)
        for button in (self.back_button, self.undo_button):
            button.animate().alpha(0.0).setDuration(120).start()
        self.fit(1.0, 0.0, 0.0, 0.0, 300, self.dismiss)

    def drop_unchanged(self):
        """A copy made for the editor, with nothing changed in it: the design as it was, and no copy left behind."""
        theme = self.theme
        if self.made and theme is not None and theme.id == self.theme_id and theme.text == self.born:
            self.made = False
            themes.use(self.plugin, "")
            themes.store(self.plugin).delete(theme.id)

    def dismiss(self):
        if self.dialog is not None:
            self.dialog.dismiss()

    def release(self):
        """The window is gone, by the way out or with the player."""
        dialog, self.dialog = self.dialog, None
        if dialog is None:
            return
        sculpt_method("sculpt.Stage", "release").invoke(None, self.stage, self.player.layout)
        self.insets.action = None
        self.root.setOnApplyWindowInsetsListener(None)
        self.keys.action = None
        for run in self.runs:
            run.action = None
        self.runs = []
        self.screen.dispose()
        self.drop_unchanged()
        if getattr(self.player, "theme_editor", None) is self:
            self.player.theme_editor = None
        self.screen = self.stage = self.panel = self.root = None


class EditorScreen(ExtScreen):
    """The panel: "Look" with the strip of parts and the chosen one's settings, "Code" with the theme's text."""

    LINK = None

    def __init__(self, owner, editor):
        super().__init__(owner, "")
        self.plugin = owner.plugin
        self.editor = editor
        self.sliders = []
        self.tab = 0
        self.field = self.answer = self.strip = None
        self.token = 0
        self.unread = False
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        from .kit import segments
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        self.top = top = LinearLayout(owner.context)
        row, self.repaint_tabs = segments(self, ((("msg_customize", "msg_theme"), tr("Вид")), (("msg_log", "msg_edit"), tr("Код"))), 0, self.turn)
        top.addView(row, Params(-1, -2))
        page.addView(top, Params(-1, -2))
        self.strip = jclass("android.widget.HorizontalScrollView")(owner.context)
        self.strip.setHorizontalScrollBarEnabled(False)
        page.addView(self.strip, Params(-1, -2))
        self.answer = owner.text_view(13)  # what is wrong in the text stays over it, however far it is scrolled
        self.answer.setPadding(_dp(16), _dp(4), _dp(16), _dp(4))
        self.answer.setSingleLine(False)
        self.answer.setMaxLines(4)
        self.tint_text(self.answer, "accent")
        page.addView(self.answer, Params(-1, -2))
        self.content = LinearLayout(owner.context)
        self.content.setOrientation(1)
        self.content.setPadding(0, 0, 0, _dp(24))
        self.scroll = fenced_scroll(owner.context, self.content)
        page.addView(self.scroll, Params(-1, 0, 1.0))
        self.view = page
        # made before start_body(): what is made after it loses its listeners and its colors with the rows
        self.ways = (self.icon_button(("ic_ab_back", "msg_arrow_back"), tr("Готово"), editor.close),
                     self.icon_button(("msg_reset", "msg_retry"), tr("Отменить шаг"), editor.undo))
        self.start_body()
        self.show_look()

    def say(self, text, *_):
        jclass("android.widget.Toast").makeText(self.owner.context, text, 0).show()  # the player's own notices are under this window

    def retint(self):
        super().retint()
        self.repaint_tabs(self.tab)

    def turn(self, index):
        self.tab = index
        self.repaint_tabs(index)
        self.refill()

    def refill(self):
        if self.tab == 0:
            self.show_look()
        else:
            self.show_code()

    def clear(self):
        from .kit import release_sliders
        self.finish_code()
        release_sliders(self)
        self.clear_body()
        self.field = None

    # -- the settings of a part

    def show_look(self):
        if self.tab != 0:
            self.tab = 0
            self.repaint_tabs(0)
        self.clear()
        self.strip.setVisibility(0)
        self.answer.setVisibility(8)
        self.fill_strip()
        editor = self.editor
        theme = editor.theme
        for block, prop, field in fields_of(editor.part, theme.base):
            works = WORKS.get((block, prop))
            if works is not None and not works(lambda *at: value_now(self.plugin, theme, *at)):
                continue
            if field.attr in themes.GAPS and not gap_works(field.attr, theme.style().blocks):
                continue
            self.add(block, prop, field, theme)
        self.add_restore()
        self.add_own()

    def fill_strip(self):
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(self.owner.context)
        row.setPadding(_dp(16), _dp(6), _dp(8), _dp(6))
        chosen = None
        for part, label, _, _ in PARTS:
            if not fields_of(part, self.editor.theme.base):
                continue
            pill = self.pill(tr(label), part == self.editor.part, lambda p=part: self.editor.choose(p), chip=True)
            place = Params(-2, -2)
            place.setMarginEnd(_dp(8))
            row.addView(pill, place)
            if part == self.editor.part:
                chosen = pill
        at = self.strip.getScrollX()
        self.strip.removeAllViews()
        self.strip.addView(row)
        strip = self.strip

        def bring():
            strip.scrollTo(at, 0)
            if chosen is not None:
                strip.smoothScrollTo(int(chosen.getLeft() + chosen.getWidth() / 2 - strip.getWidth() / 2), 0)
        strip.post(self.editor.run(bring))

    def add(self, block, prop, field, theme):
        kind, name = field.kind, name_of(block, prop)
        value, editor = value_now(self.plugin, theme, block, prop), self.editor
        if isinstance(kind, themes.Size):
            from .kit import slider_row
            unit = " " + kind.unit if kind.unit not in ("%", "") else kind.unit
            value = float(value if isinstance(value, (int, float)) else kind.low)
            slider_row(self, self.body, name, kind.low, kind.high, step_of(kind), value, lambda v: themes._short(v) + unit,
                       lambda v: editor.done(block, prop, int(round(v)) if kind.whole else float(v)),
                       live=lambda v: editor.live(block, prop, int(round(v)) if kind.whole else float(v)))
        elif isinstance(kind, themes.Switch):
            def turned(on):
                editor.done(block, prop, bool(on))
                if (block, prop) in LEADS:
                    self.rows_later()
            self.item_row(self.body, name, None, trailing=self.switch(bool(value), turned, name))
        elif isinstance(kind, themes.Color):
            self.add_color(block, prop, name, value)
        elif isinstance(kind, themes.Row):
            self.add_tools(name, tuple(value))
        elif isinstance(kind, themes.Blocks):
            self.add_blocks(name, tuple(value))
        else:
            self.add_words(block, prop, name, value, kind)

    def add_blocks(self, name, order):
        """The player's blocks as they stand, top to bottom."""
        base = self.editor.theme.base
        self.add_order(name, tr("Можно тянуть прямо на плеере: вверх или вниз."), order, styles.STYLES[base].blocks + styles.BLOCKS, BLOCKS,
                       styles.STYLES[base].KEPT, (tr("Выше"), tr("Ниже")),
                       self.editor.reorder, lambda block: styles.with_block(base, order, block))

    def add_tools(self, name, order):
        """The buttons in the tools' row, the first at the start."""
        base = self.editor.theme.base
        self.add_order(name, tr("Можно тянуть прямо на плеере: влево или вправо."), order, styles.tool_choices(base),
                       {word: called for word, (_, called) in style_parts.TOOLS.items()},
                       ("more",), (tr("Левее"), tr("Правее")), lambda _, row: self.editor.reorder_tools(row), lambda word: order + (word,))

    def add_order(self, name, hint, order, choices, names, kept, sides, changed, with_one):
        """A list in its order: the arrows move one, the switch hides it."""
        self.heading(name)
        self.note(self.body, hint, top=0)
        LinearLayout = jclass("android.widget.LinearLayout")
        for one in order + tuple(dict.fromkeys(other for other in choices if other not in order)):
            label, shown = tr(names[one]), one in order
            ways = LinearLayout(self.owner.context)
            ways.setGravity(16)
            for side, icon, where in ((-1, "msg_go_up", sides[0]), (1, "msg_go_down", sides[1])) if shown else ():
                at = order.index(one)
                usable = 0 <= at + side < len(order)

                def move(at=at, side=side, one=one):
                    moved = list(order)
                    moved.insert(at + side, moved.pop(at))
                    changed(one, moved)
                button = self.icon_button((icon,), "%s: %s" % (label, where), move)
                button.setEnabled(usable)
                button.setAlpha(1.0 if usable else 0.3)
                ways.addView(button, self.owner.params(44, 44))
            if one in kept:
                ways.addView(jclass("android.view.View")(self.owner.context), self.owner.params(52 if self.look.key == "m3e" else 46, 1))
            else:
                def show(on, one=one):
                    changed(one, with_one(one) if on else [other for other in order if other != one])
                ways.addView(self.switch(shown, show, label))
            self.item_row(self.body, label, None, trailing=ways)

    def heading(self, name):
        label = self.label(16, "text")
        label.setText(name)
        label.setPadding(_dp(20), _dp(12), _dp(20), _dp(4))
        self.body.addView(label, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))

    def sideways(self):
        """A row that scrolls sideways; what is added to it stands with a gap."""
        scroll = jclass("android.widget.HorizontalScrollView")(self.owner.context)
        scroll.setHorizontalScrollBarEnabled(False)
        row = jclass("android.widget.LinearLayout")(self.owner.context)
        row.setGravity(16)
        row.setPadding(_dp(20), _dp(4), _dp(12), _dp(8))
        scroll.addView(row)
        self.body.addView(scroll, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))
        return row

    def spaced(self, width=-2, height=-2):
        place = jclass("android.widget.LinearLayout$LayoutParams")(width, height)
        place.setMarginEnd(_dp(8))
        return place

    def add_words(self, block, prop, name, value, kind):
        self.heading(name)
        row, chosen = self.sideways(), None
        for word, label in words_of(block, prop, self.editor.theme.base):
            on = kind.values[word] == value and (kind.values[word] is None) == (value is None)
            pill = self.pill(label, on, lambda w=word: self.pick(block, prop, kind.values[w]), chip=True)
            row.addView(pill, self.spaced())
            chosen = pill if on else chosen
        self.bring(row, chosen)

    def bring(self, row, chosen):
        """The chosen pill of a row that scrolls sideways is in sight."""
        if chosen is not None:
            scroll = row.getParent()
            scroll.post(self.editor.run(lambda: scroll.scrollTo(max(0, chosen.getLeft() - _dp(20)), 0)))

    def pick(self, block, prop, value):
        self.editor.done(block, prop, value)
        self.show_look_kept()

    def to_top(self):
        """Another part's settings start with its own, not from where the last one was left."""
        from .common import fence_scroll_to
        fence_scroll_to(self.scroll, 0)

    def show_look_kept(self):
        """The rows again, with the page where it was."""
        from .common import fence_scroll_to, fence_scroll_y
        at = fence_scroll_y(self.scroll)
        self.show_look()
        self.scroll.post(self.editor.run(lambda: fence_scroll_to(self.scroll, at)))  # once the rows have their height

    def add_color(self, block, prop, name, value):
        self.heading(name)
        row = self.sideways()
        row.addView(self.pill(tr("С обложки"), value is None, lambda: self.pick(block, prop, None), chip=True), self.spaced())
        for color in SWATCHES:
            color |= 0xFF000000
            row.addView(self.swatch(color, value == color, lambda c=color: self.pick(block, prop, c)), self.spaced(_dp(34), _dp(34)))
        if value is None:
            return
        row.addView(self.pill("#%06x" % (value & 0xFFFFFF), False, lambda: self.ask_color(block, prop, value)), self.spaced())
        from .kit import slider_row
        hue, light, rich = colorsys.rgb_to_hls(*(((value >> shift) & 255) / 255.0 for shift in (16, 8, 0)))
        now = [hue * 360.0, rich * 100.0, light * 100.0]

        def color_with(index, amount):
            now[index] = amount
            red, green, blue = colorsys.hls_to_rgb(now[0] / 360.0, now[2] / 100.0, now[1] / 100.0)
            return 0xFF000000 | int(round(red * 255)) << 16 | int(round(green * 255)) << 8 | int(round(blue * 255))

        for index, label, high, unit in ((0, tr("Оттенок"), 360, "°"), (1, tr("Насыщенность"), 100, "%"), (2, tr("Светлота"), 100, "%")):
            slider_row(self, self.body, label, 0, high, 1, now[index], lambda v, u=unit: "%d%s" % (round(v), u),
                       lambda v, i=index: self.editor.done(block, prop, color_with(i, v)),
                       live=lambda v, i=index: self.editor.live(block, prop, color_with(i, v)))

    def swatch(self, color, on, action):
        view = jclass("android.view.View")(self.owner.context)
        shape = jclass("android.graphics.drawable.GradientDrawable")()
        shape.setShape(1)
        shape.setColor(jint(color - 0x100000000))
        shape.setStroke(_dp(3 if on else 1), jint(self.owner.color("text" if on else "textSecondary")))
        view.setBackground(shape)
        view.setContentDescription("#%06x" % (color & 0xFFFFFF))
        self.click(view, action)
        return view

    def ask_color(self, block, prop, value):
        from .sheets import ask_text
        kind = themes.FIELDS[block][prop].kind

        def wrong(text):
            try:
                kind.read(text.lower())
            except ValueError as e:
                return str(e)
            return None

        ask_text(self.owner.context, name_of(block, prop), kind.write(value), tr("Применить"),
                 lambda text: self.guarded(self.pick, block, prop, kind.read(text.lower())), owner=self.owner, max_length=7, check=wrong)

    # -- the player's own settings of the part

    def add_own(self):
        groups = part_settings.groups_of(self.plugin, self.editor.part)
        if not groups:
            return
        self.section(self.body, tr("Настройки плеера"))
        self.note(self.body, tr("Работают в любом дизайне. В файл темы не входят."), top=0)
        for name, rows in groups:
            if name is not None:
                self.section(self.body, name)
            for row in rows:
                self.add_own_row(row)

    def add_own_row(self, row):
        editor, value = self.editor, row.read(self.plugin)
        if isinstance(row, part_settings.Pick):
            self.heading(row.title)
            line, chosen = self.sideways(), None
            for own, label in zip(row.values, row.labels):
                pill = self.pill(label, own == value, lambda v=own: self.pick_own(row, v), chip=True)
                line.addView(pill, self.spaced())
                chosen = pill if own == value else chosen
            self.bring(line, chosen)
        elif isinstance(row, part_settings.Slide):
            from .kit import slider_row
            slider_row(self, self.body, row.title, row.low, row.high, row.step, float(value), row.label, lambda v: editor.set_own(row, int(round(v))),
                       live=None if row.live is None else lambda v: row.live(editor.player, v))
        else:
            def turned(on):
                editor.set_own(row, bool(on))
                if row.leads:
                    self.rows_later()
            self.item_row(self.body, row.title, row.hint or None, trailing=self.switch(value, turned, row.title))

    def pick_own(self, row, value):
        self.editor.set_own(row, value)
        self.show_look_kept()

    def rows_later(self):
        """The rows again, not inside the switch's own callback and after it has slid over."""
        run_on_ui_thread(lambda: self.alive and self.tab == 0 and self.editor.dialog is not None and self.guarded(self.show_look_kept), 320)

    def add_restore(self):
        row = self.sideways()
        row.addView(self.pill(tr("Вернуть как в дизайне"), False, lambda: self.editor.restore(self.editor.part)), self.spaced())

    # -- the text

    def show_code(self):
        from .library_ui import TextChanged
        from .themes_ui import code_field
        self.clear()
        self.strip.setVisibility(8)
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.answer.setVisibility(0)
        self.field = code_field(self, self.editor.theme.text)
        self.body.addView(self.field, Params(-1, -2))
        self.tell(self.editor.theme.notes)
        watcher = TextChanged(lambda _: self.guarded(self.typed))
        self.field.addTextChangedListener(watcher)
        self.watchers.append((self.field, watcher))

    def tell(self, notes):
        from .themes_ui import notes_text
        text = notes_text(notes)
        self.answer.setText(text or tr("Меняй числа — плеер сверху обновится сам."))

    def typed(self):
        self.unread = True
        self.token += 1
        token = self.token
        run_on_ui_thread(lambda: self.alive and token == self.token and self.guarded(self.finish_code), CODE_MS)

    def finish_code(self):
        """What is typed so far becomes the theme."""
        if self.field is None or not self.unread:
            return
        self.unread = False
        text = str(self.field.getText())
        if text != self.editor.theme.text:
            theme = self.editor.read(text)
            self.tell(theme.notes)


def open_editor(player, say, back=False):
    """The editor over the player; with no theme in use a copy of the design is made for it first.
    back: it was opened from the list of themes, and leaves to it."""
    plugin = player.plugin
    if getattr(player, "theme_editor", None) is not None:
        return
    if sculpt_method("sculpt.Stage", "attach") is None:
        say(tr("Редактор не открылся: не загрузилась часть плеера."))
        return
    if player.landscape:
        say(tr("Поверни телефон вертикально: редактору нужно место."))
        return
    made = styles.active_theme is None
    if made:
        from .themes_ui import design_name
        name = themes.copy_current(plugin, tr("Моя: %s") % design_name(styles.design_of(plugin)))
        if themes.use(plugin, name) is None:
            say(tr("Тему не удалось прочитать."))
            return
    editor = ThemeEditor(player, made, back)
    try:
        editor.show()
    except Exception as e:
        plugin.report("theme editor", e)
        editor.release()
        _log("theme editor did not open")
