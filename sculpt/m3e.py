# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Material 3 Expressive (m3.material.io, May 2025) declarative config, tonal surface palette resolver,
Java Spring1D config sync, and segmented-list background helpers (ROADMAP P-148)."""

import functools

from java.lang import Boolean as JBoolean, Float as JFloat

from .common import _dp, _log, sculpt_method
from .i18n import tr

# Official M3 Expressive spring tokens: (dampingRatio, stiffness)
SPRING_FAST_SPATIAL = (0.6, 800.0)
SPRING_DEFAULT_SPATIAL = (0.8, 380.0)
SPRING_SLOW_SPATIAL = (0.8, 200.0)
SPRING_FAST_EFFECTS = (1.0, 3800.0)
SPRING_DEFAULT_EFFECTS = (1.0, 1600.0)
SPRING_SLOW_EFFECTS = (1.0, 800.0)
SPRING_FALLBACK = (1.0, 1800.0)

# Choice setting enum values
COVER_CAROUSEL, COVER_SINGLE = 0, 1
TOP_QUEUE, TOP_LYRICS, TOP_LIKE, TOP_EQUALIZER, TOP_INFO = 0, 1, 2, 3, 4
PLAY_SQUARE, PLAY_CAPSULE, PLAY_COOKIE = 0, 1, 2
SEEK_WAVE, SEEK_THIN, SEEK_CAPSULE = 0, 1, 2
ALIGN_LEFT, ALIGN_CENTER = 0, 1
INST_SHAPE, INST_DOTS = 0, 1
LIST_SEGMENTED, LIST_FLAT = 0, 1
DOCK_FLOATING, DOCK_ATTACHED = 0, 1

GROUPS = ("player", "lyrics", "lists", "dock")

# Declarative M3E settings schema (pure metadata; localized labels live in ui_groups())
SETTINGS = (
    # Player
    {"key": "m3e_springs", "group": "player", "kind": "bool", "default": True},
    {"key": "m3e_morph", "group": "player", "kind": "bool", "default": True},
    {"key": "m3e_cover_style", "group": "player", "kind": "choice", "default": COVER_CAROUSEL, "count": 2},
    {"key": "m3e_top_right", "group": "player", "kind": "choice", "default": TOP_QUEUE, "count": 5},
    {"key": "m3e_play_shape", "group": "player", "kind": "choice", "default": PLAY_SQUARE, "count": 3},
    {"key": "m3e_seek_style", "group": "player", "kind": "choice", "default": SEEK_WAVE, "count": 3},
    {"key": "m3e_title_align", "group": "player", "kind": "choice", "default": ALIGN_LEFT, "count": 2},
    {"key": "m3e_cover_scale", "group": "player", "kind": "bool", "default": True},
    {"key": "m3e_quality_pill", "group": "player", "kind": "bool", "default": True},
    {"key": "m3e_cover_glow", "group": "player", "kind": "bool", "default": False},
    {"key": "m3e_cover_radius", "group": "player", "kind": "range", "default": 28, "min": 12, "max": 36, "step": 2},
    # Lyrics
    {"key": "m3e_lyrics_sweep", "group": "lyrics", "kind": "bool", "default": True},
    {"key": "m3e_lyrics_align", "group": "lyrics", "kind": "choice", "default": ALIGN_LEFT, "count": 2},
    {"key": "m3e_lyrics_blur", "group": "lyrics", "kind": "bool", "default": True},
    {"key": "m3e_lyrics_immersive", "group": "lyrics", "kind": "bool", "default": False},
    {"key": "m3e_immersive_delay", "group": "lyrics", "kind": "range", "default": 4, "min": 2, "max": 12, "step": 1},
    {"key": "m3e_lyrics_size", "group": "lyrics", "kind": "range", "default": 22, "min": 18, "max": 28, "step": 1},
    {"key": "m3e_inst_style", "group": "lyrics", "kind": "choice", "default": INST_SHAPE, "count": 2},
    # Lists
    {"key": "m3e_list_style", "group": "lists", "kind": "choice", "default": LIST_SEGMENTED, "count": 2},
    {"key": "m3e_compact_rows", "group": "lists", "kind": "bool", "default": False},
    {"key": "m3e_show_carousel", "group": "lists", "kind": "bool", "default": True},
    # Dock
    {"key": "m3e_dock_style", "group": "dock", "kind": "choice", "default": DOCK_FLOATING, "count": 2},
    {"key": "m3e_dock_compact", "group": "dock", "kind": "bool", "default": False},
    {"key": "m3e_dock_labels", "group": "dock", "kind": "bool", "default": True},
    {"key": "m3e_dock_glass", "group": "dock", "kind": "bool", "default": False},
)

SETTINGS_BY_KEY = {spec["key"]: spec for spec in SETTINGS}
DEFAULTS = {spec["key"]: spec["default"] for spec in SETTINGS}
ALL_PRESET_KEYS = tuple(spec["key"] for spec in SETTINGS)

PALETTE_KEYS = (
    "surface",
    "surface_low",
    "surface_mid",
    "surface_high",
    "surface_highest",
    "primary",
    "on_primary",
    "primary_container",
    "on_primary_container",
    "on_primary_container_var",
    "secondary_container",
    "on_secondary_container",
    "on_surface",
    "on_surface_var",
    "glass_bg",
    "cover_glow",
    "scrim",
)


def ui_groups():
    """Declarative M3E settings groups with live-translated titles, subtitles, and chip options."""
    labels = {
        "m3e_springs": (tr("Пружинная физика M3E"), tr("Живой overshoot vs плоский MD3"), None, None),
        "m3e_morph": (tr("Морфинг форм кнопок"), tr("Play, Текст и панель меняют углы"), None, None),
        "m3e_cover_style": (tr("Обложка трека"), "", (tr("Карусель"), tr("Одиночная")), None),
        "m3e_top_right": (
            tr("Кнопка справа сверху"),
            "",
            (tr("Очередь"), tr("Текст"), tr("Лайк"), tr("Эквалайзер"), tr("О треке")),
            None,
        ),
        "m3e_play_shape": (
            tr("Форма кнопки Play"),
            "",
            (tr("Квадрат 20dp"), tr("Капсула"), tr("Cookie 12")),
            None,
        ),
        "m3e_seek_style": (
            tr("Стиль ползунка"),
            "",
            (tr("Волна M3E"), tr("Тонкая"), tr("Капсула")),
            None,
        ),
        "m3e_title_align": (tr("Заголовок трека"), "", (tr("Слева"), tr("По центру")), None),
        "m3e_cover_scale": (tr("Скейл обложки на паузе"), tr("Сжатие 1.0 → 0.92 при паузе"), None, None),
        "m3e_quality_pill": (tr("Плашка качества FLAC"), tr("Частота и битрейт под ползунком"), None, None),
        "m3e_cover_glow": (tr("Свечение от обложки"), tr("Мягкий тон обложки на фоне экрана"), None, None),
        "m3e_cover_radius": (tr("Радиус обложки"), "", None, "dp"),
        "m3e_lyrics_sweep": (tr("Пословная заливка"), tr("Плавный sweep слов по ходу строки"), None, None),
        "m3e_lyrics_align": (tr("Выравнивание текста"), "", (tr("Слева"), tr("По центру")), None),
        "m3e_lyrics_blur": (tr("Размытие неактивных строк"), tr("Прогрессивный фокус от текущей строки"), None, None),
        "m3e_lyrics_immersive": (
            tr("Иммерсивный авторежим"),
            tr("Скрывает всё кроме текста при бездействии"),
            None,
            None,
        ),
        "m3e_immersive_delay": (tr("Скрытие через"), "", None, tr("с")),
        "m3e_lyrics_size": (tr("Размер шрифта текста"), "", None, "sp"),
        "m3e_inst_style": (tr("Экран инструментала"), "", (tr("Фигура M3E"), tr("Точки")), None),
        "m3e_list_style": (tr("Стиль списков"), "", (tr("Сегменты M3E"), tr("Плоский")), None),
        "m3e_compact_rows": (tr("Компактные строки"), tr("Высота строк 60 dp вместо 72 dp"), None, None),
        "m3e_show_carousel": (tr("Карусель альбомов"), tr("Недавние альбомы в шапке медиатеки"), None, None),
        "m3e_dock_style": (tr("Расположение дока"), "", (tr("Плавающий"), tr("Прижатый")), None),
        "m3e_dock_compact": (tr("Компактный док"), tr("Узкая капсула 52 dp без подписей"), None, None),
        "m3e_dock_labels": (tr("Подписи вкладок дока"), tr("Названия разделов под иконками"), None, None),
        "m3e_dock_glass": (tr("Живое стекло дока"), tr("Полупрозрачное размытие фона"), None, None),
    }
    group_titles = {
        "player": tr("Экран плеера"),
        "lyrics": tr("Экран текста песен"),
        "lists": tr("Медиатека и очередь"),
        "dock": tr("Док и мини-плеер"),
    }
    grouped = {gid: [] for gid in GROUPS}
    for spec in SETTINGS:
        key = spec["key"]
        title, subtitle, options, unit = labels[key]
        item = dict(spec)
        item["title"] = title
        item["subtitle"] = subtitle
        if options is not None:
            item["options"] = options
        if unit is not None:
            item["unit"] = unit
        grouped[spec["group"]].append(item)
    return tuple({"id": gid, "title": group_titles[gid], "items": tuple(grouped[gid])} for gid in GROUPS)


def ui_spec(key):
    """Localized UI descriptor for a single M3E setting key, or None."""
    for group in ui_groups():
        for item in group["items"]:
            if item["key"] == key:
                return item
    return None


class Config(dict):
    """Lightweight dict + attribute namespace for M3E settings (supports both c['m3e_springs'] and c.springs).
    A setting is read when it is first asked for, and stays as it was then."""

    def __init__(self, plugin=None):
        super().__init__()
        self._plugin = plugin

    def __missing__(self, key):
        if key not in SETTINGS_BY_KEY:
            raise KeyError(key)
        value = self[key] = get(self._plugin, key)
        return value

    def __getattr__(self, name):
        for key in (name, "m3e_" + name):
            if key in SETTINGS_BY_KEY:
                return self[key]
        raise AttributeError(name)


def _coerce(spec, raw):
    default = spec["default"]
    if raw is None:
        return default
    kind = spec["kind"]
    if kind == "bool":
        return bool(raw)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    if kind == "choice":
        return value if 0 <= value < spec["count"] else default
    if kind == "range":
        return max(spec["min"], min(spec["max"], value))
    return default


# what every design has a setting for, and a theme one word: ours -> (that setting, its value as ours, ours as its)
COMMON = {
    "m3e_cover_style": ("cover_carousel", lambda on: COVER_CAROUSEL if on else COVER_SINGLE, lambda how: int(how) == COVER_CAROUSEL),
    "m3e_cover_radius": ("cover_radius_dp", int, int),
    "m3e_quality_pill": ("quality_pill", lambda where: int(where) != 0, lambda on: 1 if on else 0),
    "m3e_lyrics_align": ("lyrics_align", lambda side: ALIGN_CENTER if int(side) == 1 else ALIGN_LEFT,
                         lambda side: 1 if int(side) == ALIGN_CENTER else 0),
}


def theme():
    """The person's theme in use: it keeps these settings, the design its own (P-262). One of another design may have
    Material 3's details too, and what it doesn't say is as they come (P-243)."""
    from . import styles
    return styles.active_theme


def put(plugin, key, value):
    """One of these settings changed: into the theme in use, else into the design's own."""
    if theme() is None:
        plugin.set_setting(key, value)
        return
    from . import themes
    common, _, back = COMMON.get(key, (key, None, None))
    themes.put(plugin, common, back(value) if back is not None else value)


