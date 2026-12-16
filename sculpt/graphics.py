# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Graphics levels (ROADMAP P-112), like a game's graphics preset: Low and Medium make the player light for weak
phones, High is the player as designed. Auto takes the level from Telegram's own device performance class. Power
saving (power.py) drops the player to its own chosen level while it is active.

A level is a set of cuts plus a few numbers. The cuts are the flags every effect already checks on plugin.power
(cut_vis, cut_glow, ...): PowerSaver.refresh merges the level's cuts with power saving's, so an effect turns off
through the one path it always had. The numbers go to the DEX once per change (apply_java), never per frame.

No "Max": the bars are laid out 41 times a second and their fall is counted per layout, so drawing them on every
vsync would show nothing new (agy's review, 2026-12-16)."""

from .common import _log, sculpt_method

AUTO = -1
LOW, MEDIUM, HIGH = 0, 1, 2
CUSTOM = 9  # power saving only: the five switches of its screen, as before levels existed

LEVELS = (LOW, MEDIUM, HIGH)
# the Russian words are the keys of tr()
LABELS = {AUTO: "Авто", LOW: "Низкая", MEDIUM: "Средняя", HIGH: "Высокая", CUSTOM: "Свой набор"}
HINTS = {
    LOW: "Для слабых телефонов: без визуализатора, свечения, частиц, размытия, стекла и видео Canvas. "
         "Цвета обложки и дизайн остаются.",
    MEDIUM: "Без частиц и эффектов, которые считаются на каждом кадре: размытие строк текста, смаз при смене песни, "
            "пульс полоски и ореол кнопки. Визуализатор рисуется 30 раз в секунду, обложка — в размер экрана. "
            "Фон, стекло и видео остаются.",
    HIGH: "Плеер как задуман: все эффекты, которые включены в настройках.",
}

# every flag PowerSaver keeps, in the order of its log line
FLAGS = ("cut_vis", "cut_glow", "cut_particles", "cut_blur", "cut_canvas",
         "cut_motion",    # per-frame blur and smear: lyrics lines, title change, mini player swipe, Canvas swipe
         "cut_beats",     # the seek line's pulse and the play button's breathing halo (vsync loops)
         "cut_tab_glow")  # the glow keeps moving under the tabs (setting glow_under_tabs)

CUTS = {
    LOW: frozenset(FLAGS),
    MEDIUM: frozenset(("cut_particles", "cut_motion", "cut_beats", "cut_tab_glow")),
    HIGH: frozenset(),
}

# redraw delay after a frame, ms: 0 = every vsync; 10 = the next vsync after 10 ms (60 fps on 120 Hz, the bars as
# they always were); 33 = about 30 fps. Bars: sculpt.Bars (the player), mini: sculpt.MiniViz (its motion goes by dt)
BARS_FRAME_MS = {LOW: 33, MEDIUM: 33, HIGH: 10}
MINI_FRAME_MS = {LOW: 33, MEDIUM: 33, HIGH: 0}
# the playing cover read from its file (hooks.load_full_cover): times the screen's short side; 0 = the big cover size
FULL_COVER_SCALE = {LOW: 0, MEDIUM: 0, HIGH: 1.8}

PERFORMANCE_LEVEL = {0: LOW, 1: MEDIUM, 2: HIGH}  # SharedConfig.PERFORMANCE_CLASS_LOW / AVERAGE / HIGH
PERFORMANCE_LABELS = {LOW: "слабый", MEDIUM: "средний", HIGH: "мощный"}

_device_level = None


def device_level():
    """The level Auto picks: from Telegram's SharedConfig.getDevicePerformanceClass (it also honours the class a
    person forced in Telegram's own settings). Read once: the class does not change while the app runs."""
    global _device_level
    if _device_level is None:
        level = HIGH
        try:
            from java import jclass
            performance = int(jclass("org.telegram.messenger.SharedConfig").getDevicePerformanceClass())
            level = PERFORMANCE_LEVEL.get(performance, HIGH)
        except Exception as e:
            _log("graphics: performance class unknown (%s), Auto = High" % type(e).__name__)
        _device_level = level
    return _device_level


def chosen(plugin):
    """The setting as saved: AUTO or one of LEVELS."""
    try:
        value = int(plugin.get_setting("gfx_level", AUTO))
    except Exception:
        return AUTO
    return value if value == AUTO or value in LEVELS else AUTO


def level(plugin):
    """The level the person chose, Auto resolved."""
    value = chosen(plugin)
    return device_level() if value == AUTO else value


SAVING_SWITCHES = (("power_cut_vis", "cut_vis"), ("power_cut_glow", "cut_glow"),
                   ("power_cut_particles", "cut_particles"), ("power_cut_blur", "cut_blur"),
                   ("power_cut_canvas", "cut_canvas"))


def saving_choice(plugin):
    """What power saving switches to: LOW, MEDIUM or CUSTOM (its five switches). Anyone who had turned one of those
    switches off before levels existed keeps that set."""
    value = plugin.get_setting("power_gfx", None)
    if value is None:
        return CUSTOM if any(not bool(plugin.get_setting(key, True)) for key, _ in SAVING_SWITCHES) else LOW
    try:
        value = int(value)
    except Exception:
        return LOW
    return value if value in (LOW, MEDIUM, CUSTOM) else LOW


def effective(plugin, saving):
    """(level, cuts) in force now. Power saving never raises the graphics: it takes the lower of the two levels;
    with its own set, its switches add to the level's cuts and the numbers are Medium's at most."""
    current = level(plugin)
    cuts = set(CUTS[current])
    if saving:
        choice = saving_choice(plugin)
        if choice == CUSTOM:
            for key, flag in SAVING_SWITCHES:
                if bool(plugin.get_setting(key, True)):
                    cuts.add(flag)
            current = min(current, MEDIUM)
        else:
            current = min(current, choice)
            cuts |= CUTS[current]
    if "cut_blur" in cuts:
        cuts.add("cut_motion")  # no blur at all means none while moving either
    return current, cuts


def full_cover_side(current, screen_short, big):
    """The playing cover's longest side in px for the level (hooks.load_full_cover)."""
    scale = FULL_COVER_SCALE.get(current, 1.8)
    return big if not scale else max(big, int(screen_short * scale))


_applied = {}


def apply_java(current):
    """Hands the level's numbers to the DEX; called on every change, cheap when nothing changed."""
    for key, cls, table in (("bars", "sculpt.Bars", BARS_FRAME_MS), ("mini", "sculpt.MiniViz", MINI_FRAME_MS)):
        frame_ms = table.get(current, table[HIGH])
        if _applied.get(key) == frame_ms:
            continue
        method = sculpt_method(cls, "frameMs")
        if method is None:
            continue
        try:
            from java.lang import Long as JLong
            method.invoke(None, JLong(frame_ms))
            _applied[key] = frame_ms
        except Exception as e:
            _log("graphics %s: %s" % (key, e))
