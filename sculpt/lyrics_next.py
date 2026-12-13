# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The next song's lyrics: looked up while this one plays, and joined to this one's through a crossfade.

Ahead (ROADMAP P-82): a while into each song, the client's own LyricsRepository.fetch runs for the song that comes
next, on its network queue, LyricFy first through the request hooks (lyrics_more.py). What it finds stays in the
client's memory and disk cache, so the lyrics screen has the text the moment the song changes.

Through a crossfade (P-83, an experimental feature of developer mode): a crossfade switches the playing song at its
start, while the old song is still heard, and the lyrics screen jumped to the new text at once. Now the old text plays
on, timed on the new song's clock (sculpt.LyricsJoin), a line with the next song's name follows, then its own text,
in one list. Without a text for the next song the old lines stay, the last one to the end."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass
from java.lang import Float as JFloat, Long as JLong

from .common import CONFIG, MEDIA_CONTROLLER, _java_class, _log, sculpt_method
from .devmode import feature
from .lyrics_more import REPOSITORY, TRACK_QUERY, _flag

AHEAD_MS = 15000  # how long into a song the next one's text is looked for: the playing song's own search goes first
STATE_READY = 3  # LyricsView.STATE_READY
FEATURE = "lyrics_mix"
SHEET = "com.exteragram.messenger.player.MusicPlayerSheet"

_callback_class = []