def said(plugin, setting):
    """What a theme's word for this setting would say now (cover_radius_dp, m3e_cover_style); None: none of Material 3's."""
    key = next((own for own, (common, _, _) in COMMON.items() if common == setting), setting)
    if key not in SETTINGS_BY_KEY:
        return None
    value = get(plugin, key)
    return COMMON[key][2](value) if key in COMMON else value


def get(plugin, key):
    """Reads and validates a single M3E setting from plugin, or from the person's theme."""
    spec = SETTINGS_BY_KEY[key]
    if plugin is None:
        return spec["default"]
    own = theme()
    if own is not None:
        common, ours, _ = COMMON.get(key, (key, None, None))
        if own.has_setting(common):
            value = own.setting(common)
            return ours(value) if ours is not None else _coerce(spec, value)
        if not own.style().material:
            return spec["default"]  # what was chosen for the design itself is not this theme's
    try:
        raw = plugin.get_setting(key, spec["default"])
    except Exception:
        return spec["default"]
    return _coerce(spec, raw)


_passes = 0  # steady() calls inside one another
_pass_cfg = None  # what cfg() read in the outermost of them


def steady(work):
    """For one pass over the player (its measure, its layout, a change of tab): a setting is read once in it. Each read
    is a lock and a deep copy in the SDK, and a fold's last frame made some eight hundred of them, 70 ms (P-214).
    Nothing changes a setting in the middle of a pass; between passes they are read anew."""
    @functools.wraps(work)
    def run(*args, **kwargs):
        global _passes, _pass_cfg
        if not _passes:
            _pass_cfg = None
        _passes += 1
        try:
            return work(*args, **kwargs)
        finally:
            _passes -= 1
    return run


