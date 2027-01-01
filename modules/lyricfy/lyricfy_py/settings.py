"""LyricFy's part of the player's lyrics settings: the search (its services and their order, the waiting, the
server, Saved Messages, the retries, the cache), the pane's look (lyricfy.Pane's settings), and what LyricFy's add-ons
did: words guessed (Predict), voices (MoreVoices), gestures (Gestures), the viewer's backdrop (VisualFeatures) and
lines stretched over a song (AutoSync)."""

import json
import threading

from . import search
from .words import Page, tr

# lyricfy.Pane's settings, in its order (Pane.P_*), with its defaults
FX_DEFAULTS = [0, 0, 30, 1, 350, 1, 1, 60, 0, 1500, 2.6, 0, 0, 150, 35, 60, 10, 1, 0, 40, 0, 0,
               0.92, 0.38, 1, 4.8, 0, 1, 0.6, 0.4, 16, 1, 1, 0.45,
               0, 0, 0.8,
               0, 1, 1, 1, 400, 1, 1, 1, 0, 0.1, 1,
               52, 0, 35, 4,
               0, 0, 1, 1, 3, 0, 0, 0, 0, 0, 12, 80]
P_BRIGHTNESS, P_ANCHOR, P_HOLD, P_CURVE, P_FADE_OUT_MS, P_WORD_FADE, P_CHAR_RAMP, P_CHAR_RAMP_PCT = 0, 1, 2, 3, 4, 5, 6, 7
P_SCROLL, P_SLIDE_MS, P_DECELERATE, P_OFFSET, P_WHEEL, P_WHEEL_RADIUS, P_WHEEL_DRIFT = 8, 9, 10, 11, 12, 13, 14
P_SWEEP_OUT, P_SWEEP_EARLY, P_SWEEP_REVERSE, P_SWEEP_SOFT, P_SWEEP_SOFT_DP, P_SWEEP_CURVE, P_SWEEP_WORD_CURVE = 15, 16, 17, 18, 19, 20, 21
P_INACTIVE_SCALE, P_INACTIVE_ALPHA, P_BLUR, P_BLUR_DP = 22, 23, 24, 25
P_ALIGN, P_DUET, P_BACKING_ALPHA, P_FOCUS, P_GAP_DP, P_GLOW, P_TEXT_SCALE, P_UNFILLED_ALPHA = 26, 27, 28, 29, 30, 31, 32, 33
P_PREDICT, P_SOUNDS, P_BACKING_SCALE = 34, 35, 36
P_DOUBLE_SEEK, P_TAP_PAUSE, P_SWIPE, P_SCRUB, P_SCRUB_HOLD_MS, P_SCRUB_SPEED = 37, 38, 39, 40, 41, 42
P_HAPTIC, P_SCRUB_FLAT, P_PILL_OUTLINE, P_PILL_ALPHA, P_WIDE_TAP = 43, 44, 45, 46, 47
P_VIGNETTE, P_DIM, P_GRAIN, P_SHADOW = 48, 49, 50, 51
P_CAP_FIRST, P_ALL_CAPS, P_ALL_CAPS_NO_BG, P_AUTO_PAUSE = 52, 53, 54, 55
P_FREE_SCROLL_SEC, P_SCROLL_OFFSET = 56, 57
P_PAUSE_LIT_MS, P_PAUSE_DIM_MS, P_PAUSE_LIT_CURVE, P_PAUSE_DIM_CURVE = 58, 59, 60, 61
P_PILL_PAD_DP, P_PILL_RADIUS_PCT = 62, 63

WAITS = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0)
OFFSETS = (-1.0, -0.5, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.5, 1.0)  # players before 0.74.5: no field to type in
PAUSE_CURVES = ("Сглаженная", "Линейная", "Разгон", "Затухание")
SWEEP_CURVES = ("Круговая", "Квадрат", "Куб", "Четвёртая степень", "Экспонента", "Синус", "Линейная")
SWEEP_WORD_CURVES = ("Вокальная", "Линейная", "Сглаженная", "Затухание", "По кривой заливки")
WHEEL_MODES = (("Мельница", 0), ("Барабан", 1), ("Плоско", 2))

