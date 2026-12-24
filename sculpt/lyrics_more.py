# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""LyricFy's lookup behind the player's own lyrics screen, ahead of the client's.

exteraGram (13.2) searches its providers in LyricsRepository.request, on its lyrics thread. LyricFy looks first (its
cache, the .lrc in Saved Messages, its search, its server) and hands back TTML; exteraGram's own TtmlLyricsReader
turns it into Lyrics with words, voices and backing lines, and the client caches and shows it like any other find.
Only when LyricFy has nothing timed does the client's own search run, and the better of the two is shown.

What the client found before LyricFy was first (its memory, its disk cache, its "no lyrics" marks) would keep LyricFy
from ever being asked: until LyricFy has looked for a song once, its marks and anything short of word timing in its
caches are passed over (loadLyrics, readDisk). The songs LyricFy has looked for are kept in a file, so that happens
once per song. (LyricsRepository.key itself cannot be hooked: ART inlines it into its callers.)

exteraGram 13.1 (AyuGram) has neither request(...) nor the TTML reader: there LyricFy answers requestLrclib, before
LRCLIB is asked, and its text goes in as LRC timed by lines (that client keeps no word timings). Its key is
TrackQuery.key().
"""

import json
import os
import threading
import time
import xml.etree.ElementTree as ElementTree

from java import jclass
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import PLAYER_COVERS, _java_class, _log
from .storage import data_dir

LYRICS = "com.exteragram.messenger.player.lyrics.Lyrics"
READER = "com.exteragram.messenger.player.lyrics.TtmlLyricsReader"
OUTCOME = "com.exteragram.messenger.player.lyrics.LyricsRepository$Outcome"
REPOSITORY = "com.exteragram.messenger.player.lyrics.LyricsRepository"
TRACK_QUERY = "com.exteragram.messenger.player.TrackQuery"
MEDIA_CONTROLLER = "org.telegram.messenger.MediaController"
TRIED_FILE = "lyricfy_tried.json"
STAMPS_FILE = "lyricfy_stamps.json"
RENEW_FILE = "lyricfy_renew.json"
RENEW_MAX = 200
TRIED_MAX = 800
LOOKUP_BUDGET = 7.0  # seconds the client's own search waits for LyricFy's; what LyricFy finds later is in its cache
FROM_NETWORK = 1

MODE_OFF = 0  # Settings -> Lyrics -> "LyricFy": not used
MODE_PLAYER = 1  # its lookup behind the player's lyrics screen, its viewer behind a button there
MODE_VIEWER = 2  # the lyrics button opens LyricFy's own viewer


TTML = "{http://www.w3.org/ns/ttml}"
TTML_ROLE = "{http://www.w3.org/ns/ttml#metadata}role"


def _seconds(clock):
    """A TTML time: "12.5s", "01:02.345" or "1:01:02.345"."""
    clock = clock.strip()
    if clock.endswith("s") and ":" not in clock:
        return float(clock[:-1])
    total = 0.0
    for part in clock.split(":"):
        total = total * 60 + float(part)
    return total


def _line_text(element):
    """The words of a <p>, without its backing lines (<span ttm:role="x-bg">)."""
    pieces = [element.text or ""]
    for child in element:
        if child.get(TTML_ROLE) != "x-bg":
            pieces.append(_line_text(child))
        pieces.append(child.tail or "")
    return "".join(pieces)


def ttml_to_lrc(ttml):
    """LRC timed by lines from LyricFy's TTML, for a client without a TTML reader; None when the lines have no times."""
    lines = []
    for paragraph in ElementTree.fromstring(ttml.encode("utf-8")).iter(TTML + "p"):
        text = " ".join(_line_text(paragraph).split())
        begin = paragraph.get("begin")
        if not text:
            continue
        if begin is None:
            return None
        seconds = max(0.0, _seconds(begin))
        lines.append("[%02d:%05.2f]%s" % (int(seconds // 60), seconds % 60, text))
    return "\n".join(lines) or None


def mode(plugin):
    return int(plugin.get_setting("lyricfy_mode", MODE_PLAYER))


_FLAGS = {}


def _flag(lyrics, name):
    """A boolean field of Lyrics. Read through java.lang.reflect.Field: Lyrics also has static methods synced(...)
    and instrumental(...), and Chaquopy's lyrics.synced is that method (always true), not the field."""
    if name not in _FLAGS:
        try:
            _FLAGS[name] = _java_class(LYRICS).getField(name)
        except Exception:
            _FLAGS[name] = None  # 13.1 has no timedWords: its lyrics are never timed by words
    field = _FLAGS[name]
    return field is not None and bool(field.getBoolean(lyrics))


def rank(lyrics):
    """As LyricsRepository.rank: 3 timed by words, 2 by lines, 1 plain text, 0 nothing."""
    if lyrics is None:
        return 0
    if _flag(lyrics, "timedWords"):
        return 3
    if _flag(lyrics, "synced"):
        return 2
    return 0 if _flag(lyrics, "instrumental") else 1


class Upgrade:
    def __init__(self, plugin):
        self.plugin = plugin
        self.read = None
        self.make = None
        self.lyrics_of = None
        self.parse = None
        self.memory = None  # LyricsRepository.memory and .missing, the client's LruCaches
        self.missing = None
        self.tried = None  # keys LyricFy has looked for, oldest first
        self.unsure = set()  # keys whose cached client finds wait for LyricFy's look
        # keys LyricFy asked to show again (the listener's choice, a late upgrade): the client's copy, however well
        # timed, is passed over once, and LyricFy's text is the answer of the next request
        self.forced = set()
        # the client keeps LyricFy's text with the shift of every text already in its times: key -> that shift ("" is
        # none and is not written). After another shift is set the copy is passed over once (recheck)
        self.stamps = None
        self.stale = set()
        # songs LyricFy got another text for while they were not playing, "title\nartist": renewed when they come
        self.renew = None
        self.late = set()  # keys whose text came after LOOKUP_BUDGET and was shown again: once each
        self.broken = False
        self.pending = None  # (thread, Lyrics): LyricFy's plain text, waiting for the client's search

    def source(self):
        if self.plugin.modules is None or mode(self.plugin) == MODE_OFF:
            return None
        return self.plugin.modules.get("lyrics_source")

    def prepare(self):
        if self.parse is None:
            from java.lang import String, Class
            loader = _java_class(LYRICS).getClassLoader()
            try:
                reader = Class.forName(READER, False, loader)
                method = reader.getDeclaredMethod("read", String, JInteger.TYPE, String, jclass("java.util.Locale"))
                method.setAccessible(True)
                outcome = Class.forName(OUTCOME, False, loader)
                constructor = outcome.getDeclaredConstructor(Class.forName(LYRICS, False, loader), JBoolean.TYPE, JBoolean.TYPE)
                constructor.setAccessible(True)
                field = outcome.getDeclaredField("lyrics")
                field.setAccessible(True)
            except Exception:
                method = constructor = field = None  # 13.1: LyricFy answers requestLrclib instead (legacy_lookup)
            parse = Class.forName(LYRICS, False, loader).getMethod("parse", String, JInteger.TYPE, String)
            repository = Class.forName(REPOSITORY, False, loader)
            caches = []
            for name in ("memory", "missing"):
                cache = repository.getDeclaredField(name)
                cache.setAccessible(True)
                caches.append(cache.get(None))
            self.memory, self.missing = caches
            self.read, self.make, self.lyrics_of, self.parse = method, constructor, field, parse

    def ready(self):
        """LyricFy's lookup function, once the client's classes are at hand; None when it is off or missing."""
        if self.broken:
            return None
        find = self.source()
        if find is None:
            return None
        try:
            self.prepare()
        except Exception as e:
            self.broken = True  # another client build: the player's search stays as it is
            _log("lyricfy lookup unavailable: %s" % e)
            return None
        return find

    def tried_keys(self):
        if self.tried is None:
            try:
                with open(os.path.join(data_dir(), TRIED_FILE), "r", encoding="utf-8") as f:
                    self.tried = [str(key) for key in json.load(f)][-TRIED_MAX:]
            except Exception:
                self.tried = []
            self.tried_set = set(self.tried)
        return self.tried_set

    def stamp(self):
        """The shift and switches LyricFy makes its texts with now ("lyrics_stamp", LyricFy 1.9.3 on), "" at default."""
        give = self.plugin.modules.get("lyrics_stamp") if self.plugin.modules is not None else None
        return str(give() or "") if give is not None else ""

    def kept_stamps(self):
        if self.stamps is None:
            try:
                with open(os.path.join(data_dir(), STAMPS_FILE), "r", encoding="utf-8") as f:
                    self.stamps = {str(key): str(stamp) for key, stamp in json.load(f).items()}
            except Exception:
                self.stamps = {}
        return self.stamps

    def stamped(self, key, stamp):
        stamps = self.kept_stamps()
        if stamps.get(key, "") == stamp:
            return
        stamps.pop(key, None)
        if stamp:
            stamps[key] = stamp
        while len(stamps) > TRIED_MAX:
            stamps.pop(next(iter(stamps)))
        try:
            path = os.path.join(data_dir(), STAMPS_FILE)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(stamps, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except Exception as e:
            _log("lyricfy stamps: %s" % e)

    def renewed(self):
        if self.renew is None:
            try:
                with open(os.path.join(data_dir(), RENEW_FILE), "r", encoding="utf-8") as f:
                    self.renew = [str(name) for name in json.load(f)]
            except Exception:
                self.renew = []
        return self.renew

    def set_renew(self, name, on):
        names = [n for n in self.renewed() if n != name] + ([name] if on else [])
        self.renew = names[-RENEW_MAX:]
        try:
            path = os.path.join(data_dir(), RENEW_FILE)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.renew, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except Exception as e:
            _log("lyricfy renew: %s" % e)

    def recheck(self, query):
        """The client's copy of a LyricFy text made with another shift than now, or of a song LyricFy has another text
        for since (refresh), is forgotten: LyricFy is asked again. UI thread."""
        key = self.key_of(query)
        name = "%s\n%s" % (query.title() or "", query.artist() or "")
        if name in self.renewed():
            self.set_renew(name, False)
        elif key not in self.tried_keys() or self.kept_stamps().get(key, "") == self.stamp():
            return
        self.stale.add(key)  # its disk copy (after_read_disk)
        self.missing.remove(key)
        self.memory.remove(key)

    def looked(self, key, stamp=""):
        """LyricFy has looked for this song: from now on the client's caches answer for it. Lyrics thread."""
        self.unsure.discard(key)
        self.stale.discard(key)
        self.stamped(key, stamp)
        if key in self.tried_keys():
            return
        self.tried.append(key)
        self.tried_set.add(key)
        if len(self.tried) > TRIED_MAX:
            self.tried_set.discard(self.tried.pop(0))
        try:
            path = os.path.join(data_dir(), TRIED_FILE)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.tried, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except Exception as e:
            _log("lyricfy tried: %s" % e)

    @staticmethod
    def key_of(query):
        try:
            return str(jclass(REPOSITORY).key(query))
        except Exception:
            return str(query.key())  # 13.1: the key is TrackQuery's own

    def before_load(self, param):
        """Before MusicPlayerSheet.loadLyrics (UI thread): a song LyricFy has not looked for yet loses the client's
        "no lyrics" mark and anything short of word timing in its memory, so the search runs, LyricFy first."""
        if self.ready() is None:
            return
        playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        query = jclass(TRACK_QUERY).forMessage(playing) if playing is not None else None
        if query is None:
            return
        self.step_aside(query)

    def step_aside(self, query):
        """A song LyricFy has not looked for yet loses the client's "no lyrics" mark and anything short of word timing
        in its memory (UI thread): the next load or fetch of it asks LyricFy first. Also for the next song's text
        looked for ahead (lyrics_next.py)."""
        self.recheck(query)
        key = self.key_of(query)
        if key in self.tried_keys() or key in self.unsure:
            return
        self.unsure.add(key)
        self.missing.remove(key)
        hit = self.memory.get(key)
        if hit is not None and rank(hit) < 3:
            self.memory.remove(key)

    def skip_tags(self, param):
        """Before LyricsRepository.fromTags(message) (UI thread): a text written in the file's tags is shown before
        any search, so LyricFy's buttons could never replace it. Once the listener used them for this song (or
        LyricFy asked to show it again), LyricFy's text is shown instead. So it is over a text a service gave and
        nobody edited (lyrics_save.source_of), when LyricFy has it by words or lines and the file does not."""
        message = param.args[0] if param.args else None
        if message is None or self.ready() is None:
            return
        query = jclass(TRACK_QUERY).forMessage(message)
        if query is None:
            return
        title, artist = str(query.title() or ""), str(query.artist() or "")
        chosen = self.plugin.modules.get("lyrics_chosen") if self.plugin.modules is not None else None
        if self.key_of(query) in self.forced or (chosen is not None and chosen(title, artist, int(query.duration()))):
            param.setResult(None)
            return
        better = self.plugin.modules.get("lyrics_better") if self.plugin.modules is not None else None  # LyricFy 1.9.8 on
        if better is None:
            return
        from .lyrics_save import source_of
        info = jclass(PLAYER_COVERS).getPlayingAudioInfo(message)
        kept = source_of(str(info.getLyrics() or "")) if info is not None else None
        if kept is not None and better(title, artist, int(query.duration()), kept[1]):
            param.setResult(None)

    def refresh(self, title, artist):
        """LyricFy found a better text after the client showed one (its late upgrade): the client forgets what it has
        for the song and loads again, LyricFy first; a song not playing now does so when it comes. Any thread."""
        from android_utils import run_on_ui_thread

        def run():
            try:
                if self.ready() is None:
                    return
                playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
                query = jclass(TRACK_QUERY).forMessage(playing) if playing is not None else None
                if query is None or str(query.title() or "") != title or str(query.artist() or "") != artist:
                    self.set_renew("%s\n%s" % (title, artist), True)
                    return
                key = self.key_of(query)
                self.unsure.add(key)  # the client's disk copy is passed over once (after_read_disk)
                self.forced.add(key)  # whatever its timing: it once kept the client from asking LyricFy at all
                self.missing.remove(key)
                self.memory.remove(key)
                if self.reload(query):
                    _log("lyricfy: a better text for %s - %s, shown again" % (artist, title))
            except Exception as e:
                _log("lyricfy refresh: %s" % e)

        run_on_ui_thread(run)

    def reload(self, query):
        """The playing song's lyrics loaded again in the popup and in the open player (UI thread). True: in the player."""
        popup = getattr(self.plugin, "popup", None)
        if popup is not None:
            popup.lyrics_changed(query)
        player = self.plugin.player
        sheet = player.sheet if player is not None else None
        if sheet is None:
            return False
        load = _java_class("com.exteragram.messenger.player.MusicPlayerSheet").getDeclaredMethod("loadLyrics", JBoolean.TYPE)
        load.setAccessible(True)
        load.invoke(sheet, JBoolean(True))
        return True

    def restamp(self):
        """LyricFy's shift of every text is another now: the playing song's text is shown with it. Any thread."""
        from android_utils import run_on_ui_thread

        def run():
            try:
                if self.ready() is None:
                    return
                playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
                query = jclass(TRACK_QUERY).forMessage(playing) if playing is not None else None
                if query is not None:
                    self.recheck(query)
                    self.reload(query)
                    _log("lyricfy: every text is made anew (%s)" % (self.stamp() or "defaults"))
            except Exception as e:
                _log("lyricfy shift: %s" % e)

        run_on_ui_thread(run)

    def after_read_disk(self, param):
        """After LyricsRepository.readDisk(key): what the client saved for a song LyricFy has not looked for counts
        only if it is timed by words."""
        if not param.args:
            return
        key = str(param.args[0])
        if key in self.forced or key in self.stale or (key in self.unsure and rank(param.getResult()) < 3):
            param.setResult(None)

    def convert(self, found):
        """exteraGram's Lyrics from what LyricFy found: its TTML, or its plain text when the lines have no timings
        (TtmlLyricsReader drops those)."""
        if not found:
            return None
        lyrics = None
        if found.get("synced") and self.read is None:
            lrc = ttml_to_lrc(found["ttml"])  # 13.1: lines only
            if lrc:
                lyrics = self.parse.invoke(None, lrc, JInteger(FROM_NETWORK), found["source"])
        elif found.get("synced"):
            lyrics = self.read.invoke(None, found["ttml"], JInteger(FROM_NETWORK), found["source"],
                                      jclass("java.util.Locale").getDefault())
        if lyrics is None and found.get("plain"):
            lyrics = self.parse.invoke(None, found["plain"], JInteger(FROM_NETWORK), found["source"])
        if lyrics is None:
            _log("lyricfy found %s (synced %s, %d chars of TTML, %d of text) but it reads as nothing" % (
                found.get("source"), found.get("synced"), len(found.get("ttml") or ""), len(found.get("plain") or "")))
        return lyrics

    def before_request(self, param):
        """Before LyricsRepository.request(query, providers, early): LyricFy first. A timed text is the answer and
        the client does not search; plain text waits for the client's search (after_request) to be beaten."""
        query = param.args[0] if param.args else None
        if query is None or not str(query.getClass().getName()).endswith("TrackQuery"):
            return  # another request(...) of LyricsRepository: the providers' own HTTP calls, inside the search
        self.pending = None
        first = self.look_first(query)
        if first is None:
            return
        forced, lyrics = first
        if rank(lyrics) >= 2 or (forced and lyrics is not None):
            # a text LyricFy was asked to show (the listener's pick) stands even if the client's search does better
            param.setResult(self.make.newInstance(lyrics, JBoolean(False), JBoolean(True)))
        elif lyrics is not None:
            self.pending = (threading.get_ident(), lyrics)

    def legacy_lookup(self, param):
        """Before LyricsRepository.requestLrclib(query) in exteraGram 13.1, which has no request(...): LyricFy's find
        is the answer. A text without timings still lets the client's lrcmux look for timed lines. True: answered."""
        if self.ready() is None or self.make is not None or not param.args:
            return False
        first = self.look_first(param.args[0])
        if first is None or first[1] is None:
            return False
        param.setResult(first[1])
        return True

    def look_first(self, query):
        """LyricFy's find for the query as the client's Lyrics, on the client's lyrics thread: (forced, Lyrics or
        None), or None when LyricFy is off or still looking after LOOKUP_BUDGET."""
        find = self.ready()
        if find is None:
            return None
        title = str(query.title() or "")
        artist = str(query.artist() or "")
        key = self.key_of(query)
        forced = key in self.forced
        self.forced.discard(key)
        stamp = self.stamp()
        started = time.monotonic()
        box = {}
        done = threading.Event()
        gone = threading.Event()  # nobody waits for this look any more

        def look():
            try:
                box["found"] = find(title, artist, int(query.duration()))
            except Exception as e:
                box["error"] = e
            finally:
                done.set()
            found = box.get("found")
            if gone.is_set() and found and key not in self.late:
                self.late.add(key)
                if (3 if found.get("words") else 2 if found.get("synced") else 1) > rank(self.memory.get(key)):
                    self.refresh(title, artist)

        threading.Thread(target=look, name="succubus-lyricfy", daemon=True).start()
        if not done.wait(LOOKUP_BUDGET):
            # Not marked as looked: LyricFy's cache answers the next time, at the latest when this look ends (look)
            gone.set()
            _log("lyricfy first: %s - %s: still looking after %.0f s, the client searches meanwhile" % (
                artist, title, LOOKUP_BUDGET))
            return None
        if "error" in box:
            raise box["error"]
        found = box.get("found")
        lyrics = self.convert(found)
        took = time.monotonic() - started
        _log("lyricfy first: %s - %s: %s, rank %d in %.1f s" % (artist, title, "found" if found else "nothing",
                                                                  rank(lyrics), took))
        self.looked(key, stamp)
        return forced, lyrics

    def after_request(self, param):
        """After the client's own search: LyricFy's plain text stays unless the client found better."""
        query = param.args[0] if param.args else None
        if query is None or not str(query.getClass().getName()).endswith("TrackQuery"):
            return
        pending, self.pending = self.pending, None
        if pending is None or pending[0] != threading.get_ident() or self.make is None:
            return
        outcome = param.getResult()
        found = self.lyrics_of.get(outcome) if outcome is not None else None
        if rank(pending[1]) >= rank(found):
            param.setResult(self.make.newInstance(pending[1], JBoolean(False), JBoolean(True)))