def cfg(plugin):
    """The M3E settings of plugin as a lightweight Config, for a moment's use: not to be kept nor written to."""
    global _pass_cfg
    if _passes and _pass_cfg is not None and plugin is not None:
        return _pass_cfg
    values = Config(plugin)
    if _passes and plugin is not None:
        _pass_cfg = values
    return values


def has(plugin, part):
    """Whether this part is Material 3's, in its own design or in a person's theme: "bar", "screen", "lines", "lists"."""
    if plugin is None:
        return False
    from .styles import style_of
    return style_of(plugin).takes(part)


def is_m3e(plugin):
    """True when the active player design is Material 3 Expressive."""
    if plugin is None:
        return False
    from .styles import DESIGN_M3E, design_of
    return design_of(plugin) == DESIGN_M3E


# -- Color math & tonal palette resolver (pure Python, zero JNI per call) -----

def _signed(argb):
    value = int(argb) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def _opaque(argb):
    return _signed((int(argb) & 0x00FFFFFF) | 0xFF000000)


def _with_alpha(argb, alpha):
    a = max(0, min(255, int(alpha)))
    return _signed((int(argb) & 0x00FFFFFF) | (a << 24))


def _rgb(argb):
    v = int(argb) & 0xFFFFFFFF
    return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF


def _pack(a, r, g, b):
    return _signed(((int(a) & 0xFF) << 24) | ((int(r) & 0xFF) << 16) | ((int(g) & 0xFF) << 8) | (int(b) & 0xFF))


