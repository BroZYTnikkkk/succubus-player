"""What the listener said about a song's text: the buttons under LyricFy's lines.

↻ another text: the next one the services have for the song (the ones already shown come last).
♥ keep this text: it stays for good (not dropped after the cache's 15 days, no late upgrade replaces it).
⊖ wrong text: never shown for this song again; the next one takes its place.

A text is known by its fingerprint: its service and the start of its words, so the same text found again by the
same service is the same one. Kept in choices.json beside the lyrics cache.
"""

import hashlib
import json
import os
import threading


def fingerprint(song):
    if song is None:
        return ""
    words = " ".join((song.plain() or "").split())[:400]
    return hashlib.sha1(("%s|%s" % (song.source or "", words)).encode("utf-8")).hexdigest()[:16]


class Choices:
    def __init__(self, folder):
        self.path = os.path.join(folder, "choices.json")
        self.lock = threading.Lock()
        self.data = None  # cache key -> {"blocked": [fp], "seen": [fp], "liked": fp, "picked": fp}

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
            if any(entry.get(name) for name in ("blocked", "seen", "liked", "picked")):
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
