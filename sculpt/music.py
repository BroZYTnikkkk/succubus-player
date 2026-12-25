# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import collections
import hashlib
import json
import os
import re
import threading
import time

from android_utils import run_on_ui_thread
from file_utils import get_files_dir
from java import dynamic_proxy, jarray, jbyte, jclass, jint
from java.lang import Integer as JInteger, Long as JLong

from . import storage
from .i18n import plural, tr
from .common import profile_order, ARTIST_SEP, BIG_COVER_SIZE, BIG_COVERS_KEPT, COVER_SIZE, GENERIC_FOLDERS, HISTORY_MAX, LISTEN_SECONDS, LISTEN_TICK_MS, NO_TRACK_NUMBER, QUEUE_MAX, UNKNOWN_ARTIST, _ctx, _log, sculpt_method, MEDIA_CONTROLLER, QUEUE_HEAD, QUEUE_CHUNK, run_on_work

try:
    import mutagen
except Exception:
    mutagen = None

# 2: read with mutagen. Rows fixed by the retriever alone (1) still hold its "?" and are read again.
TAGS_FIXED = 2
LOOK_SECONDS = 10.0  # opening tabs scans the phone's music no more often than this (Music.look)
LOOK_MS = 700  # after a tab opened: it has come by then, and its fade is over
LOOK_QUIET_MS = 1500  # since the last touch


# ---------------------------------------------------------------------------
# Media library: the phone's music, favorites, history
# ---------------------------------------------------------------------------


def local_path(message):
    """The file of a track started from the media library (negative id, attachPath set), else None."""
    try:
        if message is None or message.getId() >= 0:
            return None
        path = message.messageOwner.attachPath
        return str(path) if path else None
    except Exception:
        return None


def decode_picture(path, limit, side=None):
    """The picture in a song's file at its own size, halved until its long side is at most limit; None when the
    file has none. On a background thread: a 4K picture takes a moment. side: brought down to about this many pixels on
    its short side. One up to a quarter bigger is left as it is: each scaling costs sharpness."""
    retriever = jclass("android.media.MediaMetadataRetriever")()
    try:
        retriever.setDataSource(path)
        data = retriever.getEmbeddedPicture()
    finally:
        retriever.release()
    if data is None:
        return None
    Factory = jclass("android.graphics.BitmapFactory")
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inJustDecodeBounds = True
    Factory.decodeByteArray(data, 0, len(data), options)
    if options.outWidth <= 0 or options.outHeight <= 0:
        return None
    sample = 1
    while max(options.outWidth, options.outHeight) // sample > limit:
        sample *= 2
    short = min(options.outWidth, options.outHeight)
    while side and short // (sample * 2) >= side:
        sample *= 2
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inSampleSize = sample
    bitmap = Factory.decodeByteArray(data, 0, len(data), options)
    if side and bitmap is not None and min(bitmap.getWidth(), bitmap.getHeight()) > side * 1.25:
        scale = float(side) / min(bitmap.getWidth(), bitmap.getHeight())
        small = jclass("android.graphics.Bitmap").createScaledBitmap(
            bitmap, max(1, int(round(bitmap.getWidth() * scale))), max(1, int(round(bitmap.getHeight() * scale))), True)
        bitmap.recycle()
        bitmap = small
    return bitmap


def split_artists(text):
    out = []
    for part in ARTIST_SEP.split(text or ""):
        part = part.strip()
        if part and part.lower() not in (p.lower() for p in out):
            out.append(part)
    return out or [(text or "").strip()]


def sort_text(text):
    """Letters first and ё next to е, so a list reads in the order people expect."""
    return re.sub(r"^\W+", "", (text or "").casefold()).replace("ё", "е")


def find_group(music, kind, name):
    """The library's author, album or genre called this; an author also by any one of several names."""
    groups = music.groups().get(kind, [])
    for wanted in [name] + (split_artists(name) if kind == "artists" else []):
        key = sort_text(wanted)
        item = next((g for g in groups if sort_text(g["name"]) == key), None)
        if item is not None:
            return item
    return None


def first_letter(text):
    key = sort_text(text)
    return key[0].upper() if key and key[0].isalnum() else "#"


def songs_label(count):
    return "%d %s" % (count, plural(count, tr("песня"), tr("песни"), tr("песен")))