# (title, index, [(label, value)])
# under "Анимация строки" while it is on (P_BRIGHTNESS 2 is the switch's "off")
LINE_CHOICES = (
    ("Как загорается", P_BRIGHTNESS, [("Плавно", 0), ("Заливка по словам (Sweep)", 1)]),
    ("Гаснет после слов, мс", P_FADE_OUT_MS, [(str(v), v) for v in (0, 150, 350, 600, 1000)]),
)
SCROLL_TIMING_CHOICES = (
    ("Возврат после прокрутки, с", P_FREE_SCROLL_SEC, [("Сразу", 0)] + [(str(v), v) for v in (1, 2, 3, 5, 8, 10, 15)]),
    ("Опережение прокрутки, с", P_SCROLL_OFFSET, [("%+.1f" % v if v else "0", v) for v in (-0.5, -0.2, 0.0, 0.2, 0.4, 0.7, 1.0)]),
)
VIEW_CHOICES = (
    ("Текст без таймингов", P_WHEEL, list(WHEEL_MODES)),
    ("Размер текста", P_TEXT_SCALE, [("%d%%" % round(v * 100), v) for v in (0.8, 0.9, 1.0, 1.15, 1.3, 1.5)]),
    ("Прозрачность остальных строк", P_INACTIVE_ALPHA, [("%d%%" % round(v * 100), v) for v in (0.2, 0.3, 0.38, 0.5, 0.65)]),
    ("Размер остальных строк", P_INACTIVE_SCALE, [("%d%%" % round(v * 100), v) for v in (0.8, 0.86, 0.92, 0.96, 1.0)]),
    ("Где текущая строка", P_FOCUS, [("Выше", 0.3), ("Чуть выше центра", 0.4), ("По центру", 0.5)]),
    ("Сдвиг анимаций, с", P_OFFSET, [("%+.1f" % v if v else "0", v) for v in (-0.5, -0.2, 0.0, 0.2, 0.5)]),
)  # the alignment is the player's "Выравнивание текста" (succubus.LyricFy.configure_pane)
VIEW_TOGGLES = (
    ("Паузы при проигрыше", "Показывать три точки в паузах дольше 5 секунд.", P_AUTO_PAUSE),
    ("Заглавная в начале строки", "Первая буква каждой строки становится заглавной.", P_CAP_FIRST),
    ("Все буквы заглавные", "Отображать строки текста прописными буквами.", P_ALL_CAPS),
)
ALL_CAPS_BG_TOGGLE = (
    ("Кроме бэк-вокала", "Оставлять бэк-вокал в обычном регистре.", P_ALL_CAPS_NO_BG),
)
# effects that are only on or off: (title, note, index)
ON_OFF_EFFECTS = (
    ("Слова по их таймингам", "Каждое слово загорается в своё время, а не вся строка сразу.", P_WORD_FADE),
    ("Свечение спетого", "Мягкий свет вокруг уже спетых слов.", P_GLOW),
    ("Размытие дальних строк", "Чем дальше строка от текущей, тем она размытее.", P_BLUR),
)

PERCENT = lambda values: [("%d%%" % round(v * 100), v) for v in values]  # noqa: E731
# (title, note, index) toggles and (title, index, options) choices of each add-on's section
PREDICT_HINT = ("У текста только по строкам LyricFy сам раскладывает слоги по ритму строки (как LFy Predict). "
                "Повторы строк поются одинаково.")
AUTOSYNC_HINT = ("Строки идут по песне, каждая по доле своих букв (как LFy AutoSync). Грубо: начало и паузы не "
                 "угадываются.")
