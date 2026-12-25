# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Graphics levels (ROADMAP P-112), like a game's graphics preset: Low and Medium make the player light for weak
phones, High is the player as designed. Auto takes the level from Telegram's own device performance class. Power
saving (power.py) drops the player to its own chosen level while it is active.

A level is a set of cuts plus a few numbers. The cuts are the flags every effect already checks on plugin.power
(cut_vis, cut_glow, ...): PowerSaver.refresh merges the level's cuts with power saving's, so an effect turns off
through the one path it always had. The numbers go to the DEX once per change (apply_java), never per frame.

No "Max": the sound's levels come about 40 times a second, so more than 60 frames of bars would show nothing new."""

import weakref

from java.lang import Boolean as JBoolean, Integer as JInteger, Long as JLong

from .common import _log, sculpt_method

AUTO = -1
LOW, MEDIUM, HIGH = 0, 1, 2
CUSTOM = 9  # an own set: every effect a switch (CutsScreen), for the level and for power saving apart

LEVELS = (LOW, MEDIUM, HIGH)
# the Russian words are the keys of tr()
LABELS = {AUTO: "Авто", LOW: "Низкая", MEDIUM: "Средняя", HIGH: "Высокая", CUSTOM: "Свой набор"}
LEVEL_CUSTOM = "Своя"  # the same CUSTOM in the level's menu ("graphics" is feminine in Russian)
HINTS = {
    LOW: "Для слабых телефонов: без визуализатора, свечения, частиц, размытия, стекла и видео Canvas. "
         "Цвета обложки и дизайн остаются.",
    MEDIUM: "Без частиц и эффектов, которые считаются на каждом кадре: размытие строк текста, смаз при смене песни, "
            "пульс полоски и ореол кнопки. Визуализатор рисуется 30 раз в секунду, обложка — в размер экрана. "
            "Фон, стекло и видео остаются.",
    HIGH: "Плеер как задуман: все эффекты, которые включены в настройках.",
    CUSTOM: "Свой набор: каждый эффект включается отдельно. Шестерёнка справа открывает его.",
}

# every flag PowerSaver keeps, in the order of its log line
FLAGS = ("cut_vis", "cut_glow", "cut_particles", "cut_blur", "cut_canvas",
         "cut_motion",    # per-frame blur and smear: lyrics lines, title change, mini player swipe, Canvas swipe
         "cut_beats",     # the seek line's pulse and the play button's breathing halo (vsync loops)
         "cut_play",      # the play button's own motion: Flower, Sun and Clover turn, Orbit runs (setting play_motion)
         "cut_tab_glow")  # the glow keeps moving under the tabs (setting glow_under_tabs)

# (flag, title, hint): the switches of an own set, in the order of its screen; the Russian words are tr() keys
EFFECTS = (
    ("cut_vis", "Визуализатор", "Столбики в плеере и мини-плеере, ритм полоски."),
    ("cut_glow", "Свечение", "Фон в такт музыке и ореол кнопки плея."),
    ("cut_particles", "Частицы", "Частицы на фоне плеера."),
    ("cut_blur", "Размытие и стекло", "Размытая обложка на фоне, живое стекло, размытие текста и видео."),
    ("cut_canvas", "Видео Canvas", "Короткое видео вместо обложки."),
    ("cut_motion", "Размытие в движении",
     "Размытие строк текста, смаз названия при смене песни, свайпы мини-плеера и Canvas. Без размытия выше "
     "его нет и здесь."),
    ("cut_beats", "Пульс в такт", "Полоска вздрагивает на ударах, ореол кнопки плея дышит."),
    ("cut_play", "Движение кнопки плея", "«Цветок», «Солнце» и «Клевер» крутятся, «Орбита», «Стекло» и «Неон» движутся."),
    ("cut_tab_glow", "Свечение под вкладками", "Фон продолжает двигаться под открытой вкладкой."),
)
FPS = (30, 60)  # the visualizer rate an own set picks from