def format_time(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)
    return "%d:%02d" % (seconds // 60, seconds % 60)


def track_number(track):
    try:
        return int(str(track.get("track", "")).split("/")[0])
    except ValueError:
        return NO_TRACK_NUMBER


COVER_VERSION = 2  # 2: a cover that is not square is fitted into a square, not cut by the views that show it
STEP_HANG = 8.0  # seconds one cover may take before the covers' queue moves to a new thread
SLICE = 0.02  # seconds of covers already kept looked through at a time
WEB_GAP_MS = 3000  # between two songs looked up online: iTunes answers about 20 searches a minute
WEB_RETRY = 14 * 86400  # seconds before a song found nowhere online is looked up again


class _Runnable(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        try:
            self.action()
        except Exception as e:
            _log("covers: %s" % e)


WEB_NAME = "web:"  # a "path" for a song known only by its names (a chat's song in the statistics): looked up online


def web_name(title, artist):
    """The cover cache's name for a song with no file here, looked up online by its title and author."""
    return "%s%s\x1f%s" % (WEB_NAME, artist or "", title or "")


class CoverCache:
    """Covers read from the files once and kept as small square JPEGs, so a list never decodes a whole picture."""

    # a picture with plain bars at its sides (a video's thumbnail around a square cover) is cut to what is between
    # them; setting crop_bars, on by default. Part of the kept file's name, so switching it reads the covers again.
    crop_bars = True
    # a song whose file has no picture gets one from the internet (cover_search); setting cover_online, on by default
    online = True

    def __init__(self, directory):
        self.dir = os.path.join(directory, "covers")
        os.makedirs(self.dir, exist_ok=True)
        self._drop_older()
        self.lock = threading.Lock()
        self.extracting = threading.Lock()  # ensure() on the plugins' queue and a step here never read one file twice
        self.wanted = collections.deque()
        self.queued = set()
        self.working = False
        self.beat = 0.0  # when the covers' thread last started a step: a step that hangs is noticed by warm()
        self.thread = None
        # called on the covers' thread for every cover asked for, once it is known; every list that shows covers
        # is here, each finds its own rows
        self.listeners = []
        # called on the covers' thread for every cover read from a file, whoever asked for it
        self.on_extracted = None
        # path -> jpeg path or None, for the files whose cover is read: a scrolling list asks this for every row
        self.known = {}
        self.checked = {}  # path -> monotonic timestamp of last exists() check on jpg
        self.names = {}  # path -> the cache file's base name
        # the player's big covers (BIG_COVER_SIZE), made only for the playing song and its neighbors: path -> the
        # file, or None when the song's file has no picture of its own (the small kept one is all there is)
        self.big_known = {}
        self.big_wanted = set()
        # the search online: path -> (title, author, seconds, the "unknown author" name), set by MusicData
        self.describe = None
        self.web_wanted = collections.deque()
        self.web_seen = set()  # looked up, or waiting to be, since the plugin started
        self.web_working = False
        self.web_thread = None

    def _drop_older(self):
        """Covers kept by an older way of keeping them are made again, as they are shown."""
        marker = os.path.join(self.dir, ".v%d" % COVER_VERSION)
        if os.path.exists(marker):
            return
        dropped = 0
        for name in os.listdir(self.dir):
            if name.endswith((".jpg", ".none", ".tmp")):
                try:
                    os.remove(os.path.join(self.dir, name))
                    dropped += 1
                except OSError:
                    pass
        open(marker, "w").close()
        _log("covers: %d of an older version dropped" % dropped)

    def _name(self, path):
        # the song's mtime is read once: a stat on /storage goes through FUSE and costs a list row its frame
        name = self.names.get(path)
        if name is not None:
            return name
        if path.startswith(WEB_NAME):
            key = "%s|%d" % (path, COVER_VERSION)
            name = self.names[path] = os.path.join(self.dir, hashlib.sha1(key.encode("utf-8")).hexdigest())
            return name
        try:
            mtime = int(os.path.getmtime(path))
        except OSError:
            return None
        key = "%s|%d|%d" % (path, mtime, COVER_VERSION) + ("|bars" if CoverCache.crop_bars else "")
        name = os.path.join(self.dir, hashlib.sha1(key.encode("utf-8")).hexdigest())
        self.names[path] = name
        return name

    def forget(self, path):
        """The file changed here (its tags or cover were written): its cover is read again."""
        self.known.pop(path, None)
        self.checked.pop(path, None)
        self.names.pop(path, None)
        with self.lock:
            self.web_seen.discard(path)

    def cached(self, path):
        """(known, jpeg path or None): known is False while the file has not been read yet."""
        if path in self.known:
            jpg = self.known[path]
            if jpg is None:
                self.look_online(path)
                return True, None
            now = time.monotonic()
            if now - self.checked.get(path, 0.0) < 15.0:
                return True, jpg
            if os.path.exists(jpg):
                self.checked[path] = now
                return True, jpg
            # the kept square was deleted (the cache folder was cleaned): the player and the lists were pointed at
            # a missing file and stayed without a cover; now the cover is read from the song again
            self.known.pop(path, None)
            self.checked.pop(path, None)
            with self.lock:
                self.queued.discard(path)
        base = self._name(path)
        if base is None:
            return True, None
        if os.path.exists(base + ".jpg"):
            self.known[path] = base + ".jpg"
            self.checked[path] = time.monotonic()
            return True, base + ".jpg"
        if os.path.exists(base + ".none") or path.startswith(WEB_NAME):
            self.known[path] = None
            self.look_online(path)
            return True, None
        return False, None

    def get(self, path):
        known, jpg = self.cached(path)
        if not known:
            self.warm([path], first=True)
        return jpg

    def ensure(self, path):
        """Reads the cover now, on the calling thread."""
        try:
            with self.extracting:
                if not self.cached(path)[0]:
                    self._extract(path)
        except Exception as e:
            _log("cover %s: %s" % (os.path.basename(path), e))

    def warm(self, paths, first=False):
        with self.lock:
            if first:
                # what is on screen now goes ahead of everything, even if it already waits in the queue
                for path in paths:
                    if path in self.queued:
                        try:
                            self.wanted.remove(path)
                        except ValueError:
                            pass
                    self.queued.add(path)
                    self.wanted.appendleft(path)
            else:
                for path in paths:
                    # the whole library comes here after every scan; a cover known already is looked at when it is shown
                    if path not in self.queued and path not in self.known:
                        self.queued.add(path)
                        self.wanted.append(path)
            if not self.wanted:
                return
            if self.working:
                # The covers' thread runs a step that never ends (a file that hangs its reader): a new thread
                # takes the rest, the old one finds the queue taken when it wakes. Before, one such file
                # left every later cover unread until the plugin was loaded again.
                if time.time() - self.beat < STEP_HANG:
                    return
                _log("covers: a step hangs for %.0f s, a new thread takes the queue" % (time.time() - self.beat))
                hung, self.thread = self.thread, None
                if hung is not None:
                    hung.recycle()  # it ends once the step does
            self.working = True
            self.beat = time.time()
            if self.thread is None:  # one for all: a new one for each song was never let go, and its start held the screen
                self.thread = self._thread()
            thread = self.thread
        self._post(thread)

    @staticmethod
    def _thread():
        # Its own thread, not the plugins' queue: a task of another plugin that blocks that queue must not stop
        # the covers. A Java thread, so the app's classes are found from it.
        return jclass("org.telegram.messenger.DispatchQueue")("sculptCovers")

    def _post(self, thread):
        thread.postRunnable(_Runnable(lambda: self._step(thread)))

    def _step(self, thread):
        """Reads one cover, or looks through kept ones for a SLICE. A post for each of them was a Java object calling
        Python 1144 times in a second after every scan: Python had little time left for the screen, and the app died in
        Chaquopy, in the hash of such an object (P-230)."""
        end = time.monotonic() + SLICE
        while True:
            with self.lock:
                if thread is not self.thread:
                    return  # replaced while this step hung
                if not self.wanted:
                    self.working = False
                    return
                path = self.wanted.popleft()
                self.beat = time.time()
            if self._look_at(path) or time.monotonic() >= end:
                break
        self._post(thread)

    def _look_at(self, path):
        """Whether the cover had to be read from its file."""
        fresh = False
        try:
            with self.extracting:
                fresh = not self.cached(path)[0]
                if fresh:
                    self._extract(path)
            if fresh:
                extracted = self.on_extracted
                if extracted is not None:
                    extracted(path)
            for callback in list(self.listeners):
                callback(path)
        except Exception as e:
            _log("cover %s: %s" % (os.path.basename(path), e))
        finally:
            with self.lock:
                if path not in self.wanted:
                    self.queued.discard(path)  # asked again later, it is looked at again
        return fresh

    def close(self):
        with self.lock:
            thread, self.thread = self.thread, None
            web, self.web_thread = self.web_thread, None
            self.wanted.clear()
            self.queued.clear()
            self.web_wanted.clear()
            self.working = False
            self.web_working = False
        for queue in (thread, web):
            if queue is not None:
                try:
                    queue.recycle()
                except Exception:
                    pass

    # -- covers from the internet, for files without a picture

    def look_online(self, path):
        """Queues a song whose file has no picture for the search online, once a run; a song found nowhere waits
        WEB_RETRY before it is asked about again. Cheap: called for list rows as they scroll."""
        if not CoverCache.online or self.describe is None or path in self.web_seen:
            return  # the usual answer for a scrolling row, without the lock
        with self.lock:
            if path in self.web_seen:
                return
            self.web_seen.add(path)
        base = self._name(path)
        if base is None:
            return
        try:
            if time.time() - os.path.getmtime(base + ".noweb") < WEB_RETRY:
                return
        except OSError:
            pass
        with self.lock:
            self.web_wanted.append(path)
            if self.web_working:
                return
            self.web_working = True
            if self.web_thread is None:
                # its own thread: a slow answer must not hold up the covers read from files
                self.web_thread = jclass("org.telegram.messenger.DispatchQueue")("sculptCoversWeb")
            thread = self.web_thread
        thread.postRunnable(_Runnable(lambda: self._web_step(thread)))

    def _web_next(self):
        """The playing song first, if it waits; else the oldest. Under the lock."""
        try:
            playing = local_path(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject())
        except Exception:
            playing = None
        if playing is not None and playing in self.web_wanted:
            self.web_wanted.remove(playing)
            return playing
        return self.web_wanted.popleft()

    def _web_step(self, thread):
        with self.lock:
            if thread is not self.web_thread:
                return
            if not self.web_wanted:
                self.web_working = False
                return
            path = self._web_next()
        asked = False
        try:
            asked = self._web_one(path)
        except Exception as e:
            _log("cover online %s: %s" % (os.path.basename(path), e))
        # a song skipped without asking anyone goes on at once; after a search, the services get their pause
        thread.postRunnable(_Runnable(lambda: self._web_step(thread)), WEB_GAP_MS if asked else 0)

    def _web_one(self, path):
        """Looks the song up; True when a service was asked."""
        base = self._name(path)
        named = path.startswith(WEB_NAME)
        if base is None or not CoverCache.online or not (named or os.path.exists(base + ".none")):
            return False  # the file was read again meanwhile, or the setting went off
        if named:
            artist, _, title = path[len(WEB_NAME):].partition("\x1f")
            words = (title, artist, 0, "")
        else:
            words = self.describe(path)
        if not words:
            with self.lock:
                self.web_seen.discard(path)  # not in the library yet: asked about again when it is shown
            return False
        from .cover_search import find
        data, answered = find(*words)
        saved = False
        if data is not None:
            with self.extracting:
                saved = self._save_scaled(data, base + ".jpg")
                if saved:
                    if not named:
                        try:
                            os.remove(base + ".none")
                        except OSError:
                            pass
                    self.known[path] = base + ".jpg"
        if not saved:
            if answered:
                open(base + ".noweb", "w").close()
            _log("cover online none %s (%s)" % (os.path.basename(path), "not found" if answered else "no answer"))
            return True
        _log("cover online found %s" % os.path.basename(path))
        extracted = self.on_extracted
        if extracted is not None:
            extracted(path)
        for callback in list(self.listeners):
            callback(path)
        return True

    # -- the player's big covers

    def big(self, path):
        """The big cover kept for a song's file (a library song or a downloaded Telegram one), or None: the client's
        cover is shown until want_big has made it."""
        if path in self.big_known:
            return self.big_known[path]
        base = self._name(path)
        if base is None:
            return None
        jpg = os.path.join(self.dir, "big", os.path.basename(base) + ".jpg")
        if os.path.exists(jpg):
            self.big_known[path] = jpg
            return jpg
        return None

    def want_big(self, paths, made=None):
        """Big covers for these songs, read from their files on the plugin's work thread; made(path) runs there for
        each one made. The player's cover view is up to 1080 px wide: the 640 px list covers looked soft in it."""
        paths = [p for p in paths if p and p not in self.big_known and p not in self.big_wanted]
        if not paths:
            return
        self.big_wanted.update(paths)

        def work():
            for path in paths:
                try:
                    if self._make_big(path) and made is not None:
                        made(path)
                except Exception as e:
                    _log("big cover %s: %s" % (os.path.basename(path), e))
                finally:
                    self.big_wanted.discard(path)

        run_on_work(work)

    def _make_big(self, path):
        if self.big(path) is not None:
            return False
        base = self._name(path)
        if base is None:
            return False
        folder = os.path.join(self.dir, "big")
        os.makedirs(folder, exist_ok=True)
        retriever = jclass("android.media.MediaMetadataRetriever")()
        try:
            retriever.setDataSource(path)
            data = retriever.getEmbeddedPicture()
        except Exception:
            data = None
        finally:
            retriever.release()
        jpg = os.path.join(folder, os.path.basename(base) + ".jpg")
        # a picture under 640 px is no better than what the client shows (its own search finds a bigger one then)
        if data is None or not self._save_scaled(data, jpg, BIG_COVER_SIZE, COVER_SIZE):
            self.big_known[path] = None  # no big picture in the file: the client's cover stays
            return False
        self.big_known[path] = jpg
        self._trim_big(folder)
        return True

    def _trim_big(self, folder):
        try:
            files = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".jpg")]
            if len(files) <= BIG_COVERS_KEPT:
                return
            files.sort(key=os.path.getmtime)
            for old in files[:len(files) - BIG_COVERS_KEPT]:
                os.remove(old)
            gone = set(files[:len(files) - BIG_COVERS_KEPT])
            for path, jpg in list(self.big_known.items()):
                if jpg in gone:
                    del self.big_known[path]
        except OSError as e:
            _log("big covers: %s" % e)

    def _extract(self, path):
        base = self._name(path)
        if base is None:
            return
        os.makedirs(self.dir, exist_ok=True)  # the cache folder may have been cleared while the plugin runs
        retriever = jclass("android.media.MediaMetadataRetriever")()
        data = None
        why = "no picture"
        try:
            retriever.setDataSource(path)
            data = retriever.getEmbeddedPicture()
        except Exception as e:
            data, why = None, "read failed: %s" % e
        finally:
            retriever.release()
        if data is not None:
            why = "decode failed (%d bytes)" % len(data)
        if data is None or not self._save_scaled(data, base + ".jpg"):
            _log("cover none %s: %s" % (os.path.basename(path), why))
            open(base + ".none", "w").close()
            self.known[path] = None
            self.look_online(path)

    @staticmethod
    def _inside_bars(bitmap):
        """(x, y, width, height) of the picture between plain bars at its long sides, when what is left is about
        square; None for a picture without such bars. Looked for on a copy 160 px across, one line at a time."""
        width, height = bitmap.getWidth(), bitmap.getHeight()
        if abs(width - height) <= max(width, height) * 0.04:
            return None
        wide = width > height
        long_side, short_side = (width, height) if wide else (height, width)
        small_long = 160
        small_short = max(8, int(round(small_long * short_side / float(long_side))))
        sw, sh = (small_long, small_short) if wide else (small_short, small_long)
        Bitmap = jclass("android.graphics.Bitmap")
        small = Bitmap.createScaledBitmap(bitmap, sw, sh, True)
        pixels = jarray(jint)(sw * sh)
        small.getPixels(pixels, 0, sw, 0, 0, sw, sh)
        if small is not bitmap:
            small.recycle()
        px = list(pixels)

        def line(i):
            """The colors of one line across the bars: a column of a wide picture, a row of a tall one."""
            if wide:
                return [px[y * sw + i] for y in range(sh)]
            return px[i * sw:(i + 1) * sw]

        def plain(colors, like=None):
            channels = [[(c >> shift) & 255 for c in colors] for shift in (16, 8, 0)]
            if any(max(ch) - min(ch) > 26 for ch in channels):
                return None
            mean = tuple(sum(ch) // len(ch) for ch in channels)
            if like is not None and any(abs(a - b) > 30 for a, b in zip(mean, like)):
                return None
            return mean

        def bar(order):
            edge = plain(line(order[0]))
            if edge is None:
                return 0
            count = 0
            for i in order:
                if plain(line(i), edge) is None:
                    break
                count += 1
            return count

        lines = small_long
        first = bar(range(lines))
        last = bar(range(lines - 1, -1, -1))
        inside = lines - first - last
        if first < lines * 0.04 or last < lines * 0.04 or inside <= 0:
            return None
        if not 0.8 <= inside / float(small_short) <= 1.25:
            return None  # what is left is not a square cover: the picture stays whole
        scale = long_side / float(small_long)
        start = int(round(first * scale))
        size = min(long_side - start, int(round(inside * scale)))
        return (start, 0, size, height) if wide else (0, start, width, size)

    @staticmethod
    def _save_scaled(data, out, size=COVER_SIZE, smallest=0):
        Factory = jclass("android.graphics.BitmapFactory")
        Options = jclass("android.graphics.BitmapFactory$Options")
        Bitmap = jclass("android.graphics.Bitmap")
        options = Options()
        options.inJustDecodeBounds = True
        Factory.decodeByteArray(data, 0, len(data), options)
        if options.outWidth <= 0 or options.outHeight <= 0 or min(options.outWidth, options.outHeight) < smallest:
            return False
        sample = 1
        while min(options.outWidth, options.outHeight) // (sample * 2) >= size:
            sample *= 2
        options = Options()
        options.inSampleSize = sample
        bitmap = Factory.decodeByteArray(data, 0, len(data), options)
        if bitmap is None:
            return False
        if CoverCache.crop_bars:
            box = CoverCache._inside_bars(bitmap)
            if box is not None:
                cut = Bitmap.createBitmap(bitmap, *box)
                if cut is not bitmap:
                    bitmap.recycle()
                bitmap = cut
        width, height = bitmap.getWidth(), bitmap.getHeight()
        scale = float(size) / max(1, min(width, height))
        if scale < 1.0:
            small = Bitmap.createScaledBitmap(bitmap, max(1, int(width * scale)), max(1, int(height * scale)), True)
            if small is not bitmap:
                bitmap.recycle()
            bitmap = small
            width, height = bitmap.getWidth(), bitmap.getHeight()
        if abs(width - height) > max(width, height) * 0.02:
            square = CoverCache._squared(bitmap, width, height, size)
            bitmap.recycle()
            bitmap = square
        temp = "%s.%d.tmp" % (out, threading.get_ident())
        os.makedirs(os.path.dirname(out), exist_ok=True)
        stream = jclass("java.io.FileOutputStream")(temp)
        try:
            bitmap.compress(jclass("android.graphics.Bitmap$CompressFormat").JPEG, 85, stream)
        finally:
            stream.close()
            bitmap.recycle()
        os.replace(temp, out)
        return True

    @staticmethod
    def _squared(bitmap, width, height, size=COVER_SIZE):
        """The whole picture in a square, the rest of it filled with the same picture blurred, the way players show
        a cover that is not square: every view cuts its cover to a square, which loses the sides."""
        Bitmap = jclass("android.graphics.Bitmap")
        side = min(max(width, height), size)
        middle = min(width, height)
        crop = Bitmap.createBitmap(bitmap, (width - middle) // 2, (height - middle) // 2, middle, middle)
        tiny = Bitmap.createScaledBitmap(crop, 12, 12, True)
        if crop is not bitmap:
            crop.recycle()
        out = Bitmap.createScaledBitmap(tiny, side, side, True).copy(jclass("android.graphics.Bitmap$Config").ARGB_8888, True)
        tiny.recycle()
        canvas = jclass("android.graphics.Canvas")(out)
        canvas.drawARGB(70, 0, 0, 0)
        fit = float(side) / max(width, height)
        w, h = width * fit, height * fit
        left, top = (side - w) / 2.0, (side - h) / 2.0
        paint = jclass("android.graphics.Paint")(2 | 1)  # FILTER_BITMAP_FLAG | ANTI_ALIAS_FLAG
        canvas.drawBitmap(bitmap, None, jclass("android.graphics.RectF")(left, top, left + w, top + h), paint)
        return out


class MusicData:
    """Everything the media library knows, independent of any open player."""

    def __init__(self, plugin):
        self.plugin = plugin
        # user data lives in the internal files dir (Telegram's Clear Cache empties get_files_dir()); covers are a cache
        self.dir = storage.data_dir()
        storage.migrate(os.path.join(get_files_dir(), "sculpt_player"), self.dir)
        # the plugin's data folder, not the app's cache folder: Android empties caches whenever the phone is short of
        # space, and a full phone wiped the covers every few minutes, in the middle of writing them too
        self.covers = CoverCache(self.dir)
        self.covers.describe = self._cover_words
        self.all_tracks = []
        self.tracks = []
        self.by_path = {}
        self.revision = 0
        self.queue_settling = False  # a saved queue is being built around the song it started from
        self.loaded = False
        self.scanning = False
        self.looked = None  # when the last scan began (time.monotonic)
        self.look_posted = False
        self.quiet = False  # the scan that runs is look()'s: when it finds nothing new, only the open tab is told
        self.rescan = False
        self.after_scan = []
        self.grouped = None
        self.favorites = self._load("favorites.json", {})
        self.history = self._load("history.json", [])
        # how many times each song was heard (the same 30 seconds the history counts), from 0.15.0 on
        self.plays = self._load("plays.json", {})
        # hidden songs (P-19): path -> {at, title, artist}; hidden files stay on disk, in queues and in playlists
        self.hidden = self._load_hidden()
        # MediaController sorts negative ids from the largest down and plays towards larger ids: ids grow in listening order.
        self.id_seq = -2000000000 + int(time.time() * 10) % 500000000
        # the queue started from the library: a new start makes the parts of the last one that are still coming stale
        self.queue_generation = 0
        self.queue_title = ""
        self.queue_total = 0
        self._import_mornye()

    def _load(self, name, default, directory=None):
        try:
            with open(os.path.join(directory or self.dir, name), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _load_hidden(self):
        return self._clean_hidden(self._load("hidden.json", {}))

    def set_hidden(self, raw):
        """The hidden songs from a restored backup; its file is written already."""
        self.hidden = self._clean_hidden(raw)
        self._rebuild_visible()
        self._notify(include_queue=False)

    @staticmethod
    def _clean_hidden(raw):
        if isinstance(raw, list):
            return {str(p): {"at": 0, "title": "", "artist": ""} for p in raw if p}
        if not isinstance(raw, dict):
            return {}
        out = {}
        for path, info in raw.items():
            if not path:
                continue
            key = str(path)
            if isinstance(info, dict):
                out[key] = {"at": int(info.get("at") or 0), "title": str(info.get("title") or ""),
                            "artist": str(info.get("artist") or "")}
            else:
                try:
                    at = int(info or 0)
                except (TypeError, ValueError):
                    at = 0
                out[key] = {"at": at, "title": "", "artist": ""}
        return out

    def _save(self, name, data):
        try:
            temp = os.path.join(self.dir, name + ".tmp")
            with open(temp, "w", encoding="utf-8") as f:
                # not json.dump: it goes piece by piece in Python, four times as long, and the queues are saved every
                # ten seconds of a song, with the screen waiting for Python meanwhile
                f.write(json.dumps(data, ensure_ascii=False))
            os.replace(temp, os.path.join(self.dir, name))
        except Exception as e:
            _log("save %s: %s" % (name, e))

    def _import_mornye(self):
        """Once: what was already marked and heard in Mornye Player moves here. After that the two lists live apart."""
        if self.plugin.get_setting("mornye_imported", False):
            return
        self.plugin.set_setting("mornye_imported", True)
        folder = os.path.join(get_files_dir(), "mornye_player")
        now = int(time.time())
        changed = False
        for path in self._load("favorites.json", [], folder):
            if path and path not in self.favorites:
                self.favorites[path] = now
                changed = True
        if changed:
            self._save("favorites.json", self.favorites)
        known = {h["path"] for h in self.history}
        history = list(self.history)
        for entry in self._load("history.json", [], folder):
            path = entry.get("path") if isinstance(entry, dict) else None
            if path and path not in known:
                known.add(path)
                history.append({"path": path, "at": int(entry.get("at", 0))})
        if len(history) != len(self.history):
            self.history = history[:HISTORY_MAX]
            self._save("history.json", self.history)

    # -- permission ---------------------------------------------------------

    @staticmethod
    def permission():
        version = jclass("android.os.Build$VERSION").SDK_INT
        return "android.permission.READ_MEDIA_AUDIO" if version >= 33 else "android.permission.READ_EXTERNAL_STORAGE"

    def has_permission(self):
        return _ctx().checkSelfPermission(self.permission()) == 0

    # -- scanning -----------------------------------------------------------

    def look(self):
        """A tab opened: a scan, unless there was one a moment ago, and only once the tab has come. It holds Python for
        some 200 ms, and beside it a change of tab took two to four times as long (P-215)."""
        if not self.loaded:
            self.scan()
        elif not self.look_posted and (self.looked is None or time.monotonic() - self.looked >= LOOK_SECONDS):
            self.look_posted = True
            run_on_ui_thread(self._look, LOOK_MS)

    def _look(self):
        from .gestures import touch
        quiet = touch("quiet")
        if quiet is not None and int(quiet) < LOOK_QUIET_MS:  # tabs are changed one after another: not between them
            run_on_ui_thread(self._look, LOOK_MS)
            return
        self.look_posted = False
        if not self.scanning:
            self.quiet = True
        self.scan()

    def scan(self, then=None):
        """The saved list first, so the screen fills at once, then a fresh look at the phone in the background.

        then() runs on the UI thread once a look that started after this call is done: a downloaded song is in
        the list by then. A call during a scan asks for one more scan after it."""
        if then is not None:
            self.after_scan.append(then)
        if self.scanning:
            self.quiet = False
            if then is not None:
                self.rescan = True
            return
        self.scanning = True
        self.looked = time.monotonic()
        waiting, self.after_scan = self.after_scan, []

        def work():
            try:
                # what is known already: tags fixed before are not read from the files again
                known = self.by_path
                if not self.loaded:
                    saved = self._load("library.json", [])
                    if saved:
                        known = {t["path"]: t for t in saved}
                        run_on_ui_thread(lambda: self._publish(saved))
                if not self.has_permission():
                    _log("scan: no permission to read music")
                    return
                started = time.monotonic()
                tracks = self._query(known)
                _log("scan: %d songs in %.0f ms, mangled tags: %s" % (
                    len(tracks), (time.monotonic() - started) * 1000, self.fixes or "none"))
                self._save("library.json", tracks)
                run_on_ui_thread(lambda: self._publish(tracks))
                hidden = set(self.hidden)
                self.covers.warm([t["path"] for t in tracks if t["path"] not in hidden])
            except Exception as e:
                failure = e
                run_on_ui_thread(lambda: self.plugin.report("scan", failure))
            finally:
                self.scanning = False
                run_on_ui_thread(lambda: self._finished(waiting))

        run_on_work(work)

    def _finished(self, waiting=()):
        self.loaded = True
        quiet, self.quiet = self.quiet, False
        if quiet and not waiting:
            self._tell_open()  # the screens made ahead (ahead.py) are as they should be; a change told them already
        else:
            self._notify()
        for then in waiting:
            try:
                then()
            except Exception as e:
                self.plugin.report("after scan", e)
        if self.rescan:
            self.rescan = False
            self.scan()

    def _cover_words(self, path):
        """What the search for a missing cover is told about a song: title, author, length, and the name a song
        without an author has here. None for a file the library does not hold."""
        track = self.by_path.get(path)
        if track is None:
            return None
        return track.get("title") or "", track.get("artist") or "", int(track.get("duration") or 0), UNKNOWN_ARTIST

    def _rebuild_visible(self):
        hidden = self.hidden
        self.tracks = [t for t in self.all_tracks if t["path"] not in hidden] if hidden else list(self.all_tracks)
        self.grouped = None
        self.revision += 1

    def _publish(self, tracks):
        same = tracks == self.all_tracks
        self.loaded = True
        if same:
            return
        self.all_tracks = tracks
        self.by_path = {t["path"]: t for t in tracks}
        self._rebuild_visible()
        self._notify()

    def _tell_open(self):
        player = self.plugin.player
        stack = player.visible_stack() if player is not None else None
        if stack is not None:
            stack.data_changed()

    def _notify(self, include_queue=True):
        share = getattr(self.plugin, "link_share", None)
        if share is not None:
            share.library_changed()
        player = self.plugin.player
        if player is None:
            return
        if include_queue:
            queue = getattr(player, "queue_screen", None)
            if queue is not None:
                # a saved queue is made of the library's songs: opened right after a start, it waits for them
                queue.guarded(queue.renew)
        for name in ("library", "search_tab", "settings", "downloads_tab", "mornye"):
            changed = getattr(getattr(player, name, None), "data_changed", None)
            if changed is not None:
                changed()

    def _query(self, old):
        self.fixes = {}
        Media = jclass("android.provider.MediaStore$Audio$Media")
        strings = jclass("java.lang.String")
        base = ["_data", "title", "artist", "album", "duration", "date_modified"]
        extra = ["year", "composer", "album_artist", "track", "date_added", "genre"]
        cursor = None
        # genre and album_artist are columns on newer Android only: drop them one by one when refused
        for count in range(len(extra), -1, -1):
            try:
                cursor = _ctx().getContentResolver().query(Media.EXTERNAL_CONTENT_URI, jarray(strings)(base + extra[:count]),
                                                           "is_music != 0", None, "title")
                extra = extra[:count]
                break
            except Exception:
                continue
        tracks = []
        if cursor is None:
            return tracks
        try:
            while cursor.moveToNext():
                path = cursor.getString(0)
                if not path:
                    continue
                path = str(path)
                if not os.path.exists(path):
                    continue
                artist = cursor.getString(2)
                artist = str(artist) if artist and str(artist) != "<unknown>" else UNKNOWN_ARTIST
                album = str(cursor.getString(3) or "")
                # Android names a file with no album tag after its folder
                if album.lower() in GENERIC_FOLDERS and album == os.path.basename(os.path.dirname(path)):
                    album = ""
                row = {"path": path, "title": str(cursor.getString(1) or os.path.basename(path)), "artist": artist,
                       "album": album, "duration": int(cursor.getLong(4) // 1000), "mtime": int(cursor.getLong(5))}
                for index, column in enumerate(extra):
                    value = cursor.getString(6 + index)
                    if value and str(value) != "<unknown>":
                        row[column] = str(value)
                row["added"] = int(row.pop("date_added", 0) or row["mtime"])
                # broken letters, or a file Android could not read at all: no author, no length
                if "?" in row["title"] + row["artist"] + row["album"] or artist == UNKNOWN_ARTIST or not row["duration"]:
                    way = self._fix_mangled(row, old.get(path))
                    self.fixes[way] = self.fixes.get(way, 0) + 1
                tracks.append(row)
        finally:
            cursor.close()
        return tracks

    @staticmethod
    def _fix_mangled(row, cached):
        """MediaStore turns characters it cannot store into "?", and knows nothing of some files; the file's own tags
        still have it all.

        Android's own tag reader loses the same characters (letters outside the basic plane, such as styled
        bold ones), so mutagen reads the tags first and the retriever is only the fallback."""
        if cached and cached.get("mtime") == row["mtime"] and cached.get("tags_fixed") == TAGS_FIXED:
            for key in ("title", "artist", "album", "duration"):
                if key != "artist" or not cached.get("no_artist"):  # the word for it is in the language of now
                    row[key] = cached.get(key) or row[key]
            if cached.get("no_artist"):
                row["no_artist"] = True
            row["tags_fixed"] = TAGS_FIXED
            return "saved"
        way = MusicData._read_row(row)
        row["tags_fixed"] = TAGS_FIXED
        if row["artist"] == UNKNOWN_ARTIST:
            row["no_artist"] = True
        return way

    @staticmethod
    def _read_row(row):
        if mutagen is not None:
            try:
                tags = None
                try:
                    easy = mutagen.File(row["path"], easy=True)
                    tags = easy.tags if easy is not None else None
                    if easy is not None and not row["duration"]:
                        row["duration"] = int(getattr(easy.info, "length", 0) or 0)
                except Exception:
                    pass
                if tags is None:
                    # an mp3 whose audio mutagen cannot make sense of still has readable ID3 tags
                    from mutagen.easyid3 import EasyID3
                    tags = EasyID3(row["path"])
                if tags is not None:
                    found = False
                    for key in ("title", "artist", "album"):
                        value = tags.get(key)
                        if value:
                            row[key] = str(value[0])
                            found = True
                    if found:
                        return "mutagen"
            except Exception as e:
                _log("tags %s: %s" % (os.path.basename(row["path"]), e))
        Retriever = jclass("android.media.MediaMetadataRetriever")
        retriever = Retriever()
        try:
            retriever.setDataSource(row["path"])
            for key, code in (("title", Retriever.METADATA_KEY_TITLE), ("artist", Retriever.METADATA_KEY_ARTIST),
                              ("album", Retriever.METADATA_KEY_ALBUM)):
                value = retriever.extractMetadata(code)
                if value:
                    row[key] = str(value)
        except Exception:
            pass
        finally:
            retriever.release()
        return "retriever" if mutagen is not None else "retriever, no mutagen"

    # -- lists --------------------------------------------------------------

    def groups(self):
        """Authors, albums and genres, computed once per scan."""
        if self.grouped is not None:
            return self.grouped
        artists, albums, genres = {}, {}, {}

        def add(table, key, name, track, **more):
            group = table.get(key)
            if group is None:
                group = table[key] = dict(name=name, tracks=[], **more)
            group["tracks"].append(track)

        for track in self.tracks:
            names = split_artists(track["artist"])
            for name in names:
                add(artists, sort_text(name), name, track)
            if track["album"]:
                owner = track.get("album_artist") or names[0]
                add(albums, (sort_text(track["album"]), sort_text(owner)), track["album"], track, artist=owner)
            for genre in re.split(r"\s*[;,/]\s*", track.get("genre", "")):
                if genre.strip():
                    add(genres, sort_text(genre), genre.strip(), track)

        def ordered(table):
            return sorted(table.values(), key=lambda g: sort_text(g["name"]))

        self.grouped = {"artists": ordered(artists), "albums": ordered(albums), "genres": ordered(genres)}
        return self.grouped

    def recent_albums(self, most=14):
        """The albums a song was added to last come first."""
        groups = self.groups()
        if "recent" not in groups:
            groups["recent"] = sorted(groups["albums"], key=lambda a: -max(t.get("added", 0) or 0 for t in a["tracks"]))
        return groups["recent"][:most]

    @staticmethod
    def artist_albums(tracks):
        table = {}
        for track in tracks:
            if track["album"]:
                owner = track.get("album_artist") or split_artists(track["artist"])[0]
                group = table.setdefault(sort_text(track["album"]), {"name": track["album"], "artist": owner, "tracks": []})
                group["tracks"].append(track)
        return sorted(table.values(), key=lambda g: sort_text(g["name"]))

    def recently_added(self):
        return sorted(self.tracks, key=lambda t: -t.get("added", 0))

    def history_tracks(self):
        found = (self.by_path.get(h["path"]) for h in self.history)
        return [t for t in found if t is not None and t["path"] not in self.hidden]

    def favorite_tracks(self):
        found = (self.by_path.get(p) for p in self.favorites)
        return [t for t in found if t is not None and t["path"] not in self.hidden]

    def is_hidden(self, path):
        return bool(path) and path in self.hidden

    def hidden_count(self):
        return len(self.hidden)

    def hidden_entries(self):
        """Hidden songs with live metadata when scanned, falling back to what was stored when hidden."""
        items = []
        for path, info in self.hidden.items():
            track = self.by_path.get(path)
            if track is not None:
                title = track.get("title") or os.path.basename(path)
                artist = track.get("artist") or UNKNOWN_ARTIST
                duration = int(track.get("duration") or 0)
            else:
                title = info.get("title") or os.path.basename(path)
                artist = info.get("artist") or UNKNOWN_ARTIST
                duration = 0
            items.append({"path": path, "title": title, "artist": artist, "duration": duration,
                          "at": int(info.get("at") or 0), "present": track is not None})
        items.sort(key=lambda e: (-e["at"], sort_text(e["title"])))
        return items

    def hide(self, items):
        """Hides local songs (track dicts or paths) from library views without touching their files, queues or playlists."""
        now = int(time.time())
        added = 0
        for item in items:
            if isinstance(item, dict):
                path = item.get("path")
                title, artist = item.get("title") or "", item.get("artist") or ""
            else:
                path, title, artist = item, "", ""
            if not path or path in self.hidden:
                continue
            known = self.by_path.get(path)
            if known is not None:
                title = title or known.get("title") or ""
                artist = artist or known.get("artist") or ""
            self.hidden[path] = {"at": now, "title": str(title), "artist": str(artist)}
            added += 1
        if not added:
            return 0
        data = {p: dict(v) for p, v in self.hidden.items()}
        run_on_work(lambda: self._save("hidden.json", data))
        self._rebuild_visible()
        self._notify(include_queue=False)
        return added

    def unhide(self, paths):
        """Brings hidden paths back into the library lists."""
        removed = 0
        for path in paths:
            if path in self.hidden:
                del self.hidden[path]
                removed += 1
        if not removed:
            return 0
        data = {p: dict(v) for p, v in self.hidden.items()}
        run_on_work(lambda: self._save("hidden.json", data))
        self._rebuild_visible()
        self._notify(include_queue=False)
        return removed

    def unhide_all(self):
        return self.unhide(list(self.hidden))

    def is_favorite(self, path):
        return path in self.favorites

    def toggle_favorite(self, path):
        if path in self.favorites:
            del self.favorites[path]
        else:
            self.favorites[path] = int(time.time())
        data = dict(self.favorites)
        run_on_work(lambda: self._save("favorites.json", data))
        return path in self.favorites

    def add_history(self, path):
        entry = {"path": path, "at": int(time.time())}
        known = any(h["path"] == path for h in self.history)
        self.history = [entry] + [h for h in self.history if h["path"] != path][:HISTORY_MAX - 1]
        # a song heard before the counter existed has played at least once already
        self.plays[path] = self.plays.get(path, 1 if known else 0) + 1
        data, plays = list(self.history), dict(self.plays)
        run_on_work(lambda: (self._save("history.json", data), self._save("plays.json", plays)))
        self._notify()

    def last_played(self, path):
        return next((h["at"] for h in self.history if h["path"] == path), 0)

    def play_count(self, path):
        return self.plays.get(path, 1 if self.last_played(path) else 0)

    def clear_history(self, path):
        """The song is as if never heard: out of the history, its count back to nothing."""
        self.history = [h for h in self.history if h["path"] != path]
        self.plays.pop(path, None)
        data, plays = list(self.history), dict(self.plays)
        run_on_work(lambda: (self._save("history.json", data), self._save("plays.json", plays)))
        self._notify()

    # -- playback -----------------------------------------------------------

    def java_queue(self, tracks, first=None, ids=None):
        """MessageObjects for the tracks, built by sculpt.Queue in one call; None when the DEX is not there.

        ids: an id for every track, when they do not go one after another."""
        builder = sculpt_method("sculpt.Queue", "build" if ids is None else "buildIds")
        if builder is None:
            return None
        UserConfig = jclass("org.telegram.messenger.UserConfig")
        account = UserConfig.selectedAccount
        user_id = UserConfig.getInstance(account).getClientUserId()
        if first is None:
            first = self.id_seq + 1
            self.id_seq += len(tracks)
        strings = jarray(jclass("java.lang.String"))
        # Method.invoke boxes plain Python ints as Long: every int parameter gets its own Integer
        return builder.invoke(None, JInteger(account), JLong(user_id),
                              JInteger(first) if ids is None else jarray(jint)([int(i) for i in ids]), JInteger(int(time.time())),
                              strings([t["path"] for t in tracks]), strings([t.get("title") or "" for t in tracks]),
                              strings([t.get("artist") or "" for t in tracks]), jarray(jint)([int(t.get("duration") or 0) for t in tracks]))

    def message_for(self, track):
        """A local MessageObject, the same shape Telegram's attach menu uses."""
        built = self.java_queue([track])
        if built is not None:
            return built.get(0)
        UserConfig = jclass("org.telegram.messenger.UserConfig")
        account = UserConfig.selectedAccount
        TL = "org.telegram.tgnet.TLRPC$"
        path = track["path"]
        message = jclass(TL + "TL_message")()
        self.id_seq += 1
        message.id = self.id_seq
        message.out = True
        user_id = UserConfig.getInstance(account).getClientUserId()
        message.peer_id = jclass(TL + "TL_peerUser")()
        message.peer_id.user_id = user_id
        message.from_id = jclass(TL + "TL_peerUser")()
        message.from_id.user_id = user_id
        message.date = int(time.time())
        message.message = ""
        message.attachPath = path
        media = jclass(TL + "TL_messageMediaDocument")()
        media.flags |= 3
        media.document = jclass(TL + "TL_document")()
        message.media = media
        message.flags |= 768
        document = media.document
        document.id = 0
        document.access_hash = 0
        document.file_reference = jarray(jbyte)(0)
        document.date = message.date
        extension = os.path.splitext(path)[1][1:].lower() or "mp3"
        document.mime_type = "audio/" + ("mpeg" if extension == "mp3" else extension)
        try:
            document.size = os.path.getsize(path)
        except OSError:
            document.size = 0
        document.dc_id = 0
        audio = jclass(TL + "TL_documentAttributeAudio")()
        is_double = str(audio.getClass().getField("duration").getType().getName()) == "double"
        audio.duration = float(track.get("duration") or 0) if is_double else int(track.get("duration") or 0)
        audio.title = track.get("title") or os.path.basename(path)
        audio.performer = track.get("artist") or ""
        audio.flags |= 3
        document.attributes.add(audio)
        name = jclass(TL + "TL_documentAttributeFilename")()
        name.file_name = os.path.basename(path)
        document.attributes.add(name)
        return jclass("org.telegram.messenger.MessageObject")(account, message, False, True)

    def _messages(self, tracks, first=None, ids=None):
        """(ArrayList of MessageObjects, "java" or "python"). first: the id of the first one, when they are given ahead."""
        items = self.java_queue(tracks, first, ids)
        if items is not None:
            return items, "java"
        items = jclass("java.util.ArrayList")()
        for track in tracks:
            items.add(self.message_for(track))
        return items, "python"

    def play_in_place(self, tracks, index, title="", progress=0.0, order=None, paused=False, replace=False):
        """A saved queue from one of its songs: its order stays, with the songs before that one built after it.

        order: the same songs in the order they play with shuffle on. MediaController would mix a queue anew
        each time it starts; given this, it plays on in the order the queue had (and showed) before.
        paused: restore the queue paused (Player Resume), without starting audio or overwriting queues.json."""
        if not tracks:
            return
        queue = tracks[:QUEUE_MAX]
        index = listed = min(index, len(queue) - 1)
        base = self.id_seq + 1
        ids = played = None  # the songs' ids and places in the list, in their playing order, when that is not the list's
        if order is not None and jclass("org.telegram.messenger.SharedConfig").shuffleMusic is True and sculpt_method("sculpt.Queue", "buildIds") is not None:
            place = {t["path"]: i for i, t in enumerate(queue)}
            line = [t for t in order if t["path"] in place]
            if len(place) == len(queue) and len(line) == len(queue) and len({t["path"] for t in line}) == len(queue):
                played = [place[t["path"]] for t in line]
                # ids go by the place in the list, so the list itself stays in order under the mixed one
                ids = [base + i for i in played]
                index = played.index(listed)
                queue = line
        queues = getattr(self.plugin, "queues", None)
        if not paused and queues is not None:
            queues.library_started(title, tracks, listed, progress, played)
        self.queue_generation += 1
        generation = self.queue_generation
        self.id_seq += len(queue)
        self.queue_settling = True
        self.covers.warm([t["path"] for t in queue[index:index + 8]], first=True)
        end = index + QUEUE_HEAD
        parts = [(i, min(i + QUEUE_CHUNK, len(queue)), False) for i in range(end, len(queue), QUEUE_CHUNK)]
        parts += [(max(0, i - QUEUE_CHUNK), i, True) for i in range(index, 0, -QUEUE_CHUNK)]

        def head():
            try:
                items, way = self._messages(queue[index:end], base + index, None if ids is None else ids[index:end])
                first = items.get(0)
                timing = {"songs": items.size(), "way": way, "waited": 0.0, "built": 0.0}
                first_id = first.getId()
                run_on_ui_thread(lambda: self._start(generation, items, first, title, len(queue), timing, progress, ids is not None, paused=paused, replace=replace))
                run_on_work(lambda: self._build_around(generation, queue, base, parts, first_id, ids))
            except Exception as e:
                failure = e
                self.queue_settling = False
                run_on_ui_thread(lambda: self.plugin.report("play", failure))

        run_on_work(head)

    def _build_around(self, generation, queue, base, parts, first_id, ids=None):
        if generation != self.queue_generation:
            return
        if not parts:
            self.queue_settling = False
            run_on_ui_thread(self._queue_settled)
            return
        try:
            start, end, earlier = parts[0]
            items, _ = self._messages(queue[start:end], base + start, None if ids is None else ids[start:end])
            run_on_ui_thread(lambda: self._append(generation, items, first_id, earlier, ids is not None))
            run_on_work(lambda: self._build_around(generation, queue, base, parts[1:], first_id, ids))
        except Exception as e:
            _log("queue part failed to build: %s" % type(e).__name__)
            self.queue_settling = False
            run_on_ui_thread(self._queue_settled)

    def _queue_settled(self):
        player = self.plugin.player
        screen = getattr(player, "queue_screen", None) if player is not None else None
        if screen is not None:
            screen.guarded(screen.renew)

    def play(self, tracks, index, title="", progress=0.0):
        """The list becomes the queue, starting from the song that was tapped, `progress` (0..1) into it.

        The first songs start the music at once; the rest is built in parts and joins the queue behind them.
        """
        if not tracks:
            return
        queues = getattr(self.plugin, "queues", None)
        if queues is not None:
            queues.library_started(title, tracks, index, progress)
        queue = (tracks[index:] + tracks[:index])[:QUEUE_MAX]
        self.queue_settling = False  # a queue still being built around its song is dropped by this one
        self.covers.warm([t["path"] for t in queue[:8]], first=True)
        self.queue_generation += 1
        generation = self.queue_generation
        tapped = time.monotonic()

        def head():
            try:
                started = time.monotonic()
                # the covers' worker may be busy with the whole library: the player asks for this cover at once,
                # and does not ask again for a file that is already on the phone
                self.covers.ensure(queue[0]["path"])
                items, way = self._messages(queue[:QUEUE_HEAD])
                first = items.get(0)
                timing = {"songs": items.size(), "way": way, "waited": started - tapped, "built": time.monotonic() - started}
                run_on_ui_thread(lambda: self._start(generation, items, first, title, len(queue), timing, progress))
                if len(queue) > QUEUE_HEAD:
                    run_on_work(lambda: self._build_rest(generation, queue, QUEUE_HEAD, first.getId()))
            except Exception as e:
                failure = e
                run_on_ui_thread(lambda: self.plugin.report("play", failure))

        run_on_work(head)

    def _start(self, generation, items, first, title, total, timing, progress=0.0, kept=False, paused=False, replace=False):
        if generation != self.queue_generation:
            return
        queues = getattr(self.plugin, "queues", None)
        resume = getattr(self.plugin, "resume", None) if paused else None
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            if paused and not replace and controller.getPlayingMessageObject() is not None:
                # something started playing while the first songs were being built: drop the restore
                self.queue_settling = False
                self.queue_generation += 1
                return
            started = time.monotonic()
            # set before the playlist: starting it redraws the player's header, which reads these
            self.queue_title = title
            self.queue_total = total
            if progress > 0.0:
                if paused:
                    from .resume import apply_progress
                    apply_progress(first, progress)
                else:
                    # MediaController seeks there itself once the file is open
                    first.forceSeekTo = float(progress)
            if queues is not None:
                queues.starting = True
            if resume is not None:
                resume.restoring = True
            try:
                controller.setPlaylist(items, first, 0, False, None)
                if kept and jclass("org.telegram.messenger.SharedConfig").shuffleMusic is True:
                    # setPlaylist has just mixed these songs; they go back into the order the queue played in. The mixed
                    # list is walked towards index 0, so the first song stands at its end
                    mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
                    if mixed is not None:
                        backwards = jclass("java.util.ArrayList")(items)
                        jclass("java.util.Collections").reverse(backwards)
                        mixed.clear()
                        mixed.addAll(backwards)
                        self.plugin.media_fields.set_int(controller, "currentPlaylistNum", items.size() - 1)
                # This overload forces looping; the repeat button stays in charge.
                self.plugin.media_fields.field("forceLoopCurrentPlaylist").setBoolean(controller, False)
                if paused:
                    controller.pauseMessage(first, False)
            finally:
                if resume is not None:
                    resume.restoring = False
                if queues is not None:
                    queues.starting = False
            if paused:
                self.plugin.last_song = self.plugin.song_identity(first)
                self.plugin.update_pill()
                _log("resume: library queue restored paused (%d of %d songs, %.0f%%, built %.0f ms)" % (
                    timing["songs"], total, progress * 100.0, timing["built"] * 1000))
            else:
                _log("queue: %d of %d songs via %s, waited %.0f ms, built %.0f ms, setPlaylist %.0f ms" % (
                    timing["songs"], total, timing["way"], timing["waited"] * 1000, timing["built"] * 1000,
                    (time.monotonic() - started) * 1000))
        except Exception as e:
            self.plugin.report("play", e)

    def _build_rest(self, generation, queue, offset, first_id):
        """One part of the rest of the queue per step: other work on this thread gets its turn in between."""
        if generation != self.queue_generation:
            return
        try:
            items, _ = self._messages(queue[offset:offset + QUEUE_CHUNK])
            run_on_ui_thread(lambda: self._append(generation, items, first_id))
            if offset + QUEUE_CHUNK < len(queue):
                run_on_work(lambda: self._build_rest(generation, queue, offset + QUEUE_CHUNK, first_id))
        except Exception as e:
            _log("queue part %d failed to build: %s" % (offset, e))
            failure = e
            run_on_ui_thread(lambda: self.plugin.report("queue", failure))

    def _append(self, generation, items, first_id, earlier=False, kept=False):
        """Songs that come after everything already queued, in the order the list had them.

        MediaController keeps a library queue sorted by id from the largest down and walks it towards index 0,
        so later songs (larger ids) go in front and the current position moves by as many.
        """
        if generation != self.queue_generation:
            _log("queue part dropped: a newer queue started")
            return
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            table = self.plugin.media_fields.get(controller, "playlistMap")
            if table is None or not table.containsKey(JInteger(first_id)):
                # the queue was replaced from somewhere else in the meantime
                _log("queue part dropped: song %d is no longer queued (map %s)" % (
                    first_id, "missing" if table is None else table.size()))
                return
            config, playlist, active = self._active_list(controller)
            Collections = jclass("java.util.Collections")
            newest_first = jclass("java.util.ArrayList")(items)
            Collections.reverse(newest_first)
            count = items.size()
            number = controller.getPlayingMessageObjectNum()
            if kept:
                # a queue in the order it played mixed: the list stays sorted by id, the mixed one takes the songs as
                # they come, the later ones in front of the playing song and the earlier ones behind everything
                playlist.addAll(items)
                sculpt_method("sculpt.Queue", "sortNewestFirst").invoke(None, playlist)
                if config.shuffleMusic is True:
                    if earlier:
                        active.addAll(newest_first)
                    else:
                        active.addAll(0, newest_first)
                        self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + count)
                else:
                    # shuffle was switched off while the queue was still being built
                    at = playlist.indexOf(controller.getPlayingMessageObject())
                    if at >= 0:
                        self.plugin.media_fields.set_int(controller, "currentPlaylistNum", at)
            elif earlier and not config.shuffleMusic:
                # songs of a smaller id: behind the others in the list that goes from the largest down
                if config.playOrderReversed:
                    playlist.addAll(0, items)
                    self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + count)
                else:
                    playlist.addAll(newest_first)
            elif config.shuffleMusic:
                mixed = jclass("java.util.ArrayList")(items)
                Collections.shuffle(mixed)
                playlist.addAll(0, newest_first)
                active.addAll(0, mixed)
                self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + count)
            elif config.playOrderReversed:
                playlist.addAll(items)
            else:
                playlist.addAll(0, newest_first)
                self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + count)
            for i in range(count):
                message = items.get(i)
                table.put(JInteger(message.getId()), message)
            _log("queue part: +%d songs, %d queued" % (count, playlist.size()))
            player = self.plugin.player
            if player is not None and player.queue_visible():
                player.queue_screen.refresh_soon()
        except Exception as e:
            _log("queue part failed: %s" % e)
            self.plugin.report("queue", e)

    def _active_list(self, controller):
        config = jclass("org.telegram.messenger.SharedConfig")
        playlist = controller.getPlaylist()
        active = self.plugin.media_fields.get(controller, "shuffledPlaylist") if config.shuffleMusic else playlist
        return config, playlist, active

    def _remember(self, controller, config, playlist, message):
        if config.shuffleMusic:
            playlist.add(message)
        table = self.plugin.media_fields.get(controller, "playlistMap")
        if table is not None:
            table.put(JInteger(message.getId()), message)

    def insert_message(self, message, next_song):
        """A song from a chat, next or at the end of what plays now; nothing plays: it starts. True if it started."""
        controller = jclass("org.telegram.messenger.MediaController").getInstance()
        if controller.getPlayingMessageObject() is None:
            controller.playMessage(message)
            return True
        playing = controller.getPlayingMessageObject()
        if playing.getId() == message.getId() and playing.getDialogId() == message.getDialogId():
            return False
        self._take_out(controller, message)
        self._insert(controller, message, next_song)
        return False

    def _take_out(self, controller, message):
        """A chat's song that is in the queue already moves: twice the same message would confuse the player."""
        _, playlist, active = self._active_list(controller)
        key = (message.getDialogId(), message.getId())
        for items in (playlist, self.plugin.media_fields.get(controller, "shuffledPlaylist")):
            for i in range(items.size() - 1 if items is not None else -1, -1, -1):
                other = items.get(i)
                if other.getId() == key[1] and other.getDialogId() == key[0]:
                    items.remove(other)
        index = active.indexOf(controller.getPlayingMessageObject()) if active is not None else -1
        if index >= 0:
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)

    def _insert(self, controller, message, next_song):
        """As play_next and play_last do for a library song: the normal order plays toward index 0."""
        config, playlist, active = self._active_list(controller)
        number = controller.getPlayingMessageObjectNum()
        if active is None or number < 0 or number >= active.size():
            return
        if config.playOrderReversed != profile_order(controller):
            active.add(number + 1 if next_song else active.size(), message)
        else:
            active.add(number if next_song else 0, message)
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + 1)
        self._remember(controller, config, playlist, message)
        if next_song:
            self._pin(message)

    def play_next(self, track):
        controller = jclass("org.telegram.messenger.MediaController").getInstance()
        if controller.getPlayingMessageObject() is None:
            self.play([track], 0)
            return
        message = self.message_for(track)
        config, playlist, active = self._active_list(controller)
        number = controller.getPlayingMessageObjectNum()
        if active is None or number < 0 or number >= active.size():
            return
        if config.playOrderReversed != profile_order(controller):
            active.add(number + 1, message)
        else:
            # the next song is at index - 1: the new one goes before the current, which shifts by one
            active.add(number, message)
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + 1)
        self._remember(controller, config, playlist, message)
        self._pin(message)

    def _pin(self, message):
        """A song put next by hand keeps its place in smart shuffle (smart_shuffle.py)."""
        smart = getattr(self.plugin, "smart", None)
        if smart is not None:
            smart.pin(message)

    def play_last(self, track):
        controller = jclass("org.telegram.messenger.MediaController").getInstance()
        if controller.getPlayingMessageObject() is None:
            self.play([track], 0)
            return
        message = self.message_for(track)
        config, playlist, active = self._active_list(controller)
        number = controller.getPlayingMessageObjectNum()
        if active is None or number < 0:
            return
        if config.playOrderReversed != profile_order(controller):
            active.add(message)
        else:
            # the list plays from its end towards index 0
            active.add(0, message)
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", number + 1)
        self._remember(controller, config, playlist, message)