def _blend(c1, c2, ratio):
    t = max(0.0, min(1.0, float(ratio)))
    r1, g1, b1 = _rgb(c1)
    r2, g2, b2 = _rgb(c2)
    return _pack(
        255,
        int(round(r1 + (r2 - r1) * t)),
        int(round(g1 + (g2 - g1) * t)),
        int(round(b1 + (b2 - b1) * t)),
    )


def _linear(ch):
    s = ch / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def _luminance(argb):
    r, g, b = _rgb(argb)
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast_ratio(fg, bg):
    """WCAG 2.1 contrast ratio between two opaque ARGB colors (1.0 .. 21.0)."""
    l1 = _luminance(fg)
    l2 = _luminance(bg)
    hi = l1 if l1 >= l2 else l2
    lo = l2 if l1 >= l2 else l1
    return (hi + 0.05) / (lo + 0.05)


def _rgb_to_hsl(r, g, b):
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    hi = max(rf, gf, bf)
    lo = min(rf, gf, bf)
    l = (hi + lo) * 0.5
    d = hi - lo
    if d == 0.0:
        return 0.0, 0.0, l
    s = d / (2.0 - hi - lo) if l > 0.5 else d / (hi + lo)
    if hi == rf:
        h = ((gf - bf) / d + (6.0 if gf < bf else 0.0)) / 6.0
    elif hi == gf:
        h = ((bf - rf) / d + 2.0) / 6.0
    else:
        h = ((rf - gf) / d + 4.0) / 6.0
    return h, s, l


