# SPDX-License-Identifier: LGPL-3.0-only
# Mornye extensions in Succubus Player. Copyright 2026 BroNik (@BroZYTnikkkk).
# Based on Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""The extensions' log lines go to logcat under Succubus Player's tag."""

from ..player import names, part
_log = part("common")._log


def log(text):
    _log(text)
