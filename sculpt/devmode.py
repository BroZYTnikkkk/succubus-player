# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Developer mode: one switch that opens unfinished features, extra settings and the tools for feedback.

Unfinished code asks feature("id") before it runs; the feature appears in the developer screen once it is
registered in FEATURES. Nothing here runs per frame.
"""

import os
import shutil

from java import jclass

from .common import VERSION, _ctx, _log

DEV_MODE = "dev_mode"
PRERELEASE = "update_prerelease"  # the 0.66 switch, before the update channels: read once by updater.channel
FEATURE_PREFIX = "dev_feature_"
LOG_NAME = "sculpt_log.txt"
LOG_TAIL = 16 * 1024

# Experimental features: id -> (title, hint). Titles and hints are Russian and go through tr() in the screen.
# Example: register("new_queue", "Новая очередь", "Очередь на RecyclerView вместо списка.")
FEATURES = {}  # id -> (title, hint, key, changed)
EXPERIMENTAL = "experimental:"  # a module's switch: api.provide("experimental:<id>", (title, hint, get, set))


def register(feature_id, title, hint=None, key=None, changed=None):
    """Adds an experimental switch to the developer screen. Without key it is FEATURE_PREFIX + id and the feature
    runs only in developer mode (feature()). With key it is a setting of its own that keeps working as before, only
    its switch lives on the developer screen. changed(plugin, on) runs after a flip."""
    FEATURES[feature_id] = (title, hint, key, changed)


def switches(plugin):
    """(title, hint, value, flip(on)) of every experimental switch: the player's, then those modules offer."""
    found = []
    for feature_id in sorted(FEATURES):
        title, hint, key, changed = FEATURES[feature_id]
        key = key or FEATURE_PREFIX + feature_id

        def flip(on, key=key, changed=changed):
            plugin.set_setting(key, bool(on))
            if changed is not None:
                changed(plugin, bool(on))

        found.append((title, hint, bool(plugin.get_setting(key, False)), flip))
    host = plugin.modules
    if host is not None:
        for name in sorted(host.provided):
            if name.startswith(EXPERIMENTAL):
                title, hint, get, put = host.provided[name][1]
                found.append((title, hint, bool(get()), put))
    return found


register("chat_pill", "Пилл у поиска чатов",
         "Пилл в ряду exteraGram рядом с поиском: что играет сейчас, нажатие открывает плеер.",
         key="entry_pill", changed=lambda plugin, on: plugin.register_entries())
# BroNik 2026-12-11: only in dev builds for now, not in betas and releases (services are slow to hand a song over)
register("chat_download", "Скачать в чат",
         "В меню песни из поиска и в окне скачивания: песня качается во временную папку и сама уходит в выбранный чат.")
# BroNik 2026-12-12: hidden until a song plays while it is fetched (ROADMAP P-59): now it is fetched whole first
# BroNik 2026-12-11 (ROADMAP P-83): in betas and releases only on BroNik's word
register("lyrics_mix", "Текст через переход",
         "Во время кроссфейда и AutoMix текст прошлой песни доигрывает, за ним идёт название следующей и её текст "
         "одной лентой. Нет текста у следующей — остаётся последняя строка прошлой.")
register("listen_unsaved", "Слушать без сохранения",
         "Нажатие на песню в поиске сразу играет её и не кладёт в медиатеку. Песня сначала качается целиком, "
         "это бывает долго.")


def is_on(plugin):
    return bool(plugin.get_setting(DEV_MODE, False))


def feature(plugin, feature_id):
    """Whether an experimental feature runs: developer mode on and the feature switched on in its screen."""
    return is_on(plugin) and bool(plugin.get_setting(FEATURE_PREFIX + feature_id, False))


def log_path():
    folder = _ctx().getExternalFilesDir(None)
    if folder is None:
        return None
    return os.path.join(str(folder.getAbsolutePath()), LOG_NAME)


def log_tail():
    """The last lines of the plugin's log, cut at a line start; empty when there is no log yet."""
    path = log_path()
    if path is None or not os.path.exists(path):
        return ""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if size > LOG_TAIL:
            f.seek(size - LOG_TAIL)
        data = f.read().decode("utf-8", "replace")
    if size > LOG_TAIL and "\n" in data:
        data = data.split("\n", 1)[1]
    return data.strip()


