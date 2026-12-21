# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Listening statistics: how long music played, day by day and song by song, and every stretch of listening with
its exact time, kept forever. In the plugin's own data folder, which clearing Telegram's cache does not touch:
stats.json holds the songs and each day's seconds and plays per song, stats/YYYY-MM.json each month's stretches.

The screen is one strip of time (sculpt.StatsChart, drawn in Java): bars of months, weeks or days, by how far it is
pinched, and a day pinched wide opens into its songs, all in the theme's accent. Under it, everything about what is picked or, with nothing
picked, about what is in sight: the time, what played when, the songs and authors heard most, the new ones.

A play counts when one run of the song reaches PLAYED of its length: a song skipped halfway is time, not a play.

One song kept as several (the file, the same song sent in a chat, a copy in another folder) is shown as one: same
author and same title once "(Official Video)", "feat." and the like are taken off (identity). A remix, a live or a
slowed version keeps its own words in the title and stays apart (BroNik 2026-12-15). Nothing is merged on disk."""

import datetime
import functools
import inspect
import json
import os
import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jfloat, jint, jlong
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import FENCE_TAG, _dp, _log, on_ui, run_on_work, sculpt_class, sculpt_method
from .gestures import DRAG_TAG
from .i18n import language, plural, tr
from .library_ui import Screen, shaped
from .music import local_path, songs_label, split_artists, web_name

SESSION_GAP = 20.0  # seconds of silence that end one stretch of listening and start the next
SAVE_EVERY = 60.0
TOP_SONGS = 10
TOP_ARTISTS = 5
NEW_SONGS = 10
PLAYED_ROWS = 30  # "what played" rows shown at first; the rest behind a button
PLAYED = 0.9  # the share of a song one run must reach to count as heard once
BAR_SHARE, BAR_MIN, BAR_MAX = 0.25, 15.0, 60.0  # a run kept at all: a quarter of the song, 15 s to a minute
INDEX = "stats.json"
FOLDER = "stats"
BLOCKED = "blocked.json"  # in FOLDER: the sources never counted (a channel only peeked at), kept apart from the rest
BACKUP = "before-cleanup"  # in FOLDER: the files as they were before old skips were cleaned out (0.91.0)
DAY = 86400
SELECT, VIEW, NEED = 1, 2, 3  # sculpt.StatsChart's events
CHART_H = 236  # dp
SORT_KEY = "stats_sort"  # what the songs are sorted by
SORT_PLAYS, SORT_TIME, SORT_NEW = "plays", "time", "new"


def heard_bar(length):
    """Seconds a run of a song must play to be kept: a quarter of it, never under 15 s nor over a minute (a song
    of 1:30 needs 22 s, of 3 min 45 s, an hour-long mix a minute); 30 s when its length is not known."""
    if length <= 0:
        return 30.0
    return max(BAR_MIN, min(BAR_MAX, length * BAR_SHARE))


def is_month(name):
    """A month's file in FOLDER ("2026-12.json"), not the blocked list or a backup."""
    return len(name) == 12 and name.endswith(".json") and name[4] == "-" and name[:4].isdigit() and name[5:7].isdigit()


def source_of(key, path=None):
    """Where a song came from: "tg:<dialog>" for a chat or channel, "dir:<folder>" for a file on the phone."""
    key = str(key)
    if key.startswith("tg:"):
        return "tg:" + key.split(":")[1]
    return "dir:" + os.path.dirname(path or key)


@functools.lru_cache(maxsize=8192)
def identity(title, artist):
    """What makes two kept songs one, or None when there is too little to tell (no author)."""
    from .cover_search import clean, fold
    title, artist = clean(title, artist)
    title, artist = fold(title), fold(artist)
    return "%s\n%s" % (artist, title) if title and artist else None


@functools.lru_cache(maxsize=4096)
def _artists(text):
    return tuple(split_artists(text))


def day_key(stamp):
    return time.strftime("%Y-%m-%d", time.localtime(stamp))


def month_key(stamp):
    return time.strftime("%Y-%m", time.localtime(stamp))


def midnight(date):
    # (not date.timetuple(): it imports "time" again each call, 0.1 ms through Chaquopy's importer)
    return int(time.mktime((date.year, date.month, date.day, 0, 0, 0, 0, 0, -1)))


def _signed(color):
    color = int(color) & 0xFFFFFFFF
    return color - 0x100000000 if color > 0x7FFFFFFF else color