def _callback(action):
    """A LyricsRepository.Callback that calls action(lyrics, status); built once, the client's class at hand."""
    if not _callback_class:
        class Done(dynamic_proxy(jclass(REPOSITORY + "$Callback"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onResult(self, lyrics, status):
                try:
                    self.action(lyrics, int(status))
                except Exception as e:
                    _log("lyrics ahead: %s" % e)

        _callback_class.append(Done)
    return _callback_class[0](action)


def _identity(message):
    return (int(message.getId()), int(message.getDialogId())) if message is not None else None


class Mix:
    """One crossfade: the old song's text and how its clock lands on the new one's."""

    def __init__(self, song, lyrics, old_at, new_at, rate, fade_ms, divider):
        self.song = song  # identity of the song that comes in
        self.lyrics = lyrics
        self.old_at, self.new_at, self.rate, self.fade_ms = old_at, new_at, rate, fade_ms
        self.divider = divider
        self.made = None  # the joined text last handed to the screen
        self.alone = None  # the old text alone, while the next one has none (yet)


class LyricsNext:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.fetched = None  # identity of the song whose text was last looked for ahead
        self.mix = None
        self.show_method = None
        self.lyrics_view_fields = None

    # -- ahead (P-82)

    def song_started(self):
        self.token += 1
        token = self.token
        mix = self.mix
        if mix is not None and _identity(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()) != mix.song:
            self.mix = None  # another song than the crossfade's: its text is its own
        run_on_ui_thread(lambda: self.look_ahead(token), AHEAD_MS)

    def look_ahead(self, token):
        if token != self.token:
            return
        try:
            self._look_ahead()
        except Exception as e:
            _log("lyrics ahead: %s" % e)

    def _look_ahead(self):
        if not bool(jclass(CONFIG).getLyricsOnline()):
            return  # the client looks for no text online either
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if playing is None or not playing.isMusic():
            return
        from .transitions import next_song
        following = next_song(self.plugin, controller, playing)
        if following is None or not following.isMusic():
            return
        song = _identity(following)
        if song == self.fetched:
            return
        repository = jclass(REPOSITORY)
        if repository.fromTags(following) is not None:
            return  # the file's own text wins, nothing to look for
        query = jclass(TRACK_QUERY).forMessage(following)
        if query is None:
            return
        upgrade = getattr(self.plugin, "lyrics_upgrade", None)
        if upgrade is not None and upgrade.ready() is not None:
            upgrade.step_aside(query)  # a song LyricFy has not looked for yet: its search runs, not the old caches
        if repository.getCached(query) is not None or repository.isKnownMissing(query):
            return
        self.fetched = song
        title, artist = str(query.title() or ""), str(query.artist() or "")
        repository.fetch(query, _callback(lambda lyrics, status: _log("lyrics ahead: %s - %s: %s" % (
            artist, title, "found" if lyrics is not None else "nothing (%d)" % status))))

    # -- through a crossfade (P-83)

    def mix_starting(self, message, following, plan, fade_ms, old_at_ms):
        """Right before a crossfade switches to the next song (UI thread): the old text is kept for the screen."""
        self.mix = None
        if fade_ms <= 0 or following is None or not feature(self.plugin, FEATURE):
            return
        lyrics = self.shown_lyrics(message)
        if lyrics is None or not _flag(lyrics, "synced") or _flag(lyrics, "instrumental"):
            return
        query = jclass(TRACK_QUERY).forMessage(following)
        title = str(query.title() or "") if query is not None else ""
        artist = str(query.artist() or "") if query is not None else ""
        divider = "%s — %s" % (title, artist) if title and artist else (title or artist or "...")
        new_at = int(plan.incoming_start * 1000) if plan is not None else 0
        rate = float(plan.rate) if plan is not None else 1.0
        self.mix = Mix(_identity(following), lyrics, int(old_at_ms), new_at, rate, int(fade_ms), divider)
        _log("lyrics mix: %d ms, the old text from %d ms lands at %d ms of the next song" % (fade_ms, old_at_ms, new_at))

    def shown_lyrics(self, message):
        """The playing song's text: what the open player shows for it, else the file's tags or the client's memory."""
        player = self.plugin.player
        sheet = player.sheet if player is not None else None
        if sheet is not None:
            try:
                fields = self.plugin.sheet_fields
                view = fields.get(sheet, "lyricsView")
                key = str(fields.get(sheet, "lyricsKey") or "")
                lyrics = self.view_fields().get(view, "lyrics") if view is not None else None
                if lyrics is not None and ("\u0002%d\u0002" % int(message.getId())) in key:
                    return lyrics
            except Exception as e:
                _log("lyrics mix: the shown text: %s" % e)
        repository = jclass(REPOSITORY)
        lyrics = repository.fromTags(message)
        if lyrics is not None:
            return lyrics
        query = jclass(TRACK_QUERY).forMessage(message)
        return repository.getCached(query) if query is not None else None

    def view_fields(self):
        if self.lyrics_view_fields is None:
            from .common import Fields
            self.lyrics_view_fields = Fields("com.exteragram.messenger.player.ui.LyricsView")
        return self.lyrics_view_fields

    def current(self):
        """The crossfade whose next song is the one playing now, else None."""
        mix = self.mix
        if mix is None:
            return None
        if _identity(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()) != mix.song:
            self.mix = None
            return None
        return mix

    def join(self, mix, after):
        method = sculpt_method("sculpt.LyricsJoin", "join")
        if method is None:
            return None
        return method.invoke(None, mix.lyrics, after, mix.divider, JLong(mix.old_at), JLong(mix.new_at),
                             JFloat(mix.rate), JLong(mix.fade_ms))

    def before_show(self, param):
        """Before MusicPlayerSheet.showLyrics(lyrics): the next song's text joins the old one's."""
        mix = self.mix
        lyrics = param.args[0] if param.args else None
        if mix is None or lyrics is None or (mix.made is not None and lyrics.equals(mix.made)):
            return
        if self.current() is None:
            return
        if _flag(lyrics, "instrumental"):
            joined = mix.alone = mix.alone or self.join(mix, None)
        elif _flag(lyrics, "synced"):
            joined = self.join(mix, lyrics)
        else:
            return  # a text without timings: shown as the client has it
        if joined is not None:
            mix.made = joined
            param.args[0] = joined

    def before_state(self, param):
        """Before MusicPlayerSheet.showLyricsState(state): while the next text loads, or when there is none, the old
        lines stay instead of a spinner or "not found"."""
        mix = self.mix
        if mix is None or not param.args or int(param.args[0]) == STATE_READY or self.current() is None:
            return
        joined = mix.alone = mix.alone or self.join(mix, None)
        if joined is None:
            return
        if self.show_method is None:
            method = _java_class(SHEET).getDeclaredMethod("showLyrics", _java_class("com.exteragram.messenger.player.lyrics.Lyrics"))
            method.setAccessible(True)
            self.show_method = method
        mix.made = joined
        param.setResult(None)
        self.show_method.invoke(param.thisObject, joined)
