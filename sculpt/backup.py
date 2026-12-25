# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Backups of the player's data (ROADMAP P-21): one .zip archive with a versioned manifest and selectable parts on
both export and restore. Personal secrets (logins, API keys, server addresses, Mornye Link pairing, search history,
local paths) stay out on the way out and on the way in, the same way sculpt/presets.py keeps them out."""

import json
import os
import re
import shutil
import time
import zipfile

from java import jarray, jbyte, jclass
from java.lang import Integer as JInteger

from . import presets
from .common import PLUGIN_ID, VERSION as APP_VERSION, _ctx, _log
from .i18n import tr
from .modules.host import MAX_FILE as MAX_MODULE_FILE, _check_manifest, _safe_name, newer
from .stats import BLOCKED as STATS_BLOCKED, FOLDER as STATS_FOLDER, INDEX as STATS_INDEX, is_month
from .storage import cache_dir, data_dir

FORMAT = "succubus-backup"
BACKUP_VERSION = 1
FILE_PREFIX = "succubus-backup-"
FILE_EXT = ".zip"
DOWNLOAD_SUBDIR = "Succubus Player"
DOWNLOAD_REL_PATH = "Download/" + DOWNLOAD_SUBDIR

MAX_ARCHIVE_BYTES = 64 * 1024 * 1024  # 64 MB uncompressed cap
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_MODULE_FILES = 500
SKIP_MODULE_DIRS = frozenset({"__pycache__"})
SKIP_MODULE_SUFFIXES = (".pyc", ".pyo", ".tmp", ".new", ".moving")

PART_LOOK = "look"
PART_PLAYER = "player_settings"
PART_MODULES = "modules"
PART_QUEUES = "queues"
PART_FAVORITES = "favorites"
PART_PLAYLISTS = "playlists"
PART_HISTORY = "history_stats"
PART_HIDDEN = "hidden"
MOD_SETTING_PREFIX = "module_settings:"

PART_ORDER = (
    PART_LOOK,
    PART_PLAYER,
    PART_MODULES,
    PART_QUEUES,
    PART_FAVORITES,
    PART_PLAYLISTS,
    PART_HIDDEN,
    PART_HISTORY,
)

# Visual & appearance settings (what a design preset carries: Look, Cover, Visualizer, Canvas, Lyrics look, Mini, Dock)
LOOK_KEYS = frozenset({
    "player_theme",  # by its file's name in the same copy (restore() says what that name is here)
    "player_design", "backdrop", "blur_strength", "glow_under_tabs",
    "seek_style", "oneui_wave", "play_style", "play_glow", "play_motion", "flat_seek", "time_left", "seek_beat", "play_beat",
    "cover_radius_dp", "cover_radius", "cover_radius_all", "cover_tap", "quality_pill", "cover_online", "crop_bars",
    "vis_top", "vis_bottom", "vis_style", "vis_height_dp", "vis_height",
    "vis_bars", "vis_density", "vis_color_mode", "vis_exact", "vis_over_canvas",
    "canvas_place", "canvas_size", "smart_canvas", "own_cover_phone", "own_cover_chat", "canvas_blur_mode", "canvas_blur_always",
    "canvas_pause", "canvas_grain", "canvas_cover_alpha",
    "lyrics_align", "immersive_delay", "lyrics_vis", "lyricfy_mode", "open_mode",
    "bar_open", "bar_skip", "chat_fab", "chat_fab_style", "chat_fab_tap", "chat_fab_ring", "mini_player", "mini_viz", "mini_viz_height", "mini_viz_color", "mini_skips",
    "popup_back", "popup_blur", "popup_dim", "popup_alpha", "popup_round", "popup_cover_round", "popup_seek",
    "popup_rest_seek",
    "popup_time_left", "popup_play", "popup_glow", "popup_motion", "popup_like", "popup_row", "popup_grid", "popup_rest_pane",
    "popup_focus", "popup_rows", "popup_align", "popup_rim", "popup_lyric_motion", "popup_swipe", "popup_magnet", "popup_edge", "popup_vis",
    "popup_vis_shape", "popup_vis_tall", "popup_vis_high", "popup_vis_light", "popup_vis_step", "popup_vis_even", "popup_skips",
    "dock_tabs", "no_player_tab", "exit_gesture", "quick_exit", "fold_modules", "land_dock", "dock_main", "dock_downloads", "player_tab", "row_more", "library_albums",
})

# Internal bookkeeping & one-time migration flags: never exported, never cleared on restore
EPHEMERAL_KEYS = frozenset({
    "adopted_from", "settings_tab", "mornye_imported", "permission_asked",
    "mini_quiet",  # this phone began with the mini player without previous and next
    "modules_enabled",  # backed up together with installed modules
    "update_checked_at", "update_skipped", "update_notes", "update_found", "update_seen",
    "modules_checked_at", "modules_updates_found", "modules_updates_seen",
    "telemetry_told", "telemetry_id", "telemetry_exit_at",  # this phone's own: another one is told by itself
})
EPHEMERAL_PREFIXES = ("adopted_", "mod_")

# Personal secrets & device-specific paths: never exported by default and never accepted on restore
SECRET_KEYS = frozenset({"lastfm_key", "download_folder", "search_history"})
SECRET_PREFIXES = ("link_",)


class BackupError(Exception):
    """A readable error shown directly to the user."""


class NothingToSave(BackupError):
    """The chosen parts hold no data."""


def is_backup_name(name):
    low = str(name or "").lower()
    return low.startswith(FILE_PREFIX) and low.endswith(FILE_EXT)


def mod_setting_part(module_id):
    return MOD_SETTING_PREFIX + str(module_id)


def is_secret(key):
    if not isinstance(key, str):
        return True
    if key in SECRET_KEYS or key.startswith(SECRET_PREFIXES):
        return True
    return bool(presets.PRIVATE.search(key))


def is_ephemeral(key):
    if not isinstance(key, str):
        return True
    return key in EPHEMERAL_KEYS or key.startswith(EPHEMERAL_PREFIXES)


def _valid_setting(key, value):
    return isinstance(key, str) and bool(presets.KEY_SHAPE.match(key)) and not is_secret(key) and presets._plain(value)


def is_look_key(key):
    if key in LOOK_KEYS:
        return True
    if isinstance(key, str) and key.startswith("d") and "_" in key:
        prefix, _, base = key.partition("_")
        if prefix[1:].isdigit():
            from .styles import THEMED_KEYS
            return base in THEMED_KEYS
    return False


def is_player_setting_key(key):
    return isinstance(key, str) and bool(presets.KEY_SHAPE.match(key)) and not is_look_key(key) and not is_secret(key) and not is_ephemeral(key)


def classify_player_settings(settings):
    """Splits PLUGIN_ID settings into (look_dict, player_settings_dict), leaving out secrets and bookkeeping."""
    look, other = {}, {}
    for key, value in (settings or {}).items():
        if not _valid_setting(key, value) or is_ephemeral(key):
            continue
        if is_look_key(key):
            look[key] = value
        else:
            other[key] = value
    return look, other


def portable_module_settings(settings):
    """Non-secret settings of one module (mod_<id>)."""
    return {k: v for k, v in (settings or {}).items() if presets.portable(k, v)}


def _installed_modules(plugin):
    host = getattr(plugin, "modules", None)
    if host is None:
        return []
    try:
        items = host.installed() or []
    except Exception as e:
        _log("backup: installed modules: %s" % e)
        return []
    out = []
    for item in items:
        mid = str(item.get("id") or "") if isinstance(item, dict) else ""
        if mid and presets.MODULE_SHAPE.match(mid):
            out.append({"id": mid, "name": str(item.get("name") or mid), "version": str(item.get("version") or "")})
    return out


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json_atomic(path, data, compact=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _dump_bytes(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _safe_zip_path(name):
    """Rejects absolute paths, backslashes and '..' segments in zip members."""
    if not name or "\\" in name or name.startswith("/") or ".." in name.split("/"):
        raise BackupError(tr("Файл копии повреждён или содержит недопустимые пути."))
    return name


def _read_zip_json(archive, member, default=None):
    info = archive.getinfo(member)
    if info.file_size > MAX_JSON_BYTES:
        raise BackupError(tr("Файл копии повреждён: слишком большой раздел."))
    try:
        return json.loads(archive.read(info).decode("utf-8"))
    except Exception as e:
        if default is not None:
            return default
        raise BackupError(tr("Не удалось прочитать файл копии: %s") % e)


def _check_archive_limits(archive):
    total = 0
    for info in archive.infolist():
        if info.filename.endswith("/"):
            continue
        _safe_zip_path(info.filename)
        if info.file_size < 0:
            raise BackupError(tr("Файл копии повреждён."))
        total += info.file_size
        if total > MAX_ARCHIVE_BYTES:
            raise BackupError(tr("Файл копии слишком большой."))


def _module_files(folder):
    """{relative_posix_path: bytes} for one installed module folder, skipping pycache and temp files."""
    files = {}
    if not os.path.isdir(folder):
        return files
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_MODULE_DIRS and not d.endswith((".new", ".tmp")))
        for name in sorted(names):
            if name.endswith(SKIP_MODULE_SUFFIXES):
                continue
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder).replace(os.sep, "/")
            if len(files) >= MAX_MODULE_FILES:
                raise BackupError(tr("В модуле слишком много файлов."))
            if os.path.getsize(full) > MAX_MODULE_FILE:
                raise BackupError(tr("Файл в модуле слишком большой: %s") % rel)
            with open(full, "rb") as f:
                files[rel] = f.read()
    return files


# -- live summary for the Create Backup screen ----------------------------------------------------------------

THEME_MEMBER = re.compile(r"themes/([0-9a-z]{1,16})\.css")


def _themes(plugin):
    """The person's own themes, {file's name: text}: they are a part of the look."""
    from . import themes
    store = themes.store(plugin)
    found = [store.load(name) for name in store.ids()]
    return {theme.id: theme.text for theme in found if theme is not None}


def _themes_in(archive, names):
    """The themes of a copy, {their name there: the theme}; what is no theme is left out."""
    from . import themes
    found = {}
    for member in sorted(names):
        shape = THEME_MEMBER.fullmatch(member)
        if shape is None or archive.getinfo(member).file_size > 4 * themes.MOST:
            continue
        text = archive.read(member).decode("utf-8", "replace")
        if themes.is_theme(text):
            found[shape.group(1)] = themes.read(text)
    return found


def current_summary(plugin):
    """Current counts of every backupable part on this phone. Safe to run off the UI thread."""
    import plugin_settings
    mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
    look, player_cfg = classify_player_settings(mine)

    modules = _installed_modules(plugin)
    mod_settings = []
    for mod in modules:
        own = plugin_settings.get_all_settings("mod_" + mod["id"]) or {}
        kept = portable_module_settings(own)
        if kept:
            mod_settings.append({"id": mod["id"], "name": mod["name"], "count": len(kept)})

    root = data_dir()
    queues = _read_json(os.path.join(root, "queues.json"), {})
    q_entries = queues.get("entries") if isinstance(queues, dict) else []
    q_count = len(q_entries) if isinstance(q_entries, list) else 0

    favorites = _read_json(os.path.join(root, "favorites.json"), {})
    fav_count = len(favorites) if isinstance(favorites, dict) else 0

    playlists = _read_json(os.path.join(root, "playlists.json"), {})
    pl_items = playlists.get("items") if isinstance(playlists, dict) else []
    pl_tg = playlists.get("telegram") if isinstance(playlists, dict) else []
    pl_count = len(pl_items) if isinstance(pl_items, list) else 0
    tg_count = len(pl_tg) if isinstance(pl_tg, list) else 0

    hidden = _read_json(os.path.join(root, "hidden.json"), {})
    hidden_count = len(hidden) if isinstance(hidden, (dict, list)) else 0

    history = _read_json(os.path.join(root, "history.json"), [])
    hist_count = len(history) if isinstance(history, list) else 0
    stats = getattr(plugin, "stats", None)
    if stats is not None and not getattr(stats, "broken", False):
        with stats.lock:
            stats_songs = len(stats.songs)
            stats_days = len(stats.days)
    else:
        raw_stats = _read_json(os.path.join(root, STATS_INDEX), {})
        stats_songs = len(raw_stats.get("songs") or []) if isinstance(raw_stats, dict) else 0
        stats_days = len(raw_stats.get("days") or {}) if isinstance(raw_stats, dict) else 0

    return {
        "counts": {
            PART_LOOK: len(look),
            "themes": len(_themes(plugin)),
            PART_PLAYER: len(player_cfg),
            PART_MODULES: len(modules),
            PART_QUEUES: q_count,
            PART_FAVORITES: fav_count,
            PART_PLAYLISTS: pl_count,
            PART_HIDDEN: hidden_count,
            "telegram_songs": tg_count,
            "history": hist_count,
            "stats_songs": stats_songs,
            "stats_days": stats_days,
        },
        "modules": modules,
        "module_settings": mod_settings,
    }


# -- creating a backup ----------------------------------------------------------------------------------------

def _publish_zip(temp_path, filename):
    """Copies temp_path into Download/Succubus Player/<filename> (MediaStore on Android 10+, direct folder before).
    Returns {"display_path": str, "uri": Android Uri or None, "path": filesystem path or None}."""
    ctx = _ctx()
    sdk = int(jclass("android.os.Build$VERSION").SDK_INT)

    if sdk >= 29:
        try:
            Downloads = jclass("android.provider.MediaStore$Downloads")
            values = jclass("android.content.ContentValues")()
            values.put("_display_name", filename)
            values.put("mime_type", "application/zip")
            values.put("relative_path", DOWNLOAD_REL_PATH)
            values.put("is_pending", JInteger(1))
            resolver = ctx.getContentResolver()
            uri = resolver.insert(Downloads.EXTERNAL_CONTENT_URI, values)
            if uri is not None:
                try:
                    out = resolver.openOutputStream(uri)
                    if out is None:
                        raise OSError("openOutputStream returned None")
                    try:
                        with open(temp_path, "rb") as src:
                            while True:
                                chunk = src.read(256 * 1024)
                                if not chunk:
                                    break
                                out.write(jarray(jbyte)(chunk))
                    finally:
                        out.close()
                    done_values = jclass("android.content.ContentValues")()
                    done_values.put("is_pending", JInteger(0))
                    resolver.update(uri, done_values, None, None)
                    return {"display_path": DOWNLOAD_REL_PATH + "/" + filename, "uri": uri, "path": None}
                except Exception:
                    try:
                        resolver.delete(uri, None, None)
                    except Exception:
                        pass
                    raise
        except Exception as e:
            _log("backup: MediaStore.Downloads failed (%s), falling back to folder" % e)

    # Android 9 and below, or fallback when MediaStore refused
    Environment = jclass("android.os.Environment")
    candidates = []
    try:
        pub = str(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).getAbsolutePath())
        candidates.append((os.path.join(pub, DOWNLOAD_SUBDIR), DOWNLOAD_REL_PATH + "/" + filename))
    except Exception:
        pass
    ext_dir = ctx.getExternalFilesDir(None)
    if ext_dir is not None:
        app_backups = os.path.join(str(ext_dir.getAbsolutePath()), "Backups")
        candidates.append((app_backups, app_backups + "/" + filename))

    last_error = None
    for folder, display in candidates:
        try:
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, filename)
            shutil.copyfile(temp_path, dest)
            return {"display_path": display, "uri": None, "path": dest}
        except Exception as e:
            last_error = e
            _log("backup: write to %s failed: %s" % (folder, e))

    raise BackupError(tr("Не удалось сохранить файл копии: %s") % (last_error or "?"))


def create(plugin, selected_parts, suffix=""):
    """Creates succubus-backup-YYYYMMDD-HHMM<suffix>.zip with the ticked parts. Must be called off the UI thread."""
    import plugin_settings

    selected = set(selected_parts or ())
    if not selected:
        raise BackupError(tr("Выбери хотя бы одну часть для копии."))

    # Flush live statistics before reading stats files
    if PART_HISTORY in selected and getattr(plugin, "stats", None) is not None:
        try:
            plugin.stats._save_now()
        except Exception as e:
            _log("backup: stats flush: %s" % e)

    mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
    look, player_cfg = classify_player_settings(mine)
    root = data_dir()
    installed = _installed_modules(plugin)
    by_id = {m["id"]: m for m in installed}

    included_parts = []
    mod_settings_meta = {}
    counts = {}

    filename = time.strftime(FILE_PREFIX + "%Y%m%d-%H%M") + suffix + FILE_EXT
    temp_path = os.path.join(cache_dir(), "backup_build_%d.zip" % int(time.time() * 1000))

    try:
        with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as archive:
            if PART_LOOK in selected:
                archive.writestr("settings/look.json", _dump_bytes(look))
                included_parts.append(PART_LOOK)
                counts[PART_LOOK] = len(look)
                own = _themes(plugin)
                for name, text in own.items():
                    archive.writestr("themes/%s.css" % name, text.encode("utf-8"))
                counts["themes"] = len(own)

            if PART_PLAYER in selected:
                archive.writestr("settings/player.json", _dump_bytes(player_cfg))
                included_parts.append(PART_PLAYER)
                counts[PART_PLAYER] = len(player_cfg)

            # Per-module settings
            for part_id in sorted(selected):
                if not part_id.startswith(MOD_SETTING_PREFIX):
                    continue
                mid = part_id[len(MOD_SETTING_PREFIX):]
                if not presets.MODULE_SHAPE.match(mid):
                    continue
                own = plugin_settings.get_all_settings("mod_" + mid) or {}
                kept = portable_module_settings(own)
                if not kept:
                    continue
                archive.writestr("settings/modules/%s.json" % mid, _dump_bytes(kept))
                mod_settings_meta[mid] = {
                    "name": (by_id.get(mid) or {}).get("name") or mid,
                    "count": len(kept),
                }
            if mod_settings_meta:
                included_parts.append("module_settings")

            # Installed modules (only packed if at least one module is installed)
            if PART_MODULES in selected and installed and getattr(plugin, "modules", None) is not None:
                host = plugin.modules
                enabled_map = {}
                packed_modules = []
                for mod in installed:
                    mid = mod["id"]
                    files = _module_files(host.folder(mid))
                    if "module.json" not in files:
                        continue
                    for rel, raw in files.items():
                        archive.writestr("modules/files/%s/%s" % (mid, rel), raw)
                    enabled_map[mid] = bool(host.enabled(mid))
                    packed_modules.append({"id": mid, "name": mod["name"], "version": mod["version"]})
                if packed_modules:
                    archive.writestr("modules/enabled.json", _dump_bytes(enabled_map))
                    included_parts.append(PART_MODULES)
                    counts[PART_MODULES] = len(packed_modules)
                    counts["module_names"] = [m["name"] for m in packed_modules]

            if PART_QUEUES in selected:
                queues = _read_json(os.path.join(root, "queues.json"), {"active": None, "entries": []})
                if not isinstance(queues, dict):
                    queues = {"active": None, "entries": []}
                entries = queues.get("entries") if isinstance(queues.get("entries"), list) else []
                clean_queues = {"active": queues.get("active"), "entries": entries}
                archive.writestr("data/queues.json", _dump_bytes(clean_queues))
                included_parts.append(PART_QUEUES)
                counts[PART_QUEUES] = len(entries)

            if PART_FAVORITES in selected:
                favorites = _read_json(os.path.join(root, "favorites.json"), {})
                if not isinstance(favorites, dict):
                    favorites = {}
                archive.writestr("data/favorites.json", _dump_bytes(favorites))
                included_parts.append(PART_FAVORITES)
                counts[PART_FAVORITES] = len(favorites)

            if PART_PLAYLISTS in selected:
                playlists = _read_json(os.path.join(root, "playlists.json"), {"version": 1, "items": [], "telegram": []})
                if not isinstance(playlists, dict):
                    playlists = {"version": 1, "items": [], "telegram": []}
                items = playlists.get("items") if isinstance(playlists.get("items"), list) else []
                telegram = playlists.get("telegram") if isinstance(playlists.get("telegram"), list) else []
                archive.writestr("data/playlists.json", _dump_bytes(playlists))
                included_parts.append(PART_PLAYLISTS)
                counts[PART_PLAYLISTS] = len(items)
                counts["telegram_songs"] = len(telegram)

            if PART_HIDDEN in selected:
                hidden = _read_json(os.path.join(root, "hidden.json"), {})
                if not isinstance(hidden, (dict, list)):
                    hidden = {}
                archive.writestr("data/hidden.json", _dump_bytes(hidden))
                included_parts.append(PART_HIDDEN)
                counts[PART_HIDDEN] = len(hidden)

            if PART_HISTORY in selected:
                history = _read_json(os.path.join(root, "history.json"), [])
                plays = _read_json(os.path.join(root, "plays.json"), {})
                stats_index = _read_json(os.path.join(root, STATS_INDEX), {})
                if not isinstance(history, list):
                    history = []
                if not isinstance(plays, dict):
                    plays = {}
                if not isinstance(stats_index, dict):
                    stats_index = {}
                archive.writestr("data/history.json", _dump_bytes(history))
                archive.writestr("data/plays.json", _dump_bytes(plays))
                archive.writestr("data/stats.json", _dump_bytes(stats_index))

                stats_dir = os.path.join(root, STATS_FOLDER)
                blocked = _read_json(os.path.join(stats_dir, STATS_BLOCKED), [])
                if not isinstance(blocked, list):
                    blocked = []
                archive.writestr("data/stats/blocked.json", _dump_bytes(blocked))

                month_count = 0
                if os.path.isdir(stats_dir):
                    for name in sorted(os.listdir(stats_dir)):
                        if is_month(name):
                            full = os.path.join(stats_dir, name)
                            if os.path.isfile(full):
                                archive.write(full, "data/stats/" + name)
                                month_count += 1
                included_parts.append(PART_HISTORY)
                counts["history"] = len(history)
                counts["stats_songs"] = len(stats_index.get("songs") or [])
                counts["stats_days"] = len(stats_index.get("days") or {})
                counts["stats_months"] = month_count

            if not included_parts:
                raise NothingToSave(tr("В выбранных частях нет данных для сохранения."))

            manifest = {
                "format": FORMAT,
                "version": BACKUP_VERSION,
                "created_at": int(time.time()),
                "app_version": APP_VERSION,
                "parts": included_parts,
                "module_settings": mod_settings_meta,
                "counts": counts,
            }
            archive.writestr("manifest.json", _dump_bytes(manifest))

        size = os.path.getsize(temp_path)
        published = _publish_zip(temp_path, filename)
        _log("backup: created %s (%d bytes, parts=%s)" % (published["display_path"], size, ",".join(included_parts)))
        return {
            "name": filename,
            "display_path": published["display_path"],
            "uri": published["uri"],
            "path": published["path"],
            "size": size,
            "parts": included_parts,
            "module_settings": mod_settings_meta,
            "counts": counts,
        }
    finally:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass


def share(context, created):
    """Opens the Android share sheet for a created backup file. The plugin never sends anything by itself."""
    Intent = jclass("android.content.Intent")
    uri = created.get("uri")
    if uri is None:
        path = created.get("path")
        if not path or not os.path.isfile(path):
            raise BackupError(tr("Файл копии не найден."))
        application = jclass("org.telegram.messenger.ApplicationLoader").getApplicationId()
        uri = jclass("androidx.core.content.FileProvider").getUriForFile(
            context, application + ".provider", jclass("java.io.File")(path))
    intent = Intent(Intent.ACTION_SEND)
    intent.setType("application/zip")
    intent.putExtra(Intent.EXTRA_STREAM, uri)
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    chooser = Intent.createChooser(intent, tr("Поделиться резервной копией"))
    chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    context.startActivity(chooser)


# -- reading & inspecting a backup ----------------------------------------------------------------------------

def copy_uri_to_cache(uri):
    """Copies a picked content:// Uri to a temporary file in cache_dir(). Off the UI thread."""
    resolver = _ctx().getContentResolver()
    stream = resolver.openInputStream(uri)
    if stream is None:
        raise BackupError(tr("Не удалось открыть выбранный файл."))
    dest = os.path.join(cache_dir(), "backup_import_%d.zip" % int(time.time() * 1000))
    buf = jarray(jbyte)(65536)
    try:
        out = jclass("java.io.FileOutputStream")(dest)
        try:
            total = 0
            while True:
                read = int(stream.read(buf))
                if read <= 0:
                    break
                total += read
                if total > MAX_ARCHIVE_BYTES:
                    raise BackupError(tr("Файл слишком большой для резервной копии."))
                out.write(buf, 0, read)
        finally:
            out.close()
    except Exception:
        try:
            if os.path.exists(dest):
                os.remove(dest)
        except OSError:
            pass
        raise
    finally:
        try:
            stream.close()
        except Exception:
            pass
    return dest


