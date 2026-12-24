"""Found lyrics on the phone: the same folder, file names and TTML as LyricFy 0.27, so every text the old plugin
found is still there. <external cache>/lyricfy/lyrics_cache/<sha256 of the cache key>.ttml; a copy under
Download/LyricFy/"Artist - Title.ttml" when the user wants one."""

import copy
import hashlib
import os
import re
import threading
import time

from . import model

TTL_DAYS = 15
RAM_ITEMS = 120


def _external_cache():
    from org.telegram.messenger import ApplicationLoader
    return str(ApplicationLoader.applicationContext.getExternalCacheDir().getAbsolutePath())


class Cache:
    def __init__(self, folder=None, public_copy=lambda: False, ttl_days=TTL_DAYS):
        self.folder = folder or os.path.join(_external_cache(), "lyricfy", "lyrics_cache")
        self.ttl_days = ttl_days  # None: kept for good (the texts the listener keeps)
        self.public_copy = public_copy
        self.ram = {}  # key -> Song
        self.lock = threading.Lock()

    def path(self, key):
        return os.path.join(self.folder, hashlib.sha256(key.encode("utf-8")).hexdigest() + ".ttml")

    def peek_ram(self, key):
        """Returns a shallow copy of the song if already in RAM (no disk I/O), else None."""
        with self.lock:
            song = self.ram.get(key)
        return copy.copy(song) if song is not None else None

    def level(self, key):
        """(tier, length) of a kept text from the head of its file, without reading it all: quick enough for the UI
        thread. Tier as search._tier has it, 2 for syllables too; None without a text."""
        try:
            with open(self.path(key), encoding="utf-8") as f:
                head = f.read(3000)
        except (OSError, UnicodeDecodeError):
            return None
        timing = re.search(r'itunes:timing="(\w+)"', head)
        saved_at = re.search(r"<itunes:saved_at>(\d+)<", head)
        if timing is None or saved_at is None or \
                self.ttl_days is not None and time.time() - int(saved_at.group(1)) > self.ttl_days * 86400:
            return None
        length = re.search(r'<body dur="([\d.]+)s"', head)
        return {"Word": 2, "Line": 1}.get(timing.group(1), 0), float(length.group(1)) if length else 0.0

    def get(self, key):
        with self.lock:
            song = self.ram.get(key)
        if song is not None:
            return copy.copy(song)
        path = self.path(key)
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return None
        meta = model.read_meta(text)
        try:
            saved_at = float(meta.get("saved_at") or os.path.getmtime(path))
        except (ValueError, OSError):
            saved_at = time.time()
        if self.ttl_days is not None and time.time() - saved_at > self.ttl_days * 86400:
            self.delete(key)
            return None
        song = model.parse_ttml(text, meta.get("source") or "LyricFy")
        if song is None:
            return None
        song.source_url = meta.get("source_url") or ""
        song.credit = meta.get("credit") or ""
        song.credit_url = meta.get("credit_url") or ""
        song.title = meta.get("title") or ""
        song.saved_at = saved_at
        self._remember(key, song)
        return copy.copy(song)

    def _remember(self, key, song):
        with self.lock:
            self.ram[key] = song
            if len(self.ram) > RAM_ITEMS:
                oldest = min(self.ram, key=lambda k: self.ram[k].saved_at)
                self.ram.pop(oldest, None)

    def put(self, key, song):
        song.saved_at = time.time()
        self._remember(key, song)
        text = model.to_ttml(song)
        os.makedirs(self.folder, exist_ok=True)
        path = self.path(key)
        tmp = "%s.tmp.%d" % (path, threading.get_ident())
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise
        if self.public_copy():
            self._export(song, text)

    def _export(self, song, text):
        try:
            from android.os import Environment
            root = str(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).getAbsolutePath())
            folder = os.path.join(root, "LyricFy")
            os.makedirs(folder, exist_ok=True)
            name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", "%s - %s" % (song.artist or "Unknown", song.title or "Unknown"))
            with open(os.path.join(folder, name.strip()[:120] + ".ttml"), "w", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass  # Android may not let the app write to Download: the copy is a convenience

    def delete(self, key):
        with self.lock:
            self.ram.pop(key, None)
        try:
            os.remove(self.path(key))
        except OSError:
            pass

    def clear(self):
        with self.lock:
            self.ram.clear()
        count = 0
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            if name.endswith(".ttml") or name.endswith(".json"):
                try:
                    os.remove(os.path.join(self.folder, name))
                    count += 1
                except OSError:
                    pass
        return count

    def info(self):
        """(files, bytes)."""
        files = size = 0
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            if name.endswith(".ttml"):
                files += 1
                try:
                    size += os.path.getsize(os.path.join(self.folder, name))
                except OSError:
                    pass
        return files, size