def _hue_to_rgb(p, q, t):
    if t < 0.0:
        t += 1.0
    if t > 1.0:
        t -= 1.0
    if t < 1.0 / 6.0:
        return p + (q - p) * 6.0 * t
    if t < 0.5:
        return q
    if t < 2.0 / 3.0:
        return p + (q - p) * (2.0 / 3.0 - t) * 6.0
    return p


def _hsl_to_argb(h, s, l):
    s = max(0.0, min(1.0, s))
    l = max(0.0, min(1.0, l))
    if s == 0.0:
        v = int(round(l * 255.0))
        return _pack(255, v, v, v)
    q = l * (1.0 + s) if l < 0.5 else l + s - l * s
    p = 2.0 * l - q
    r = int(round(_hue_to_rgb(p, q, h + 1.0 / 3.0) * 255.0))
    g = int(round(_hue_to_rgb(p, q, h) * 255.0))
    b = int(round(_hue_to_rgb(p, q, h - 1.0 / 3.0) * 255.0))
    return _pack(255, r, g, b)


def _with_lightness(argb, target_l, max_s=None):
    h, s, _ = _rgb_to_hsl(*_rgb(argb))
    if max_s is not None and s > max_s:
        s = max_s
    return _hsl_to_argb(h, s, target_l)


def _search_contrast(h, s, l_start, pole, bg, min_ratio):
    """Binary-searches HSL lightness from l_start toward pole (0.0 or 1.0) preserving hue."""
    extreme = _hsl_to_argb(h, s, pole)
    if contrast_ratio(extreme, bg) < min_ratio:
        return None
    lo, hi = l_start, pole
    best = extreme
    for _ in range(18):
        mid = (lo + hi) * 0.5
        cand = _hsl_to_argb(h, s, mid)
        if contrast_ratio(cand, bg) >= min_ratio:
            best = cand
            hi = mid
        else:
            lo = mid
    return best


def _ensure_contrast(fg, bg, min_ratio=4.5, prefer_dark=None):
    """Adjusts fg lightness (preserving cover hue) until WCAG contrast against bg >= min_ratio."""
    fg = _opaque(fg)
    bg = _opaque(bg)
    if contrast_ratio(fg, bg) >= min_ratio:
        return fg
    h, s, l = _rgb_to_hsl(*_rgb(fg))
    if prefer_dark is None:
        prefer_dark = _luminance(bg) >= 0.18
    first_pole = 0.0 if prefer_dark else 1.0
    second_pole = 1.0 - first_pole
    found = _search_contrast(h, s, l, first_pole, bg, min_ratio)
    if found is not None:
        return found
    found = _search_contrast(h, s, l, second_pole, bg, min_ratio)
    if found is not None:
        return found
    dark_c = _pack(255, 0, 0, 0)
    light_c = _pack(255, 255, 255, 255)
    return dark_c if contrast_ratio(dark_c, bg) >= contrast_ratio(light_c, bg) else light_c


def _ensure_contrast_both(fg, bg1, bg2, min_ratio=4.5, prefer_dark=None):
    """Guarantees contrast >= min_ratio against both bg1 and bg2 (e.g. surface and surface_highest)."""
    res = _ensure_contrast(fg, bg1, min_ratio=min_ratio, prefer_dark=prefer_dark)
    if contrast_ratio(res, bg2) >= min_ratio:
        return res
    res2 = _ensure_contrast(res, bg2, min_ratio=min_ratio, prefer_dark=prefer_dark)
    if contrast_ratio(res2, bg1) >= min_ratio:
        return res2
    # Pick whichever extreme pole passes both
    dark_c = _pack(255, 0, 0, 0)
    light_c = _pack(255, 255, 255, 255)
    dark_min = min(contrast_ratio(dark_c, bg1), contrast_ratio(dark_c, bg2))
    light_min = min(contrast_ratio(light_c, bg1), contrast_ratio(light_c, bg2))
    return dark_c if dark_min >= light_min else light_c