# Predict and AutoSync are experiments: their switches are on the player's developer screen (experimental())
VOICE_TOGGLES = (
    ("Подсветка по слогам", "Слоги вместо целых слов: и у угаданных, и у настоящих таймингов.", P_SOUNDS),
    ("Второй голос с другой стороны", "Дуэт: второй голос у другого края, третий и хор — по центру.",
     P_DUET),
)
VOICE_CHOICES = (
    ("Яркость бэк-вокала", P_BACKING_ALPHA, PERCENT((0.3, 0.45, 0.6, 0.8, 1.0))),
    ("Размер бэк-вокала", P_BACKING_SCALE, PERCENT((0.7, 0.8, 0.9, 1.0))),
)
GESTURE_TOGGLES = (
    ("Двойное касание текущей строки — пауза", "Двойное касание другой строки — переход и play; мимо строк — "
                                               "play/пауза.", P_TAP_PAUSE),
    ("К строке только двойным касанием", "Одиночное касание больше не перематывает.", P_DOUBLE_SEEK),
    ("Касание между строками", "Берёт ближайшую строку, если она не дальше 48 dp.", P_WIDE_TAP),
    ("Свайпы", "Влево — следующая песня; вправо — с начала, а в первые 3 секунды — предыдущая.", P_SWIPE),
    ("Перемотка удержанием", "Удержи текущую строку и веди палец вверх или вниз: строки идут по одной, "
                             "чем дальше палец — тем быстрее.", P_SCRUB),
)
SCRUB_TOGGLES = (
    ("Отдача вибрацией", "", P_HAPTIC),
    ("Все строки в полный размер", "Пока идёт перемотка.", P_SCRUB_FLAT),
    ("Плашка контуром", "Вместо заливки.", P_PILL_OUTLINE),
)
SCRUB_CHOICES = (
    ("Задержка удержания, мс", P_SCRUB_HOLD_MS, [(str(v), v) for v in (250, 400, 600, 800)]),
    ("Скорость перемотки", P_SCRUB_SPEED, [("×%g" % v, v) for v in (0.5, 1.0, 1.5, 2.0, 3.0)]),
    ("Заливка плашки", P_PILL_ALPHA, PERCENT((0.05, 0.1, 0.2, 0.3))),
)
# effects with a strength: (title, note, index, the value it comes back with the first time, strength row)
SHADOW_EFFECT = ("Тень под текстом", "Тень под строками, чтобы их было видно на светлой обложке.", P_SHADOW, 4,
                 ("Сила тени", [("Лёгкая", 2), ("Обычная", 4), ("Заметная", 6), ("Сильная", 8)]))
VIEWER_EFFECTS = (
    ("Затемнение обложки", "Обложка под строками темнее.", P_DIM, 100,
     ("Сила затемнения", [("25%", 64), ("40%", 100), ("57%", 145), ("75%", 190)])),
    ("Виньетка", "Края экрана темнее середины.", P_VIGNETTE, 52,
     ("Сила виньетки", [("Слабая", 30), ("Обычная", 52), ("Сильная", 75), ("Максимум", 100)])),
    ("Зерно", "Плёночный шум поверх обложки.", P_GRAIN, 35,
     ("Сила зерна", [("Слабое", 20), ("Обычное", 35), ("Сильное", 55), ("Максимум", 80)])),
)
# advanced fine-tuning groups (behind advanced_fx switch)
ADV_SWEEP_CHOICES = (
    ("Кривая заливки", P_SWEEP_CURVE, [(label, i) for i, label in enumerate(SWEEP_CURVES)]),
    ("Кривая пословной заливки", P_SWEEP_WORD_CURVE, [(label, i) for i, label in enumerate(SWEEP_WORD_CURVES)]),
    ("Запас края заливки, %", P_SWEEP_EARLY, [(str(v), v) for v in (0, 5, 10, 20, 35)]),
    ("Заливка гасит спетое после, % строки", P_SWEEP_OUT, [(str(v), v) for v in (0, 40, 60, 75, 90)]),
)
ADV_SWEEP_REVERSE_TOGGLE = (
    ("Обратная заливка по словам", "Гасить спетые слова по их таймингам, а не равномерно.", P_SWEEP_REVERSE),
)
ADV_SWEEP_SOFT_CHOICE = (
    ("Ширина мягкого края, dp", P_SWEEP_SOFT_DP, [(str(v), v) for v in (16, 28, 40, 60, 80)]),
)
ADV_CHAR_RAMP_TOGGLE = (
    ("Слова по буквам", "Слово загорается буква за буквой.", P_CHAR_RAMP),
)
ADV_CHAR_RAMP_CHOICE = (
    ("Проявление буквы, % слова", P_CHAR_RAMP_PCT, [(str(v), v) for v in (25, 45, 60, 80, 100)]),
)
ADV_SCROLL_CHOICES = (
    ("Скорость прокрутки, мс", P_SLIDE_MS, [(str(v), v) for v in (600, 1000, 1500, 2200, 3000)]),
    ("Резкость замедления прокрутки", P_DECELERATE, [("%g" % v, v) for v in (1.2, 1.8, 2.6, 3.5, 4.5)]),
)
ADV_WHEEL_CHOICES = (
    ("Радиус мельницы, %", P_WHEEL_RADIUS, [(str(v), v) for v in (80, 120, 150, 220, 350)]),
    ("Дрейф колеса на строке, %", P_WHEEL_DRIFT, [(str(v), v) for v in (15, 35, 60, 85, 100)]),
)
ADV_UNFILLED_CHOICE = (
    ("Яркость неспетых слов", P_UNFILLED_ALPHA, PERCENT((0.25, 0.35, 0.45, 0.6, 0.75))),
)
ADV_BLUR_CHOICE = (
    ("Сила размытия, dp", P_BLUR_DP, [("%g" % v, v) for v in (2.0, 3.2, 4.8, 7.0, 10.0)]),
)
ADV_GAP_CHOICE = (
    ("Отступ между строками, dp", P_GAP_DP, [(str(v), v) for v in (8, 12, 16, 22, 28)]),
)
ADV_PAUSE_CHOICES = (
    ("Загорание паузы, мс", P_PAUSE_LIT_MS, [("Авто", 0)] + [(str(v), v) for v in (200, 400, 700, 1000, 1500)]),
    ("Угасание паузы, мс", P_PAUSE_DIM_MS, [("Авто", 0)] + [(str(v), v) for v in (200, 400, 700, 1000, 1500)]),
    ("Кривая загорания паузы", P_PAUSE_LIT_CURVE, [(label, i) for i, label in enumerate(PAUSE_CURVES)]),
    ("Кривая угасания паузы", P_PAUSE_DIM_CURVE, [(label, i) for i, label in enumerate(PAUSE_CURVES)]),
)
ADV_PILL_CHOICES = (
    ("Отступ плашки, dp", P_PILL_PAD_DP, [(str(v), v) for v in (6, 9, 12, 16, 20)]),
    ("Скругление плашки", P_PILL_RADIUS_PCT, [("%d%%" % v, v) for v in (0, 35, 60, 80, 100)]),
)


