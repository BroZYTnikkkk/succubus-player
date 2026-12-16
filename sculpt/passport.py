# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Song passports (P-119): each song on the phone is listened to once (sculpt.Passport, in Java) and what AutoMix and
the endless playlist need is kept in the data folder: the beat, how loud and how busy the song is, where its sound
starts and ends, its loudness second by second.

Two ways a song gets one, both on one background thread of its own, one song at a time, at background priority:
- on the go: the playing song and the next one, when they have none yet (not with the system battery saver on or a
  low battery);
- the whole library, only while the phone charges: from 40 %, not hot, no battery saver; in batches with rests; a
  charge that falls 5 % under its best while charging stops it for half an hour.
A passport belongs to the file as it is (its size and time); a changed file is listened to again."""

import json
import os
import threading
import time
from collections import deque

from java import jclass
from java.lang import Integer as JInteger

from .common import _ctx, _log, sculpt_method
from .storage import data_dir

VERSION = 1  # a passport of another version is made again
FILE = "passports.json"
SETTING_KEY = "passport_scan"  # the whole library while charging
PAUSE_MS = 30  # sculpt.Passport rests this long after every 10 s of a song
GAP = 2.0  # seconds between two songs
BATCH = 15  # songs of the library in a row, then REST
REST = 90.0
START_AT, KEEP_AT = 40, 35  # % to start the library on the charger, and to go on
DROP = 5  # % under the best charge seen while charging: the phone does not keep up, so it stops
COOL_DOWN = 30 * 60.0
HOT = 400  # tenths of a degree: 40 C
ON_THE_GO_AT = 20  # % on battery under which songs are not listened to on the go
SAVE_EVERY, SAVE_AFTER = 20, 120.0  # new passports, seconds


def battery():
    """(percent, charging, temperature in tenths of a degree, system battery saver) from the sticky battery intent."""
    percent, charging, temperature, saver = 100, False, 0, False
    try:
        ctx = _ctx()
        intent = ctx.registerReceiver(None, jclass("android.content.IntentFilter")("android.intent.action.BATTERY_CHANGED"))
        if intent is not None:
            level = int(intent.getIntExtra("level", -1))
            scale = int(intent.getIntExtra("scale", 100))
            if level >= 0 and scale > 0:
                percent = int(round(level * 100.0 / scale))
            status = int(intent.getIntExtra("status", -1))
            charging = int(intent.getIntExtra("plugged", 0)) != 0 or status in (2, 5)  # CHARGING, FULL
            temperature = int(intent.getIntExtra("temperature", 0))
        manager = ctx.getSystemService("power")
        saver = bool(manager.isPowerSaveMode()) if manager is not None else False
    except Exception as e:
        _log("passport battery: %s" % e)
    return percent, charging, temperature, saver


class Guard:
    """Whether the library may be listened to now, by the battery; why not, for the settings line."""

    def __init__(self):
        self.best = None  # the best charge seen in this charging
        self.cool_until = 0.0
        self.why = ""

    def library(self, state, now):
        percent, charging, temperature, saver = state
        if not charging:
            self.best = None
            self.why = "charger"
            return False
        if saver:
            self.why = "saver"
            return False
        if temperature >= HOT:
            self.why = "hot"
            return False
        if now < self.cool_until:
            self.why = "falls"
            return False
        if self.best is None:
            if percent < START_AT:
                self.why = "low"
                return False
            self.best = percent
        self.best = max(self.best, percent)
        if percent <= self.best - DROP or percent < KEEP_AT:
            _log("passport: the charge falls (%d %% from %d %%): the library waits" % (percent, self.best))
            self.best = None
            self.cool_until = now + COOL_DOWN
            self.why = "falls"
            return False
        self.why = ""
        return True

    @staticmethod
    def on_the_go(state):
        percent, charging, temperature, saver = state
        return not saver and temperature < HOT and (charging or percent >= ON_THE_GO_AT)


class Passports:
    def __init__(self, plugin):
        self.plugin = plugin
        self.items = {}  # path -> passport, with "m" (file time) and "s" (size); {"fail": 1} when it cannot be read
        self.loaded = False
        self.wanted = deque()  # paths to listen to on the go, the most urgent first
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.thread = None
        self.stopped = False
        self.guard = Guard()
        self.state = "idle"  # what the thread does: idle, song, library, rest, wait
        self.made = 0  # passports made since the last save
        self.saved_at = time.monotonic()
        self.batch = 0
        self.last_ms = 0  # how long the last passport took

    # -- reading

    @staticmethod
    def _stamp(path):
        try:
            st = os.stat(path)
            return int(st.st_mtime), int(st.st_size)
        except OSError:
            return None

    def get(self, path):
        """The passport of the file at path as it is now, or None."""
        if not path:
            return None
        item = self.items.get(path)
        if item is None or item.get("fail") or item.get("long"):
            return None
        stamp = self._stamp(path)
        return item if stamp is not None and (item.get("m"), item.get("s")) == stamp else None

    def _has(self, path, stamp):
        item = self.items.get(path)
        return item is not None and item.get("v") == VERSION and (item.get("m"), item.get("s")) == stamp

    def counts(self):
        """(songs of the library with a passport, songs of the library) by path, without looking at the files."""
        music = self.plugin.music
        tracks = list(music.tracks) if music is not None else []
        done = sum(1 for t in tracks if t["path"] in self.items)
        return done, len(tracks)

    # -- asking

    def want(self, paths):
        """Songs to listen to on the go (the playing one, the next one): they go before the library."""
        with self.lock:
            for path in reversed([p for p in paths if p]):
                if path in self.wanted:
                    self.wanted.remove(path)
                self.wanted.appendleft(path)
            while len(self.wanted) > 8:
                self.wanted.pop()
        self.wake.set()

    def library_on(self):
        return bool(self.plugin.get_setting(SETTING_KEY, True))

    # -- the thread

    def start(self):
        if self.thread is not None:
            return
        self.stopped = False
        self.thread = threading.Thread(target=self._run, name="sculptPassport", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped = True
        self.wake.set()
        if self.loaded and self.made:
            self._save()

    def _run(self):
        try:
            jclass("android.os.Process").setThreadPriority(10)  # THREAD_PRIORITY_BACKGROUND
        except Exception:
            pass
        self._load()
        while not self.stopped:
            try:
                if not self._step():
                    self.wake.wait(60.0)
                    self.wake.clear()
            except Exception as e:
                self.plugin.report("passport", e)
                self.wake.wait(60.0)
                self.wake.clear()
        self.state = "idle"

    def _next_wanted(self):
        with self.lock:
            while self.wanted:
                path = self.wanted.popleft()
                stamp = self._stamp(path)
                if stamp is not None and not self._has(path, stamp):
                    return path, stamp
        return None

    def _next_library(self):
        music = self.plugin.music
        if music is None:
            return None
        for track in list(music.tracks):
            path = track.get("path")
            if not path or path.startswith("tg:"):
                continue
            item = self.items.get(path)
            if item is not None and item.get("v") == VERSION:
                continue  # the library run trusts the path; a changed file is listened to again when it plays
            stamp = self._stamp(path)
            if stamp is not None:
                return path, stamp
        return None

    def _step(self):
        """One song, or nothing to do now (False: wait)."""
        state = battery()
        if self.wanted and Guard.on_the_go(state):
            job = self._next_wanted()
            if job is not None:
                self.state = "song"
                self._listen(*job)
                self.wake.wait(GAP)
                return True
        if not self.library_on() or not self.guard.library(state, time.monotonic()):
            self.state = "wait"
            self.batch = 0
            self._save_soon(force=self.made > 0)
            return False
        if self.batch >= BATCH:
            self.batch = 0
            self.state = "rest"
            self._save_soon(force=True)
            self.wake.clear()
            self.wake.wait(REST)  # a song asked for on the go wakes it
            self.wake.clear()
            return True
        job = self._next_library()
        if job is None:
            self.state = "done"
            self._save_soon(force=self.made > 0)
            return False
        self.state = "library"
        self.batch += 1
        self._listen(*job)
        self.wake.wait(GAP)
        return True

    def _listen(self, path, stamp):
        method = sculpt_method("sculpt.Passport", "analyze")
        if method is None:
            raise RuntimeError("sculpt.Passport is missing")
        started = time.monotonic()
        text = str(method.invoke(None, path, JInteger(PAUSE_MS)) or "")
        self.last_ms = int((time.monotonic() - started) * 1000)
        try:
            item = json.loads(text) if text else {"v": VERSION, "fail": 1}
        except ValueError:
            item = {"v": VERSION, "fail": 1}
        item["m"], item["s"] = stamp
        with self.lock:
            self.items[path] = item
            self.made += 1
        if item.get("fail"):
            _log("passport: cannot read %s" % os.path.basename(path))
        else:
            _log("passport: %s in %d ms: bpm %.1f (%.2f), %.1f dB, %.2f hits/s, body %.1f-%.1f s of %.1f" % (
                os.path.basename(path), self.last_ms, item.get("bpm", 0), item.get("conf", 0), item.get("loud", 0),
                item.get("hits", 0), item.get("body", 0), item.get("outro_at", 0), item.get("dur", 0)))
        self._save_soon()

    # -- the file

    def _path(self):
        return os.path.join(data_dir(), FILE)

    def _load(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                with self.lock:
                    self.items.update(data["items"])
        except FileNotFoundError:
            pass
        except Exception as e:
            _log("passport: the file is unreadable, starting over: %s" % e)
        self.loaded = True
        _log("passport: %d songs known" % len(self.items))

    def _save_soon(self, force=False):
        if not self.made:
            return
        if force or self.made >= SAVE_EVERY or time.monotonic() - self.saved_at >= SAVE_AFTER:
            self._save()

    def _save(self):
        with self.lock:
            data = {"v": VERSION, "items": dict(self.items)}
            self.made = 0
        self.saved_at = time.monotonic()
        path = self._path()
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(path + ".tmp", path)
        except Exception as e:
            _log("passport: save failed: %s" % e)
