# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Updates not looked at yet (BroNik 2026-12-11): a count over the Modules tab while a module has a newer version on
the server, and over Settings while a newer player is out. Opening the Modules tab, or Settings -> Updates for the
player (BroNik 2026-12-15: its row and a button down to it show the way), counts as looking; a still newer version
brings the count back. Found versions and seen ones are kept in the settings, so a restart keeps them."""

import json
import threading
import time

from android_utils import run_on_ui_thread

from .common import VERSION, _log

MODULES_FOUND = "modules_updates_found"  # {"module id": "version"} newer than installed, from the catalog
MODULES_SEEN = "modules_updates_seen"  # {"module id": "version"} the count was shown for and the tab opened
MODULES_CHECKED = "modules_checked_at"
PLAYER_FOUND = "update_found"  # the newest release of the chosen channel, newer than this player
PLAYER_SEEN = "update_seen"
CHECK_EVERY = 6 * 3600


def _dict(plugin, key):
    try:
        value = json.loads(plugin.get_setting(key, "") or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _put(plugin, key, value):
    plugin.set_setting(key, json.dumps(value, sort_keys=True))


def listeners(plugin):
    found = getattr(plugin, "notice_listeners", None)
    if found is None:
        found = plugin.notice_listeners = []
    return found


def changed(plugin):
    def tell():
        for listener in list(listeners(plugin)):
            try:
                listener()
            except Exception as e:
                plugin.report("update counts", e)
    run_on_ui_thread(tell)


# -- modules

def module_updates(plugin):
    """{id: version} of the found updates that are still newer than what is installed."""
    from .updater import newer
    host = getattr(plugin, "modules", None)
    if host is None:
        return {}
    have = {m["id"]: m.get("version") for m in host.installed()}
    return {module_id: version for module_id, version in _dict(plugin, MODULES_FOUND).items()
            if module_id in have and newer(version, have[module_id])}


def module_count(plugin):
    seen = _dict(plugin, MODULES_SEEN)
    return sum(1 for module_id, version in module_updates(plugin).items() if seen.get(module_id) != version)


def modules_found(plugin, entries):
    """The catalog was read: entries are its updates (host.updates())."""
    found = {e["id"]: str(e.get("version")) for e in entries}
    if found != _dict(plugin, MODULES_FOUND):
        _put(plugin, MODULES_FOUND, found)
        changed(plugin)


def modules_seen(plugin):
    if module_count(plugin):
        _put(plugin, MODULES_SEEN, dict(_dict(plugin, MODULES_SEEN), **module_updates(plugin)))
        changed(plugin)


def check_modules_at_start(plugin):
    """Twice a day at most, with the player's own check: the catalog read on a thread, its updates kept."""
    if not plugin.get_setting("update_auto", True) or getattr(plugin, "modules", None) is None:
        return
    try:
        last = int(plugin.get_setting(MODULES_CHECKED, 0))
    except (TypeError, ValueError):
        last = 0
    if time.time() - last < CHECK_EVERY:
        return

    def work():
        try:
            plugin.modules.read_catalog()  # tells modules_found itself
            plugin.set_setting(MODULES_CHECKED, int(time.time()))
        except Exception as e:
            _log("modules update check: %s" % e)

    threading.Thread(target=work, name="succubus-module-check", daemon=True).start()


# -- the player

def player_count(plugin):
    from .updater import newer, skipped
    version = str(plugin.get_setting(PLAYER_FOUND, "") or "")
    if not version or not newer(version, VERSION) or skipped(plugin, version):
        return 0
    return 0 if plugin.get_setting(PLAYER_SEEN, "") == version else 1


def player_found(plugin, version):
    """The updater's look found this version (or None: this player is the newest of its channel)."""
    version = str(version or "")
    if version != str(plugin.get_setting(PLAYER_FOUND, "") or ""):
        plugin.set_setting(PLAYER_FOUND, version)
        changed(plugin)


def player_seen(plugin):
    if player_count(plugin):
        plugin.set_setting(PLAYER_SEEN, str(plugin.get_setting(PLAYER_FOUND, "")))
        changed(plugin)