def inspect(path):
    """Validates a backup archive and returns only the parts actually present, with verified counts. Off the UI thread."""
    if not path or not os.path.isfile(path):
        raise BackupError(tr("Файл копии не найден."))
    try:
        archive = zipfile.ZipFile(path, "r")
    except Exception:
        raise BackupError(tr("Это не файл резервной копии Суккуб плеера."))
    with archive:
        _check_archive_limits(archive)
        names = set(archive.namelist())
        if "manifest.json" not in names:
            raise BackupError(tr("Это не файл резервной копии Суккуб плеера."))
        manifest = _read_zip_json(archive, "manifest.json")
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise BackupError(tr("Это не файл резервной копии Суккуб плеера."))
        version = manifest.get("version")
        if not isinstance(version, int) or version < 1:
            raise BackupError(tr("Неверная версия файла копии."))
        if version > BACKUP_VERSION:
            raise BackupError(tr("Эта копия сделана в более новой версии плеера. Обнови плеер, чтобы её открыть."))
        if version == 1:
            return _inspect_v1(archive, names, manifest, path)
        raise BackupError(tr("Неверная версия файла копии."))


def _inspect_v1(archive, names, manifest, path):
    parts = []
    counts = {}
    module_settings = []

    if "settings/look.json" in names:
        raw = _read_zip_json(archive, "settings/look.json", {})
        clean = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if is_look_key(k) and _valid_setting(k, v)}
        parts.append(PART_LOOK)
        counts[PART_LOOK] = len(clean)
        counts["themes"] = len(_themes_in(archive, names))

    if "settings/player.json" in names:
        raw = _read_zip_json(archive, "settings/player.json", {})
        clean = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if is_player_setting_key(k) and _valid_setting(k, v)}
        parts.append(PART_PLAYER)
        counts[PART_PLAYER] = len(clean)

    manifest_mods = manifest.get("module_settings") if isinstance(manifest.get("module_settings"), dict) else {}
    for member in sorted(names):
        if not member.startswith("settings/modules/") or not member.endswith(".json"):
            continue
        mid = member[len("settings/modules/"):-len(".json")]
        if "/" in mid or not presets.MODULE_SHAPE.match(mid):
            continue
        raw = _read_zip_json(archive, member, {})
        clean = portable_module_settings(raw if isinstance(raw, dict) else {})
        if clean:
            meta = manifest_mods.get(mid) if isinstance(manifest_mods.get(mid), dict) else {}
            module_settings.append({"id": mid, "name": str(meta.get("name") or mid), "count": len(clean)})

    # Installed modules: modules/files/<id>/module.json
    found_modules = []
    for member in sorted(names):
        if member.startswith("modules/files/") and member.endswith("/module.json"):
            rest = member[len("modules/files/"):]
            segs = rest.split("/")
            if len(segs) == 2 and presets.MODULE_SHAPE.match(segs[0]):
                mod_manifest = _read_zip_json(archive, member, None)
                if isinstance(mod_manifest, dict):
                    try:
                        if _check_manifest(mod_manifest) == segs[0]:
                            found_modules.append({
                                "id": segs[0],
                                "name": str(mod_manifest.get("name") or segs[0]),
                                "version": str(mod_manifest.get("version") or ""),
                            })
                    except Exception:
                        pass
    if found_modules:
        parts.append(PART_MODULES)
        counts[PART_MODULES] = len(found_modules)
        counts["module_names"] = [m["name"] for m in found_modules]

    if "data/queues.json" in names:
        raw = _read_zip_json(archive, "data/queues.json", {})
        entries = raw.get("entries") if isinstance(raw, dict) and isinstance(raw.get("entries"), list) else []
        parts.append(PART_QUEUES)
        counts[PART_QUEUES] = len(entries)

    if "data/favorites.json" in names:
        raw = _read_zip_json(archive, "data/favorites.json", {})
        parts.append(PART_FAVORITES)
        counts[PART_FAVORITES] = len(raw) if isinstance(raw, dict) else 0

    if "data/playlists.json" in names:
        raw = _read_zip_json(archive, "data/playlists.json", {})
        items = raw.get("items") if isinstance(raw, dict) and isinstance(raw.get("items"), list) else []
        tg = raw.get("telegram") if isinstance(raw, dict) and isinstance(raw.get("telegram"), list) else []
        parts.append(PART_PLAYLISTS)
        counts[PART_PLAYLISTS] = len(items)
        counts["telegram_songs"] = len(tg)

    if "data/hidden.json" in names:
        raw = _read_zip_json(archive, "data/hidden.json", {})
        parts.append(PART_HIDDEN)
        counts[PART_HIDDEN] = len(raw) if isinstance(raw, (dict, list)) else 0

    if any(n in names for n in ("data/history.json", "data/plays.json", "data/stats.json")):
        hist = _read_zip_json(archive, "data/history.json", []) if "data/history.json" in names else []
        st = _read_zip_json(archive, "data/stats.json", {}) if "data/stats.json" in names else {}
        parts.append(PART_HISTORY)
        counts["history"] = len(hist) if isinstance(hist, list) else 0
        counts["stats_songs"] = len(st.get("songs") or []) if isinstance(st, dict) else 0
        counts["stats_days"] = len(st.get("days") or {}) if isinstance(st, dict) else 0

    if not parts and not module_settings:
        raise BackupError(tr("В файле копии нет частей для восстановления."))

    return {
        "path": path,
        "version": int(manifest.get("version") or 1),
        "created_at": int(manifest.get("created_at") or 0),
        "app_version": str(manifest.get("app_version") or "")[:32],
        "parts": parts,
        "module_settings": module_settings,
        "modules": found_modules,
        "counts": counts,
    }


