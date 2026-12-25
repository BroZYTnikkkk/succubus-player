# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The player's own settings of one part of it, for the theme editor (P-262, BroNik 2026-12-25): a tap on the cover shows
what a tap on it does, live covers and Canvas too, not only its size and corners.

They are no part of a theme: they hold in every design and stay in the player's settings, where the same rows stand
with the same words (settings_ui.py; check_part_settings compares them). How a part looks is themes.FIELDS."""

from java import jclass

from . import devmode, styles
from .common import CONFIG, no_player_tab


class Own:
    """A setting of the player's. when(get): whether it means something now; get reads a setting. leads: other rows come
    and go with it."""

    def __init__(self, key, title, born, hint="", when=None, after=None, leads=False):
        self.key, self.title, self.born, self.hint = key, title, born, hint
        self.when, self.after, self.leads = when, after, leads

    def read(self, plugin):
        return styles.theme_get(plugin, self.key, self.born)

    def write(self, editor, value):
        styles.theme_set(editor.plugin, self.key, value)
        if self.after is not None:
            self.after(editor.player)
        else:
            editor.plugin.settings_changed()


class Flag(Own):
    def read(self, plugin):
        return bool(super().read(plugin))


class Pick(Own):
    def __init__(self, key, title, born, labels, values=None, **more):
        super().__init__(key, title, born, **more)
        self.labels = labels
        self.values = tuple(values) if values is not None else tuple(range(len(labels)))

    def read(self, plugin):
        value = int(super().read(plugin))
        return value if value in self.values else self.born


class Slide(Own):
    """live(player, value): what a moving finger draws."""

    def __init__(self, key, title, born, low, high, step, label, live=None, **more):
        super().__init__(key, title, born, **more)
        self.low, self.high, self.step, self.label, self.live = low, high, step, label, live


class Client(Flag):
    """A switch of the client's own (ExteraConfig): its sheet is told by the event."""

    def __init__(self, name, title, event, hint="", redress=False):
        super().__init__(name, title, None, hint)
        self.event, self.redress = event, redress

    def read(self, plugin):
        return bool(getattr(jclass(CONFIG), "get" + self.key)())

    def write(self, editor, value):
        getattr(jclass(CONFIG), "set" + self.key)(bool(value))
        editor.tell(self.event)
        if self.redress:
            editor.plugin.settings_changed()


class LineFill(Pick):
    """How a line of the lyrics fills: the client's own too, one of three."""

    def read(self, plugin):
        value = int(jclass(CONFIG).getLyricsProgress())
        return value if value in self.values else 0

    def write(self, editor, value):
        jclass(CONFIG).setLyricsProgress(int(value))
        editor.tell("onLyricsProgressChanged")


def _mini(player):
    if player.mini is not None:
        player.mini.viz_changed()


def _mini_shown(player):
    if player.mini is not None:
        player.mini.tab_changed(player.active_tab)
    player.layout.requestLayout()


def _cover_alpha(player):
    player.plugin.canvas_alpha_live = player.plugin._canvas_cover_alpha = None
    player.plugin.sync_canvas_alpha()
    player.apply_cover_alpha()


def _cover_alpha_live(player, value):
    player.plugin.canvas_alpha_live = value / 100.0
    player.plugin.sync_canvas_alpha()
    player.plugin.frame.push()
    player.apply_cover_alpha()


def _behind(get):
    """The Canvas video plays behind the player, not in the cover."""
    return int(get("canvas_place", 0)) == 0