CUTS = {
    LOW: frozenset(FLAGS),
    MEDIUM: frozenset(("cut_particles", "cut_motion", "cut_beats", "cut_tab_glow")),
    HIGH: frozenset(),
}

# the shortest time between two frames, ms, from vsync to vsync (sculpt.Pace): 0 = every vsync; 10 = 60 fps on 60 and
# 120 Hz; SLOW_MS = 30 fps on 60, 90 and 120 Hz. Bars: sculpt.Bars (the player), mini: sculpt.MiniViz
SLOW_MS = 30
BARS_FRAME_MS = {LOW: SLOW_MS, MEDIUM: SLOW_MS, HIGH: 10}
MINI_FRAME_MS = {LOW: SLOW_MS, MEDIUM: SLOW_MS, HIGH: 0}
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
    return value if value == AUTO or value == CUSTOM or value in LEVELS else AUTO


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


def _prefix(saving):
    return "power_" if saving else "gfx_"  # power_cut_vis: the keys power saving's five switches always had


def _base(plugin, saving):
    """The level an own set starts from while nothing of it is saved: the one picked now."""
    if saving:
        choice = saving_choice(plugin)
        return LOW if choice == CUSTOM else choice  # its old switches were all on by default
    current = level(plugin)
    return device_level() if current == CUSTOM else current


def own_set(plugin, saving):
    """An own set: {flag: cut}, and for the graphics level also "fps" (FPS) and "hd" (the cover read big). What is
    saved wins; the rest is the level picked now, so the set starts from what the player looks like."""
    base = _base(plugin, saving)
    get = plugin.get_setting
    prefix = _prefix(saving)
    values = {}
    for flag, _title, _hint in EFFECTS:
        saved = get(prefix + flag, None)
        values[flag] = (flag in CUTS[base]) if saved is None else bool(saved)
    if not saving:
        fps = get("gfx_viz_fps", None)
        values["fps"] = (60 if BARS_FRAME_MS[base] < SLOW_MS else 30) if fps is None else int(fps)
        hd = get("gfx_cover_hd", None)
        values["hd"] = bool(FULL_COVER_SCALE[base]) if hd is None else bool(hd)
    return values


def save_own(plugin, saving, key=None, value=None):
    """Saves the whole own set, one value changed, and picks it: from now on it no longer follows a level."""
    values = own_set(plugin, saving)
    if key is not None:
        values[key] = value
    prefix = _prefix(saving)
    for flag, _title, _hint in EFFECTS:
        plugin.set_setting(prefix + flag, bool(values[flag]))
    if not saving:
        plugin.set_setting("gfx_viz_fps", int(values["fps"]))
        plugin.set_setting("gfx_cover_hd", bool(values["hd"]))
    plugin.set_setting("power_gfx" if saving else "gfx_level", CUSTOM)


def effective(plugin, saving):
    """(level, cuts) in force now. Power saving never raises the graphics: it takes the lower of the two levels;
    with its own set, its switches add to the level's cuts and the numbers are Medium's at most."""
    _remember_plugin(plugin)
    current = level(plugin)
    if current == CUSTOM:
        own = own_set(plugin, False)
        cuts = {flag for flag in FLAGS if own[flag]}
    else:
        cuts = set(CUTS[current])
    if saving:
        choice = saving_choice(plugin)
        if choice == CUSTOM:
            own = own_set(plugin, True)
            cuts |= {flag for flag in FLAGS if own[flag]}
            current = min(current, MEDIUM)
        else:
            current = min(current, choice)
            cuts |= CUTS[current]
    if "cut_blur" in cuts:
        cuts.add("cut_motion")  # no blur at all means none while moving either
    return current, cuts