# -- restoring a backup ---------------------------------------------------------------------------------------

def restore(path, selected_parts, plugin):
    """Restores ONLY the selected parts from path. Must be called off the UI thread.
    Call apply_restored(plugin, result) on the UI thread afterwards to reload live state."""
    selected = set(selected_parts or ())
    if not selected:
        raise BackupError(tr("Выбери хотя бы одну часть для восстановления."))
    try:
        archive = zipfile.ZipFile(path, "r")
    except Exception:
        raise BackupError(tr("Не удалось открыть файл копии."))
    with archive:
        _check_archive_limits(archive)
        names = set(archive.namelist())
        if "manifest.json" not in names:
            raise BackupError(tr("Это не файл резервной копии Суккуб плеера."))
        manifest = _read_zip_json(archive, "manifest.json")
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise BackupError(tr("Это не файл резервной копии Суккуб плеера."))
        version = manifest.get("version")
        if not isinstance(version, int) or version < 1 or version > BACKUP_VERSION:
            raise BackupError(tr("Эта копия сделана в более новой версии плеера. Обнови плеер, чтобы её открыть."))
        # a damaged part reads as empty and would empty the live list: look at every checksum before touching anything
        if archive.testzip() is not None:
            raise BackupError(tr("Файл копии повреждён."))
        if version == 1:
            # what is replaced goes into a backup of its own first: a wrong file or a wrong tick can be undone
            try:
                saved = create(plugin, selected, "-before-restore")
            except NothingToSave:
                saved = None
            except Exception as e:
                _log("backup: safety copy: %s" % e)
                raise BackupError(tr("Не удалось сохранить текущие данные перед заменой, поэтому ничего не изменено: %s") % e)
            result = _restore_v1(archive, names, selected, plugin)
            result["saved_before"] = saved["name"] if saved else ""
            return result
        raise BackupError(tr("Неверная версия файла копии."))


