# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Derives a cohesive, vivid palette from the user's Telegram theme when cover colors are off (or at startup).

By default, all areas follow ExteraConfig.getPlayerCoverColors(). When cover_colors_custom is turned on via the
gear next to that switch, each area (backdrop, controls, tabs, mini, vis) chooses independently between the
song cover and the user's Telegram theme. Monochrome/neutral themes stay cleanly neutral without inventing hues.
"""

from java import jarray, jclass, jfloat

from .common import COLORS, CONFIG, _log

CUSTOM_KEY = "cover_colors_custom"
AREAS = ("backdrop", "controls", "tabs", "mini", "vis")

_cache = {"key": None, "value": None}
_theme = {"key": None, "value": None}  # theme_player_colors
_refs = {}
_plugin_ref = {"plugin": None}


def bind(plugin):
    """Stores the active plugin so helpers without a plugin argument can read per-area preferences."""
    _plugin_ref["plugin"] = plugin


def _plugin(plugin=None):
    return plugin if plugin is not None else _plugin_ref["plugin"]


def _signed(color):
    c = int(color) & 0xFFFFFFFF
    return c - 0x100000000 if c >= 0x80000000 else c


def _opaque(color):
    return (int(color) & 0x00FFFFFF) | 0xFF000000


def _cu():
    cu = _refs.get("cu")
    if cu is None:
        cu = _refs["cu"] = jclass("androidx.core.graphics.ColorUtils")
    return cu


def _hsl(color):
    buf = jarray(jfloat)([0.0, 0.0, 0.0])
    _cu().colorToHSL(_signed(_opaque(color)), buf)
    return float(buf[0]), float(buf[1]), float(buf[2])


def _from_hsl(h, s, l):
    buf = jarray(jfloat)([float(h % 360.0), max(0.0, min(1.0, float(s))), max(0.0, min(1.0, float(l)))])
    return _opaque(int(_cu().HSLToColor(buf)))


def _blend(a, b, ratio):
    r = max(0.0, min(1.0, float(ratio)))
    return _opaque(int(_cu().blendARGB(_signed(_opaque(a)), _signed(_opaque(b)), r)))


def _lum(color):
    return float(_cu().calculateLuminance(_signed(_opaque(color))))


def _contrast(a, b):
    return float(_cu().calculateContrast(_signed(_opaque(a)), _signed(_opaque(b))))


def cover_colors_on():
    """Master switch: ExteraConfig.getPlayerCoverColors()."""
    from .styles import ReadOnce
    kept = ReadOnce.kept
    if kept is not None and "cover_colors" in kept:
        return kept["cover_colors"]
    try:
        on = bool(jclass(CONFIG).getPlayerCoverColors())
    except Exception:
        on = True
    if kept is not None:
        kept["cover_colors"] = on
    return on


def use_cover(plugin=None, area=None):
    """True when the given area should take colors from the current song cover.

    By default, the blurred backdrop stays on even when master cover colors are off; turning on
    cover_colors_custom via the gear lets the user disable or enable it independently.
    """
    master = cover_colors_on()
    default = True if area == "backdrop" else master
    p = _plugin(plugin)
    if p is None or area not in AREAS:
        return default
    from .styles import theme_get
    if not bool(theme_get(p, CUSTOM_KEY, False)):
        return default
    value = theme_get(p, "cover_col_" + area, None)
    return default if value is None else bool(value)


def _tg_color(key_name):
    try:
        Theme = _refs.get("theme")
        if Theme is None:
            Theme = _refs["theme"] = jclass("org.telegram.ui.ActionBar.Theme")
        key = getattr(Theme, key_name, None)
        if key is None:
            return None
        value = int(Theme.getColor(key))
        return _opaque(value) if ((value >> 24) & 0xFF) >= 32 else None
    except Exception:
        return None


def theme_player_colors(colors, plugin=None):
    """The client's own PlayerColors of the Telegram theme: what the sheet is painted with when the cover's colors are
    off (MusicPlayerSheet.updateCoverColors), as dark as the player is now. None when the client has none."""
    p = _plugin(plugin)
    try:
        base = None
        player = getattr(p, "player", None)
        if player is not None:
            try:
                base = p.sheet_fields.get(player.sheet, "themeColors")
            except Exception:
                base = None
        cls = _refs.get("colors")
        if cls is None:
            cls = _refs["colors"] = jclass(COLORS)
        if base is None:
            base = cls.fromTheme(None)
        dark = _lum(colors.background) < 0.5
        key = (int(base.background), int(base.accent), int(base.text), dark)
        if _theme["key"] != key or _theme["value"] is None:
            if dark and not bool(base.dark):
                made = cls.fromSeed(base.accent, True)  # a light theme under a dark player: the client does the same
            else:
                made = base.copy()
            _theme["key"], _theme["value"] = key, made
        return _theme["value"]
    except Exception as e:
        if not _refs.get("said"):
            _refs["said"] = True
            _log("theme colors: %s: %s" % (type(e).__name__, e))
        return None


def dress(colors, plugin=None):
    """The player's colors with the theme's own over them (themes.OWN_COLORS), as a new PlayerColors; the same object
    when the theme has none. What stands on an own color is made to be read on it."""
    from . import styles
    theme = styles.active_theme
    own = theme.colors() if theme is not None else {}
    if not own or colors is None:
        return colors
    try:
        accent, background, text = (own.get(name) for name in ("accent", "background", "text"))
        made = colors.copy()
        if background is not None:
            dark = _lum(background) < 0.4
            if dark != bool(made.dark):  # words, icons and plates for the other side
                made = type(colors).fromSeed(_signed(accent if accent is not None else int(colors.accent)), dark)
                made.fromCover = colors.fromCover
            words = _opaque(text if text is not None else made.text)
            made.background = _signed(background)
            made.surfaceContainer = _signed(_blend(background, words, 0.09))
            made.divider = _signed(_blend(background, words, 0.12))
            if hasattr(made, "surfaceOverlay"):
                made.surfaceOverlay = _signed(_blend(background, words, 0.14))
            made.tonal = _signed(_blend(background, accent if accent is not None else int(made.accent), 0.3))
            made.onTonal = _signed(words)
        if accent is not None:
            seeded = type(colors).fromSeed(_signed(accent), bool(made.dark))
            if background is None:
                made.tonal, made.onTonal = seeded.tonal, seeded.onTonal
            made.track, made.buffer = seeded.track, seeded.buffer
            made.accent = made.wave = _signed(accent)
            made.onAccent = _signed(0xFF000000 if _lum(accent) > 0.4 else 0xFFFFFFFF)
        if text is not None:
            made.text = made.icon = _signed(text)
            made.textSecondary = _signed(_blend(text, _opaque(made.background), 0.34))
        if accent is not None or background is not None:
            glow = type(colors).fromSeed(_signed(background if background is not None else accent), bool(made.dark)).glow
            for index in range(len(glow)):  # its own array, final; setGlow() is private
                made.glow[index] = glow[index]
        return made
    except Exception as e:
        if not _refs.get("said_dress"):
            _refs["said_dress"] = True
            _log("theme's own colors: %s: %s" % (type(e).__name__, e))
        return colors


def own_background():
    """Whether the theme paints the background itself: no blurred cover over it then."""
    from . import styles
    return styles.active_theme is not None and styles.active_theme.values.get(("colors", "background")) is not None


def source(colors, plugin=None, area=None):
    """The PlayerColors an area reads. The client gives colors from the cover while its main switch is on: an area
    turned off by hand gets the theme's then. With the main switch off they are the theme's already."""
    if colors is None or use_cover(plugin, area) or not cover_colors_on():
        return colors
    return theme_player_colors(colors, plugin) or colors


def _pick_accent(base_accent, tg_keys, bg):
    """Picks the most vibrant chromatic accent among PlayerColors and Telegram's theme keys."""
    best = _opaque(base_accent)
    _, best_s, _ = _hsl(best)
    for cand in tg_keys:
        if cand is None:
            continue
        _, s, l = _hsl(cand)
        if s >= 0.22 and 0.25 <= l <= 0.85 and s > best_s + 0.05:
            best, best_s = cand, s
    dark = _lum(bg) < 0.5
    h, s, l = _hsl(best)
    if s >= 0.16:
        s = min(0.92, s * 1.12)
        best = _from_hsl(h, s, l)
        if dark and l < 0.52 and _contrast(best, bg) < 3.0:
            best = _from_hsl(h, s, min(0.76, max(0.58, l + 0.18)))
        elif not dark and l > 0.48 and _contrast(best, bg) < 3.0:
            best = _from_hsl(h, s, max(0.28, l - 0.16))
    return best