class ListenTimer:
    """Counts what is really heard: a song joins the history after 30 seconds, or half of a shorter one."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.running = False
        self.stopped = False
        self.path = None
        self.listened = 0.0
        self.counted = False
        self.last = 0.0
        self.length = 0.0  # the song's length in seconds
        self.heard_at = 0.0  # when it was last heard playing: a song left long after a pause was not skipped
        self.progress = 0.0  # how far into the song it was last heard (0..1): one left near its end was not skipped

    def kick(self):
        if self.running or self.stopped:
            return
        self.running = True
        self.last = time.monotonic()
        run_on_ui_thread(self.tick, LISTEN_TICK_MS)

    def tick(self):
        try:
            controller = jclass("org.telegram.messenger.MediaController").getInstance()
            message = controller.getPlayingMessageObject()
            stats = getattr(self.plugin, "stats", None)
            if self.stopped or message is None or controller.isMessagePaused():
                self.running = False
                if stats is not None:
                    stats.save()  # a pause ends a stretch of listening: it is kept now, not a minute later
                return
            now = time.monotonic()
            if stats is not None:
                stats.add(message, min(now - self.last, LISTEN_TICK_MS / 1000.0 + 1.0))
            path = local_path(message)
            if path != self.path:
                endless = getattr(self.plugin, "endless", None)
                ended = self.length > 0 and self.length * (1.0 - self.progress) < 30.0
                if endless is not None and self.path is not None and now - self.heard_at < 20.0 and not ended:
                    endless.song_left(self.path, self.listened, self.length)
                self.path = path
                self.listened = 0.0
                self.counted = False
                self.length = float(message.getDuration() or 0.0)
            else:
                self.listened += min(now - self.last, LISTEN_TICK_MS / 1000.0 + 1.0)
            self.heard_at = now
            self.last = now
            self.progress = float(getattr(message, "audioProgress", 0.0) or 0.0)
            if path is not None and not self.counted:
                duration = float(message.getDuration() or 0.0)
                if self.listened >= min(LISTEN_SECONDS, duration / 2.0 if duration > 0 else LISTEN_SECONDS):
                    self.counted = True
                    self.plugin.music.add_history(path)
            resume = getattr(self.plugin, "resume", None)
            if resume is not None:
                resume.on_tick()
            run_on_ui_thread(self.tick, LISTEN_TICK_MS)
        except Exception as e:
            self.running = False
            self.plugin.report("listen", e)