def _restore_v1(archive, names, selected, plugin):
    import plugin_settings

    root = data_dir()
    restored = []
    loaded_data = {}
    module_settings_changed = []
    modules_changed = modules_put = False
    settings_changed = False

    # 1. Look & Design settings (replaces only LOOK_KEYS). The copy's themes join those of the phone: none is lost
    if PART_LOOK in selected and "settings/look.json" in names:
        raw = _read_zip_json(archive, "settings/look.json", {})
        clean = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if is_look_key(k) and _valid_setting(k, v)}
        from . import themes
        store = themes.store(plugin)
        here = {name: store.add(theme) for name, theme in _themes_in(archive, names).items()}
        if themes.CHOSEN in clean:
            clean[themes.CHOSEN] = here.get(clean[themes.CHOSEN], "")
        mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
        merged = {k: v for k, v in mine.items() if not is_look_key(k)}
        merged.update(clean)
        from .styles import adopt_common
        plugin_settings.set_all_settings(PLUGIN_ID, adopt_common(merged))  # a copy from before the look was per design
        restored.append(PART_LOOK)
        settings_changed = True

    # 2. Other player settings (replaces only non-look, non-secret, non-ephemeral keys)
    if PART_PLAYER in selected and "settings/player.json" in names:
        raw = _read_zip_json(archive, "settings/player.json", {})
        clean = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if is_player_setting_key(k) and _valid_setting(k, v)}
        mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
        merged = {k: v for k, v in mine.items() if not is_player_setting_key(k)}
        merged.update(clean)
        from .styles import adopt_common
        plugin_settings.set_all_settings(PLUGIN_ID, adopt_common(merged))  # beta.7 kept the cover colors' areas here
        restored.append(PART_PLAYER)
        settings_changed = True

    # 3. Per-module settings (replaces only portable keys in mod_<id>)
    for part_id in sorted(selected):
        if not part_id.startswith(MOD_SETTING_PREFIX):
            continue
        mid = part_id[len(MOD_SETTING_PREFIX):]
        member = "settings/modules/%s.json" % mid
        if not presets.MODULE_SHAPE.match(mid) or member not in names:
            continue
        raw = _read_zip_json(archive, member, {})
        clean = portable_module_settings(raw if isinstance(raw, dict) else {})
        own = plugin_settings.get_all_settings("mod_" + mid) or {}
        kept = {k: v for k, v in own.items() if not presets.portable(k, v)}
        kept.update(clean)
        plugin_settings.set_all_settings("mod_" + mid, kept)
        restored.append(part_id)
        module_settings_changed.append(mid)

    # 4. Installed modules (replaces filesDir/sculpt_data/modules/ and modules_enabled)
    if PART_MODULES in selected and getattr(plugin, "modules", None) is not None:
        host = plugin.modules
        grouped = {}  # module_id -> {rel_path: bytes}
        for member in sorted(names):
            if not member.startswith("modules/files/") or member.endswith("/"):
                continue
            rest = member[len("modules/files/"):]
            if "/" not in rest:
                continue
            mid, rel = rest.split("/", 1)
            if not presets.MODULE_SHAPE.match(mid):
                continue
            try:
                grouped.setdefault(mid, {})[_safe_name(rel)] = archive.read(member)
            except Exception as e:
                _log("backup: file %s left out: %s" % (member, e))

        # Validate every module before modifying anything on disk
        validated = {}
        for mid, files in grouped.items():
            if "module.json" not in files:
                continue
            # a broken module is left out (inspect() does not count it either): stopping here would leave the restore half done
            try:
                if _check_manifest(json.loads(files["module.json"].decode("utf-8"))) == mid:
                    validated[mid] = files
            except Exception as e:
                _log("backup: module %s left out: %s" % (mid, e))

        if validated:
            enabled_raw = _read_zip_json(archive, "modules/enabled.json", {}) if "modules/enabled.json" in names else {}
            if not isinstance(enabled_raw, dict):
                enabled_raw = {}
            # only adds and updates: modules that are not in the backup stay, and so does the same or a newer version
            have = {m["id"]: m["version"] for m in _installed_modules(plugin)}
            for mid, files in validated.items():
                version = str(json.loads(files["module.json"].decode("utf-8")).get("version") or "")
                if mid in have and not newer(version, have[mid]):
                    _log("backup: module %s %s kept, the backup has %s" % (mid, have[mid], version))
                    continue
                host._put(mid, files)
                modules_put = True

            states = dict(plugin.get_setting("modules_enabled", None) or {})
            states.update({mid: bool(enabled_raw.get(mid, True)) for mid in validated})
            plugin.set_setting("modules_enabled", states)
            restored.append(PART_MODULES)
            modules_changed = True

    # 5. Queues
    if PART_QUEUES in selected and "data/queues.json" in names:
        raw = _read_zip_json(archive, "data/queues.json", {})
        if not isinstance(raw, dict):
            raw = {"active": None, "entries": []}
        _write_json_atomic(os.path.join(root, "queues.json"), raw)
        loaded_data["queues"] = raw
        restored.append(PART_QUEUES)

    # 6. Favorites
    if PART_FAVORITES in selected and "data/favorites.json" in names:
        raw = _read_zip_json(archive, "data/favorites.json", {})
        if not isinstance(raw, dict):
            raw = {}
        _write_json_atomic(os.path.join(root, "favorites.json"), raw)
        loaded_data["favorites"] = raw
        restored.append(PART_FAVORITES)

    # 7. Playlists
    if PART_PLAYLISTS in selected and "data/playlists.json" in names:
        raw = _read_zip_json(archive, "data/playlists.json", {})
        if not isinstance(raw, dict):
            raw = {"version": 1, "items": [], "telegram": []}
        _write_json_atomic(os.path.join(root, "playlists.json"), raw)
        loaded_data["playlists"] = raw
        restored.append(PART_PLAYLISTS)

    # Hidden songs
    if PART_HIDDEN in selected and "data/hidden.json" in names:
        raw = _read_zip_json(archive, "data/hidden.json", {})
        if not isinstance(raw, (dict, list)):
            raw = {}
        _write_json_atomic(os.path.join(root, "hidden.json"), raw)
        loaded_data["hidden"] = raw
        restored.append(PART_HIDDEN)

    # 8. History & statistics
    if PART_HISTORY in selected:
        if "data/history.json" in names:
            raw = _read_zip_json(archive, "data/history.json", [])
            hist = raw if isinstance(raw, list) else []
            _write_json_atomic(os.path.join(root, "history.json"), hist)
            loaded_data["history"] = hist
        if "data/plays.json" in names:
            raw = _read_zip_json(archive, "data/plays.json", {})
            plays = raw if isinstance(raw, dict) else {}
            _write_json_atomic(os.path.join(root, "plays.json"), plays)
            loaded_data["plays"] = plays
        if "data/stats.json" in names:
            raw = _read_zip_json(archive, "data/stats.json", {})
            _write_json_atomic(os.path.join(root, STATS_INDEX), raw if isinstance(raw, dict) else {}, compact=True)
        stats_dir = os.path.join(root, STATS_FOLDER)
        os.makedirs(stats_dir, exist_ok=True)
        if "data/stats/blocked.json" in names:
            raw = _read_zip_json(archive, "data/stats/blocked.json", [])
            _write_json_atomic(os.path.join(stats_dir, STATS_BLOCKED), raw if isinstance(raw, list) else [], compact=True)

        # Replace month files: remove stale YYYY-MM.json files, write those from the archive
        incoming_months = {}
        for member in sorted(names):
            if member.startswith("data/stats/"):
                fname = member[len("data/stats/"):]
                if "/" not in fname and is_month(fname):
                    incoming_months[fname] = _read_zip_json(archive, member, [])
        for existing in os.listdir(stats_dir):
            if is_month(existing) and existing not in incoming_months:
                try:
                    os.remove(os.path.join(stats_dir, existing))
                except OSError as e:
                    _log("backup: remove old stats month %s: %s" % (existing, e))
        for fname, stretches in incoming_months.items():
            _write_json_atomic(os.path.join(stats_dir, fname), stretches if isinstance(stretches, list) else [], compact=True)

        # Reload StatsStore off the UI thread (reads stats.json and blocked.json under stats.lock)
        if getattr(plugin, "stats", None) is not None:
            try:
                plugin.stats.reload()
            except Exception as e:
                _log("backup: stats reload: %s" % e)
        restored.append(PART_HISTORY)

    # Reload modules whose code or settings changed, off the UI thread (compiling/loading DEX reads disk)
    host = getattr(plugin, "modules", None)
    if host is not None:
        for mid in module_settings_changed:
            if mid in host.loaded:
                host.unload(mid)  # comes back below with its new settings
        for mod in _installed_modules(plugin):
            mid = mod["id"]
            if host.enabled(mid) and mid not in host.loaded:
                host.load(mid)
            elif not host.enabled(mid) and mid in host.loaded:
                host.unload(mid)

    _log("backup: restored parts=%s" % ",".join(restored))
    return {
        "restored": restored,
        "data": loaded_data,
        "settings_changed": settings_changed,
        "modules_changed": modules_changed,
        "module_settings_changed": module_settings_changed,
        "restart_recommended": modules_put,
        "reopen_recommended": settings_changed,
    }


