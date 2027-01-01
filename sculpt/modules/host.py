# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Modules: parts of the player that are installed, updated and removed on their own.

A module is a folder with module.json and its files, kept in the plugin's data folder (modules/<id>/). It comes
from the catalog in the player's GitHub repository (modules/index.json there, file by file, each checked against
its sha256, the list of them signed by an author: trust.py) or from a .sbm file sent in a chat (a zip of the same folder). See MODULES.md in the repository.

module.json:
    id, name, version, description, authors, min_player (optional),
    translations: {"uk": {"name", "description"}, "en": {...}}  (optional): shown in the player's language
    plugins: [.plugin files run through compat.py, in order]  (optional)
    debug: [those of plugins that only help the module's authors debug it]  (optional): skipped unless
        Settings -> Modules -> "Отладочные аддоны" is on. They can watch every frame of the app.
    entry: a .py file with setup(api) and optionally teardown()  (optional). It runs as part of the package
        succubus_mod_<id> (the module's folder), so it may import its other files: from .search import find
    dex: a DEX file of the module's Java code (optional): api.java_class(name). Its parent loader is the player's own
        DEX, so the module's Java may use sculpt.* and the app's classes. Anything done every frame belongs there.

Modules run with the plugin's own rights: installing one from a chat asks first."""

import hashlib
import io
import json
import os
import re
import shutil
import sys
import threading
import zipfile
from importlib.machinery import PathFinder, SourceFileLoader

from ..common import VERSION, _log
from ..storage import data_dir
from ..trust import module_signer
from .compat import describe, run_plugin_file

REPO = "BroZYTnikkkk/succubus-player"
BRANCH = "main"
RAW = "https://raw.githubusercontent.com/%s/%s/" % (REPO, BRANCH)
INDEX_URL = RAW + "modules/index.json"
RELEASES_URL = "https://api.github.com/repos/%s/releases?per_page=30" % REPO
MAX_FILE = 32 * 1024 * 1024
DEBUG_HINTS = ("diagnostics",)  # file names of debug add-ons in modules made before the manifest's "debug" list
ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_")
PACKAGE = "succubus_mod_"
OWNER = "succubus_player"  # __id__ in the globals of a module's every file: whose code it is


def _version_tuple(text):
    parts = []
    for piece in str(text or "0").split(" ")[0].split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def newer(a, b):
    return _version_tuple(a) > _version_tuple(b)


def _is_dev_version(text):
    return bool(re.search(r"[.+-]dev\.?\d+$", str(text or "").strip()))


def _is_beta_version(text):
    return bool(re.search(r"-(?:alpha|beta|rc)\.?\d*$", str(text or "").strip()))


def _release_asset_sha(asset, body):
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:"):
        return digest[7:].strip().lower()
    m_sha = re.search(r"sha256[^:\n]*:\s*([0-9a-fA-F]{64})", body)
    return m_sha.group(1).lower() if m_sha else ""


def in_language(manifest):
    """The manifest (or the catalog's entry) with its name and description in the player's language, when it has them."""
    from ..i18n import SOURCE, language
    code = language()
    table = manifest.get("translations")
    if code == SOURCE or not isinstance(table, dict):
        return manifest
    words = table.get(code) or table.get("en")
    if isinstance(words, dict):
        manifest.update({key: str(words[key]) for key in ("name", "description") if words.get(key)})
    return manifest


def _fetch(url, limit=MAX_FILE, accept=None):
    import urllib.request
    headers = {"User-Agent": "SuccubusPlayer/%s" % VERSION.split(" ")[0]}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too large: %s" % url)
    return data


def _read_sbm_archive(archive):
    names = [n for n in archive.namelist() if not n.endswith("/")]
    prefix = ""
    if "module.json" not in names:
        tops = {n.split("/", 1)[0] for n in names}
        if len(tops) == 1 and (next(iter(tops)) + "/module.json") in names:
            prefix = next(iter(tops)) + "/"  # zipped with its folder
    manifest = json.loads(archive.read(prefix + "module.json").decode("utf-8"))
    module_id = _check_manifest(manifest)
    total = sum(archive.getinfo(n).file_size for n in names)
    if total > 8 * MAX_FILE:
        raise ValueError("too large")
    files = {n[len(prefix):]: archive.read(n) for n in names if n.startswith(prefix)}
    return module_id, manifest, files


def _check_manifest(manifest):
    module_id = str(manifest.get("id") or "")
    if not module_id or set(module_id) - ID_CHARS:
        raise ValueError("manifest: bad id %r" % module_id)
    if not manifest.get("plugins") and not manifest.get("entry") and not manifest.get("dex"):
        raise ValueError("manifest: neither plugins nor entry")
    need = manifest.get("min_player")
    if need and newer(need, VERSION):
        raise ValueError("needs player %s" % need)
    return module_id


class _Loader(SourceFileLoader):
    def exec_module(self, module):
        module.__id__ = OWNER
        super().exec_module(module)


class _Finder:
    """Marks the files a module imports as the player's own code. Quanta's permission guard looks for a plugin's name in
    the calling frames: __id__ of the globals, the path of the plugins' folder, then the id of the frame's self. With
    the first two missing it took a download for a plugin named "amazon" and gave it no network (P-247)."""

    @staticmethod
    def find_spec(name, path=None, target=None):
        if path is None or not name.startswith(PACKAGE):
            return None
        spec = PathFinder.find_spec(name, path, target)
        if spec is not None and type(spec.loader) is SourceFileLoader:
            spec.loader = _Loader(spec.loader.name, spec.loader.path)
        return spec


def _package(module_id, folder):
    """The module's folder as the package succubus_mod_<id>, so its entry can import its other files."""
    import types
    name = PACKAGE + module_id
    package = types.ModuleType(name)
    package.__path__ = [folder]
    package.__package__ = name
    package.__id__ = OWNER
    sys.modules[name] = package
    if _Finder not in sys.meta_path:
        sys.meta_path.insert(0, _Finder)
    return name


def _load_dex(path):
    from java import jclass
    from ..common import sculpt_class
    with open(path, "rb") as f:
        data = f.read()
    anchor = sculpt_class("sculpt.Glyph")  # any class of the player's DEX: its loader is the module DEX's parent
    parent = anchor.getClassLoader() if anchor is not None else jclass("java.lang.Thread").currentThread().getContextClassLoader()
    return jclass("dalvik.system.InMemoryDexClassLoader")(jclass("java.nio.ByteBuffer").wrap(data), parent)


def _safe_name(name):
    name = name.replace("\\", "/")
    if name.startswith("/") or ".." in name.split("/"):
        raise ValueError("bad path in module: %s" % name)
    return name


class Api:
    """What a module's entry file gets in setup(api)."""

    def __init__(self, host, module_id):
        self.host = host
        self.id = module_id
        self.plugin = host.plugin
        self._handles = []

    def player(self):
        return self.host.plugin.player

    def log(self, text):
        self.host.log("%s: %s" % (self.id, text))

    def get(self, key, default=None):
        import plugin_settings
        return plugin_settings.get_setting("mod_" + self.id, key, default)

    def set(self, key, value):
        import plugin_settings
        plugin_settings.set_setting("mod_" + self.id, key, value)

    def java_class(self, name):
        """A class of the module's own DEX (module.json "dex"), loaded once per module load."""
        record = self.host.loaded.get(self.id)
        if record is None or record.dex is None:
            raise RuntimeError("module %s has no dex" % self.id)
        return record.dex.loadClass(name)

    def provide(self, name, value):
        """Offers something to the player under a known name, e.g. "lyrics_viewer": a function that opens lyrics."""
        self.host.provided[name] = (self.id, value)

    def settings(self, build):
        """The module's own settings: build(page) fills its screen (Settings -> Модули -> the module) with
        page.section / note / toggle / choice / action / toast / refresh. The same as
        provide("settings:" + api.id, build), which also works on players before 0.63."""
        self.provide("settings:" + self.id, build)

    def hook_method(self, *args, **kwargs):
        handle = self.host.plugin.hook_method(*args, **kwargs)
        if handle:
            self._handles.append(handle)
        return handle

    def release(self):
        for handle in self._handles:
            try:
                self.host.plugin.unhook_method(handle)
            except Exception:
                pass
        self._handles = []
        for name, (owner, _) in list(self.host.provided.items()):
            if owner == self.id:
                del self.host.provided[name]


class Loaded:
    def __init__(self, manifest):
        self.manifest = manifest
        self.plugins = []  # (id, instance) of the .plugin files, in load order
        self.api = None
        self.entry = None
        self.skipped = []  # debug add-ons left out (is_debug)
        self.dex = None  # the class loader of the module's DEX
        self.error = None


class ModuleHost:
    def __init__(self, plugin):
        self.plugin = plugin
        self.root = os.path.join(data_dir(), "modules")
        os.makedirs(self.root, exist_ok=True)
        self.loaded = {}  # id -> Loaded
        self.provided = {}  # name -> (module id, value)
        self.lock = threading.RLock()
        self.catalog = None  # the last index.json read, {"modules": [...]}
        self.listeners = []

    # -- what is installed

    def log(self, text):
        _log("modules: %s" % text)

    def folder(self, module_id):
        return os.path.join(self.root, module_id)

    def manifest(self, module_id):
        try:
            with open(os.path.join(self.folder(module_id), "module.json"), encoding="utf-8") as f:
                return in_language(json.load(f))
        except Exception:
            return None

    def installed(self):
        found = []
        for name in sorted(os.listdir(self.root)):
            manifest = self.manifest(name)
            if manifest is not None and manifest.get("id") == name:
                found.append(manifest)
        return found

    def enabled(self, module_id):
        states = self.plugin.get_setting("modules_enabled", None) or {}
        return bool(states.get(module_id, True))

    def set_enabled(self, module_id, on):
        states = dict(self.plugin.get_setting("modules_enabled", None) or {})
        states[module_id] = bool(on)
        self.plugin.set_setting("modules_enabled", states)
        if on:
            self.load(module_id)
        else:
            self.unload(module_id)
        self.changed()

    def changed(self):
        for listener in list(self.listeners):
            try:
                listener()
            except Exception as e:
                self.log("listener: %s" % e)

    # -- loading

    @staticmethod
    def is_debug(manifest, name):
        if name in (manifest.get("debug") or []):
            return True
        return any(hint in os.path.basename(name).lower() for hint in DEBUG_HINTS)

    def debug_on(self):
        return bool(self.plugin.get_setting("modules_debug", False))

    def load_all(self):
        for manifest in self.installed():
            if self.enabled(manifest["id"]):
                self.load(manifest["id"])
        from android_utils import run_on_ui_thread
        run_on_ui_thread(self.changed)  # a player opened meanwhile learns what the modules give (its remote button)

    def load(self, module_id):
        with self.lock:
            if module_id in self.loaded:
                return self.loaded[module_id]
            manifest = self.manifest(module_id)
            if manifest is None:
                return None
            record = Loaded(manifest)
            self.loaded[module_id] = record
            folder = self.folder(module_id)
            try:
                _check_manifest(manifest)
                for index, name in enumerate(manifest.get("plugins") or []):
                    if self.is_debug(manifest, name) and not self.debug_on():
                        record.skipped.append(name)
                        continue
                    path = os.path.join(folder, _safe_name(name))
                    _, instance, plugin_id = run_plugin_file(self, path, "succubus_mod_%s_%d" % (module_id, index))
                    instance.module_id = module_id
                    instance.on_plugin_load()
                    record.plugins.append((plugin_id, instance))
                if manifest.get("dex"):
                    record.dex = _load_dex(os.path.join(folder, _safe_name(manifest["dex"])))
                if manifest.get("entry"):
                    path = os.path.join(folder, _safe_name(manifest["entry"]))
                    package = _package(module_id, folder)
                    namespace = {"__file__": path, "__name__": package + "._entry", "__package__": package, "__id__": OWNER}
                    with open(path, encoding="utf-8") as f:
                        exec(compile(f.read(), path, "exec"), namespace)
                    record.entry = namespace
                    record.api = Api(self, module_id)
                    setup = namespace.get("setup")
                    if setup is not None:
                        setup(record.api)
                self.log("%s %s loaded (%d plugins)" % (module_id, manifest.get("version"), len(record.plugins)))
            except Exception as e:
                record.error = describe(e)
                self.log("%s failed: %s" % (module_id, record.error))
                self.plugin.report("module " + module_id, e)
            return record

    def unload(self, module_id):
        with self.lock:
            record = self.loaded.pop(module_id, None)
            if record is None:
                return
            if record.entry is not None and record.entry.get("teardown") is not None:
                try:
                    record.entry["teardown"]()
                except Exception as e:
                    self.log("%s teardown: %s" % (module_id, e))
            if record.api is not None:
                record.api.release()
            for plugin_id, instance in reversed(record.plugins):
                try:
                    instance.on_plugin_unload()
                except Exception as e:
                    self.log("%s unload: %s" % (plugin_id, e))
                instance._release()
            for name in [n for n in sys.modules if n.startswith("succubus_mod_%s_" % module_id)
                         or n == "succubus_mod_" + module_id or n.startswith("succubus_mod_%s." % module_id)]:
                sys.modules.pop(name, None)
            self.log("%s unloaded" % module_id)

    def unload_all(self):
        for module_id in list(self.loaded):
            self.unload(module_id)
        if _Finder in sys.meta_path:
            sys.meta_path.remove(_Finder)
        try:
            from . import compat
            compat._shims.pop(id(self), None)
        except Exception:
            pass

    def get(self, name):
        """Something a loaded module provides under that name, or None."""
        entry = self.provided.get(name)
        return entry[1] if entry is not None else None

    def settings_page(self, module_id):
        """The loaded module's settings builder (Api.settings), or None."""
        return self.get("settings:" + module_id)

    def plugin_instance(self, module_id, plugin_id):
        record = self.loaded.get(module_id)
        for pid, instance in (record.plugins if record is not None else ()):
            if pid == plugin_id:
                return instance
        return None

    # -- installing (call off the UI thread: these read the network and the disk)

    def _put(self, module_id, files):
        """files: {relative name: bytes}. Written beside the old folder, then swapped in."""
        target = self.folder(module_id)
        fresh = target + ".new"
        shutil.rmtree(fresh, ignore_errors=True)
        for name, data in files.items():
            path = os.path.join(fresh, _safe_name(name))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        was_loaded = module_id in self.loaded
        if was_loaded:
            self.unload(module_id)
        shutil.rmtree(target, ignore_errors=True)
        os.replace(fresh, target)
        return was_loaded

    def install_file(self, path):
        """A .sbm from a chat. Returns the manifest."""
        with zipfile.ZipFile(path) as archive:
            module_id, manifest, files = _read_sbm_archive(archive)
        self._put(module_id, files)
        self.after_install(module_id)
        return in_language(manifest)

    def _beta_channel(self):
        """True when the player's update channel is Beta or Dev (available to everyone, no dev mode needed)."""
        try:
            from .. import updater
            return updater.channel(self.plugin) in (updater.BETA, updater.DEV)
        except Exception:
            return False

    def _dev_channel(self):
        """True only when Developer mode is on AND the player's update channel is Dev (sculpt/updater.py)."""
        try:
            from .. import updater
            return updater.channel(self.plugin) == updater.DEV
        except Exception:
            return False

    def _merge_beta_release(self, modules, by_id, module_id, release):
        """Overlays a signed GitHub pre-release tagged '<module_id>-beta' onto the catalog."""
        assets = release.get("assets") or ()
        sbm_assets = [a for a in assets if str(a.get("name") or "").lower().endswith(".sbm")]
        json_assets = [a for a in assets if str(a.get("name") or "").lower().endswith(".json")]
        if not sbm_assets or not json_assets:
            return
        sbm_asset = next((a for a in sbm_assets if str(a.get("name") or "").lower().endswith("-beta.sbm")), sbm_assets[0])
        json_asset = next((a for a in json_assets if str(a.get("name") or "").lower().endswith("-beta.json")), json_assets[0])
        sbm_url = sbm_asset.get("browser_download_url")
        json_url = json_asset.get("browser_download_url")
        if not sbm_url or not json_url:
            return
        try:
            meta = json.loads(_fetch(json_url, 256 * 1024).decode("utf-8"))
        except Exception as e:
            self.log("beta release %s: %s" % (module_id, e))
            return
        if not isinstance(meta, dict) or meta.get("id") != module_id or not isinstance(meta.get("files"), list):
            self.log("beta release %s: invalid manifest json" % module_id)
            return
        signed_by = module_signer(meta)
        if signed_by is None:
            self.log("beta release %s %s is not signed by the authors" % (module_id, meta.get("version")))
            return
        in_language(meta)
        body = str(release.get("body") or "")
        entry = by_id.get(module_id)
        if entry is None:
            entry = {"id": module_id}
            modules.append(entry)
            by_id[module_id] = entry
        for key in ("name", "version", "description", "authors", "translations", "files", "signature"):
            if key in meta:
                entry[key] = meta[key]
        entry["signed_by"] = signed_by
        entry["beta"] = True
        entry["beta_sbm_url"] = sbm_url
        entry["beta_size"] = int(sbm_asset.get("size") or 0)
        entry["beta_sha256"] = _release_asset_sha(sbm_asset, body)
        entry.pop("dev", None)

    def _merge_dev_release(self, modules, by_id, module_id, release, ver_newer):
        """Overlays a rolling GitHub pre-release tagged '<module_id>-dev' onto the catalog in the Dev channel."""
        assets = [a for a in (release.get("assets") or ()) if str(a.get("name") or "").lower().endswith(".sbm")]
        if not assets:
            return
        asset = next((a for a in assets if str(a.get("name") or "").lower().endswith("-dev.sbm")), assets[0])
        url = asset.get("browser_download_url")
        if not url:
            return
        body = str(release.get("body") or "")
        m_ver = re.search(r"^version:\s*(\S+)", body, re.M)
        tag = str(release.get("tag_name") or "")
        version = m_ver.group(1) if m_ver else str(release.get("name") or tag)
        entry = by_id.get(module_id)
        if entry is not None and entry.get("beta") and ver_newer(entry.get("version"), version):
            return  # do not mask a newer signed beta with an older dev build
        if entry is None:
            entry = {"id": module_id, "name": module_id, "description": "", "authors": []}
            modules.append(entry)
            by_id[module_id] = entry
        entry["version"] = version
        entry["dev"] = True
        entry["dev_sbm_url"] = url
        entry["dev_size"] = int(asset.get("size") or 0)
        entry["dev_sha256"] = _release_asset_sha(asset, body)
        entry["signed_by"] = None
        entry.pop("beta", None)

    def _merge_channel_releases(self, modules, beta_on, dev_on):
        """Overlays '<module_id>-beta' (signed, Beta/Dev channels) and '<module_id>-dev' (Dev channel)."""
        try:
            releases = json.loads(_fetch(RELEASES_URL, 1024 * 1024, accept="application/vnd.github+json").decode("utf-8"))
        except Exception as e:
            self.log("channel releases: %s" % e)
            return
        try:
            from .. import updater
            ver_newer = updater.newer
        except Exception:
            ver_newer = newer
        by_id = {e["id"]: e for e in modules if isinstance(e, dict) and e.get("id")}
        known = set(by_id) | {m["id"] for m in self.installed()}
        beta_map, dev_map = {}, {}
        for release in releases or ():
            if not isinstance(release, dict) or release.get("draft"):
                continue
            tag = str(release.get("tag_name") or "")
            if tag.endswith("-beta") and len(tag) > 5:
                module_id = tag[:-5]
                if not (set(module_id) - ID_CHARS) and module_id in known and module_id not in beta_map:
                    beta_map[module_id] = release
            elif tag.endswith("-dev") and len(tag) > 4:
                module_id = tag[:-4]
                if not (set(module_id) - ID_CHARS) and module_id in known and module_id not in dev_map:
                    dev_map[module_id] = release
        if beta_on:
            for module_id, release in beta_map.items():
                self._merge_beta_release(modules, by_id, module_id, release)
        if dev_on:
            for module_id, release in dev_map.items():
                self._merge_dev_release(modules, by_id, module_id, release, ver_newer)

    def read_catalog(self):
        catalog = json.loads(_fetch(INDEX_URL, 1024 * 1024).decode("utf-8"))
        modules = catalog.get("modules") or []
        for entry in modules:
            in_language(entry)
            entry["signed_by"] = module_signer(entry)  # for the screens; install_from_catalog checks again by itself
            if entry["signed_by"] is None:
                self.log("%s %s in the catalog is not signed by the authors" % (entry.get("id"), entry.get("version")))
        beta_on = self._beta_channel()
        dev_on = self._dev_channel()
        if beta_on or dev_on:
            self._merge_channel_releases(modules, beta_on, dev_on)
        self.catalog = catalog
        try:
            from .. import notices
            notices.modules_found(self.plugin, self.updates())  # the count over the Modules tab
        except Exception as e:
            self.log("update count: %s" % e)
        return modules

    def install_from_catalog(self, entry):
        """entry: one item of index.json's modules (or a signed <id>-beta / unsigned <id>-dev GitHub pre-release)."""
        if entry.get("dev"):
            if not self._dev_channel():
                raise ValueError("dev channel is off")
            data = _fetch(entry["dev_sbm_url"], 8 * MAX_FILE)
            expected = str(entry.get("dev_sha256") or "").lower()
            if expected and hashlib.sha256(data).hexdigest().lower() != expected:
                raise ValueError("checksum mismatch: %s" % entry.get("id"))
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                module_id, manifest, files = _read_sbm_archive(archive)
            if module_id != entry["id"]:
                raise ValueError("manifest: id differs from the catalog")
            self._put(module_id, files)
            self.after_install(module_id)
            return in_language(manifest)
        if entry.get("beta"):
            if not self._beta_channel():
                raise ValueError("beta channel is off")
            if module_signer(entry) is None:
                raise ValueError("signature: %s is not signed by the player's authors" % entry.get("id"))
            data = _fetch(entry["beta_sbm_url"], 8 * MAX_FILE)
            expected = str(entry.get("beta_sha256") or "").lower()
            if expected and hashlib.sha256(data).hexdigest().lower() != expected:
                raise ValueError("checksum mismatch: %s" % entry.get("id"))
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                module_id, manifest, files = _read_sbm_archive(archive)
            if module_id != entry["id"]:
                raise ValueError("manifest: id differs from the catalog")
            if str(manifest.get("version") or "") != str(entry.get("version") or ""):
                raise ValueError("manifest: version differs from the catalog")
            signed_files = {item["name"]: item for item in entry.get("files") or ()}
            if set(files) != set(signed_files):
                raise ValueError("checksum mismatch: file list differs from the signature")
            for name, item in signed_files.items():
                raw = files[name]
                if len(raw) != int(item.get("size") or -1) or hashlib.sha256(raw).hexdigest() != item.get("sha256"):
                    raise ValueError("checksum mismatch: %s" % name)
            self._put(module_id, files)
            self.after_install(module_id)
            return in_language(manifest)
        if module_signer(entry) is None:
            raise ValueError("signature: %s is not signed by the player's authors" % entry.get("id"))
        base = RAW + entry["path"].strip("/") + "/"
        files = {}
        for item in entry["files"]:
            name = _safe_name(item["name"])
            data = _fetch(base + "/".join(_quote(p) for p in name.split("/")))
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise ValueError("checksum mismatch: %s" % name)
            files[name] = data
        manifest = json.loads(files["module.json"].decode("utf-8"))
        if _check_manifest(manifest) != entry["id"]:
            raise ValueError("manifest: id differs from the catalog")
        self._put(entry["id"], files)
        self.after_install(entry["id"])
        return in_language(manifest)

    def after_install(self, module_id):
        from android_utils import run_on_ui_thread
        if self.enabled(module_id):
            run_on_ui_thread(lambda: (self.load(module_id), self.changed()))
        else:
            run_on_ui_thread(self.changed)  # the screens redraw: never from the installing thread

    def remove(self, module_id):
        self.unload(module_id)
        shutil.rmtree(self.folder(module_id), ignore_errors=True)
        self.changed()

    def updates(self):
        """Catalog entries newer than what is installed (signed, signed beta, or dev pre-releases per channel)."""
        have = {m["id"]: m.get("version") for m in self.installed()}
        beta_on = self._beta_channel()
        dev_on = self._dev_channel()
        try:
            from .. import updater
            ver_newer = updater.newer
        except Exception:
            ver_newer = newer
        found = []
        for e in (self.catalog or {}).get("modules") or []:
            module_id = e.get("id")
            if module_id not in have:
                continue
            cur = have[module_id]
            ver = e.get("version")
            if e.get("dev"):
                if dev_on and (not _is_dev_version(cur) or ver_newer(ver, cur)):
                    found.append(e)
            elif e.get("beta"):
                if beta_on and e.get("signed_by") and (not _is_beta_version(cur) or ver_newer(ver, cur)):
                    found.append(e)
            elif e.get("signed_by") and newer(ver, cur):
                if not (dev_on and _is_dev_version(cur)) and not (beta_on and _is_beta_version(cur)):
                    found.append(e)
        return found


def _quote(part):
    import urllib.parse
    return urllib.parse.quote(part)
