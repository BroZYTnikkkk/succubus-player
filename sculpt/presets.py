# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""A preset: the player's look and behavior, and its modules' (LyricFy's effects), as one line of text to send to
someone or paste into the other client. What is the phone's own (logins, keys, servers, history, which modules are
installed) stays out, on the way out and on the way in: a preset from someone else cannot set it either."""

import base64
import json
import re
import zlib

from . import m3e
from .common import PLUGIN_ID

PREFIX = "SUCCUBUS-PRESET:1:"
MAX_CODE = 64 * 1024
M3E_KEYS = frozenset(m3e.ALL_PRESET_KEYS)

# the phone's own state, not a choice of look
OWN_KEYS = {
    "adopted_from", "settings_tab", "search_history", "mornye_imported", "permission_asked", "modules_enabled",
    "modules_debug", "player_theme", "advanced_mode", "download_direct", "download_folder", "mini_quiet",
}
OWN_PREFIXES = ("link_", "sort_", "mod_", "adopted_", "speed_", "power_", "gfx_")  # power_, gfx_: per phone
# anything that may be a secret or point somewhere
PRIVATE = re.compile(r"key|token|secret|cookie|auth|passw|session|login|account|device|server|url|path|dir|folder"
                     r"|history|email|phone", re.IGNORECASE)
KEY_SHAPE = re.compile(r"^[A-Za-z0-9_]{1,48}$")
MODULE_SHAPE = re.compile(r"^[a-z0-9_]{1,32}$")
LONG_TEXT = 4000


def portable(key, value):
    """Whether a setting goes into a preset (and may come from one)."""
    if not isinstance(key, str) or not KEY_SHAPE.match(key):
        return False
    if key in M3E_KEYS:
        return _plain(value)
    if key in OWN_KEYS or key.startswith(OWN_PREFIXES) or PRIVATE.search(key):
        return False
    return _plain(value)


def _sanitize_player(values):
    """Keeps portable settings and coerces any Material 3 Expressive keys to valid bounds/defaults."""
    cleaned = {}
    for k, v in values.items():
        if not portable(k, v):
            continue
        if k in M3E_KEYS:
            cleaned[k] = m3e._coerce(m3e.SETTINGS_BY_KEY[k], v)
        else:
            cleaned[k] = v
    return cleaned


def _plain(value, depth=0):
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return len(value) <= LONG_TEXT
    if depth < 2 and isinstance(value, list):
        return len(value) <= 200 and all(_plain(v, depth + 1) for v in value)
    if depth < 2 and isinstance(value, dict):
        return len(value) <= 200 and all(isinstance(k, str) and _plain(v, depth + 1) for k, v in value.items())
    return False


def _module_ids(plugin):
    modules = getattr(plugin, "modules", None)
    try:
        installed = modules.installed() if modules is not None else None
        if installed:
            ids = [str(m.get("id") if isinstance(m, dict) else m) for m in installed]
            return [m for m in ids if MODULE_SHAPE.match(m)]
    except Exception:
        pass
    return ["lyricfy"]


def collect(plugin):
    """The preset as a dict: {"player": {...}, "modules": {id: {...}}}."""
    import plugin_settings
    mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
    player_values = _sanitize_player(mine)
    if m3e.is_m3e(plugin):
        for key in m3e.ALL_PRESET_KEYS:
            player_values[key] = m3e.get(plugin, key)
    preset = {"player": player_values, "modules": {}}
    for module_id in _module_ids(plugin):
        own = plugin_settings.get_all_settings("mod_" + module_id) or {}
        kept = {k: v for k, v in own.items() if portable(k, v)}
        if kept:
            preset["modules"][module_id] = kept
    return preset


def encode(preset, version=""):
    body = dict(preset)
    body["from"] = version
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii").rstrip("=")


def decode(text):
    """The preset in a pasted text, or None. The code may stand inside a longer message."""
    if not text:
        return None
    text = str(text)
    at = text.find(PREFIX)
    if at < 0:
        return None
    match = re.match(r"[A-Za-z0-9_\-]+", text[at + len(PREFIX):at + len(PREFIX) + MAX_CODE])
    if match is None:
        return None
    data = match.group(0)
    try:
        packed = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        unpacker = zlib.decompressobj()
        raw = unpacker.decompress(packed, 1024 * 1024)
        if unpacker.unconsumed_tail:
            return None  # far bigger than any preset
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(body, dict) or not isinstance(body.get("player"), dict):
        return None
    preset = {"player": _sanitize_player(body["player"]), "modules": {},
              "from": str(body.get("from") or "")[:20]}
    modules = body.get("modules")
    if isinstance(modules, dict):
        for module_id, values in modules.items():
            if isinstance(module_id, str) and MODULE_SHAPE.match(module_id) and isinstance(values, dict):
                preset["modules"][module_id] = {k: v for k, v in values.items() if portable(k, v)}
    return preset


def count(preset):
    return len(preset["player"]) + sum(len(v) for v in preset["modules"].values())


def apply(preset):
    """The preset replaces the look: a setting it does not have goes back to its default, so the player looks the way
    it does on the phone it came from. What is the phone's own stays."""
    import plugin_settings
    mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
    merged = {k: v for k, v in mine.items() if not portable(k, v)}
    from .styles import adopt_common
    merged.update(adopt_common(_sanitize_player(preset["player"])))  # one made before the look was kept per design
    plugin_settings.set_all_settings(PLUGIN_ID, merged)
    m3e.reset_java_cache()
    for module_id, values in preset["modules"].items():
        own = plugin_settings.get_all_settings("mod_" + module_id) or {}
        kept = {k: v for k, v in own.items() if not portable(k, v)}
        kept.update(values)
        plugin_settings.set_all_settings("mod_" + module_id, kept)