def _fx(lyricfy):
    values = lyricfy.fx()
    return [values[i] if i < len(values) else FX_DEFAULTS[i] for i in range(len(FX_DEFAULTS))]


def _set_fx(api, lyricfy, index, value):
    values = _fx(lyricfy)
    values[index] = float(value)
    api.set("fx", json.dumps(values))
    lyricfy.configure_pane()


def _nearest(options, value):
    return min(range(len(options)), key=lambda i: abs(float(options[i][1]) - float(value)))


def page(api, lyricfy, ui):
    """ui: the player's ModulePage (section, note, toggle, choice, action, toast, refresh). The same page serves the
    module's own screen (Settings -> Модули -> LyricFy) and, on players before 0.63, the lyrics settings."""
    ui = Page(ui)  # the Russian words below are keys: it translates them
    get = lyricfy.setting
    ui.section("LyricFy: эффекты")
    ui.toggle("Эффекты LyricFy", "Строки рисует LyricFy (на Java, каждый кадр); выключено — родной экран клиента "
              "и ни один эффект ниже.", get("pane"), lambda on: (lyricfy.set_pane(on), ui.refresh()))
    if get("pane"):
        _effects(api, lyricfy, ui)
        _fonts(api, lyricfy, ui)
    _search(api, lyricfy, ui)
    _text(api, lyricfy, ui, get)
    if get("pane"):
        def reset():
            api.set("fx", "")
            lyricfy.configure_pane()
            ui.refresh()

        ui.section("LyricFy: сброс")
        ui.action("Сбросить эффекты", "Вернуть экран, голоса, жесты и фон как в LyricFy по умолчанию.", reset)


