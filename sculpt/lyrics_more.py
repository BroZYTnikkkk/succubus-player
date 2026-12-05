# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""LyricFy's lookup behind the player's own lyrics screen, ahead of the client's.

exteraGram (13.2) searches its providers in LyricsRepository.request, on its lyrics thread. LyricFy looks first (its
cache, the .lrc in Saved Messages, its search, its server) and hands back TTML; exteraGram's own TtmlLyricsReader
turns it into Lyrics with words, voices and backing lines, and the client caches and shows it like any other find.
Only when LyricFy has nothing timed does the client's own search run, and the better of the two is shown.

The client's lyrics cache is keyed by the song and its providers (LyricsRepository.key): with LyricFy on, the key
gets a mark of its own, so texts the client found before LyricFy was first do not stand in its way.
"""

import threading
import time

from java import jclass
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import _log

LYRICS = "com.exteragram.messenger.player.lyrics.Lyrics"
READER = "com.exteragram.messenger.player.lyrics.TtmlLyricsReader"
OUTCOME = "com.exteragram.messenger.player.lyrics.LyricsRepository$Outcome"
FROM_NETWORK = 1

MODE_OFF = 0  # Settings -> Lyrics -> "LyricFy": not used
MODE_PLAYER = 1  # its lookup behind the player's lyrics screen, its viewer behind a button there
MODE_VIEWER = 2  # the lyrics button opens LyricFy's own viewer
KEY_MARK = "\u0003lyricfy"


def mode(plugin):
    return int(plugin.get_setting("lyricfy_mode", MODE_PLAYER))


def rank(lyrics):
    """As LyricsRepository.rank: 3 timed by words, 2 by lines, 1 plain text, 0 nothing."""
    if lyrics is None:
        return 0
    if lyrics.timedWords:
        return 3
    if lyrics.synced:
        return 2
    return 0 if lyrics.instrumental else 1


class Upgrade:
    def __init__(self, plugin):
        self.plugin = plugin
        self.read = None
        self.make = None
        self.lyrics_of = None
        self.broken = False
        self.pending = None  # (thread, Lyrics): LyricFy's plain text, waiting for the client's search

    def source(self):
        if self.plugin.modules is None or mode(self.plugin) == MODE_OFF:
            return None
        return self.plugin.modules.get("lyrics_source")

    def prepare(self):
        if self.read is None:
            from java.lang import String, Class
            loader = jclass(LYRICS).getClassLoader()
            reader = Class.forName(READER, False, loader)
            method = reader.getDeclaredMethod("read", String, JInteger.TYPE, String, jclass("java.util.Locale"))
            method.setAccessible(True)
            outcome = Class.forName(OUTCOME, False, loader)
            constructor = outcome.getDeclaredConstructor(Class.forName(LYRICS, False, loader), JBoolean.TYPE, JBoolean.TYPE)
            constructor.setAccessible(True)
            field = outcome.getDeclaredField("lyrics")
            field.setAccessible(True)
            self.read, self.make, self.lyrics_of = method, constructor, field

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

    def after_key(self, param):
        """After LyricsRepository.key(query, providers): LyricFy's finds are cached apart from the client's."""
        if self.source() is not None:
            result = param.getResult()
            if result is not None:
                param.setResult(str(result) + KEY_MARK)

    def convert(self, found):
        if not found:
            return None
        return self.read.invoke(None, found["ttml"], JInteger(FROM_NETWORK), found["source"],
                                jclass("java.util.Locale").getDefault())

    def before_request(self, param):
        """Before LyricsRepository.request(query, providers, early): LyricFy first. A timed text is the answer and
        the client does not search; plain text waits for the client's search (after_request) to be beaten."""
        self.pending = None
        find = self.ready()
        if find is None:
            return
        query = param.args[0]
        title = str(query.title() or "")
        artist = str(query.artist() or "")
        started = time.monotonic()
        lyrics = self.convert(find(title, artist, int(query.duration())))
        took = time.monotonic() - started
        _log("lyricfy first: %s - %s: rank %d in %.1f s" % (artist, title, rank(lyrics), took))
        if rank(lyrics) >= 2:
            param.setResult(self.make.newInstance(lyrics, JBoolean(False), JBoolean(True)))
        elif lyrics is not None:
            self.pending = (threading.get_ident(), lyrics)

    def after_request(self, param):
        """After the client's own search: LyricFy's plain text stays unless the client found better."""
        pending, self.pending = self.pending, None
        if pending is None or pending[0] != threading.get_ident() or self.make is None:
            return
        outcome = param.getResult()
        found = self.lyrics_of.get(outcome) if outcome is not None else None
        if rank(pending[1]) >= rank(found):
            param.setResult(self.make.newInstance(pending[1], JBoolean(False), JBoolean(True)))