def _read_color(colors, names, default=None):
    if colors is None:
        return None if default is None else _opaque(default)
    is_dict = isinstance(colors, dict)
    for name in names:
        try:
            value = colors.get(name) if is_dict else getattr(colors, name, None)
        except Exception:
            value = None
        if value is not None:
            try:
                return _opaque(int(value))
            except (TypeError, ValueError):
                pass
    return None if default is None else _opaque(default)


def is_dark(colors):
    """True when the player's cover-derived background is a dark theme surface."""
    bg = _read_color(colors, ("background",), 0xFF181A10)
    return _luminance(bg) < 0.5


_palette_cache = {}  # the inputs -> the palette: the areas of the player may have palettes of their own


def tonal_palette(colors, area="tabs"):
    """Derives M3 Expressive tonal surface and container ARGB ints from the selected palette.

    Never reads PlayerColors.glow or invents hues; enforces WCAG contrast >= 4.5:1 for text on containers
    and >= 3.0:1 for primary accents in both dark and light themes."""
    from . import theme_colors
    tg = theme_colors.palette(colors, area=area)
    if tg is not None:
        bg = _opaque(int(tg["background"]))
        accent = _opaque(int(tg["accent"]))
        sub = _opaque(int(tg["textSecondary"]))
        surf_c = _opaque(int(tg["surfaceContainer"]))
        tonal = _opaque(int(tg["tonal"]))
        on_tonal = _opaque(int(tg["onTonal"]))
        on_accent = _opaque(int(tg["onAccent"]))
    else:
        bg = _read_color(colors, ("background",), 0xFF181A10)
        accent = _read_color(colors, ("accent",), 0xFFD9D07E)
        sub = _read_color(colors, ("textSecondary", "sub"), _blend(_read_color(colors, ("text",), 0xFFECEBD8), bg, 0.28))
        surf_c = _read_color(colors, ("surfaceContainer",), None)
        tonal = _read_color(colors, ("tonal",), None)
        on_tonal = _read_color(colors, ("onTonal",), None)
        on_accent = _read_color(colors, ("onAccent",), None)
    dark = _luminance(bg) < 0.5
    text = _opaque(int(tg["text"])) if tg is not None else _read_color(colors, ("text",), 0xFFECEBD8 if dark else 0xFF1C1D14)

    cache_key = (bg, accent, text, sub, surf_c, tonal, on_tonal, on_accent)
    known = _palette_cache.get(cache_key)
    if known is not None:
        return dict(known)

    surface = bg
    bg_lum = _luminance(surface)
    if dark:
        if bg_lum > 0.10:
            surface = _with_lightness(surface, 0.14)
        tint_ref = _blend(_pack(255, 255, 255, 255), accent, 0.30)
        if surf_c is not None and _luminance(surf_c) > _luminance(surface):
            tint_ref = _blend(tint_ref, _with_lightness(surf_c, 0.85), 0.25)
        surface_low = _blend(surface, tint_ref, 0.04)
        surface_mid = _blend(surface, tint_ref, 0.075)
        surface_high = _blend(surface, tint_ref, 0.125)
        surface_highest = _blend(surface, tint_ref, 0.18)
        # A light tint can leave even white text short of 4.5:1 at the top of the ramp.
        surface_highest = _ensure_contrast(surface_highest, -1, prefer_dark=True)
    else:
        if bg_lum < 0.72:
            surface = _with_lightness(surface, 0.94)
        shade_ref = _blend(_pack(255, 0, 0, 0), accent, 0.30)
        if surf_c is not None and _luminance(surf_c) < _luminance(surface):
            shade_ref = _blend(shade_ref, _with_lightness(surf_c, 0.18), 0.25)
        surface_low = _blend(surface, shade_ref, 0.035)
        surface_mid = _blend(surface, shade_ref, 0.070)
        surface_high = _blend(surface, shade_ref, 0.105)
        surface_highest = _blend(surface, shade_ref, 0.145)

    # Sliders and the lyrics progress bar use the far end of the ramp as their inactive track.
    primary = _ensure_contrast_both(accent, surface_highest, surface, min_ratio=3.0, prefer_dark=not dark)
    on_primary_seed = on_accent if on_accent is not None else (
        _with_lightness(primary, 0.12) if _luminance(primary) > 0.35 else _pack(255, 255, 255, 255)
    )
    on_primary = _ensure_contrast(on_primary_seed, primary, min_ratio=4.5, prefer_dark=_luminance(primary) > 0.35)

    # Primary container: hero tonal fill (Play button, playing track capsule)
    ah, asat, al = _rgb_to_hsl(*_rgb(primary))
    if dark:
        pc_l = max(0.72, min(0.84, al if al >= 0.72 else 0.78))
        primary_container = _hsl_to_argb(ah, min(asat, 0.68), pc_l)
    else:
        pc_l = max(0.80, min(0.88, 0.84))
        primary_container = _hsl_to_argb(ah, min(asat, 0.62), pc_l)
        if contrast_ratio(primary_container, surface_mid) < 1.06:
            primary_container = _blend(surface_highest, primary, 0.28)
    on_pc_seed = _hsl_to_argb(ah, min(asat, 0.70), 0.12 if _luminance(primary_container) > 0.35 else 0.94)
    on_primary_container = _ensure_contrast(
        on_pc_seed, primary_container, min_ratio=4.5, prefer_dark=_luminance(primary_container) > 0.35
    )
    # The playing row used 80% opacity. Check the composite, not the opaque title color.
    on_primary_container_var = _ensure_contrast(_blend(on_primary_container, primary_container, 0.20),
                                                primary_container, prefer_dark=_luminance(primary_container) > 0.35)

    # Secondary container: tonal buttons (Prev/Next, Lyrics pill, active dock indicator)
    if tonal is not None:
        secondary_container = _blend(tonal, primary, 0.22 if dark else 0.16)
        if contrast_ratio(secondary_container, surface_high) < 1.12:
            secondary_container = _blend(surface_high, primary, 0.30 if dark else 0.24)
    else:
        secondary_container = _blend(surface_high, primary, 0.28 if dark else 0.22)
    sc_light = _luminance(secondary_container) > 0.35
    on_sc_seed = on_tonal if on_tonal is not None else (
        _with_lightness(primary, 0.14 if sc_light else 0.90)
    )
    on_secondary_container = _ensure_contrast(on_sc_seed, secondary_container, min_ratio=4.5, prefer_dark=sc_light)

    # On-surface text roles: guaranteed >= 4.5:1 across the entire surface ramp
    on_surface = _ensure_contrast_both(text, surface_highest, surface, min_ratio=4.5, prefer_dark=not dark)
    on_surface_var = _ensure_contrast_both(sub, surface_highest, surface, min_ratio=4.5, prefer_dark=not dark)

    glass_bg = _with_alpha(surface_mid, 204 if dark else 218)
    cover_glow = _with_alpha(primary, 46 if dark else 31)
    scrim = _with_alpha(_pack(255, 0, 0, 0), 143 if dark else 92)

    palette = {
        "surface": surface,
        "surface_low": surface_low,
        "surface_mid": surface_mid,
        "surface_high": surface_high,
        "surface_highest": surface_highest,
        "primary": primary,
        "on_primary": on_primary,
        "primary_container": primary_container,
        "on_primary_container": on_primary_container,
        "on_primary_container_var": on_primary_container_var,
        "secondary_container": secondary_container,
        "on_secondary_container": on_secondary_container,
        "on_surface": on_surface,
        "on_surface_var": on_surface_var,
        "glass_bg": glass_bg,
        "cover_glow": cover_glow,
        "scrim": scrim,
    }
    if len(_palette_cache) >= 4:
        _palette_cache.clear()  # a change of colors passes through many
    _palette_cache[cache_key] = palette
    return dict(palette)