def bug_report(plugin):
    """The player's details and the end of its log as one text, ready to paste into a chat."""
    tail = log_tail()
    return "%s\n\nLog:\n%s" % (info_text(plugin), tail or "(empty)")


def clear_log():
    path = log_path()
    if path is None:
        return
    for name in (path, path + ".1"):
        if os.path.exists(name):
            os.remove(name)
    _log("devmode: log cleared")


def clear_cache():
    """Removes everything in the player's cache folder; returns the bytes freed."""
    from .storage import cache_dir
    root = str(cache_dir())
    freed = 0
    if not os.path.isdir(root):
        return 0
    for name in os.listdir(root):
        path = os.path.join(root, name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                for folder, _, files in os.walk(path):
                    for file in files:
                        try:
                            freed += os.path.getsize(os.path.join(folder, file))
                        except OSError:
                            pass
                shutil.rmtree(path, ignore_errors=True)
            else:
                freed += os.path.getsize(path)
                os.remove(path)
        except OSError as e:
            _log("devmode: cache %s: %s" % (name, e))
    _log("devmode: cache cleared, %d bytes" % freed)
    return freed


def _module_ids(installed):
    ids = []
    for item in installed or ():
        if isinstance(item, str):
            ids.append(item)
        elif isinstance(item, dict) and item.get("id"):
            ids.append(item["id"])
        elif getattr(item, "id", None):
            ids.append(item.id)
    return ids


def reload_modules(plugin):
    """Unloads and loads again every enabled module; returns how many, or None when modules did not start."""
    host = plugin.modules
    if host is None:
        return None
    ids = [i for i in _module_ids(host.installed()) if host.enabled(i)]
    for module_id in ids:
        host.unload(module_id)
    for module_id in ids:
        host.load(module_id)
    _log("devmode: modules reloaded: %s" % ", ".join(ids))
    return len(ids)


def _module_version(plugin, module_id):
    try:
        manifest = plugin.modules.manifest(module_id) if plugin.modules is not None else None
    except Exception:
        return "?"
    if manifest is None:
        return "not installed"
    version = manifest.get("version") if isinstance(manifest, dict) else getattr(manifest, "version", None)
    return str(version or "?")


def _client():
    ctx = _ctx()
    name = str(ctx.getPackageName())
    try:
        info = ctx.getPackageManager().getPackageInfo(name, 0)
        return "%s %s" % (name, info.versionName)
    except Exception:
        return name


def info_text(plugin):
    """Plain English facts for a bug report: versions, device and the switches that change behaviour."""
    from . import profiler
    build = jclass("android.os.Build")
    lines = [
        "Succubus Player %s" % VERSION,
        "LyricFy %s" % _module_version(plugin, "lyricfy"),
        "Client %s" % _client(),
        "Android %s (SDK %s), %s %s" % (build.VERSION.RELEASE, build.VERSION.SDK_INT, build.MANUFACTURER, build.MODEL),
    ]
    flags = [key for key in (DEV_MODE, "advanced_mode", "modules_debug") if plugin.get_setting(key, False)]
    for feature_id in sorted(FEATURES):
        key = FEATURES[feature_id][2] or FEATURE_PREFIX + feature_id
        if plugin.get_setting(key, False):
            flags.append(key)
    if profiler.enabled():
        flags.append("profiler")
    lines.append("Flags: %s" % (", ".join(flags) or "none"))
    from . import updater
    lines.append("Updates: %s channel" % ("stable", "beta", "dev")[updater.channel(plugin)])
    host = plugin.modules
    if host is not None:
        try:
            ids = _module_ids(host.installed())
            lines.append("Modules: %s" % (", ".join("%s%s" % (i, "" if host.enabled(i) else " (off)") for i in ids)
                                          or "none"))
        except Exception as e:
            lines.append("Modules: %s" % e)
    else:
        lines.append("Modules: not started")
    return "\n".join(lines)