def numbers(plugin, current):
    """(bars ms, mini ms, cover scale) of the level in force: the tables, or an own set's rate and cover."""
    _remember_plugin(plugin)
    if current == CUSTOM:
        own = own_set(plugin, False)
        fast = int(own["fps"]) >= 60
        return (BARS_FRAME_MS[HIGH] if fast else SLOW_MS, MINI_FRAME_MS[HIGH] if fast else SLOW_MS,
                FULL_COVER_SCALE[HIGH] if own["hd"] else 0)
    return BARS_FRAME_MS[current], MINI_FRAME_MS[current], FULL_COVER_SCALE[current]


def full_cover_side(scale, screen_short, big):
    """The playing cover's longest side in px (hooks.load_full_cover); scale: numbers()[2]."""
    return big if not scale else max(big, int(screen_short * scale))


_applied = {}
_last_plugin = None


def _remember_plugin(plugin):
    """Keeps a weak reference to the active plugin so apply_java(numbers) can sync M3E cuts too."""
    global _last_plugin
    if plugin is None:
        return
    try:
        _last_plugin = weakref.ref(plugin)
    except TypeError:
        _last_plugin = plugin


def _resolve_plugin(plugin=None):
    if plugin is not None:
        return plugin
    ref = _last_plugin
    if ref is None:
        return None
    return ref() if isinstance(ref, weakref.ReferenceType) else ref


def apply_java(frames, plugin=None):
    """Hands frame delays and Material 3 Expressive power/graphics cuts to the DEX.

    Accepts either numbers()' tuple (from PowerSaver.refresh) or a plugin instance directly
    (apply_java(plugin)); cheap when unchanged, never called per frame."""
    if frames is not None and not isinstance(frames, (tuple, list)):
        plugin = frames
        _remember_plugin(plugin)
        power = getattr(plugin, "power", None)
        frames = getattr(power, "numbers", None)
        if frames is None:
            try:
                frames = numbers(plugin, level(plugin))
            except Exception:
                frames = None
    else:
        plugin = _resolve_plugin(plugin)

    if frames is not None and len(frames) >= 2:
        for key, cls, frame_ms in (("bars", "sculpt.Bars", frames[0]), ("mini", "sculpt.MiniViz", frames[1])):
            if _applied.get(key) == frame_ms:
                continue
            method = sculpt_method(cls, "frameMs")
            if method is None:
                continue
            try:
                method.invoke(None, JLong(frame_ms))
                _applied[key] = frame_ms
            except Exception as e:
                _log("graphics %s: %s" % (key, e))

    if plugin is None:
        return

    try:
        from . import m3e
        m3e.apply_java(plugin, force=True)
    except Exception as e:
        _log("graphics m3e.apply_java: %s" % e)

    power = getattr(plugin, "power", None)
    cut_blur = bool(getattr(power, "cut_blur", False))
    cut_motion = bool(getattr(power, "cut_motion", False))
    cut_glow = bool(getattr(power, "cut_glow", False))

    set_cuts = sculpt_method("sculpt.LyricsFx", "setM3ePowerCuts")
    if set_cuts is not None:
        try:
            set_cuts.invoke(None, JBoolean(cut_blur), JBoolean(cut_motion))
            _applied["m3e_lyrics_cuts"] = (cut_blur, cut_motion)
        except Exception as e:
            _log("graphics m3e lyrics cuts: %s" % e)

    try:
        from . import m3e as _m3e
        if _m3e.is_m3e(plugin):
            player = getattr(plugin, "player", None)
            style = getattr(player, "style", None) if player is not None else None
            if cut_glow:
                set_surf = sculpt_method("sculpt.Frame", "setM3eSurface")
                if set_surf is not None:
                    set_surf.invoke(None, JInteger(1), JInteger(0))  # Frame.M3E_SURFACE_FLAT
                if style is not None and hasattr(style, "_m3e_surface_state"):
                    style._m3e_surface_state = None
            elif _applied.get("m3e_cut_glow"):
                if style is not None and hasattr(style, "_m3e_surface_state"):
                    style._m3e_surface_state = None
            _applied["m3e_cut_glow"] = cut_glow
    except Exception as e:
        _log("graphics m3e glow cut: %s" % e)