def apply_restored(plugin, result):
    """Applies restored state in memory and refreshes open UI. Must be called on the UI thread (no disk I/O)."""
    restored = set(result.get("restored") or ())
    loaded = result.get("data") or {}

    # Swap in-memory data stores
    if PART_FAVORITES in restored and plugin.music is not None:
        plugin.music.favorites = dict(loaded.get("favorites") or {})
        plugin.music._notify()

    if PART_HISTORY in restored and plugin.music is not None:
        if "history" in loaded:
            plugin.music.history = list(loaded["history"])
        if "plays" in loaded:
            plugin.music.plays = dict(loaded["plays"])
        plugin.music._notify()

    if PART_HIDDEN in restored and plugin.music is not None:
        plugin.music.set_hidden(loaded.get("hidden"))

    if PART_QUEUES in restored and plugin.queues is not None:
        try:
            plugin.queues.reload(loaded.get("queues"))
        except Exception as e:
            plugin.report("backup queues reload", e)

    if PART_PLAYLISTS in restored and plugin.playlists is not None:
        try:
            plugin.playlists.reload(loaded.get("playlists"))
        except Exception as e:
            plugin.report("backup playlists reload", e)

    # Apply player settings & visuals
    if result.get("settings_changed"):
        try:
            from . import themes
            from .devmode import feature
            if PART_LOOK in restored and feature(plugin, "themes"):
                themes.start(plugin)
        except Exception as e:
            _log("backup themes: %s: %s" % (type(e).__name__, e))
        try:
            from . import profiler
            profiler.configure(plugin)
        except Exception as e:
            _log("backup profiler: %s" % e)
        try:
            plugin.settings_changed()
        except Exception as e:
            plugin.report("backup settings", e)
        try:
            plugin.register_entries()
        except Exception as e:
            plugin.report("backup entries", e)
        player = getattr(plugin, "player", None)
        if player is not None:
            try:
                player.dock_changed()
            except Exception as e:
                plugin.report("backup dock", e)
            if getattr(player, "mini", None) is not None:
                try:
                    player.mini.tab_changed(player.active_tab)
                except Exception as e:
                    _log("backup mini: %s" % e)

    # Refresh open tabs so restored lists show up immediately
    player = getattr(plugin, "player", None)
    if player is not None:
        for _, stack in player.stacks():
            if stack is not None:
                try:
                    stack.data_changed()
                except Exception:
                    pass

    # Notify UI listeners that modules changed (reloaded off the UI thread in restore())
    host = getattr(plugin, "modules", None)
    if host is not None and (result.get("modules_changed") or result.get("module_settings_changed")):
        host.changed()

    if result.get("restart_recommended"):
        text = tr("Восстановлено. Перезапусти клиент, чтобы модули заработали полностью.")
    elif result.get("reopen_recommended"):
        text = tr("Восстановлено. Закрой и открой плеер, чтобы вид обновился целиком.")
    else:
        text = tr("Данные восстановлены.")
    if result.get("saved_before"):
        text += " " + tr("Прежние данные — в Загрузках.")
    return text


# -- formatting helpers ---------------------------------------------------------------------------------------

def format_size(size):
    size = max(0, int(size or 0))
    if size < 1024:
        return tr("%d Б") % size
    if size < 1024 * 1024:
        return tr("%d КБ") % max(1, (size + 512) // 1024)
    return tr("%.1f МБ") % (size / (1024.0 * 1024.0))


def format_date(stamp):
    if not stamp:
        return ""
    try:
        return time.strftime("%d.%m.%Y %H:%M", time.localtime(int(stamp)))
    except Exception:
        return ""