def _paint_color(paint, color):
    """Paint.setColor(int) loses to its long overload from Python (a color long is not a color): the channels."""
    color = int(color) & 0xFFFFFFFF
    paint.setARGB(color >> 24, (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)


def times_text(count):
    if language() == "en":
        return "%d play%s" % (count, "" if count == 1 else "s")  # Russian has one word for one and for many
    return "%d %s" % (count, plural(count, tr("раз"), tr("раза"), tr("раз")))


def plays_word(count):
    """The word after a number of plays: "раз", "раза"; "play", "plays"."""
    if language() == "en":
        return "play" if count == 1 else "plays"
    return plural(count, tr("раз"), tr("раза"), tr("раз"))


def duration_text(seconds):
    seconds = int(seconds)
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    if hours:
        return tr("%d ч %d мин") % (hours, minutes)
    if minutes:
        return tr("%d мин") % minutes
    return tr("%d сек") % seconds


def _write(path, data):
    try:
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    except Exception as e:
        _log("stats: save %s: %s" % (os.path.basename(path), e))


FINISH_KEY = "stats_card_finish"
FINISHES = ("Стекло", "Металл", "Голограмма", "Глянец")  # in the order of sculpt.Tilt GLASS..GLOSS
# the ones in use (BroNik 2026-12-15 chose metal; glass, hologram and gloss stay in sculpt.Tilt as card designs for
# later, with no switch for now)
OFFERED = (1,)


def card_finish(plugin):
    try:
        value = int(plugin.get_setting(FINISH_KEY, 1))
    except (TypeError, ValueError):
        value = 1
    return value if value in OFFERED else OFFERED[0]


def cover_colors(bitmap):
    """The cover's own colors for the card (BroNik 2026-12-15: gradients by the cover, not the cover blurred): the
    cover shrunk to 4 x 4, its top-left and bottom-right corners as the run of the gradient, the most colorful of the
    rest as glows."""
    ColorUtils = jclass("androidx.core.graphics.ColorUtils")
    small = jclass("android.graphics.Bitmap").createScaledBitmap(bitmap, 4, 4, True)
    pixels = [_alpha_of(small.getPixel(x, y), 255) for y in range(4) for x in range(4)]
    hsl = jarray(jfloat)([0.0, 0.0, 0.0])

    def colorful(color):
        ColorUtils.colorToHSL(color, hsl)
        return hsl[1] * (1 - abs(hsl[2] - 0.5) * 1.6)

    corner_a = ColorUtils.blendARGB(pixels[0], pixels[5], 0.4)
    corner_b = ColorUtils.blendARGB(pixels[15], pixels[10], 0.4)
    middle = ColorUtils.blendARGB(pixels[5], pixels[10], 0.5)
    ranked = sorted(pixels, key=colorful, reverse=True)
    glows = []
    for color in ranked:
        if colorful(color) < 0.12 or len(glows) == 2:
            break
        if all(ColorUtils.calculateContrast(color, g) > 1.25 or abs(_hue(color) - _hue(g)) > 25 for g in glows):
            glows.append(color)
    return {"stops": [_alpha_of(c, 255) for c in (corner_a, middle, corner_b)], "glows": glows}


def _hue(color):
    hsl = jarray(jfloat)([0.0, 0.0, 0.0])
    jclass("androidx.core.graphics.ColorUtils").colorToHSL(color, hsl)
    return hsl[0]


def card_material(context, stops, glows=()):
    """The song card's surface: a diagonal run through the cover's colors, its most colorful ones as soft lights in
    two corners, a sheen from the top, a thin light edge. The first layer gives the rounded outline."""
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
    radius = float(_dp(10))
    layers = []
    base = GradientDrawable(Orientation.TL_BR, jarray(jint)(list(stops)))
    base.setCornerRadius(radius)
    layers.append(base)
    for index, color in enumerate(list(glows)[:2]):
        light = GradientDrawable()
        light.setGradientType(1)  # RADIAL
        light.setColors(jarray(jint)([_alpha_of(color, 170), _alpha_of(color, 0)]))
        light.setGradientCenter(0.9 if index == 0 else 0.1, 0.12 if index == 0 else 0.9)
        light.setGradientRadius(float(_dp(260)))
        layers.append(light)
    edge = GradientDrawable()
    edge.setCornerRadius(radius)
    edge.setColor(0)
    edge.setStroke(_dp(1), _signed(0x33ffffff))
    layers.append(edge)
    return jclass("android.graphics.drawable.LayerDrawable")(
        jarray(jclass("android.graphics.drawable.Drawable"))(layers))


def _alpha_of(color, alpha):
    color = (int(color) & 0xffffff) | (alpha << 24)
    return color - (1 << 32) if color >= (1 << 31) else color


class StatsStore:
    """Songs by number: [key, title, artist, path, first day, cover color (None not known yet, 0 none)]."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.folder = os.path.join(plugin.music.dir, FOLDER)
        os.makedirs(self.folder, exist_ok=True)
        self.lock = threading.RLock()  # the months are read on the work thread too
        self.songs = []
        self.ids = {}
        self.days = {}  # "YYYY-MM-DD" -> {song: [seconds, plays]}
        self.months = {}  # "YYYY-MM" -> [[start, seconds, song], ...], read when wanted
        self.dirty_months = set()
        self.recount = False
        self.broken = False  # the kept file could not be read: it is never written over
        self.version = 0  # grows with every change: a screen that sent older data sends it again
        self.strip = None  # (version, day, what the chart shows) as strip_data() last added it up
        self._first = {}  # shown song -> the first day any of its copies was heard
        self._canon = []  # song -> the song it is shown as (identity); rebuilt when songs are added
        self._canon_of = 0
        self._canon_paths = 0
        self.cleaned = True  # old skips (runs under heard_bar, kept before 0.91.0) taken out; a v3 file says
        data = plugin.music._load(INDEX, {})
        if not isinstance(data, dict):
            data = {}
        try:
            if data.get("version") == 3:
                self._read(data)
            else:
                self._migrate(data)
        except Exception:
            import traceback
            self.broken = True
            _log("stats: reading failed, nothing is written over it:\n%s" % traceback.format_exc())
        self.blocked = set()
        try:
            kept = plugin.music._load(BLOCKED, [], self.folder)
            self.blocked = set(str(s) for s in kept) if isinstance(kept, list) else set()
        except Exception as e:
            _log("stats: blocked list: %s" % e)
        self.saved_at = time.monotonic()
        self.dirty = False
        # the song playing now: its number, how long this run of it has played, whether it has counted already
        self.run_key = None
        self.run_seconds = 0.0
        self.run_counted = False
        self.run_kept = False  # past heard_bar: the run is in the statistics
        self.run_length = None

    def reload(self):
        """Reloads stats.json and blocked.json from disk (e.g. after restoring a backup). Call off the UI thread."""
        with self.lock:
            self.songs = []
            self._canon_of = -1  # the same songs are found again
            self.ids = {}
            self.days = {}
            self.months = {}
            self.dirty_months = set()
            self.recount = False
            self.broken = False
            self.cleaned = True
            data = self.plugin.music._load(INDEX, {})
            if not isinstance(data, dict):
                data = {}
            try:
                if data.get("version") == 3:
                    self._read(data)
                else:
                    self._migrate(data)
            except Exception:
                import traceback
                self.broken = True
                _log("stats: reload failed, nothing is written over it:\n%s" % traceback.format_exc())
            self.blocked = set()
            try:
                kept = self.plugin.music._load(BLOCKED, [], self.folder)
                self.blocked = set(str(s) for s in kept) if isinstance(kept, list) else set()
            except Exception as e:
                _log("stats: blocked list: %s" % e)
            self.saved_at = time.monotonic()
            self.dirty = False
            self.run_key = None
            self.run_seconds = 0.0
            self.run_counted = False
            self.run_kept = False
            self.run_length = None
            self.version += 1

    def _read(self, data):
        self.songs = [list(s) for s in data.get("songs") or [] if isinstance(s, list) and len(s) >= 6]
        self.ids = {s[0]: i for i, s in enumerate(self.songs)}
        for day, per in (data.get("days") or {}).items():
            self.days[day] = {int(k): list(v) for k, v in per.items()}
        self.recount = not data.get("plays_recounted", True)
        self.cleaned = bool(data.get("skips_cleaned"))

    def _migrate(self, data):
        """stats.json of 0.30-0.90 (song keys everywhere, sessions in one list) becomes numbers and month files.
        The old file is kept beside as stats_v2.json."""
        if not data:
            return
        if not os.path.exists(os.path.join(self.plugin.music.dir, "stats_v2.json")):
            self.plugin.music._save("stats_v2.json", data)  # first of all: nothing is lost if the move fails
        started = time.monotonic()
        old_songs = data.get("songs") if isinstance(data.get("songs"), dict) else {}
        old_days = data.get("days") if isinstance(data.get("days"), dict) else {}
        old_plays = data.get("plays") if isinstance(data.get("plays"), dict) else {}
        sessions = data.get("sessions") if isinstance(data.get("sessions"), list) else []
        first = {}
        for day, per in list(old_days.items()) + list(old_plays.items()):
            for key in per:
                if key not in first or day < first[key]:
                    first[key] = day
        for start, seconds, key in sessions:
            day = day_key(start)
            if key not in first or day < first[key]:
                first[key] = day

        def number(key):
            if key not in self.ids:
                title, artist, path = (list(old_songs.get(key) or []) + ["", "", ""])[:3]
                self.ids[key] = len(self.songs)
                self.songs.append([key, title or "", artist or "", path or "", first.get(key, ""), None])
            return self.ids[key]

        for day, per in old_days.items():
            counts = old_plays.get(day) or {}
            self.days[day] = {number(key): [round(float(seconds), 1), int(counts.get(key, 0))] for key, seconds in per.items()}
        for day, counts in old_plays.items():
            entries = self.days.setdefault(day, {})
            for key, count in counts.items():
                entries.setdefault(number(key), [0.0, int(count)])
        for start, seconds, key in sorted(sessions, key=lambda s: s[0]):
            self.months.setdefault(month_key(start), []).append([int(start), round(float(seconds), 1), number(key)])
        self.dirty_months = set(self.months)
        self.recount = not data.get("plays_recounted")
        self.cleaned = False
        self.dirty = True
        self._save_now()
        _log("stats: %d songs, %d days, %d stretches moved to the new keeping in %.2f s"
             % (len(self.songs), len(self.days), len(sessions), time.monotonic() - started))

    def _song(self, key, title, artist, path, day):
        number = self.ids.get(key)
        if number is None:
            number = self.ids[key] = len(self.songs)
            self.songs.append([key, title, artist, path or "", day, None])
            return number
        song = self.songs[number]
        if title:
            song[1] = title
        if artist:
            song[2] = artist
        if not song[4]:
            song[4] = day
        return number

    def month(self, name):
        """One month's stretches, read from its file the first time."""
        with self.lock:
            kept = self.months.get(name)
            if kept is None:
                kept = self.plugin.music._load(name + ".json", [], self.folder)
                if not isinstance(kept, list):
                    kept = []
                self.months[name] = kept
            return kept

    def new_run(self):
        """A song started (MediaController.playMessage): the next seconds belong to a new run of it."""
        self.run_key = None

    # -- recording, from music.ListenTimer every few seconds of playing

    def add(self, message, seconds):
        if seconds <= 0:
            return
        path = local_path(message)
        if path is not None:
            key = path
            track = self.plugin.music.by_path.get(path) or {}
            title, artist = track.get("title") or "", track.get("artist") or ""
        else:
            key = "tg:%d:%d" % (message.getDialogId(), message.getId())
            title, artist = str(message.getMusicTitle() or ""), str(message.getMusicAuthor() or "")
        if not title:
            title = str(message.getMusicTitle() or "")
        if self.blocked and source_of(key, path) in self.blocked:
            return  # a source the listener chose never to count
        now = time.time()
        today = day_key(now)
        with self.lock:
            if key != self.run_key:
                self.run_key, self.run_seconds, self.run_counted, self.run_kept = key, 0.0, False, False
                self.run_length = None
            self.run_seconds += seconds
            if self.run_length is None:
                length = float((self.plugin.music.by_path.get(path) or {}).get("duration") or 0) if path else 0.0
                if length <= 0:
                    try:
                        length = float(message.getDuration())
                    except Exception:
                        length = 0.0
                self.run_length = length
            length = self.run_length
            if not self.run_kept:
                # a song skipped early is not kept at all; past the bar, all it played so far is written at once
                if self.run_seconds < heard_bar(length):
                    return
                self.run_kept = True
                seconds = self.run_seconds
            number = self._song(key, title, artist, path, today)
            entry = self.days.setdefault(today, {}).setdefault(number, [0.0, 0])
            entry[0] = round(entry[0] + seconds, 1)
            if not self.run_counted:
                if length > 0 and self.run_seconds >= PLAYED * length:
                    self.run_counted = True
                    entry[1] += 1
            name = month_key(now - seconds)
            stretches = self.month(name)
            last = stretches[-1] if stretches else None
            if last is not None and last[2] == number and last[0] + last[1] >= now - seconds - SESSION_GAP:
                last[1] = round(now - last[0], 1)
            else:
                stretches.append([int(now - seconds), round(seconds, 1), number])
            self.dirty_months.add(name)
            self.dirty = True
            self.version += 1
        if time.monotonic() - self.saved_at > SAVE_EVERY:
            self.save()

    def _snapshot(self):
        with self.lock:
            index = {"version": 3, "songs": [list(s) for s in self.songs],
                     "days": {d: {str(k): list(v) for k, v in per.items()} for d, per in self.days.items()},
                     "plays_recounted": not self.recount, "skips_cleaned": self.cleaned}
            months = {name: [list(s) for s in self.months.get(name, [])] for name in self.dirty_months}
            self.dirty_months = set()
        return index, months

    def save(self):
        if not self.dirty or self.broken:
            return
        self.dirty = False
        self.saved_at = time.monotonic()
        index, months = self._snapshot()
        folder, music_dir = self.folder, self.plugin.music.dir

        def write():
            for name, stretches in months.items():
                _write(os.path.join(folder, name + ".json"), stretches)
            _write(os.path.join(music_dir, INDEX), index)
        run_on_work(write)

    def _save_now(self):
        if self.broken:
            return
        self.dirty = False
        index, months = self._snapshot()
        for name, stretches in months.items():
            _write(os.path.join(self.folder, name + ".json"), stretches)
        _write(os.path.join(self.plugin.music.dir, INDEX), index)

    # -- reading

    def canon(self, number):
        """The song this one is shown as: of the songs that are the same (identity), the one with a file in the
        library, else the first kept."""
        by_path = self.plugin.music.by_path
        if self._canon_of != len(self.songs) or self._canon_paths != len(by_path):
            with self.lock:
                groups = {}
                canon = list(range(len(self.songs)))
                for n, song in enumerate(self.songs):
                    key = identity(song[1], song[2])
                    if key is None:
                        continue
                    first = groups.get(key)
                    if first is None:
                        groups[key] = n
                        continue
                    if not (self.songs[first][3] in by_path) and song[3] in by_path:
                        groups[key] = n
                first = {}
                for n, song in enumerate(self.songs):
                    key = identity(song[1], song[2])
                    if key is not None:
                        canon[n] = groups[key]
                    if song[4] and (canon[n] not in first or song[4] < first[canon[n]]):
                        first[canon[n]] = song[4]
                self._canon, self._first = canon, first
                self._canon_of, self._canon_paths = len(self.songs), len(by_path)
        return self._canon[number] if number < len(self._canon) else number

    def merged(self, seconds, plays):
        """{song: seconds}, {song: plays} with the same songs added together under the one they are shown as."""
        out_s, out_p = {}, {}
        for number, amount in seconds.items():
            n = self.canon(number)
            out_s[n] = out_s.get(n, 0.0) + amount
        for number, count in plays.items():
            n = self.canon(number)
            out_p[n] = out_p.get(n, 0) + count
        return out_s, out_p

    def song_details(self, number):
        """A shown song all along: plays, seconds, the days heard, the best day (day, plays) and the time of day it
        plays most, from its stretches."""
        plays, seconds, days = self.song_totals(number)
        best = None
        with self.lock:
            for day in days:
                count = sum(p for n, (s, p) in self.days.get(day, {}).items() if self.canon(n) == number)
                if best is None or count > best[1]:
                    best = (day, count)
        hours = [0.0] * 4  # night, morning, afternoon, evening
        for name in sorted(set(d[:7] for d in days)):
            for start, length, n in self.month(name):
                if self.canon(n) == number:
                    hours[datetime.datetime.fromtimestamp(start).hour // 6] += length
        daytime = None
        if sum(hours) > 0:
            daytime = (tr("ночью"), tr("утром"), tr("днём"), tr("вечером"))[hours.index(max(hours))]
        return {"plays": plays, "seconds": seconds, "days": days, "best": best, "daytime": daytime}

    def song_totals(self, number):
        """(plays, seconds, days heard) of a shown song and all its copies, all along."""
        self._recount()
        self.canon(number)
        plays, seconds, days = 0, 0.0, []
        with self.lock:
            for day, per in self.days.items():
                here = False
                for n, (s, p) in per.items():
                    if self.canon(n) == number:
                        seconds += s
                        plays += p
                        here = True
                if here:
                    days.append(day)
        return plays, seconds, days

    def plays_within(self, seconds, days):
        """{song: plays} for a stretch shorter than its days (an hour, the strip on its way): plays are kept per day,
        so each day's plays go to the stretch by its share of the song's time that day (BroNik 2026-12-15: the hours
        showed no plays at all)."""
        self._recount()
        day_seconds, day_plays = {}, {}
        for d in days:
            for number, (s, p) in self.days.get(d, {}).items():
                if number in seconds:
                    day_seconds[number] = day_seconds.get(number, 0.0) + s
                    day_plays[number] = day_plays.get(number, 0) + p
        plays = {}
        for number, amount in seconds.items():
            whole, count = day_seconds.get(number, 0.0), day_plays.get(number, 0)
            if count and whole > 0:
                share = int(round(count * min(1.0, amount / whole)))
                if share:
                    plays[number] = share
        return plays

    def first_heard(self, number):
        """The first day any of the same songs was heard."""
        self.canon(number)
        return self._first.get(number) or self.songs[number][4]

    def total(self, days):
        return sum(sum(v[0] for v in self.days.get(d, {}).values()) for d in days)

    def summary(self, days):
        """{song: seconds}, {song: plays} over the days."""
        self._recount()
        seconds, plays = {}, {}
        for d in days:
            for number, (s, p) in self.days.get(d, {}).items():
                seconds[number] = seconds.get(number, 0.0) + s
                if p:
                    plays[number] = plays.get(number, 0) + p
        return seconds, plays

    def top(self, days):
        seconds = self.summary(days)[0]
        return max(seconds, key=seconds.get) if seconds else None

    def per_artist(self, seconds):
        out = {}
        for number, amount in seconds.items():
            artist = self.songs[number][2]
            for name in _artists(artist) if artist else ():
                out[name] = out.get(name, 0.0) + amount
        return out

    def stretches(self, start, end):
        """[start, seconds, song] that overlap [start, end), in order."""
        out = []
        day = datetime.date.fromtimestamp(start - DAY).replace(day=1)
        last = datetime.date.fromtimestamp(end)
        while day <= last:
            for s in self.month(day.strftime("%Y-%m")):
                if s[0] < end and s[0] + s[1] > start:
                    out.append(s)
            day = (day + datetime.timedelta(days=32)).replace(day=1)
        return sorted(out, key=lambda s: s[0])

    def first_day(self):
        known = [d for d in self.days if self.days[d]]
        return datetime.date.fromisoformat(min(known)) if known else datetime.date.today()

    def _recount(self):
        """Stretches kept before plays were counted are counted once, when the library knows the songs' lengths."""
        if not self.recount or not self.plugin.music.by_path:
            return
        self.recount = False
        self.all_months()
        with self.lock:
            for stretches in self.months.values():
                for start, seconds, number in stretches:
                    key = self.songs[number][0]
                    track = self.plugin.music.by_path.get(key) if not str(key).startswith("tg:") else None
                    length = float((track or {}).get("duration") or 0)
                    count = int(seconds / length + (1.0 - PLAYED)) if length > 0 else 0
                    if count > 0:
                        entry = self.days.setdefault(day_key(start), {}).setdefault(number, [0.0, 0])
                        entry[1] += count
            self.dirty = True
        self.save()

    def all_months(self):
        for name in os.listdir(self.folder):
            if is_month(name):
                self.month(name[:-5])

    # -- sources: where the songs came from; one can be taken out for good, and kept out

    def sources(self):
        """{source: [seconds, songs]} over all days, the most heard first."""
        seconds, songs = {}, {}
        for per in self.days.values():
            for number, (amount, plays) in per.items():
                song = self.songs[number]
                source = source_of(song[0], song[3])
                seconds[source] = seconds.get(source, 0.0) + amount
                songs.setdefault(source, set()).add(number)
        return {s: [seconds[s], len(songs[s])] for s in sorted(seconds, key=lambda s: -seconds[s])}

    def remove_source(self, source, block):
        """Every song of the source out of every day and month (on the work thread: all months are read)."""
        self.all_months()
        with self.lock:
            numbers = {i for i, s in enumerate(self.songs) if source_of(s[0], s[3]) == source}
            for name, stretches in self.months.items():
                kept = [s for s in stretches if s[2] not in numbers]
                if len(kept) != len(stretches):
                    stretches[:] = kept
                    self.dirty_months.add(name)
            for day in list(self.days):
                per = self.days[day]
                for number in numbers & set(per):
                    del per[number]
                if not per:
                    del self.days[day]
            if self.run_key is not None and source_of(self.run_key, self.run_key) == source:
                self.run_key = None
            if block:
                self.blocked.add(source)
            self.dirty = True
            self.version += 1
        if block:
            _write(os.path.join(self.folder, BLOCKED), sorted(self.blocked))
        self._save_now()
        _log("stats: %s removed (%d songs)%s" % (source, len(numbers), ", blocked" if block else ""))

    def unblock(self, source):
        with self.lock:
            self.blocked.discard(source)
        _write(os.path.join(self.folder, BLOCKED), sorted(self.blocked))

    def clean_skips(self):
        """Once: the runs kept before 0.91.0 that played less than heard_bar go, as they would not be kept now.
        The files as they were are copied to FOLDER/BACKUP first. Needs the library (the songs' lengths)."""
        if self.cleaned or self.broken or not self.plugin.music.by_path:
            return
        import shutil
        started = time.monotonic()
        backup = os.path.join(self.folder, BACKUP)
        self.save()
        if not os.path.exists(os.path.join(backup, INDEX)):
            # copyfile: copying the file's mode too is refused on Android
            os.makedirs(backup, exist_ok=True)
            for name in os.listdir(self.folder):
                if is_month(name):
                    shutil.copyfile(os.path.join(self.folder, name), os.path.join(backup, name))
            index = os.path.join(self.plugin.music.dir, INDEX)
            if os.path.exists(index):
                shutil.copyfile(index, os.path.join(backup, INDEX))  # last: its being there says the copy is whole
        self.all_months()
        by_path = self.plugin.music.by_path
        dropped = 0
        with self.lock:
            for name, stretches in self.months.items():
                kept = []
                for stretch in stretches:
                    start, seconds, number = stretch
                    song = self.songs[number]
                    track = by_path.get(song[3]) if song[3] else None
                    if seconds >= heard_bar(float((track or {}).get("duration") or 0)):
                        kept.append(stretch)
                        continue
                    dropped += 1
                    day = day_key(start)
                    entry = (self.days.get(day) or {}).get(number)
                    if entry is not None:
                        entry[0] = round(max(0.0, entry[0] - seconds), 1)
                        if entry[0] < 1.0 and not entry[1]:
                            del self.days[day][number]
                            if not self.days[day]:
                                del self.days[day]
                if len(kept) != len(stretches):
                    stretches[:] = kept
                    self.dirty_months.add(name)
            self.cleaned = True
            self.dirty = True
            self.version += 1
        self._save_now()
        _log("stats: %d old skips cleaned out in %.2f s" % (dropped, time.monotonic() - started))

    # -- cover colors, a real pixel of each song's cover (mix_art.cover_color), found once and kept

    def color(self, number):
        if number is None or number < 0 or number >= len(self.songs):
            return 0
        return self.songs[number][5] or 0

    def find_colors(self, numbers, done):
        """Finds the colors not known yet, on the work thread; done() on the UI thread after each few found."""
        wanted = [n for n in dict.fromkeys(numbers) if 0 <= n < len(self.songs) and self.songs[n][5] is None]
        if not wanted:
            return
        covers = self.plugin.music.covers

        def work():
            from .mix_art import cover_color
            found = 0
            for number in wanted:
                song = self.songs[number]
                color = 0
                path = song[3]
                if path:
                    try:
                        covers.ensure(path)
                        jpg = covers.cached(path)[1]
                        color = cover_color(jpg) if jpg else 0
                    except Exception as e:
                        _log("stats: cover color: %s" % e)
                song[5] = _signed(color or 0)
                found += 1
                if found % 40 == 0:
                    run_on_ui_thread(done)
            self.dirty = True
            self.version += 1
            run_on_ui_thread(done)
        run_on_work(work)


class Events(dynamic_proxy(jclass("android.os.Handler$Callback"))):
    """StatsChart's events, passed on while the screen lives."""

    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def handleMessage(self, message):
        screen = self.screen
        if screen is not None:
            screen.guarded(screen.event, message.what, message.arg1, None if message.obj is None else str(message.obj))
        return True


def _locale():
    try:
        return jclass("org.telegram.messenger.LocaleController").getInstance().getCurrentLocale()
    except Exception:
        return jclass("java.util.Locale").getDefault()


def locale_names():
    """Short weekday names (Monday first), short and full month names, in the language of the player."""
    try:
        symbols = jclass("java.text.DateFormatSymbols").getInstance(_locale())
        weekdays = [str(w) for w in symbols.getShortWeekdays()]  # index 1 is Sunday
        return ([weekdays[(i + 1) % 7 + 1] for i in range(7)], [str(m) for m in symbols.getShortMonths()][:12],
                [str(m) for m in symbols.getMonths()][:12])
    except Exception as e:
        _log("stats names: %s" % e)
        numbers = [str(n) for n in range(1, 13)]
        return [str(n) for n in range(1, 8)], numbers, numbers


def _format(pattern, stamp):
    return _format_in(pattern, int(stamp), language())


@functools.lru_cache(maxsize=512)
def _format_in(pattern, stamp, _language):
    if pattern == "H:mm":
        at = time.localtime(int(stamp))
        return "%d:%02d" % (at.tm_hour, at.tm_min)
    text = str(jclass("java.text.SimpleDateFormat")(pattern, _locale()).format(jclass("java.util.Date")(jlong(int(stamp) * 1000))))
    return text[:1].upper() + text[1:]


_METHODS = {}


def methods_of(class_name):
    """{name: static method} of a class of ours, looked through once: a View has some 350 inherited ones."""
    if class_name not in _METHODS:
        cls = sculpt_class(class_name)
        if cls is None:
            return {}
        _METHODS[class_name] = {str(m.getName()): m for m in cls.getDeclaredMethods() if int(m.getModifiers()) & 9 == 9}
    return _METHODS[class_name]


def range_name(start, end):
    """A year, a month, a week or a day by its name; anything else from its first to its last moment."""
    first = datetime.date.fromtimestamp(start)
    last = datetime.date.fromtimestamp(end - 1)
    whole = midnight(first) == start and midnight(last + datetime.timedelta(days=1)) == end
    count = (last - first).days + 1
    if whole and count == 1:
        return _format("EEEE, d MMMM", start)
    if whole and count == 7 and first.weekday() == 0:
        if first.month == last.month:
            return tr("Неделя · %s") % ("%d–%s" % (first.day, _format("d MMM", end - 1)))
        return tr("Неделя · %s") % ("%s – %s" % (_format("d MMM", start), _format("d MMM", end - 1)))
    if whole and first.day == 1 and (last + datetime.timedelta(days=1)).day == 1 and first.month == last.month:
        return _format("LLLL yyyy", start)
    if whole and first.timetuple().tm_yday == 1 and last.month == 12 and last.day == 31 and first.year == last.year:
        return str(first.year)
    if count <= 1:
        return "%s, %s–%s" % (_format("d MMM", start), _format("H:mm", start), _format("H:mm", end))
    if first.year != last.year:
        return "%s – %s" % (_format("d MMM yyyy", start), _format("d MMM yyyy", end - 1))
    return "%s – %s" % (_format("d MMM", start), _format("d MMM", end - 1))


def strip_data(store):
    """Every day from the first heard to today, every week and month, each with its time and its main song's color;
    the songs' names and colors for the stretches. Off the UI thread: 40 ms and more. Kept in store.strip."""
    today = datetime.date.today()
    if store.songs:
        store.canon(0)  # which songs are the same: the rows under the chart ask for it
    version = store.version
    with store.lock:
        first = store.first_day()
        songs = [(s[1], s[5]) for s in store.songs]
    first = min(first, today - datetime.timedelta(days=today.weekday()))
    first = min(first - datetime.timedelta(days=first.weekday()), first.replace(day=1))  # whole weeks and months
    days = []
    day = first
    while day <= today:
        days.append(day)
        day += datetime.timedelta(days=1)

    def units(groups):
        starts, ends, seconds, colors = [], [], [], []
        for start, end, keys in groups:
            with store.lock:
                per, _ = store.summary(keys)
            starts.append(midnight(start))
            ends.append(midnight(end))
            seconds.append(float(sum(per.values())))
            colors.append(store.color(max(per, key=per.get)) if per else 0)
        return jarray(jlong)(starts), jarray(jlong)(ends), jarray(jfloat)(seconds), jarray(jint)(colors)

    strip = []
    one = datetime.timedelta(days=1)
    groups = [(d, d + one, [d.isoformat()]) for d in days]
    strip.append(units(groups))
    weeks = {}
    for d in days:
        weeks.setdefault(d - datetime.timedelta(days=d.weekday()), []).append(d.isoformat())
    groups = [(monday, monday + datetime.timedelta(days=7), keys) for monday, keys in sorted(weeks.items())]
    strip.append(units(groups))
    months = {}
    for d in days:
        months.setdefault((d.year, d.month), []).append(d.isoformat())
    groups = []
    for (year, month), keys in sorted(months.items()):
        start = datetime.date(year, month, 1)
        end = datetime.date(year + month // 12, month % 12 + 1, 1)
        groups.append((start, end, keys))
    strip.append(units(groups))
    names = (jarray(jclass("java.lang.String"))([title or tr("Без названия") for title, _ in songs]),
             jarray(jint)([_signed(color or 0) for _, color in songs]))
    store.strip = (version, today, (strip, names))
    return store.strip[2]


def strip_ahead(store):
    """The statistics are a tap away (the library is open): what the screen would add up is added up before it."""
    if store.strip is None or store.strip[:2] != (store.version, datetime.date.today()):
        run_on_work(lambda: strip_data(store))


class StatsScreen(Screen):
    """The strip of time and, under it, everything about what is picked or in sight."""

    def __init__(self, owner):
        super().__init__(owner, tr("Статистика"))
        self.store = owner.plugin.stats
        run_on_ui_thread(self.store.save, 1500)  # what the pictures read is in memory: the files can wait
        self.events = Events(self)
        self.methods = {}
        self.chart = None
        self.sent_version = -1
        self.picked = None  # ("bar", start, end) or ("song", start, end, number)
        today = datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        self.view_range = (midnight(monday), midnight(monday + datetime.timedelta(days=7)))
        self.played_all = False
        self.numbers = {}  # song -> (plays, seconds) as its row shows them
        self.waiting = {}  # cover path -> rows without a cover yet, filled when the cover comes (looked up online)
        self.owner.plugin.music.covers.listeners.append(self.cover_came)
        self.generation = 0  # each fill of the rows under the chart; an older one still coming in stops
        LinearLayout = jclass("android.widget.LinearLayout")
        FrameLayout = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        context = owner.context
        page = LinearLayout(context)
        page.setOrientation(1)
        self.drawer = None
        page.addView(self.header(trailing=self.icon_button(("msg_folders", "msg_channel", "msg_list"), tr("Источники"),
                                                            self.open_sources)))
        self.body = LinearLayout(context)
        self.body.setOrientation(1)
        self.body.setPadding(_dp(16), 0, _dp(16), _dp(24))
        # rows come and go under the chart while a finger moves it: inside a fence their layout stops at the list
        # instead of laying out the whole player each time (10 ms and more a row)
        fence = sculpt_method("sculpt.Fence", "attach")
        if fence is not None:
            scroll = FrameLayout(context)
            scroll.setTag(FENCE_TAG)
            fence.invoke(None, scroll, self.body)
        else:
            scroll = jclass("android.widget.ScrollView")(context)
            scroll.setVerticalScrollBarEnabled(False)
            scroll.addView(self.body)
        page.addView(scroll, Params(-1, 0, 1.0))
        root = FrameLayout(context)
        root.addView(page, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        self.view = root

        range_row = LinearLayout(context)
        range_row.setOrientation(0)
        range_row.setGravity(16)
        self.range_label = self.label(15, "textSecondary", True)
        self.range_label.setPadding(0, _dp(2), 0, 0)
        range_row.addView(self.range_label, Params(0, -2, 1.0))
        prev_btn = self.icon_button(("ic_ab_back",), tr("Предыдущий период"), lambda: self.shift_range(-1))
        next_btn = self.icon_button(("ic_ab_back",), tr("Следующий период"), lambda: self.shift_range(1))
        next_btn.setRotation(180.0)
        range_row.addView(prev_btn, Params(_dp(34), _dp(34)))
        range_row.addView(next_btn, Params(_dp(34), _dp(34)))
        self.body.addView(range_row, Params(-1, -2))
        holder = FrameLayout(context)
        holder.setTag(DRAG_TAG)  # its sideways drags move through time: the player does not page the tabs with them
        self.methods = methods_of("sculpt.StatsChart")
        if self.methods:
            try:
                self.methods["attach"].invoke(None, context, self.events, holder)
                self.chart = holder
            except Exception as e:
                _log("stats chart: %s" % e)
        if self.chart is None:
            note = self.label(14, "textSecondary")
            note.setText(tr("График не загрузился."))
            holder.addView(note)
        self.body.addView(holder, Params(-1, _dp(CHART_H)))
        self.below = LinearLayout(context)
        self.below.setOrientation(1)
        self.views, self.order, self.pending, self.put_at = {}, [], [], None
        self.moving, self.sliding = False, True
        self.icon = None
        self.row_methods = methods_of("sculpt.StatsRows")
        self.below.setLayoutTransition(self.transitions())
        self.body.addView(self.below, Params(-1, -2))

        weekdays, months, _ = locale_names()
        self.call("names", jarray(jclass("java.lang.String"))(weekdays),
                  jarray(jclass("java.lang.String"))([m.rstrip(".") for m in months]),
                  tr("ч"), tr("мин"), tr("сек"))
        self.colors_changed()
        self.send_data()
        self.call("show", jlong(self.view_range[0]), jlong(self.view_range[1]), False)
        self.range_label.setText(range_name(*self.view_range))
        self.kept = len(self.keep)  # the listeners beyond this are the rows' below, which come and go
        if self.store.strip is not None:
            # a frame later than the page itself (30 ms of work); with nothing added up yet the rows come with the
            # chart's data (send_data)
            run_on_ui_thread(lambda: self.events.screen is not None and not self.order
                             and self.guarded(self.fill_below), 1)
        if not self.store.cleaned:
            run_on_work(self.clean_skips)

    # -- the chart

    def shift_range(self, direction):
        """Step the chart backward or forward by one calendar week (aligned to Monday)."""
        start, end = self.view_range
        span = max(DAY, end - start)
        if span >= 6 * DAY and span <= 8 * DAY:
            first = datetime.date.fromtimestamp(start)
            weeks = direction if direction > 0 or first.weekday() == 0 else 0  # from the middle of a week: its start first
            monday = first - datetime.timedelta(days=first.weekday()) + datetime.timedelta(days=7 * weeks)
            new_start = midnight(monday)
            new_end = midnight(monday + datetime.timedelta(days=7))
        else:
            new_start = start + direction * span
            new_end = end + direction * span
        today = datetime.date.today()
        max_end = midnight(today - datetime.timedelta(days=today.weekday()) + datetime.timedelta(days=7))
        if new_end > max_end and direction > 0:
            return
        self.picked = None
        self.view_range = (new_start, new_end)
        self.call("show", jlong(new_start), jlong(new_end), True)
        self.range_label.setText(range_name(new_start, new_end))
        self.range_label.setContentDescription(range_name(new_start, new_end))
        self.played_all = False
        self.fill_below()

    def clean_skips(self):
        version = self.store.version
        try:
            self.store.clean_skips()
        except Exception as e:
            _log("stats: cleaning old skips: %s" % e)
        if self.store.version != version:
            on_ui(lambda: self.guarded(self.refresh_all))

    def refresh_all(self):
        """After songs left the statistics: the chart's data and months again, the rows for what is in sight."""
        if self.events.screen is None:
            return
        self.send_data()
        for name in list(self.store.months):
            self.call("forget", jint(int(name.replace("-", ""))))
        self.fill_below(now=True)

    # -- sources: a panel from the right with where the music came from

    def source_name(self, source):
        """(name, kind) of a source: a chat or channel by its title, a folder by its name."""
        if source.startswith("tg:"):
            try:
                dialog = int(source[3:])
                account = jclass("org.telegram.messenger.UserConfig").selectedAccount
                controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
                if dialog < 0:
                    chat = controller.getChat(jclass("java.lang.Long")(-dialog))
                    if chat is not None:
                        channel = jclass("org.telegram.messenger.ChatObject").isChannelAndNotMegaGroup(chat)
                        return str(chat.title), tr("Канал") if channel else tr("Группа")
                else:
                    if dialog == jclass("org.telegram.messenger.UserConfig").getInstance(account).getClientUserId():
                        return tr("Избранное"), tr("Чат")
                    user = controller.getUser(jclass("java.lang.Long")(dialog))
                    if user is not None:
                        return str(jclass("org.telegram.messenger.UserObject").getUserName(user)), tr("Чат")
            except Exception as e:
                _log("stats: source name %s: %s" % (source, e))
            return tr("Чат") + " " + source[3:], tr("Чат")
        folder = source[4:]
        return os.path.basename(folder.rstrip("/")) or folder or "/", tr("Папка")

    def open_sources(self):
        if self.drawer is not None:
            return
        owner = self.owner
        context = owner.context
        FrameLayout = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        LinearLayout = jclass("android.widget.LinearLayout")
        holder = FrameLayout(context)
        shade = jclass("android.view.View")(context)
        shade.setBackgroundColor(_signed(0x66000000))
        shade.setAlpha(0.0)
        self.click(shade, self.close_sources)
        holder.addView(shade, Params(-1, -1))
        width = min(_dp(340), int(self.view.getWidth() * 0.86) or _dp(320))
        panel = LinearLayout(context)
        panel.setOrientation(1)
        panel.setTag(DRAG_TAG)  # its sideways touches are its own: the player does not page the tabs with them
        panel.setClickable(True)  # a tap on its empty places stays in it
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        is_m3e = getattr(self.look, "key", None) == "m3e"
        if is_m3e:
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            plate.setStroke(0, 0)
            plate.setColor(int(pal["surface_high"]))
            r = float(_dp(28))
        else:
            plate.setColor(owner.color("background"))
            r = float(shaped(_dp(24)))
        plate.setCornerRadii(jarray(jfloat)([r, r, 0.0, 0.0, 0.0, 0.0, r, r]))
        panel.setBackground(plate)
        panel.setElevation(float(_dp(12)))
        top = LinearLayout(context)
        top.setOrientation(0)
        top.setGravity(16)
        top.setPadding(_dp(20), _dp(14), _dp(8), _dp(4))
        title = self.label(20, "text", True)
        title.setText(tr("Источники"))
        top.addView(title, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        top.addView(self.icon_button(("ic_close_white", "msg_close", "ic_ab_back"), tr("Закрыть"), self.close_sources),
                    owner.params(40, 40))
        panel.addView(top)
        scroll = jclass("android.widget.ScrollView")(context)
        scroll.setVerticalScrollBarEnabled(False)
        self.sources_list = LinearLayout(context)
        self.sources_list.setOrientation(1)
        self.sources_list.setPadding(_dp(20), 0, _dp(16), _dp(120))
        scroll.addView(self.sources_list)
        panel.addView(scroll, jclass("android.widget.LinearLayout$LayoutParams")(-1, 0, 1.0))
        at = Params(width, -1)
        at.gravity = 5  # end
        holder.addView(panel, at)
        self.view.addView(holder, Params(-1, -1))
        self.drawer = (holder, shade, panel, width)
        self.fill_sources()
        panel.setTranslationX(float(width))
        shade.animate().alpha(1.0).setDuration(240).start()
        panel.animate().translationX(0.0).setDuration(300) \
            .setInterpolator(jclass("android.view.animation.DecelerateInterpolator")(2.0)).withLayer().start()

    def close_sources(self):
        if self.drawer is None:
            return
        holder, shade, panel, width = self.drawer
        self.drawer = None
        shade.animate().alpha(0.0).setDuration(200).start()
        panel.animate().translationX(float(width)).setDuration(220) \
            .setInterpolator(jclass("android.view.animation.AccelerateInterpolator")(1.5)).withLayer().start()
        run_on_ui_thread(lambda: self.view.removeView(holder), 240)

    def back_pressed(self):
        """Back closes the panel first."""
        if self.drawer is not None:
            self.close_sources()
            return True
        return False

    def fill_sources(self):
        listing = self.sources_list
        listing.removeAllViews()
        hint = self.label(13, "textSecondary")
        hint.setSingleLine(False)
        hint.setText(tr("Откуда шла музыка. Нажми на источник, чтобы убрать его песни из статистики."))
        hint.setPadding(0, 0, 0, _dp(8))
        listing.addView(hint)
        sources = self.store.sources()
        if not sources:
            empty = self.label(14, "textSecondary")
            empty.setText(tr("Пока пусто."))
            listing.addView(empty)
        unknown = []
        for source, (seconds, count) in sources.items():
            name, kind = self.source_name(source)
            if source.startswith("tg:") and name == tr("Чат") + " " + source[3:]:
                unknown.append(source)
            row = self.source_row(name, "%s · %s" % (kind, songs_label(count)), duration_text(seconds))
            self.click(row, self.ask_remove, source, name, seconds, count)
            listing.addView(row)
        blocked = sorted(self.store.blocked)
        if blocked:
            head = self.label(16, "text", True)
            head.setText(tr("Не считать"))
            head.setPadding(0, _dp(20), 0, _dp(4))
            listing.addView(head)
            for source in blocked:
                name, kind = self.source_name(source)
                row = self.source_row(name, "%s · %s" % (kind, tr("больше не считается")), "")
                self.click(row, self.ask_unblock, source, name)
                listing.addView(row)
        if unknown:
            self.look_up_sources(unknown)

    def look_up_sources(self, sources):
        """Chats the app has on disk but not in memory (not opened since it started): read them from its database,
        off the UI thread, then the panel shows their names. Once per source."""
        looked = getattr(self, "sources_looked", None)
        if looked is None:
            looked = self.sources_looked = set()
        wanted = [s for s in sources if s not in looked]
        if not wanted:
            return
        looked.update(wanted)

        def work():
            found = False
            try:
                account = jclass("org.telegram.messenger.UserConfig").selectedAccount
                storage = jclass("org.telegram.messenger.MessagesStorage").getInstance(account)
                controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
                for source in wanted:
                    dialog = int(source[3:])
                    if dialog < 0:
                        chat = storage.getChatSync(-dialog)
                        if chat is not None:
                            controller.putChat(chat, True)
                            found = True
                    else:
                        user = storage.getUserSync(dialog)
                        if user is not None:
                            controller.putUser(user, True)
                            found = True
            except Exception as e:
                _log("stats: source names: %s" % e)
            if found:
                run_on_ui_thread(lambda: self.drawer is not None and self.fill_sources())

        run_on_work(work)

    def source_row(self, name, line, value):
        owner = self.owner
        is_m3e = getattr(self.look, "key", None) == "m3e"
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = LinearLayout(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        if is_m3e:
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            row.setPadding(_dp(14), _dp(10), _dp(14), _dp(10))
            bg = jclass("android.graphics.drawable.GradientDrawable")()
            bg.setShape(0)
            bg.setStroke(0, 0)
            bg.setCornerRadius(float(_dp(16)))
            bg.setColor(int(pal["surface_mid"]))
            row.setBackground(bg)
            rlp = Params(-1, -2)
            rlp.bottomMargin = _dp(6)
            row.setLayoutParams(rlp)
        else:
            row.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
            row.setBackground(owner.selector(_dp(12)))
        texts = LinearLayout(owner.context)
        texts.setOrientation(1)
        top = self.label(15, "text")
        top.setText(name)
        texts.addView(top)
        under = self.label(13, "textSecondary")
        under.setText(line)
        texts.addView(under)
        row.addView(texts, Params(0, -2, 1.0))
        if value:
            amount = self.label(13, "textSecondary")
            amount.setText(value)
            row.addView(amount)
        return row

    def ask_remove(self, source, name, seconds, count):
        from .sheets import Sheet
        sheet = Sheet(self.owner.context, self.owner)
        sheet.icon(("msg_delete",), danger=True)
        sheet.title(tr("Убрать «%s» из статистики?") % name)
        sheet.text(tr("%s и %s этого источника пропадут из всех дней. Вернуть их будет нельзя.")
                   % (songs_label(count), duration_text(seconds)))
        sheet.button(tr("Убрать"), lambda: self.remove_source(source, False), kind="danger")
        sheet.button(tr("Убрать и больше не считать"), lambda: self.remove_source(source, True), kind="danger")
        sheet.button(tr("Отмена"), None, kind="tonal")
        sheet.show()

    def remove_source(self, source, block):
        def work():
            try:
                self.store.remove_source(source, block)
            except Exception as e:
                self.owner.plugin.report("stats", e)

            def done():
                if self.events.screen is None:
                    return
                self.refresh_all()
                if self.drawer is not None:
                    self.fill_sources()
            on_ui(lambda: self.guarded(done))
        run_on_work(work)

    def ask_unblock(self, source, name):
        from .sheets import confirm

        def unblock():
            self.store.unblock(source)
            if self.drawer is not None:
                self.fill_sources()
        confirm(self.owner.context, tr("Снова считать «%s»?") % name, tr("Его новые песни снова попадут в статистику."),
                tr("Считать"), lambda: self.guarded(unblock), owner=self.owner)

    def call(self, name, *args):
        if self.chart is not None and name in self.methods:
            self.methods[name].invoke(None, self.chart, *args)

    def dispose(self):
        self.generation += 1
        self.events.screen = None
        try:
            self.owner.plugin.music.covers.listeners.remove(self.cover_came)
        except ValueError:
            pass
        self.waiting = {}
        super().dispose()

    def colors_changed(self):
        owner = self.owner
        self.call("colors", jint(_signed(owner.color("text"))), jint(_signed(owner.color("textSecondary"))),
                  jint(_signed(owner.color("background"))), jint(_signed(owner.color("accent"))))
        if self.row_methods:
            self.palette()
            self.row_methods["recolor"].invoke(None, self.below)

    def send_data(self):
        """The chart's data (strip_data), added up on the work thread; what was added up before is shown meanwhile."""
        store = self.store
        self.sent_version = store.version
        kept = store.strip
        if kept is not None and kept[1] == datetime.date.today():
            self.give_data(kept[2])
            if kept[0] == store.version:
                return

        def work():
            try:
                data = strip_data(store)
            except Exception as e:
                self.owner.plugin.report("stats", e)
                data = None  # no strip, but the rows still come

            def give():
                if self.events.screen is None:
                    return
                if data is not None:
                    self.give_data(data)
                if not self.order:
                    self.guarded(self.fill_below)
            on_ui(give)
        run_on_work(work)

    def give_data(self, data):
        units, songs = data
        for kind, arrays in enumerate(units):
            self.call("units", jint(kind), *arrays)
        self.call("songs", *songs)

    def send_month(self, key):
        """A month's stretches (key = year * 100 + month), read on the work thread."""
        name = "%04d-%02d" % (key // 100, key % 100)
        store = self.store

        def work():
            with store.lock:
                stretches = sorted((list(s) for s in store.month(name)), key=lambda s: s[0])

            def give():
                if self.events.screen is None:
                    return
                self.call("stretches", jint(key), jarray(jlong)([int(s[0]) for s in stretches]),
                          jarray(jfloat)([float(s[1]) for s in stretches]), jarray(jint)([int(s[2]) for s in stretches]))
            on_ui(give)
        run_on_work(work)

    def event(self, what, arg, text):
        if self.store.version != self.sent_version and not (what == VIEW and arg):
            # (not under a finger that moves the strip: every day, week and month is added up again)
            # music played since the data was sent: send it again, and this month's stretches when seen
            self.send_data()
            self.call("forget", jint(int(time.strftime("%Y%m"))))
        if what == NEED:
            self.send_month(arg)
        elif what == VIEW and text:
            self.moving = bool(arg)
            start, end = (int(p) for p in text.split())
            if (start, end) == self.view_range:
                return  # told while the strip moved, and it came to rest on the same
            self.view_range = (start, end)
            self.range_label.setText(range_name(start, end))
            self.range_label.setContentDescription(range_name(start, end))
            if self.picked is None:
                self.played_all = False
                self.fill_below()
        elif what == SELECT:
            self.moving = False
            if text:
                parts = text.split()
                self.picked = (parts[0], int(parts[1]), int(parts[2])) + ((int(parts[3]),) if len(parts) > 3 else ())
            else:
                self.picked = None
            self.played_all = False
            self.fill_below()

    # -- under the chart: rows by key, so what stays stays. When the strip moves or another piece is picked, rows
    # gone from it sink a little, tilt and fade; new ones come up into their place the same way, one a frame or two
    # apart; the rest slide to their new places (a LayoutTransition), only their numbers changing.

    FEW = 6  # more rows than this coming and going at once do not slide the others: all of them moved every frame
    HEAD = 12  # the rows on the screen: while the strip moves only they follow it, the rest when it comes to rest
    BATCH_SECONDS = 0.007  # rows are built for this long in one frame, then the next ones wait for the next

    def transitions(self):
        """The rows' leaving and sliding, run by Android on its own. They come by themselves (StatsRows.arrive)."""
        LayoutTransition = jclass("android.animation.LayoutTransition")
        ObjectAnimator = jclass("android.animation.ObjectAnimator")
        Holder = jclass("android.animation.PropertyValuesHolder")
        down = float(_dp(10))
        moves = LayoutTransition()
        moves.setAnimateParentHierarchy(False)  # the list's own rows only: never the player around it
        going = ObjectAnimator.ofPropertyValuesHolder(None, jarray(Holder)([
            Holder.ofFloat("alpha", jarray(jfloat)([1.0, 0.0])),
            Holder.ofFloat("translationY", jarray(jfloat)([0.0, down]))]))
        moves.setAnimator(LayoutTransition.DISAPPEARING, going)
        moves.setDuration(LayoutTransition.DISAPPEARING, 140)
        moves.setInterpolator(LayoutTransition.DISAPPEARING, jclass("android.view.animation.AccelerateInterpolator")(1.3))
        moves.setStartDelay(LayoutTransition.CHANGE_DISAPPEARING, 40)
        moves.setDuration(LayoutTransition.CHANGE_APPEARING, 200)
        moves.setDuration(LayoutTransition.CHANGE_DISAPPEARING, 200)
        moves.disableTransitionType(LayoutTransition.APPEARING)
        return moves

    def fill_below(self, now=False):
        """The rows for what is picked or in sight now: told often while the strip moves."""
        self.generation += 1
        old = self.order
        steps = self.plan_below()
        if self.moving and old:
            steps = steps[:self.HEAD]
            head = {step[0] for step in steps}
            steps += [(key, None, None) for key in old[self.HEAD:] if key not in head]  # below the screen: as they are
        wanted = [key for key, build, refresh in steps]
        place = {key: i for i, key in enumerate(wanted)}
        # what stays where it was among the others: the longest run of old rows still in the same order
        staying = longest_run([place[key] for key in old if key in place])
        stay = {wanted[i] for i in staying}
        gone = [key for key in old if key not in stay]
        new = [(i, key, build) for i, (key, build, refresh) in enumerate(steps) if key not in stay and build is not None]
        self.slides(not self.moving and len(gone) + len(new) <= self.FEW)
        for key in gone:
            view = self.views.pop(key, None)
            if view is not None:
                self.below.removeView(view)
        self.order = [key for key in old if key in stay]
        for key, build, refresh in steps:
            if key in stay and refresh is not None:
                try:
                    refresh(self.views[key])
                except Exception as e:
                    _log("stats: row %r: %s" % (key, e))
        if gone and not self.moving:
            run_on_ui_thread(lambda: self.guarded(self.prune), 400)  # a row that leaves is attached until it is out
        self.pending = [(key, build, wanted[:i]) for i, key, build in new]
        self.come = 0
        self.feed(self.generation)

    def slides(self, on):
        """A few rows coming or going: they fade out, and the others slide to their places. Many, or the strip moving:
        they are simply there."""
        if on == self.sliding:
            return
        self.sliding = on
        moves = self.below.getLayoutTransition()
        for kind in (0, 1, 3):  # CHANGE_APPEARING, CHANGE_DISAPPEARING, DISAPPEARING
            if on:
                moves.enableTransitionType(kind)
            else:
                moves.disableTransitionType(kind)

    def prune(self):
        """Rows gone keep no listener here: their entries go."""
        self.keep[self.kept:] = [k for k in self.keep[self.kept:] if k[0].isAttachedToWindow()]

    def live(self, generation):
        return generation == self.generation and self.events.screen is not None

    def feed(self, generation):
        """The new rows, as many as a frame has room for; the rest in the next ones."""
        if not self.live(generation):
            return
        began = time.monotonic()
        while self.pending:
            key, build, before = self.pending.pop(0)
            index = 0
            for previous in reversed(before):
                if previous in self.views:
                    index = self.order.index(previous) + 1
                    break
            self.put_at = index
            try:
                view = build()
            except Exception as e:
                self.owner.plugin.report("stats", e)
                view = None
            finally:
                self.put_at = None
            if view is not None:
                self.views[key] = view
                self.order.insert(index, key)
                if index < self.HEAD and not self.moving:
                    self.row_methods["arrive"].invoke(None, view, JInteger(min(self.come, 8)))
                    self.come += 1
            if time.monotonic() - began > self.BATCH_SECONDS:
                break
        if self.pending:
            run_on_ui_thread(lambda: self.feed(generation), 1)

    def row(self, kind, *args):
        """A row built by sculpt.StatsRows (Java: a row built in Python cost a frame), where feed() wants it."""
        index = -1 if self.put_at is None else self.put_at
        return self.row_methods[kind].invoke(None, self.below, JInteger(index), *args)

    def plan_below(self):
        """The rows for what is picked, or with nothing picked for what is in sight: (key, build, refresh) each, the
        key telling a row that stays from one that comes, refresh (or None) giving a staying row its new numbers."""
        store = self.store
        picked = self.picked
        song = None
        if picked is None:
            start, end = self.view_range
        elif picked[0] == "song":
            song = picked[3]
            day = datetime.date.fromtimestamp(picked[1])
            start, end = midnight(day), midnight(day + datetime.timedelta(days=1))
        else:
            start, end = picked[1], picked[2]
        first = datetime.date.fromtimestamp(start)
        last = datetime.date.fromtimestamp(end - 1)
        keys = [(first + datetime.timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
        whole = start == midnight(first) and end == midnight(last + datetime.timedelta(days=1))
        if end - start < DAY - 60 or (not whole and end - start <= 36 * 3600):
            # less than a day, or a day or so not on midnights (the strip on its way): what played in it, by stretches
            seconds, plays = {}, {}
            for begin, length, number in store.stretches(start, end):
                overlap = min(end, begin + length) - max(start, begin)
                if overlap > 0:
                    seconds[number] = seconds.get(number, 0.0) + overlap
            plays = store.plays_within(seconds, keys)
        else:
            seconds, plays = store.summary(keys)
        seconds, plays = store.merged(seconds, plays)
        total = sum(seconds.values())
        steps = []

        if song is not None:
            title, artist, path = store.songs[song][1:4]
            when = "%s–%s" % (_format("H:mm", picked[1]), _format("H:mm", picked[2]))
            steps.append((("picked", picked[1], song), lambda: self.song_line(
                title or tr("Без названия"), artist, path, 0, picked[2] - picked[1], when), None))
        if not total:
            text = (tr("Пока тишина: статистика копится, пока играет музыка.") if not store.days
                    else tr("В это время музыка не играла."))
            steps.append((("summary",), lambda: self.summary_line(text), lambda view: view.setText(text)))
            return steps
        # BroNik 2026-12-15, variant A: the plays first and big, the songs and the time beside them
        heard = sum(plays.values())
        # Count distinct songs with at least one completed play when plays > 0 so songs never exceed plays (B37).
        songs_count = len([n for n, c in plays.items() if c > 0]) if heard else len(seconds)
        tiles = (str(heard), plural(heard, tr("прослушивание"), tr("прослушивания"), tr("прослушиваний")),
                 str(songs_count), plural(songs_count, tr("песня"), tr("песни"), tr("песен")),
                 duration_text(total), tr("музыки"))
        steps.append((("tiles",), lambda: self.row("tiles", *tiles),
                       lambda view: self.row_methods["setTiles"].invoke(None, view, *tiles)))

        steps.append((("h", "songs"), lambda: self.section(tr("Песни")), None))
        # what the songs are sorted by (BroNik 2026-12-15): plays as before, the time, or the newest first
        mode = self.sort_mode()
        steps.append((("sort", mode), self.sort_row, None))
        if mode == SORT_TIME:
            ranked = sorted(seconds.items(), key=lambda kv: -kv[1])
        elif mode == SORT_NEW:
            first = {n: store.first_heard(n) or "" for n in seconds}
            ranked = sorted(seconds.items(), key=lambda kv: (first[kv[0]], kv[1]), reverse=True)
        else:
            ranked = sorted(seconds.items(), key=lambda kv: (-plays.get(kv[0], 0), -kv[1]))
        for number, amount in ranked[:TOP_SONGS]:
            title, artist, path = store.songs[number][1:4]
            count = plays.get(number, 0)
            steps.append((("s", mode, number, bool(count) or mode == SORT_TIME),
                          lambda n=number, t=title, a=artist, p=path, c=count, s=amount, m=mode: self.ranked_line(
                              n, t or tr("Без названия"), a, p, c, s, m),
                          lambda view, n=number, a=artist, s=amount, c=count, m=mode: self.ranked_again(
                              view, n, a, c, s, m)))
        if self.moving and len(steps) >= self.HEAD:
            return steps  # the rest is below the screen: when the strip comes to rest
        if end - start <= 36 * 3600:
            # a day or less: what played when, under the songs (BroNik 2026-12-15: first how often, then when)
            steps += self.played(store.stretches(start, end), picked[1] if song is not None else None)
        heard_by = store.per_artist(plays)
        timed_by = store.per_artist(seconds)
        artists = sorted(timed_by, key=lambda n: (-heard_by.get(n, 0), -timed_by[n]))[:TOP_ARTISTS]
        if artists:
            amounts = [str(int(heard_by[n])) if heard_by.get(n) else duration_text(timed_by[n]) for n in artists]
            steps.append((("h", "artists"), lambda: self.section(tr("Исполнители")), None))
            steps.append((("a", tuple(artists), tuple(amounts)), lambda names=artists, values=amounts: self.row(
                "chips", jarray(jclass("java.lang.String"))(names), jarray(jclass("java.lang.String"))(values)), None))
        first_days = {n: store.first_heard(n) for n in seconds}
        fresh = [n for n in seconds if first_days[n] and keys[0] <= first_days[n] <= keys[-1]]
        if fresh and len(fresh) < len(seconds):  # all new: the songs above say it already
            steps.append((("h", "new"), lambda: self.section(tr("Новое")), None))
            for number in sorted(fresh, key=lambda n: -seconds[n])[:NEW_SONGS]:
                title, artist, path = store.songs[number][1:4]
                since = _format("d MMM", midnight(datetime.date.fromisoformat(first_days[number])))
                steps.append((("n", number), lambda t=title, a=artist, p=path, s=seconds[number], w=since:
                              self.song_line(t or tr("Без названия"), a, p, 0, s, w), None))
        return steps

    def summary_line(self, text):
        return self.row("note", text, False)

    def played(self, stretches, chosen):
        """What played when, in order; a tap plays them from that song on."""
        if not stretches:
            return []
        store = self.store
        tracks = []
        index_of = []
        by_path = self.owner.plugin.music.by_path
        for start, seconds, number in stretches:
            track = by_path.get(store.songs[number][3]) if store.songs[number][3] else None
            index_of.append(len(tracks) if track is not None else None)
            if track is not None:
                tracks.append(track)
        steps = [(("h", "played"), lambda: self.section(tr("Что играло")), None)]
        shown = stretches if self.played_all else stretches[:PLAYED_ROWS]

        def row(position, start, seconds, number):
            title, artist, path = store.songs[number][1:4]
            at = index_of[position]
            view = self.song_line(title or tr("Без названия"), artist, path, 0, seconds, _format("H:mm", start), small=True,
                                  chosen=chosen is not None and start == chosen, pressable=at is not None)
            if at is not None:
                self.click(view, self.play_from, tracks, at)
            return view

        for position, (start, seconds, number) in enumerate(shown):
            steps.append((("p", start, number, chosen is not None and start == chosen),
                          lambda p=position, s=start, l=seconds, n=number: row(p, s, l, n),
                          lambda view, l=seconds: self.set_amount(view, duration_text(l))))
        if len(stretches) > len(shown):
            more_text = tr("Показать все (%d)") % len(stretches)

            def more():
                view = self.row("note", more_text, True)
                self.click(view, self.show_all_played)
                return view
            steps.append((("more",), more, lambda view: view.setText(more_text)))
        return steps

    def show_all_played(self):
        self.played_all = True
        self.fill_below()

    def play_from(self, tracks, index):
        self.owner.play(tracks, index, self.range_label.getText().toString())

    def section(self, text):
        return self.row("section", text)

    def line(self, name, value):
        return self.row("line", name, value)

    def cover_came(self, path):
        """On the covers' thread: a cover found later (online) goes to the rows that wait for it."""
        views = self.waiting.pop(path, None)
        if views:
            for view in views:
                self.load_cover(view, path, again=False)

    def load_cover(self, view, path, again=True):
        """The cover read and scaled on the work thread; it fades in over the placeholder once there. A song without
        one waits for the search online (cover_came)."""
        covers = self.owner.plugin.music.covers
        if again and bool(self.row_methods["kept"].invoke(None, view, path)):
            return
        context = self.owner.context

        def work():
            if self.events.screen is None or view.getParent() is None:
                return  # the strip has moved on while other covers were read
            try:
                covers.ensure(path)  # a cover not read since the start is read now, here
                known, jpg = covers.cached(path)
                bitmap = self.row_methods["read"].invoke(None, context, path, jpg) if jpg else None
            except Exception as e:
                _log("stats: cover: %s" % e)
                bitmap = None
            if bitmap is None:
                if again and self.events.screen is not None:
                    self.waiting.setdefault(path, []).append(view)
                return

            def show():
                if self.events.screen is None or view.getParent() is None:
                    return  # its row left before the cover came
                self.row_methods["cover"].invoke(None, view, bitmap)
            on_ui(show)
        run_on_work(work)

    def song_line(self, title, artist, path, count, seconds, note="", small=False, chosen=False, pressable=False):
        """A song: its cover, its names, how many times it was heard to the end on a pill, and its time (or a note:
        when it played)."""
        when = note if (small and note) else None
        amount = duration_text(seconds) if (small or not note) else note
        row = self.row("song", when, title, artist or "", times_text(count) if count > 0 else None, amount,
                       JBoolean(small), JBoolean(chosen), JBoolean(pressable))
        self.cover_for(row, title, artist, path)
        return row

    def cover_for(self, row, title, artist, path):
        music = self.owner.plugin.music
        if path and (path in music.by_path or not music.loaded):
            self.load_cover(row, path)
        elif artist and title != tr("Без названия"):
            self.load_cover(row, web_name(title, artist))  # a chat's song, or a file gone: its cover online

    def sort_mode(self):
        mode = self.owner.plugin.get_setting(SORT_KEY, SORT_PLAYS)
        return mode if mode in (SORT_PLAYS, SORT_TIME, SORT_NEW) else SORT_PLAYS

    def sort_row(self):
        modes = (SORT_PLAYS, SORT_TIME, SORT_NEW)
        names = [tr("Чаще"), tr("Дольше"), tr("Новые")]
        row = self.row("filters", jarray(jclass("java.lang.String"))(names), jint(modes.index(self.sort_mode())))
        for i, mode in enumerate(modes):
            self.click(row.getChildAt(i), self.sort_by, mode)
        return row

    def sort_by(self, mode):
        if mode == self.sort_mode():
            return
        self.owner.plugin.set_setting(SORT_KEY, mode)
        self.fill_below()

    @staticmethod
    def ranked_text(artist, seconds, count=0, mode=None):
        """The line under a song's title: the author and whatever the big number does not say already."""
        if mode == SORT_TIME:
            other = times_text(count) if count else tr("не дослушана")
        else:
            other = duration_text(seconds)
        return " · ".join(part for part in (artist, other) if part)

    def ranked_line(self, number, title, artist, path, count, seconds, mode=None):
        """A song of the most heard: big on the right how many times it was heard to the end (variant A), or with the
        time sort its minutes (hours:minutes past an hour); a tap opens its card."""
        big, word = self.ranked_count(count, seconds, mode)
        row = self.row("ranked", title, self.ranked_text(artist, seconds, count, mode), big, word)
        self.cover_for(row, title, artist, path)
        self.numbers[number] = (count, seconds)  # what its card says: ranked_again gives newer ones
        self.click(row, lambda: self.song_card(number, *self.numbers[number]))
        return row

    @staticmethod
    def ranked_count(count, seconds, mode):
        if mode == SORT_TIME:
            minutes = int(seconds // 60)
            return (("%d:%02d" % (minutes // 60, minutes % 60), tr("ч")) if minutes >= 60
                    else (str(max(1, minutes)), tr("мин")))
        return (str(count) if count > 0 else None), plays_word(count)

    def ranked_again(self, row, number, artist, count, seconds, mode):
        """The same song with the numbers of another stretch of time; its card gets them too."""
        self.row_methods["setRanked"].invoke(None, row, self.ranked_text(artist, seconds, count, mode),
                                             *self.ranked_count(count, seconds, mode))
        self.numbers[number] = (count, seconds)

    def song_card(self, number, count, seconds):
        """All about one song (BroNik 2026-12-15, variant C): a polaroid alone over the blur, leaning under the finger
        (sculpt.Tilt). A small cover and the names, then big how many times it was heard, then its days: first, last,
        the best one, the time of day it plays most, this stretch's share. Under it, apart, a pill to share it as a
        picture and one to play it."""
        from .sheets import Sheet, pressable, rounded, with_alpha
        store = self.store
        title, artist, path = store.songs[number][1:4]
        title = title or tr("Без названия")
        info = store.song_details(number)
        plays, heard, days = info["plays"], info["seconds"], info["days"]
        owner = self.owner
        sheet = Sheet(owner.context, owner=owner, center=True, bare=True)
        context = owner.context
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        Ellipsize = jclass("android.text.TextUtils$TruncateAt").END
        # the card in the cover's own color (BroNik 2026-12-15): a dark cover makes a dark card, and the words are
        # light or dark by what is under them
        music = owner.plugin.music
        lookup = path if path and (path in music.by_path or not music.loaded) else (
            web_name(title, artist) if artist else None)
        picture = None  # the cover when it is on the phone already: the card takes its colors from it
        try:
            jpg = music.covers.cached(lookup)[1] if lookup else None
            if jpg and os.path.isfile(jpg):
                picture = jclass("android.graphics.BitmapFactory").decodeFile(jpg)
        except Exception as e:
            _log("stats: card cover: %s" % e)
        base = _signed(store.color(number) or sheet.colors.accent)
        colors = cover_colors(picture) if picture is not None else None
        if not colors:
            colors = {"stops": [base, ColorUtils.blendARGB(base, _signed(0xff000000), 0.35)], "glows": []}
        stops = colors["stops"]
        middle = stops[0]
        for i, stop in enumerate(stops[1:]):
            middle = ColorUtils.blendARGB(middle, stop, 1.0 / (i + 2))
        middle = _alpha_of(middle, 255)  # contrast is only counted on an opaque color
        # behind the card in the shared picture: its own colors, deeper
        backdrop = (_alpha_of(ColorUtils.blendARGB(stops[0], _signed(0xff000000), 0.55), 255),
                    _alpha_of(ColorUtils.blendARGB(stops[-1], _signed(0xff000000), 0.7), 255))
        # dark words where they stand out more than white ones (a mid blue read badly in white)
        light = ColorUtils.calculateContrast(_signed(0xff1e1a1c), middle) > ColorUtils.calculateContrast(
            _signed(0xffffffff), middle)
        ink = _signed(0xff1e1a1c) if light else _signed(0xffffffff)
        # quieter, but opaque: through see-through letters the metal's streaks lay over them (BroNik 2026-12-20)
        muted = _alpha_of(ColorUtils.blendARGB(middle, ink, 0.8 if light else 0.87), 255)
        hsl = jarray(jfloat)([0.0, 0.0, 0.0])
        ColorUtils.colorToHSL(middle, hsl)
        if hsl[1] < 0.12:
            accent = ink  # a grey cover: no hue to lean on
        else:
            accent = ColorUtils.HSLToColor(jarray(jfloat)([hsl[0], min(1.0, hsl[1] + 0.25), 0.28 if light else 0.82]))
        def words(size, color, text, bold=False):
            view = sheet.label(size, color, bold=bold)
            view.setText(text)
            return view

        card = LinearLayout(context)
        card.setOrientation(1)
        card.setPadding(_dp(22), _dp(22), _dp(22), _dp(18))
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
        card.setBackground(card_material(context, stops, colors["glows"]))
        card.setElevation(float(_dp(14)))
        card.setRotation(-1.5)  # laid down by hand

        head = LinearLayout(context)
        head.setOrientation(0)
        head.setGravity(16)
        ImageView = jclass("android.widget.ImageView")
        cover = ImageView(context)
        cover.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_CROP)
        cover.setBackground(rounded(with_alpha(accent, 40), _dp(8)))
        cover.setClipToOutline(True)
        head.addView(cover, Params(_dp(96), _dp(96)))
        names = LinearLayout(context)
        names.setOrientation(1)
        name = words(21, ink, title, bold=True)
        name.setMaxLines(3)
        name.setEllipsize(Ellipsize)
        names.addView(name)
        if artist:
            who = words(15, muted, artist)
            who.setMaxLines(2)
            who.setEllipsize(Ellipsize)
            names.addView(who)
        at = Params(0, -2, 1.0)
        at.leftMargin = _dp(14)
        head.addView(names, at)
        card.addView(head, Params(-1, -2))

        def dashes(top):
            line = jclass("android.view.View")(context)
            drawn = jclass("android.graphics.drawable.GradientDrawable")()
            drawn.setShape(2)  # LINE
            drawn.setStroke(_dp(1), with_alpha(muted, 110), float(_dp(4)), float(_dp(4)))
            # drawn by the GPU at the card's own turn: a software layer was a picture of the dashes, resampled
            # every frame as the card turned, and they shimmered (BroNik 2026-12-15)
            line.setBackground(drawn)
            place = Params(-1, _dp(3))
            place.topMargin = _dp(top)
            card.addView(line, place)

        dashes(16)
        big = LinearLayout(context)
        big.setOrientation(0)
        big.setGravity(80)
        number_view = words(58, accent, str(plays), bold=True)
        number_view.setIncludeFontPadding(False)
        big.addView(number_view)
        rest = words(15, muted, "%s · %s · %s" % (plays_word(plays), duration_text(heard),
                                                  plural(len(days), tr("%d день"), tr("%d дня"), tr("%d дней")) % len(days)))
        rest.setPadding(_dp(8), 0, 0, _dp(6))
        big.addView(rest)
        at = Params(-1, -2)
        at.topMargin = _dp(8)
        card.addView(big, at)

        rows = []
        if days:
            rows.append((tr("Впервые"), _format("d MMMM yyyy", midnight(datetime.date.fromisoformat(min(days))))))
            if max(days) != min(days):
                rows.append((tr("Последний раз"), _format("d MMMM yyyy", midnight(datetime.date.fromisoformat(max(days))))))
        best = info.get("best")
        if best is not None and best[1] > 1:
            rows.append((tr("Лучший день"), "%s, %s" % (_format("d MMM", midnight(datetime.date.fromisoformat(best[0]))),
                                                        times_text(best[1]))))
        if info.get("daytime"):
            rows.append((tr("Чаще всего"), info["daytime"]))
        rows.append((tr("В этот период"), "%s, %s" % (times_text(count) if count else tr("не дослушана"),
                                                     duration_text(seconds))))
        dashes(10)
        for label, value in rows:
            row = LinearLayout(context)
            row.setOrientation(0)
            row.addView(words(15, muted, label), Params(0, -2, 1.0))
            row.addView(words(15, ink, value))
            at = Params(-1, -2)
            at.topMargin = _dp(7)
            card.addView(row, at)

        foot = LinearLayout(context)
        foot.setOrientation(0)
        mark = words(11, muted, "SUCCUBUS PLAYER", bold=True)
        mark.setLetterSpacing(0.2)
        foot.addView(mark, Params(0, -2, 1.0))
        foot.addView(words(11, muted, _format("d.MM.yyyy", time.time())))
        at = Params(-1, -2)
        at.topMargin = _dp(18)
        card.addView(foot, at)

        holder = LinearLayout(context)
        holder.setOrientation(1)
        holder.setGravity(1)
        holder.setClipChildren(False)
        holder.setClipToPadding(False)  # the turned card's corner reached into the top padding and was cut flat there
        # room around the card: turned and leaning, its corners reach past its box (they were cut at the sides)
        holder.setPadding(0, _dp(36), 0, _dp(8))
        screen = owner.context.getResources().getDisplayMetrics().widthPixels
        holder.addView(card, Params(min(_dp(380), screen - _dp(72)), -2))
        sculpt_method("sculpt.Tilt", "attachRound").invoke(None, card, JFloat(float(_dp(10))))
        finish = [card_finish(owner.plugin)]
        sculpt_method("sculpt.Tilt", "setFinish").invoke(None, card, JInteger(finish[0]))

        # apart from the card: share it, play it
        actions = LinearLayout(context)
        actions.setOrientation(0)
        actions.setGravity(17)
        tint = sheet.colors.text
        m3e_on = bool(sheet.m3e)

        def pill(icon_names, text, action, hold=None, primary=False):
            from .sheets import drawable
            fg = (sheet.colors.on_primary_container if primary else sheet.colors.on_secondary_container) if m3e_on else tint
            bg = (sheet.colors.primary_container if primary else sheet.colors.secondary_container) if m3e_on else with_alpha(tint, 34)
            view = LinearLayout(context)
            view.setOrientation(0)
            view.setGravity(16)
            view.setPadding(_dp(16), 0, _dp(18) if text else _dp(16), 0)
            icon = ImageView(context)
            picture = drawable(context, icon_names)
            if picture is not None:
                picture.setTint(fg)
                icon.setImageDrawable(picture)
            view.addView(icon, Params(_dp(22), _dp(22)))
            if text:
                label = words(14, fg, text, bold=True)
                label.setPadding(_dp(8), 0, 0, 0)
                view.addView(label)
            pressable(view, bg, _dp(22), with_alpha(fg, 50 if m3e_on else 60))
            sheet.click(view, action)
            if hold is not None:
                from .library_ui import LongClick
                listener = LongClick(lambda _: hold())
                view.setOnLongClickListener(listener)
                # kept alive here, not in sheet.listeners: those are views the sheet unhooks on close
                sheet.holds = getattr(sheet, "holds", []) + [listener]
            place = Params(-2, _dp(44))
            place.leftMargin = place.rightMargin = _dp(5)
            actions.addView(view, place)

        # a tap: to a chat in Telegram itself; held: the Android share sheet, to any app (BroNik 2026-12-15)
        def to_telegram():
            self.share_card(card, title, backdrop, inside=True)  # drawn now, while the card is still there
            sheet.close()

        pill(("msg_share", "share_arrow", "msg_forward"), tr("Поделиться"), to_telegram,
             hold=lambda: self.share_card(card, title, backdrop), primary=True)
        track = owner.plugin.music.by_path.get(path) if path else None
        if track is not None:
            def play():
                sheet.close()
                owner.play([track], 0, title)
            pill(("pip_play_large", "msg_play", "player_new_play"), None, play)
        at = Params(-1, -2)
        at.topMargin = _dp(22)
        holder.addView(actions, at)
        sheet.view(holder, top=0)
        sheet.column.setClipChildren(False)
        sheet.column.setPadding(0, 0, 0, 0)  # the window is the whole screen: the card keeps its own room
        sheet.show()
        set_cover = sculpt_method("sculpt.Tilt", "setCover")
        if picture is not None:
            set_cover.invoke(None, card, cover, picture)
            return
        if lookup is None:
            return

        def work():  # a cover still to be found online: it comes into its place, the colors stay
            try:
                music.covers.ensure(lookup)
                jpg = music.covers.cached(lookup)[1]
                bitmap = jclass("android.graphics.BitmapFactory").decodeFile(jpg) if jpg else None
            except Exception as e:
                _log("stats: card cover: %s" % e)
                return
            if bitmap is not None:
                on_ui(lambda: set_cover.invoke(None, card, cover, bitmap))
        run_on_work(work)

    def share_card(self, card, title, backdrop, inside=False):
        """The card as a picture, flat: inside, to chats picked in Telegram's own picker, sent as a photo once picked;
        else to the Android share sheet. The plugin sends nothing by itself."""
        from .storage import cache_dir
        # flat (the lean is the parent's), round, on a backdrop of the card's own colors
        bitmap = sculpt_method("sculpt.Tilt", "snapshot").invoke(None, card, JInteger(backdrop[0]),
                                                                  JInteger(backdrop[1]))
        if bitmap is None:
            return
        path = os.path.join(cache_dir(), "song_card.png")

        def work():
            try:
                stream = jclass("java.io.FileOutputStream")(path)
                try:
                    bitmap.compress(jclass("android.graphics.Bitmap$CompressFormat").PNG, 100, stream)
                finally:
                    stream.close()
            except Exception as e:
                _log("stats: card picture: %s" % e)
                on_ui(lambda: self.owner.plugin.bulletin(self.owner.player.sheet, "info",
                                                         tr("Не получилось сохранить картинку.")))
                return
            on_ui(lambda: self.send_in_telegram(path) if inside else self.send_picture(path, title))
        run_on_work(work)

    def send_in_telegram(self, path):
        """Telegram's chat picker (the player closes so it shows); the card goes as a photo to the chats picked."""
        from . import send_chat
        plugin = self.owner.plugin

        def chosen(choice):
            try:
                from client_utils import send_photo
                try:
                    takes_account = "account" in inspect.signature(send_photo).parameters
                except Exception:
                    takes_account = False
                for did, topic_msg in choice.targets:
                    extra = {"notify": bool(choice.notify)}
                    if topic_msg is not None:
                        extra["replyToMsg"] = topic_msg
                        extra["replyToTopMsg"] = topic_msg
                    if choice.schedule_date:
                        extra["scheduleDate"] = int(choice.schedule_date)
                    if takes_account:
                        extra["account"] = choice.account
                    send_photo(did, path, choice.text or "", True, **extra)
                send_chat._show_sent_bulletin(choice.account, choice.targets, 1)
            except Exception as e:
                plugin.report("stats card send", e)

        send_chat.pick_chats(plugin, chosen)

    def send_picture(self, path, title):
        context = self.owner.context
        Intent = jclass("android.content.Intent")
        application = jclass("org.telegram.messenger.ApplicationLoader").getApplicationId()
        uri = jclass("androidx.core.content.FileProvider").getUriForFile(
            context, application + ".provider", jclass("java.io.File")(path))
        intent = Intent(Intent.ACTION_SEND)
        intent.setType("image/png")
        intent.putExtra(Intent.EXTRA_STREAM, uri)
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        chooser = Intent.createChooser(intent, title)
        chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(chooser)

    def set_amount(self, row, text):
        self.row_methods["amount"].invoke(None, row, text)

    def palette(self):
        """The rows' colors and shapes, given to StatsRows: at the start and with every new cover."""
        owner = self.owner
        if self.icon is None:
            probe = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(probe, ("files_music", "filter_note", "msg_played"))
            self.icon = probe.getDrawable()
        self.row_methods["palette"].invoke(
            None, self.below, *[JInteger(_signed(owner.color(role))) for role in ("text", "textSecondary", "onTonal", "tonal", "accent")],
            JFloat(float(shaped(_dp(8)))), JFloat(float(shaped(_dp(10)))), JFloat(float(shaped(_dp(10)))), owner.bold, self.icon)

def longest_run(values):
    """The longest rising run of values (not side by side), as a set: the rows that can stay where they are."""
    best, before = [], {}
    tails = []  # tails[k]: index into values of the smallest end of a run of length k + 1
    for i, value in enumerate(values):
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if values[tails[mid]] < value:
                lo = mid + 1
            else:
                hi = mid
        before[i] = tails[lo - 1] if lo else None
        if lo == len(tails):
            tails.append(i)
        else:
            tails[lo] = i
    i = tails[-1] if tails else None
    while i is not None:
        best.append(values[i])
        i = before[i]
    return set(best)


def draw_week(owner, values, today, width, height):
    """The library's look at this week: a bar a day in the theme's accent, today's brighter. Drawn once."""
    Bitmap = jclass("android.graphics.Bitmap")
    Paint = jclass("android.graphics.Paint")
    RectF = jclass("android.graphics.RectF")
    ColorUtils = jclass("androidx.core.graphics.ColorUtils")
    bitmap = Bitmap.createBitmap(int(width), int(height), jclass("android.graphics.Bitmap$Config").ARGB_8888)
    canvas = jclass("android.graphics.Canvas")(bitmap)
    muted = owner.color("textSecondary")
    accent = owner.color("accent")
    top = max(values) if values and max(values) > 0 else 1.0
    slot = width / 7.0
    bar = slot * 0.62
    radius = float(min(_dp(5), bar / 2))
    stub = _dp(3)
    lane = height - _dp(2)
    paint = Paint(1)
    line = Paint(1)
    _paint_color(line, ColorUtils.setAlphaComponent(muted, 50))
    line.setStrokeWidth(float(max(1, _dp(1))))
    canvas.drawLine(0.0, float(height - 1), float(width), float(height - 1), line)
    for index, value in enumerate(values):
        left = slot * index + (slot - bar) / 2
        h = max(stub * 1.5, value / top * lane) if value > 0 else stub
        color = accent
        alpha = 255 if index == today else 140
        if value <= 0:
            color, alpha = muted, 60
        _paint_color(paint, ColorUtils.setAlphaComponent(color, alpha))
        # rounded at the top only, in one shape: two see-through shapes laid over each other show a seam
        canvas.save()
        canvas.clipRect(float(left), float(height - h), float(left + bar), float(height))
        canvas.drawRoundRect(RectF(float(left), float(height - h), float(left + bar), float(height + radius)), radius, radius, paint)
        canvas.restore()
    return bitmap