# -- Java DEX Spring1D config sync --------------------------------------------

_applied_java = {"state": None}


def reset_java_cache():
    """Clears the cached Spring1D config state so the next apply_java pushes again."""
    _applied_java["state"] = None


def apply_java(plugin, force=False):
    """Pushes m3e_springs, m3e_morph, and power.cut_motion to sculpt.Spring1D.setConfig safely."""
    if plugin is None:
        return False
    c = cfg(plugin)
    springs = bool(c["m3e_springs"])
    morph = bool(c["m3e_morph"])
    power = getattr(plugin, "power", None)
    cut_motion = bool(getattr(power, "cut_motion", False))
    state = (springs, morph, cut_motion)
    if not force and _applied_java["state"] == state:
        return True
    method = sculpt_method("sculpt.Spring1D", "setConfig")
    if method is None:
        return False
    try:
        params = None
        try:
            params = len(method.getParameterTypes())
        except Exception:
            params = 3
        if params == 2:
            method.invoke(None, JBoolean(springs and not cut_motion), JBoolean(morph and not cut_motion))
        else:
            method.invoke(None, JBoolean(springs), JBoolean(morph), JBoolean(cut_motion))
        _applied_java["state"] = state
        return True
    except Exception as e:
        _applied_java["state"] = None
        _log("m3e.apply_java: %s" % e)
        return False