def _effects(api, lyricfy, ui):
    values = _fx(lyricfy)

    def switch(title, note, index, off, first):
        """An effect as a switch: off sets it to off and keeps what it was, on brings that back (or first).
        True while it is on."""
        on_now = abs(float(values[index]) - off) > 1e-6

        def flip(on):
            current = _fx(lyricfy)[index]
            if on:
                back = api.get("fx_on_%d" % index, None)
                value = float(back) if back is not None and abs(float(back) - off) > 1e-6 else first
            else:
                api.set("fx_on_%d" % index, float(current))
                value = off
            _set_fx(api, lyricfy, index, value)
            ui.refresh()

        ui.toggle(title, note, on_now, flip)
        return on_now

    def choices(items):
        for title, index, options in items:
            def pick(i, index=index, options=options):
                _set_fx(api, lyricfy, index, options[i][1])

            ui.choice(title, [label for label, _ in options], _nearest(options, values[index]), pick)

    def toggles(items, refresh=False):
        for title, note, index in items:
            def flip(on, index=index):
                _set_fx(api, lyricfy, index, 1 if on else 0)
                if refresh:
                    ui.refresh()

            ui.toggle(title, note, values[index] >= 0.5, flip)

    def strong(effect):
        title, note, index, first, (label, options) = effect
        if switch(title, note, index, 0, first):
            choices(((label, index, options),))

    if switch("Анимация строки", "Текущая строка загорается плавно или заливается по словам; выключено — сразу "
              "целиком.", P_BRIGHTNESS, 2, 0):
        choices(LINE_CHOICES)
    for title, note, index in ON_OFF_EFFECTS:
        switch(title, note, index, 0, 1)
    switch("Анимация прокрутки", "Строки плавно едут к текущей; выключено — переходят сразу.", P_SCROLL, 2, 0)
    choices(SCROLL_TIMING_CHOICES)
    strong(SHADOW_EFFECT)

    ui.section("LyricFy: вид")
    choices(VIEW_CHOICES)
    toggles(VIEW_TOGGLES, refresh=True)
    if values[P_ALL_CAPS] >= 0.5:
        toggles(ALL_CAPS_BG_TOGGLE)

    ui.section("LyricFy: слова и голоса")
    toggles(VOICE_TOGGLES)
    choices(VOICE_CHOICES)

    ui.section("LyricFy: жесты")
    toggles(GESTURE_TOGGLES, refresh=True)
    if values[P_SCRUB] >= 0.5:
        toggles(SCRUB_TOGGLES)
        choices(SCRUB_CHOICES)

    ui.section("LyricFy: свой экран")
    ui.note("Экран LyricFy на весь экран (кнопка в углу текста): обложка под строками и эффекты поверх неё.")
    for effect in VIEWER_EFFECTS:
        strong(effect)

    ui.section("LyricFy: тонкая настройка")
    adv = bool(lyricfy.setting("advanced_fx"))
    ui.toggle("Тонкая настройка эффектов", "Дополнительные параметры заливки, размытия, колеса, пауз и плашки.",
              adv, lambda on: (api.set("advanced_fx", bool(on)), ui.refresh()))
    if adv:
        if int(values[P_BRIGHTNESS]) == 1:
            choices(ADV_SWEEP_CHOICES)
            toggles(ADV_SWEEP_REVERSE_TOGGLE)
        if int(values[P_BRIGHTNESS]) != 2 and values[P_WORD_FADE] >= 0.5:
            toggles(ADV_CHAR_RAMP_TOGGLE, refresh=True)
            if values[P_CHAR_RAMP] >= 0.5:
                choices(ADV_CHAR_RAMP_CHOICE)
            if switch("Мягкие края заливки", "", P_SWEEP_SOFT, 0, 1):
                choices(ADV_SWEEP_SOFT_CHOICE)
        if int(values[P_BRIGHTNESS]) != 2:
            choices(ADV_UNFILLED_CHOICE)
        if int(values[P_SCROLL]) != 2:
            choices(ADV_SCROLL_CHOICES)
        if values[P_BLUR] >= 0.5:
            choices(ADV_BLUR_CHOICE)
        choices(ADV_GAP_CHOICE)
        if int(values[P_WHEEL]) != 2:
            choices(ADV_WHEEL_CHOICES)
        choices(ADV_PAUSE_CHOICES)
        if values[P_SCRUB] >= 0.5:
            choices(ADV_PILL_CHOICES)


_folder_pick_slot = None


