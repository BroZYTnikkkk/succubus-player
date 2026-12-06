# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Which features hide behind a mode: one line per feature in GATES, the player's author decides.

None shows a feature to everyone (as in 0.65.9), "advanced" only while Advanced mode is on (Settings, Mornye part),
"dev" only while developer mode is on. A hidden feature does not run and its switch is not shown; its saved value
stays untouched, so it comes back as it was once the feature is shown again. Unknown ids are shown: a newer module
on an older player hides nothing. Nothing here runs per frame.
"""

from . import devmode
from .common import advanced

ADVANCED = "advanced"
DEV = "dev"
LEVELS = (None, ADVANCED, DEV)

# How developer mode is turned on. True: seven taps on the player's version line at the bottom of Settings,
# Player part; the developer section with its switch appears only after that and hides again once the switch
# is turned off. False: an open switch in the same section, as in 0.66.0.
SECRET_ENTRY = True
SECRET_TAPS = 7
# seconds between two taps before the count starts again
TAP_GAP = 2.0

GATES = {
    # Pill beside the chats' search (setting entry_pill, off by default). Its switch: settings_ui.py SettingsRoot,
    # "Где открывать плеер"; its start: plugin.py register_entries.
    # Advice: "dev" - after a hot reload it shows only the cover (ROADMAP, known bugs).
    "entry_pill": None,
    # Mornye Link, "Песни компьютера": the computer's songs streamed to the phone. Row: link_ui.py
    # LinkScreen.render_paired, screen LinkSongsScreen, stream link_stream.py.
    # Advice: "dev" - a prototype of the stream (ROADMAP, Mornye Link).
    "link_pc_songs": None,
    # "Отладочные аддоны" (setting modules_debug): debug parts of modules such as LFy Diagnostics, they watch every
    # frame. Switch: modules_ui.py ModulesScreen and the developer screen; check: modules/host.py ModuleHost.debug_on.
    # Advice: "dev".
    "modules_debug": None,
    # LyricFy candidates. The module does not ask the player yet (it will call api.shown("lyricfy.predict") and
    # so on), so these lines change nothing until LyricFy is updated.
    # LyricFy Predict pane (lyricfy_py/settings.py P_PREDICT). Advice: "advanced".
    "lyricfy.predict": None,
    # LyricFy AutoSync switch (lyricfy_py/settings.py, setting autosync, off by default). Advice: "advanced".
    "lyricfy.autosync": None,
    # LyricFy "Ждать сервис выше, с" (lyricfy_py/settings.py, setting race_wait). Advice: "advanced".
    "lyricfy.race_wait": None,
}

# Titles for the developer screen; Russian ones go through tr() there.
TITLES = {
    "entry_pill": "Пилл у поиска чатов",
    "link_pc_songs": "Песни компьютера",
    "modules_debug": "Отладочные аддоны",
    "lyricfy.predict": "LyricFy: Predict",
    "lyricfy.autosync": "LyricFy: AutoSync",
    "lyricfy.race_wait": "LyricFy: ожидание сервиса выше",
}

# Gates the module itself has to ask for; the player only keeps their level.
MODULE_ASKS = ("lyricfy.",)


def level(gate_id):
    value = GATES.get(gate_id)
    return value if value in LEVELS else None


def shown(plugin, gate_id):
    """Whether a feature is shown and runs now."""
    value = level(gate_id)
    if value == ADVANCED:
        return advanced(plugin)
    if value == DEV:
        return devmode.is_on(plugin)
    return True


def by_module(gate_id):
    return gate_id.startswith(MODULE_ASKS)
