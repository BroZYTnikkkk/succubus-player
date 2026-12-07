# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The player's own files, for the module's: the client loads the player under a package name of its own
(ElyxPlugins.succubus_player.sculpt), so the module asks the running player where it is. succubus.py binds it in
setup(), before any other file of the module is imported."""

import importlib

_root = {"name": None}


def bind(plugin):
    _root["name"] = type(plugin).__module__.rpartition(".")[0]


def part(name):
    """The player's file sculpt/<name>.py, the very module the player runs (not a second copy)."""
    if _root["name"] is None:
        raise RuntimeError("mornye_search: player.bind() has not run")
    return importlib.import_module(_root["name"] + "." + name)


def names(module, *wanted):
    """Several names of one of the player's files at once: a, b = names("common", "a", "b")."""
    found = part(module)
    return tuple(getattr(found, name) for name in wanted)


def tr(text):
    return part("i18n").tr(text)