def _fonts(api, lyricfy, ui):
    global _folder_pick_slot
    from . import fonts

    def apply():
        lyricfy.configure_pane()

    def _weight_options():
        return [tr(label) for label, _ in fonts.WEIGHT_OPTIONS]

    def _weight_index(val):
        try:
            v = int(val)
        except Exception:
            v = 0
        for i, (_, value) in enumerate(fonts.WEIGHT_OPTIONS):
            if value == v:
                return i
        return 0

    def _after_weight_change(key, val):
        fonts.set_weight(api, key, val)
        ok_w, warn_w = fonts.check_weight_support(api)
        apply()
        if warn_w:
            ui.toast(tr(warn_w))
        ui.refresh()

    def set_custom(on):
        global _folder_pick_slot
        _folder_pick_slot = None
        fonts.set_custom_enabled(api, on)
        # If user turns on custom fonts while non-zero weights are configured, warn if static.
        if on:
            has_weights = any(fonts.get_weight(api, k) > 0 for k in fonts.WEIGHT_KEYS)
            if has_weights:
                ok_w, warn_w = fonts.check_weight_support(api)
                if not ok_w:
                    ui.toast(tr(warn_w))
                elif warn_w:
                    ui.toast(tr(warn_w))
        apply()
        ui.refresh()

    def set_multi(on):
        global _folder_pick_slot
        _folder_pick_slot = None
        fonts.set_multi_enabled(api, on)
        apply()
        ui.refresh()

    def after_pick(ok, msg):
        if ok:
            ui.toast(tr("Шрифт применён: %s") % msg)
            # Warn if installed font is static but weights are configured.
            has_weights = any(fonts.get_weight(api, k) > 0 for k in fonts.WEIGHT_KEYS)
            if has_weights:
                ok_w, warn_w = fonts.check_weight_support(api)
                if not ok_w:
                    ui.toast(tr(warn_w))
                elif warn_w:
                    ui.toast(tr(warn_w))
        else:
            ui.toast(tr("Не удалось загрузить шрифт: %s") % msg)
        apply()
        ui.refresh()

    def clear_all():
        global _folder_pick_slot
        _folder_pick_slot = None
        fonts.clear_all(api)
        apply()
        ui.toast("Все шрифты сброшены")
        ui.refresh()

    def set_vector_morph(on):
        fonts.set_vector_morph_enabled(api, bool(on))
        apply()
        ui.refresh()

    ui.section("LyricFy: шрифты")
    ui.toggle("Свой шрифт", "Файл .ttf / .otf для текста песни: из файла, папки или по ссылке.",
              fonts.is_custom_enabled(api), set_custom)

    # Weight controls are always visible (work with system font too).
    ui.note("Толщина применяется к системным шрифтам на Android 9+ и к вариативным (Variable) шрифтам.")
    w_opts = _weight_options()

    def _pick_weight(key):
        def on_pick(i):
            if i < 0 or i >= len(fonts.WEIGHT_OPTIONS):
                return
            _after_weight_change(key, fonts.WEIGHT_OPTIONS[i][1])
        return on_pick

    ui.choice("Мин. толщина текста", w_opts, _weight_index(fonts.get_weight(api, "font_main_min_w")), _pick_weight("font_main_min_w"))
    ui.choice("Макс. толщина текста", w_opts, _weight_index(fonts.get_weight(api, "font_main_max_w")), _pick_weight("font_main_max_w"))
    ui.choice("Фон-текст: мин. толщина", w_opts, _weight_index(fonts.get_weight(api, "font_bg_min_w")), _pick_weight("font_bg_min_w"))
    ui.choice("Фон-текст: макс. толщина", w_opts, _weight_index(fonts.get_weight(api, "font_bg_max_w")), _pick_weight("font_bg_max_w"))

    def _slot_menu(slot, title, status, allow_folder=True):
        global _folder_pick_slot
        labels = [
            status,
            "Выбрать файл (.ttf / .otf)",
            "Из папки Download/LyricFyFonts",
            "Загрузить по ссылке",
            "Сбросить",
        ]

        def chosen(i, slot=slot, title=title):
            global _folder_pick_slot
            if i == 0:
                return
            if i == 1:
                _folder_pick_slot = None
                fonts.pick_from_system(api, slot, after_pick)
                return
            if i == 2:
                found = fonts.list_folder_fonts(api)
                if not found:
                    _folder_pick_slot = None
                    ui.toast("Положите .ttf/.otf в Download/LyricFyFonts")
                    return
                _folder_pick_slot = slot
                ui.refresh()
                return
            if i == 3:
                _folder_pick_slot = None
                if not ui.can_ask_text():
                    ui.toast("В этой версии нельзя вставить ссылку здесь")
                    return

                def typed(url, slot=slot):
                    url = str(url or "").strip()
                    if not url:
                        return
                    ui.toast("Загружаю шрифт...")
                    fonts.install_from_url(api, slot, url, after_pick)

                ui.ask_text("Ссылка на шрифт", "", typed, hint="https://.../font.ttf",
                            text="Вставьте прямую ссылку на .ttf или .otf файл.")
                return
            if i == 4:
                _folder_pick_slot = None
                fonts.clear_slot(api, slot)
                apply()
                ui.toast("Шрифт сброшен")
                ui.refresh()

        ui.choice(title, labels, 0, chosen)

        if _folder_pick_slot == slot:
            found = fonts.list_folder_fonts(api)
            if not found:
                _folder_pick_slot = None
                ui.toast("Положите .ttf/.otf в Download/LyricFyFonts")
            else:
                for item in found:
                    name = item["name"]
                    path = item["path"]
                    folder = path.rsplit("/", 1)[0].rsplit("\\", 1)[-1]

                    def pick_file(path=path, slot=slot):
                        global _folder_pick_slot
                        _folder_pick_slot = None
                        ok, msg = fonts.install_from_local_path(api, slot, path)
                        after_pick(ok, msg)

                    ui.action(name, folder, pick_file)

                def close_list():
                    global _folder_pick_slot
                    _folder_pick_slot = None
                    ui.refresh()

                ui.action("Отмена", "", close_list)

    if not fonts.is_custom_enabled(api):
        _folder_pick_slot = None
        return

    ui.toggle("Несколько шрифтов по языкам", "Отдельный шрифт для кириллицы, латиницы, цифр и символов, иероглифов и арабской.",
              fonts.is_multi_enabled(api), set_multi)

    slots = list(fonts.SLOT_ORDER_SINGLE if not fonts.is_multi_enabled(api) else fonts.SLOT_ORDER)
    for slot in slots:
        title = fonts.slot_label(slot)
        status = fonts.slot_status(api, slot)
        _slot_menu(slot, title, status)

    ui.toggle("Векторный морфинг шрифта", "Плавная геометрическая морфинг-форма из неактивного шрифта в активный по клику (экспериментально).",
              fonts.is_vector_morph_enabled(api), set_vector_morph)
    if fonts.is_vector_morph_enabled(api):
        inactive_slots = list(fonts.INACTIVE_SLOT_ORDER if fonts.is_multi_enabled(api) else (fonts.SLOT_INACTIVE,))
        for slot in inactive_slots:
            _slot_menu(slot, fonts.slot_label(slot), fonts.slot_status(api, slot))

    ui.action("Сбросить все шрифты", "Удалить выбранные файлы шрифтов и вернуться к системным.", clear_all)


