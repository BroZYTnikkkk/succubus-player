"""What the listener said about a song's text: the buttons under LyricFy's lines.

↻ another text: the next one the services have for the song (the ones already shown come last).
♥ keep this text: it stays for good (not dropped after the cache's 15 days, no late upgrade replaces it).
⊖ wrong text: never shown for this song again; the next one takes its place.
± the song's own shift of its lines in time ("offset", seconds), added to the one for every song.

A text is known by its fingerprint: its service and the start of its words, so the same text found again by the
same service is the same one. Kept in choices.json beside the lyrics cache.
"""

import hashlib
import json
import os
import threading

from .words import decimal, tr

SHIFT_LIMIT = 30.0  # seconds a text can be moved by, either way


def shift_label(seconds):
    """+0,4 с / −1,25 с / Без сдвига."""
    if not seconds:
        return tr("Без сдвига")
    amount = ("%.2f" % abs(seconds)).rstrip("0").rstrip(".")
    return ("+" if seconds > 0 else "\u2212") + decimal(amount) + tr(" с")


def shift_value(seconds):
    """The shift as the field shows it: "-0,4", "" for none."""
    if not seconds:
        return ""
    return decimal(("%.2f" % seconds).rstrip("0").rstrip("."))


def parse_shift(text):
    """Seconds from what was typed ("-0,4", "−1.25", "+2", "" for none); None when it is not a number."""
    text = str(text or "").strip().replace("\u2212", "-").replace("\u2013", "-").replace(",", ".").replace(" ", "")
    text = text.rstrip("сcs").strip()
    if not text:
        return 0.0
    try:
        value = float(text)
    except ValueError:
        return None
    if value != value:
        return None
    return round(max(-SHIFT_LIMIT, min(SHIFT_LIMIT, value)), 2)


STEPS = (-0.5, -0.1, 0.1, 0.5)  # the buttons under the shift's field


def shift_steps():
    """(label, change) pairs for the player's field: each moves what is typed by its step, as the field shows it."""
    def step(by):
        def change(text):
            now = parse_shift(text) or 0.0
            return shift_value(round(max(-SHIFT_LIMIT, min(SHIFT_LIMIT, now + by)), 2)) or "0"
        return change
    return [(("+" if by > 0 else "\u2212") + decimal("%g" % abs(by)), step(by)) for by in STEPS]


def fingerprint(song):
    if song is None:
        return ""
    words = " ".join((song.plain() or "").split())[:400]
    return hashlib.sha1(("%s|%s" % (song.source or "", words)).encode("utf-8")).hexdigest()[:16]


class Choices:
    def __init__(self, folder):
        self.path = os.path.join(folder, "choices.json")
        self.lock = threading.Lock()
        self.data = None  # cache key -> {"blocked": [fp], "seen": [fp], "liked": fp, "picked": fp, "offset": s}

    def _load(self):
        if self.data is None:
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                self.data = data if isinstance(data, dict) else {}
            except Exception:
                self.data = {}
        return self.data

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def entry(self, key):
        with self.lock:
            return dict(self._load().get(key) or {})

    def update(self, key, change):
        """change(entry dict) under the lock, then saved."""
        with self.lock:
            data = self._load()
            entry = dict(data.get(key) or {})
            change(entry)
            if any(entry.get(name) for name in ("blocked", "seen", "liked", "picked", "offset")):
                data[key] = entry
            else:
                data.pop(key, None)
            self._save()

    def blocked(self, key):
        return set(self.entry(key).get("blocked") or ())

    def liked(self, key):
        return self.entry(key).get("liked") or ""

    def chosen(self, key):
        """The listener picked or kept this song's text: nothing found later replaces it."""
        entry = self.entry(key)
        return bool(entry.get("liked") or entry.get("picked"))
