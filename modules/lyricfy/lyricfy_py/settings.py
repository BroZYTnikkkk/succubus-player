"""LyricFy's part of the player's lyrics settings: the search (its services and their order, the waiting, the
server, Saved Messages, the retries, the cache) and the pane's look (lyricfy.Pane's settings)."""

import json
import threading

from . import search

# lyricfy.Pane's settings, in its order (Pane.P_*), with its defaults
FX_DEFAULTS = [0, 0, 30, 1, 350, 1, 1, 60, 0, 1500, 2.6, 0, 0, 150, 35, 60, 10, 1, 0, 40, 0, 0,
               0.92, 0.38, 1, 4.8, 0, 1, 0.6, 0.4, 16, 1, 1, 0.45]
P_BRIGHTNESS, P_ANCHOR, P_HOLD, P_CURVE, P_FADE_OUT_MS, P_WORD_FADE, P_CHAR_RAMP = 0, 1, 2, 3, 4, 5, 6
P_SCROLL, P_SLIDE_MS, P_OFFSET, P_WHEEL = 8, 9, 11, 12
P_SWEEP_OUT, P_SWEEP_SOFT, P_SWEEP_CURVE = 15, 18, 20
P_INACTIVE_SCALE, P_INACTIVE_ALPHA, P_BLUR, P_BLUR_DP = 22, 23, 24, 25
P_ALIGN, P_DUET, P_FOCUS, P_GLOW, P_TEXT_SCALE = 26, 27, 29, 31, 32

WAITS = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0)
CURVES = ("Линейная", "Синус", "Плавная", "Квадрат", "Куб", "Четвёртая степень", "Круговая")
SWEEP_CURVES = ("Круговая", "Квадрат", "Куб", "Четвёртая степень", "Экспонента", "Синус", "Линейная")

# (title, index, [(label, value)])
FX_CHOICES = (
    ("Подсветка строки", P_BRIGHTNESS, [("Плавная", 0), ("Заливка по словам (Sweep)", 1), ("Без анимации", 2)]),
    ("Прокрутка", P_SCROLL, [("Кинетическая", 0), ("Вместе со строкой", 1), ("Без анимации", 2)]),
    ("Кривая строки", P_CURVE, [(label, i) for i, label in enumerate(CURVES)]),
    ("Окно строки", P_ANCHOR, [("Вокруг начала", 0), ("С начала", 1)]),
    ("Полная яркость, % строки", P_HOLD, [(str(v), v) for v in (0, 15, 30, 50, 70, 90)]),
    ("Гаснет после слов, мс", P_FADE_OUT_MS, [(str(v), v) for v in (0, 150, 350, 600, 1000)]),
    ("Скорость прокрутки, мс", P_SLIDE_MS, [(str(v), v) for v in (600, 1000, 1500, 2200)]),
    ("Заливка гасит спетое после, % строки", P_SWEEP_OUT, [(str(v), v) for v in (30, 45, 60, 80, 100)]),
    ("Кривая заливки", P_SWEEP_CURVE, [(label, i) for i, label in enumerate(SWEEP_CURVES)]),
    ("Текст без таймингов", P_WHEEL, [("Мельница", 0), ("Барабан", 1), ("Плоско", 2)]),
    ("Размер текста", P_TEXT_SCALE, [("%d%%" % round(v * 100), v) for v in (0.8, 0.9, 1.0, 1.15, 1.3, 1.5)]),
    ("Прозрачность остальных строк", P_INACTIVE_ALPHA, [("%d%%" % round(v * 100), v) for v in (0.2, 0.3, 0.38, 0.5, 0.65)]),
    ("Размер остальных строк", P_INACTIVE_SCALE, [("%d%%" % round(v * 100), v) for v in (0.8, 0.86, 0.92, 0.96, 1.0)]),
    ("Где текущая строка", P_FOCUS, [("Выше", 0.3), ("Чуть выше центра", 0.4), ("По центру", 0.5)]),
    ("Сдвиг анимаций, с", P_OFFSET, [("%+.1f" % v if v else "0", v) for v in (-0.5, -0.2, 0.0, 0.2, 0.5)]),
    ("Выравнивание", P_ALIGN, [("Слева", 0), ("По центру", 1), ("Справа", 2)]),
)
FX_TOGGLES = (
    ("Слова по их таймингам", P_WORD_FADE),
    ("Слова по буквам", P_CHAR_RAMP),
    ("Мягкие края заливки", P_SWEEP_SOFT),
    ("Размытие дальних строк", P_BLUR),
    ("Свечение спетого", P_GLOW),
    ("Второй голос с другой стороны", P_DUET),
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
    """ui: the player's ModulePage (section, note, toggle, choice, action, toast, refresh)."""
    get = lyricfy.setting

    def setter(key):
        return lambda value: api.set(key, value)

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
            api.set("order", ",".join(current))
            ui.refresh()

        ui.action("%d. %s" % (position + 1, search.LABELS.get(name, name)), "", move)
    wait = float(get("race_wait") or 0)
    ui.choice("Ждать сервис выше, с", ["%g" % w for w in WAITS], min(range(len(WAITS)), key=lambda i: abs(WAITS[i] - wait)),
              lambda i: api.set("race_wait", WAITS[i]))
    ui.toggle("Сервер LyricFy", "Свой сервер автора LyricFy: тексты по словам там, где их нет у других.",
              get("server"), setter("server"))
    ui.toggle("Тексты из «Избранного»", ".lrc, .ttml, .krc и другие файлы в Избранном, по имени файла "
              "(«Исполнитель Название» или «Название»).", get("saved"), setter("saved"))
    ui.toggle("Повторять поиск в фоне", "Если текста нет нигде: ещё 6 попыток за 6 минут, с другими формами названия.",
              get("retry"), setter("retry"))
    ui.toggle("Копия в Загрузки", "Каждый найденный текст ещё и в Download/LyricFy как .ttml.",
              get("public_copy"), setter("public_copy"))

    def clear():
        def work():
            count = lyricfy.cache.clear()
            from android_utils import run_on_ui_thread
            run_on_ui_thread(lambda: (ui.toast("Удалено текстов из кэша: %d" % count), ui.refresh()))

        threading.Thread(target=work, name="lyricfy-clear", daemon=True).start()

    files, size = lyricfy.cache.info()
    ui.action("Очистить кэш", "%d текстов, %.1f МБ. Хранятся 15 дней." % (files, size / 1048576.0), clear)

    ui.section("LyricFy: экран текста")
    ui.toggle("Эффекты LyricFy", "Строки рисует LyricFy (на Java, каждый кадр); выключено — родной экран клиента.",
              get("pane"), lambda on: (api.set("pane", bool(on)), ui.refresh()))
    if not get("pane"):
        return
    values = _fx(lyricfy)
    for title, index, options in FX_CHOICES:
        if index in (P_SWEEP_OUT, P_SWEEP_CURVE) and int(values[P_BRIGHTNESS]) != 1:
            continue
        if index == P_SLIDE_MS and int(values[P_SCROLL]) != 0:
            continue
        ui.choice(title, [label for label, _ in options], _nearest(options, values[index]),
                  lambda i, index=index, options=options: _set_fx(api, lyricfy, index, options[i][1]))
    for title, index in FX_TOGGLES:
        ui.toggle(title, "", values[index] >= 0.5, lambda on, index=index: _set_fx(api, lyricfy, index, 1 if on else 0))

    def reset():
        api.set("fx", "")
        lyricfy.configure_pane()
        ui.refresh()

    ui.action("Сбросить эффекты", "Вернуть всё как в LyricFy по умолчанию.", reset)