def palette(colors, plugin=None, area=None):
    """Returns enriched Telegram-theme ARGB ints for area, or None when cover colors apply to it."""
    if colors is None or use_cover(plugin, area):
        return None
    colors = source(colors, plugin, area)
    try:
        bg_in = _opaque(colors.background)
        surf_in = _opaque(colors.surfaceContainer)
        tonal_in = _opaque(colors.tonal)
        acc_in = _opaque(colors.accent)
        text_in = _opaque(colors.text)
        sub_in = _opaque(colors.textSecondary)
    except Exception:
        return None

    tg_bar = _tg_color("key_inappPlayerBackground") or _tg_color("key_actionBarDefault")
    tg_header = _tg_color("key_actionBarDefault")
    tg_bubble = _tg_color("key_chat_outBubble")
    tg_acc1 = _tg_color("key_featuredStickers_addButton")
    tg_acc2 = _tg_color("key_chats_actionBackground")
    tg_acc3 = _tg_color("key_windowBackgroundWhiteBlueButton")

    key = (bg_in, surf_in, tonal_in, acc_in, text_in, sub_in, tg_bar, tg_header, tg_bubble, tg_acc1, tg_acc2, tg_acc3)
    if _cache["key"] == key and _cache["value"] is not None:
        return _cache["value"]

    dark = _lum(bg_in) < 0.5
    accent = _pick_accent(acc_in, (tg_acc1, tg_acc2, tg_acc3, tg_bubble), bg_in)
    _, asat, _ = _hsl(accent)
    chromatic = asat >= 0.16

    surface_ref = None
    if dark:
        for cand in (tg_bar, tg_header, tg_bubble):
            if cand is None:
                continue
            _, cs, cl = _hsl(cand)
            if cl <= 0.40 and cs >= 0.16:
                if surface_ref is None or cs > _hsl(surface_ref)[1]:
                    surface_ref = cand

    if dark:
        bg = bg_in
        if chromatic:
            if surface_ref is not None:
                bg = _blend(bg, surface_ref, 0.55)
            bg = _blend(bg, accent, 0.08)
            bh, bs, bl = _hsl(bg)
            bg = _from_hsl(bh, min(0.55, max(bs, asat * 0.42)), max(0.08, min(0.16, bl)))
        surf = surf_in
        if surface_ref is not None:
            surf = _blend(surf, surface_ref, 0.40)
        surf = _blend(surf, accent, 0.24 if chromatic else 0.08)
        sh, ss, sl = _hsl(surf)
        if chromatic:
            ss = min(0.62, max(ss * 1.28 + 0.05, asat * 0.48))
            sl = max(0.20, min(0.31, sl + 0.06))
        else:
            sl = max(0.16, min(0.26, sl + 0.04))
        surf = _from_hsl(sh, ss, sl)

        tonal = _blend(tonal_in, accent, 0.34 if chromatic else 0.12)
        th, ts, tl = _hsl(tonal)
        if chromatic:
            ts = min(0.68, max(ts * 1.30 + 0.06, asat * 0.52))
            tl = max(0.25, min(0.42, tl + 0.08))
        tonal = _from_hsl(th, ts, tl)

        sub = _blend(sub_in, accent, 0.18) if chromatic else sub_in
        if _contrast(sub, bg) < 4.2:
            sub = _blend(sub, text_in, 0.35)
    else:
        bg = _blend(bg_in, accent, 0.03) if chromatic else bg_in
        bh, bs, bl = _hsl(bg)
        if bl < 0.90:
            bg = _from_hsl(bh, bs, 0.94)
        surf = _blend(surf_in, accent, 0.12 if chromatic else 0.0)
        tonal = _blend(tonal_in, accent, 0.22 if chromatic else 0.06)
        sub = _blend(sub_in, accent, 0.10) if chromatic else sub_in

    on_tonal = bg if (_lum(tonal) > (0.20 if not dark else 0.42)) != (not dark) else text_in
    on_accent = 0xFF000000 if _lum(accent) > 0.5 else 0xFFFFFFFF
    pill_bg = _opaque(_blend(bg, accent, 0.24 if chromatic else 0.12))

    result = {
        "background": _signed(bg),
        "surfaceContainer": _signed(surf),
        "tonal": _signed(tonal),
        "onTonal": _signed(on_tonal),
        "accent": _signed(accent),
        "onAccent": _signed(on_accent),
        "text": _signed(text_in),
        "textSecondary": _signed(sub),
        "pill": _signed(pill_bg),
    }
    _cache["key"] = key
    _cache["value"] = result
    return result


def role(colors, name, fallback=None, plugin=None, area=None):
    pal = palette(colors, plugin=plugin, area=area)
    if pal is not None and name in pal:
        return pal[name]
    if fallback is not None:
        return int(fallback)
    return int(getattr(source(colors, plugin, area), name))


def background(colors, plugin=None, area=None):
    return role(colors, "background", plugin=plugin, area=area)


def surface_container(colors, plugin=None, area=None):
    return role(colors, "surfaceContainer", plugin=plugin, area=area)


def tonal(colors, plugin=None, area=None):
    return role(colors, "tonal", plugin=plugin, area=area)


def accent(colors, plugin=None, area=None):
    return role(colors, "accent", plugin=plugin, area=area)


def text_secondary(colors, plugin=None, area=None):
    return role(colors, "textSecondary", plugin=plugin, area=area)


def pill_bg(colors, plugin=None, area=None):
    pal = palette(colors, plugin=plugin, area=area)
    if pal is not None:
        return pal["pill"]
    return int(_cu().setAlphaComponent(_signed(int(colors.text)), 30))