def _search(api, lyricfy, ui):
    get = lyricfy.setting

    def setter(key):
        return lambda value: lyricfy.set_search(key, value)

    ui.section("LyricFy: поиск")
    ui.note("Порядок сервисов: нажатие поднимает сервис на одну строку (первый уходит в конец). "
            "Сверху — те, чей ответ лучше.")
    order = lyricfy.order()
    for position, name in enumerate(order):
        def move(name=name):
            current = lyricfy.order()
            i = current.index(name)
            if i == 0:
                current.append(current.pop(0))
            else:
                current[i - 1], current[i] = current[i], current[i - 1]
            lyricfy.set_search("order", ",".join(current))
            ui.refresh()

        ui.action("%d. %s" % (position + 1, tr(search.LABELS.get(name, name))), "", move)
    ui.toggle("Сервер LyricFy", "Свой сервер автора LyricFy: тексты по словам там, где их нет у других.",
              get("server"), setter("server"))
    ui.toggle("Тексты из «Избранного»", ".lrc, .ttml, .krc и другие файлы в Избранном, по имени файла "
              "(«Исполнитель Название» или «Название»).", get("saved"), setter("saved"))
    ui.toggle("Файл .lrc рядом с песней", "«Песня.lrc» в одной папке с «Песня.mp3»: этот текст идёт первым, "
              "раньше поиска. Две строки с одним временем — строка и её перевод.", get("beside"),
              lambda on: lyricfy.set_for_texts("beside", bool(on)))
    ui.toggle("Повторять поиск в фоне", "Если текста нет нигде: ещё 6 попыток за 6 минут, с другими формами названия.",
              get("retry"), setter("retry"))
    ui.toggle("Параллельный поиск", "Опрашивать все сервисы одновременно; выключено — по очереди, по порядку выше "
              "(экономит трафик и батарею).", get("parallel_search"), setter("parallel_search"))
    ui.toggle("Улучшать тексты в кэше", "Раз в сутки проверять в фоне, появился ли текст по словам вместо построчного "
              "или обычного.", get("cache_upgrade"), setter("cache_upgrade"))
    ui.toggle("Копия в Загрузки", "Каждый найденный текст ещё и в Download/LyricFy как .ttml.",
              get("public_copy"), setter("public_copy"))

    def clear():
        def work():
            count = lyricfy.clear()
            from android_utils import run_on_ui_thread
            run_on_ui_thread(lambda: (ui.toast(tr("Удалено текстов из кэша: %d") % count), ui.refresh()))

        threading.Thread(target=work, name="lyricfy-clear", daemon=True).start()

    files, size = lyricfy.cache.info()
    ui.action("Очистить кэш", tr("%d текстов, %.1f МБ. Хранятся 15 дней.") % (files, size / 1048576.0), clear)
    if getattr(ui, "dev", False):  # the player's developer mode (players 0.74.5 on)
        _developer(api, lyricfy, ui)