def _rows():
    """part -> its groups: (the group's name or None, its settings). Made anew each time: the words follow the language."""
    from .i18n import tr
    from .immersive import DEFAULT, DELAY, DELAYS
    from .lyrics_next import AHEAD_KEY, ENDLESS_DEFAULT, ENDLESS_KEY
    from .mini_player import VIZ_BACK, VIZ_COLOR_LABELS, VIZ_COVER, VIZ_HEIGHT_LABELS, VIZ_LABELS, skips
    from .player_taps import COVER_ACTIONS, COVER_DEFAULT
    from .settings_ui import LYRICS_PROGRESS

    def with_bars(get):
        return int(get("mini_viz", VIZ_BACK)) != 0

    quiet = Flag("mini_skips", tr("Кнопки «назад» и «вперёд»"), None, after=_mini)
    quiet.read = lambda plugin: skips(plugin.get_setting)
    blur = Pick("canvas_blur_mode", tr("Размытие видео"), 0, (tr("Только под вкладками"), tr("Только за обложкой"), tr("Везде")))
    blur.read = lambda plugin: int(plugin.get_setting("canvas_blur_mode", 2 if plugin.get_setting("canvas_blur_always", False) else 0))
    return {
        "cover": (
            (None, (
                Pick("cover_tap", tr("Нажатие на обложку"), COVER_DEFAULT, COVER_ACTIONS),
                Client("PlayerMotionCovers", tr("Живые обложки"), "onMotionCoversChanged", tr("Анимированные обложки там, где они есть.")),
                Flag("cover_online", tr("Искать обложки в интернете"), True,
                     tr("Для песен без картинки — из iTunes или Deezer. Туда уходят только название и исполнитель.")),
                Flag("crop_bars", tr("Обрезать полосы по бокам"), True,
                     tr("У картинок из видео убираются однотонные поля: остаётся квадрат обложки.")),
                Flag("own_cover_phone", tr("Оригинал у песен с телефона"), True,
                     tr("Живая обложка показывается, только если это та же картинка.")),
                Flag("own_cover_chat", tr("Оригинал у песен из Telegram"), True,
                     tr("То же для медиатеки Telegram и подмешанных песен, вместе с обычными обложками.")))),
            (tr("Видео Canvas"), (
                Pick("canvas_place", tr("Где показывать"), 0, (tr("На весь экран"), tr("В обложке"))),
                Pick("canvas_size", tr("Размер видео"), 1, (tr("На весь экран"), tr("Между шапкой и панелью")), when=_behind),
                Slide("canvas_cover_alpha", tr("Непрозрачность обложки"), 75, 0, 100, 1, lambda v: tr("Скрыта") if v == 0 else "%d%%" % v,
                      live=_cover_alpha_live, after=_cover_alpha, when=_behind),
                blur,
                Flag("smart_canvas", tr("Умный Canvas"), True, tr("Видео с той же обложкой играет на её месте, любое другое — за плеером.")),
                Flag("canvas_pause", tr("Пауза видео"), True, tr("Видео останавливается и идёт дальше вместе с песней.")),
                Flag("canvas_grain", tr("Зерно на видео"), True,
                     tr("Лёгкий шум, чтобы растянутое видео не мылило. Чем хуже качество, тем его больше."))))),
        "background": ((None, (
            Client("PlayerRhythmBackground", tr("Фон в такт музыке"), "onRhythmBackgroundChanged", tr("Свечение за обложкой двигается под музыку.")),
            Client("PlayerParticles", tr("Частицы"), "onRhythmBackgroundChanged", tr("Частицы на фоне плеера.")))),),
        "colors": ((None, (
            Client("PlayerCoverColors", tr("Цвета обложки в плеере"), "onCoverColorsChanged", tr("Плеер окрашивается в цвета обложки."), redress=True),
            Client("PlayerMiniCoverColors", tr("Цвета обложки над чатами"), "onCoverColorsChanged",
                   tr("Полоска с песней над чатами красится в цвета обложки.")))),),
        "bars": ((None, (
            Flag("vis_over_canvas", tr("Столбики поверх видео"), True, tr("Визуализатор виден и когда за обложкой играет видео.")),)),),
        "lyrics": ((None, (
            Client("LyricsOnline", tr("Автоматический поиск текста"), "onLyricsOnlineChanged",
                   tr("Если в файле текста нет: сначала расширения, потом LRCLIB и lrcmux.")),
            Flag(AHEAD_KEY, tr("Искать текст следующей песни заранее"), True, after=lambda player: None, leads=True),
            Pick(ENDLESS_KEY, tr("Бесконечный текст"), ENDLESS_DEFAULT,
                 (tr("Выключен"), tr("Только с AutoMix"), tr("С AutoMix и кроссфейдом"), tr("Всегда")),
                 when=lambda get: bool(get(devmode.DEV_MODE, False)) and bool(get(AHEAD_KEY, True))),
            Pick("open_mode", tr("При открытии плеера"), 0, (tr("Как в прошлый раз"), tr("Всегда обложка"), tr("Всегда текст песни"))),
            LineFill("lyrics_progress", tr("Прогресс строки"), 0, LYRICS_PROGRESS, when=lambda get: not material()),
            Pick(DELAY, tr("Прятать кнопки над текстом"), DEFAULT, [tr("Не прятать")] + [tr("Через %d с") % s for s in DELAYS[1:]], DELAYS,
                 when=lambda get: not material()))),),
        "tabs": ((None, (
            Pick("land_dock", tr("Панель в горизонтальном положении"), 0,
                 (tr("Как в вертикальном положении"), tr("Справа"), tr("Слева"), tr("Внизу"))),)),),
        "mini": ((None, (
            Flag("mini_player", tr("Мини-плеер"), True, after=_mini_shown),
            quiet,
            Pick("mini_viz", tr("Визуализатор"), VIZ_BACK, VIZ_LABELS, after=_mini),
            Pick("mini_viz_height", tr("Высота визуализатора"), 1, VIZ_HEIGHT_LABELS, after=_mini, when=with_bars),
            Pick("mini_viz_color", tr("Цвет визуализатора"), VIZ_COVER, VIZ_COLOR_LABELS, after=_mini, when=with_bars))),),
        "row": ((None, (
            Flag("row_more", tr("Кнопка «Ещё» (⋯) у песен"), True, tr("Меню песни справа в строке. Без кнопки удержите песню: всё нужное — в «Опциях».")),)),),
    }


def material():
    """Whether the theme in the editor has Material 3's lyrics screen: it has ways of its own for some of these."""
    theme = styles.active_theme
    return theme is not None and theme.style().takes("screen")


def groups_of(plugin, part):
    """[(the group's name or None, the settings of it that mean something now)] of a part."""
    found = []
    for name, rows in _rows().get(part, ()):
        rows = [row for row in rows if row.when is None or row.when(plugin.get_setting)]
        if part == "mini" and no_player_tab(plugin):
            rows = [row for row in rows if row.key != "mini_player"]  # it is always there in this mode
        if rows:
            found.append((name, rows))
    return found
