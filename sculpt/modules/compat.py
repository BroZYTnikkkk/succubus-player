# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Runs a plain exteraGram plugin file (.plugin, a BasePlugin subclass) as a part of a module.

The file is executed in a namespace of its own. Its `import base_plugin` gets a stand-in whose BasePlugin keeps
settings under the plugin's own __id__ (so settings of a plugin that was installed on its own carry over), hooks
through the host plugin while remembering every handle, and puts menu items under the host's name. Everything else
the file imports is the real thing. Nothing else in the app sees the stand-in."""

import builtins
import os
import sys
import traceback
import types

import base_plugin as _real

_shims = {}


def _host_call(host, name):
    return getattr(host.plugin, name)


def shim_module(host):
    """The stand-in for base_plugin, one per host: the real module's names, with BasePlugin replaced."""
    found = _shims.get(id(host))
    if found is not None:
        return found
    module = types.ModuleType("base_plugin")
    for name in dir(_real):
        if not name.startswith("__"):
            setattr(module, name, getattr(_real, name))
    module.BasePlugin = _base_class(host)
    module.__succubus_shim__ = True
    _shims[id(host)] = module
    return module


def _base_class(host):
    import plugin_settings

    class BasePlugin:
        """What a .plugin file run inside a module gets for BasePlugin."""

        def __init__(self):
            self.id = None
            self.name = None
            self.error_message = None
            self.module_id = None
            self._handles = []
            self._menu_items = []

        # -- lifecycle (the module host calls these)
        def on_plugin_load(self):
            pass

        def on_plugin_unload(self):
            pass

        def create_settings(self):
            return []

        # -- settings, under the plugin's own id
        def get_setting(self, key, default=None):
            if not self.id or not key:
                return default
            return plugin_settings.get_setting(self.id, key, default)

        def set_setting(self, key, value, reload_settings=False):
            if self.id and key:
                plugin_settings.set_setting(self.id, key, value)

        def export_settings(self):
            return plugin_settings.get_all_settings(self.id) if self.id else {}

        def import_settings(self, settings, reload_settings=True):
            if self.id:
                plugin_settings.set_all_settings(self.id, dict(settings or {}))

        # -- log
        def log(self, message):
            host.log("%s: %s" % (self.id, message))

        def logger(self):
            return _real.BasePlugin.logger(host.plugin) if hasattr(_real.BasePlugin, "logger") else None

        # -- hooks: through the host plugin, every handle kept for the unload
        def _keep(self, handle):
            if isinstance(handle, (list, tuple)):
                self._handles.extend(h for h in handle if h)
            elif handle:
                self._handles.append(handle)
            return handle

        def hook_method(self, *args, **kwargs):
            return self._keep(host.plugin.hook_method(*args, **kwargs))

        def hook_all_methods(self, *args, **kwargs):
            return self._keep(host.plugin.hook_all_methods(*args, **kwargs))

        def hook_all_constructors(self, *args, **kwargs):
            return self._keep(host.plugin.hook_all_constructors(*args, **kwargs))

        def unhook_method(self, handle):
            try:
                host.plugin.unhook_method(handle)
            finally:
                if handle in self._handles:
                    self._handles.remove(handle)

        def hook_call_site(self, *args, **kwargs):
            return self._keep(("partial", host.plugin.hook_call_site(*args, **kwargs)))

        def hook_field_read(self, *args, **kwargs):
            return self._keep(("partial", host.plugin.hook_field_read(*args, **kwargs)))

        def hook_field_write(self, *args, **kwargs):
            return self._keep(("partial", host.plugin.hook_field_write(*args, **kwargs)))

        def hook_string_constant(self, *args, **kwargs):
            return self._keep(("partial", host.plugin.hook_string_constant(*args, **kwargs)))

        def hook_return_value(self, *args, **kwargs):
            return self._keep(("partial", host.plugin.hook_return_value(*args, **kwargs)))

        def unhook_partial(self, handle):
            host.plugin.unhook_partial(handle[1] if isinstance(handle, tuple) else handle)

        # -- menu items, added by the host under ids of this module
        def add_menu_item(self, data):
            item_id = getattr(data, "item_id", None)
            result = host.plugin.add_menu_item(data)
            self._menu_items.append(result or item_id)  # the app's id for the item, or the one asked for
            return result

        def remove_menu_item(self, item_id):
            try:
                return host.plugin.remove_menu_item(item_id)
            finally:
                if item_id in self._menu_items:
                    self._menu_items.remove(item_id)

        # -- request and message hooks need a plugin of their own in the app: not available inside a module
        def _unsupported(self, *args, **kwargs):
            host.log("%s: request/message hooks are not available inside a module" % self.id)

        add_hook = add_on_send_message_hook = remove_hook = add_file_hook = remove_file_hook = _unsupported
        add_intent_hook = remove_intent_hook = _unsupported

        # -- the host's side
        def _release(self):
            for handle in list(self._handles):
                try:
                    if isinstance(handle, tuple) and handle[0] == "partial":
                        host.plugin.unhook_partial(handle[1])
                    else:
                        host.plugin.unhook_method(handle)
                except Exception:
                    pass
            self._handles = []
            for item_id in list(self._menu_items):
                try:
                    if item_id:
                        host.plugin.remove_menu_item(item_id)
                except Exception:
                    pass
            self._menu_items = []

    return BasePlugin


def run_plugin_file(host, path, module_name):
    """Executes one .plugin file; returns (namespace, instance of its plugin class, its __id__). Raises on errors."""
    with open(path, encoding="utf-8") as f:
        source = f.read()
    shim = shim_module(host)
    real_import = builtins.__import__

    def module_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name == "base_plugin":
            return shim
        return real_import(name, globals, locals, fromlist, level)

    namespace = types.ModuleType(module_name)
    namespace.__file__ = path
    patched = dict(builtins.__dict__)
    patched["__import__"] = module_import
    namespace.__dict__["__builtins__"] = patched
    sys.modules[module_name] = namespace  # for code that looks itself up (dataclasses, pickle, typing)
    try:
        exec(compile(source, path, "exec"), namespace.__dict__)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    base = shim.BasePlugin
    classes = [value for value in namespace.__dict__.values()
               if isinstance(value, type) and issubclass(value, base) and value is not base]
    if not classes:
        raise RuntimeError("%s: no BasePlugin class" % os.path.basename(path))
    # the plugin class is the one nothing else in the file derives from
    leaves = [c for c in classes if not any(o is not c and issubclass(o, c) for o in classes)]
    plugin_id = namespace.__dict__.get("__id__") or os.path.splitext(os.path.basename(path))[0]
    instance = leaves[0]()
    instance.id = plugin_id
    instance.name = namespace.__dict__.get("__name__") if isinstance(namespace.__dict__.get("__name__"), str) else plugin_id
    return namespace, instance, plugin_id


def describe(exc):
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