def _developer(api, lyricfy, ui):
    get = lyricfy.setting
    ui.section("LyricFy: для разработчика")
    wait = float(get("race_wait") or 0)
    ui.choice("Ждать сервис выше, с", ["%g" % w for w in WAITS], min(range(len(WAITS)), key=lambda i: abs(WAITS[i] - wait)),
              lambda i: api.set("race_wait", WAITS[i]))
    current = str(get("server_url") or search.SERVER_URL)
    if hasattr(ui, "ask_text"):
        def changed(text):
            lyricfy.set_search("server_url", text.strip() or search.SERVER_URL)
            ui.refresh()

        ui.action("Адрес сервера LyricFy", current + ("" if current != search.SERVER_URL else tr(" (по умолчанию)")),
                  lambda: ui.ask_text(tr("Адрес сервера LyricFy"), current, changed, tr("http://адрес:порт")))
    ui.toggle("Токенизация с сервера", "Запрашивать разбиение на слоги с сервера LyricFy (/tokenize); при ошибке "
              "используется локальный разбор.", bool(get("remote_tokenizer")),
              lambda on: api.set("remote_tokenizer", bool(on)))

    def copy_debug_log():
        try:
            text = lyricfy.export_diag()
            from java import jclass
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            clipboard = ctx.getSystemService(jclass("android.content.Context").CLIPBOARD_SERVICE)
            clip = jclass("android.content.ClipData").newPlainText("LyricFy Debug Log", text)
            clipboard.setPrimaryClip(clip)
            ui.toast("Debug-лог скопирован в буфер обмена")
        except Exception as e:
            lyricfy.record("error", "copy_log: %s" % e)
            ui.toast(tr("Не вышло: %s") % e)

    ui.action("Скопировать debug-лог", "Журнал событий в памяти и состояние панели (Pane.describe).", copy_debug_log)


def experimental(api, lyricfy):
    """The module's switches on the player's developer screen: api.provide("experimental:<id>", ...)."""
    api.provide("experimental:lyricfy_predict", (
        tr("LyricFy: угадывать слова"), tr(PREDICT_HINT), lambda: _fx(lyricfy)[P_PREDICT] >= 0.5,
        lambda on: _set_fx(api, lyricfy, P_PREDICT, 1 if on else 0)))
    api.provide("experimental:lyricfy_autosync", (
        tr("LyricFy: текст без таймингов — по длине песни"), tr(AUTOSYNC_HINT),
        lambda: bool(lyricfy.setting("autosync")),
        lambda on: lyricfy.set_for_texts("autosync", bool(on))))


def _text(api, lyricfy, ui, get):
    def setter(key):
        return lambda value: lyricfy.set_for_texts(key, bool(value))

    ui.section("LyricFy: текст")
    ui.toggle("Скобки — в бэк-вокал", "«(yeah, yeah)» и «[oh]» внутри строки уходят под неё отдельной строкой "
              "бэк-вокала, со своими таймингами.", get("brackets"), setter("brackets"))
    ui.toggle("Строки с одним временем — бэк-вокал", "Строка, что начинается вместе с предыдущей, становится её "
              "бэк-вокалом.", get("same_time"), setter("same_time"))

    from .choices import parse_shift, shift_label, shift_steps, shift_value
    offset = float(get("offset") or 0)
    if hasattr(ui, "ask_text"):
        def typed(text):
            seconds = parse_shift(text)
            if seconds is None:
                ui.toast("Нужно число секунд, например -0,4 или 1,25")
                return
            lyricfy.set_offset(seconds)
            ui.refresh()

        def ask():
            if "steps" in ui.ask_text.__func__.__code__.co_varnames:  # players before 0.76.9: the field alone
                ui.ask_text(tr("Сдвиг всех текстов"), shift_value(offset) or "0", typed, tr("например -0,4 или 1,25"),
                            text=tr("Секунды: плюс — строки позже, минус — раньше. Кнопки двигают на шаг, своё "
                                    "число — в поле."), steps=shift_steps())
            else:
                ui.ask_text(tr("Сдвиг всех текстов, секунды"), shift_value(offset), typed, tr("например -0,4 или 1,25"))

        ui.action("Сдвиг всех текстов", shift_label(offset), ask)
    else:
        ui.choice("Сдвиг всех текстов", [shift_label(o) for o in OFFSETS],
                  min(range(len(OFFSETS)), key=lambda i: abs(OFFSETS[i] - offset)),
                  lambda i: lyricfy.set_offset(OFFSETS[i]))
    ui.note("Плюс — строки позже, минус — раньше. Для одной песни — кнопка с часами под текстом; оба сдвига складываются.")