def stop_motion(view):
    if view is not None:
        cancel = sculpt_method("sculpt.M3eMotion", "cancel")
        if cancel is not None:
            try:
                cancel.invoke(None, view)
            except Exception as e:
                _log("M3eMotion.cancel: %s" % e)


def fade(view, alpha):
    """Change opacity only. Folding or dragging the view still owns its position."""
    method = sculpt_method("sculpt.M3eMotion", "fade")
    if method is not None:
        try:
            method.invoke(None, view, JFloat(float(alpha)))
            return
        except Exception as e:
            _log("M3eMotion.fade: %s" % e)
    view.setAlpha(float(alpha))


def move(view, y=0.0, scale=1.0, alpha=1.0, fast=False, done=None):
    """Retarget a visible view. If the DEX is missing, leave it in the final state."""
    method = sculpt_method("sculpt.M3eMotion", "move")
    if method is not None:
        try:
            method.invoke(None, view, JFloat(float(y)), JFloat(float(scale)), JFloat(float(alpha)),
                          JBoolean(bool(fast)), done)
            return
        except Exception as e:
            _log("M3eMotion.move: %s" % e)
    view.setTranslationY(float(y))
    view.setScaleX(float(scale))
    view.setScaleY(float(scale))
    view.setAlpha(float(alpha))
    if done is not None:
        done.run()


# -- Segmented grouped list helpers -------------------------------------------

def segmented_radii(index, count, outer_dp=20, inner_dp=4):
    """Returns (tl, tr, br, bl) corner radii in dp for an item in an M3E segmented list."""
    outer = float(outer_dp)
    inner = float(inner_dp)
    if count <= 1:
        return outer, outer, outer, outer
    if index <= 0:
        return outer, outer, inner, inner
    if index >= count - 1:
        return inner, inner, outer, outer
    return inner, inner, inner, inner


def apply_segmented_bg(view, index, count, color, outer_dp=20, inner_dp=4):
    """Applies a tonal segmented GradientDrawable background (zero stroke/outline) to view."""
    if view is None:
        return None
    from java import jarray, jclass, jfloat
    tl, tr, br, bl = segmented_radii(index, count, outer_dp=outer_dp, inner_dp=inner_dp)
    radii = jarray(jfloat)([
        float(_dp(tl)), float(_dp(tl)),
        float(_dp(tr)), float(_dp(tr)),
        float(_dp(br)), float(_dp(br)),
        float(_dp(bl)), float(_dp(bl)),
    ])
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    drawable = None
    try:
        existing = view.getBackground()
        if existing is not None and str(existing.getClass().getName()) == "android.graphics.drawable.GradientDrawable":
            drawable = existing.mutate()
    except Exception:
        drawable = None
    if drawable is None:
        drawable = GradientDrawable()
        drawable.setShape(0)  # RECTANGLE
        view.setBackground(drawable)
    drawable.setStroke(0, 0)
    drawable.setColor(_signed(color))
    drawable.setCornerRadii(radii)
    return drawable
