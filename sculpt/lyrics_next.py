# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The next song's lyrics: looked up while this one plays, and shown after this one's as one endless text.

Ahead (ROADMAP P-82, setting lyrics_ahead, on): a while into each song, the client's own LyricsRepository.fetch runs
for the song that comes next, on its network queue, LyricFy first through the request hooks (lyrics_more.py). What
it finds stays in the client's memory and disk cache, so the lyrics screen has the text the moment the song changes.

Endless text (P-83, setting lyrics_endless; for now only in developer mode): once the next song's text is known, it
is added under this one's, after a line with its name, on this song's clock (where it will be heard: after the
crossfade's start, or after the end). When the song changes the same lines stay, on the new song's clock, so the
list does not jump. Through a crossfade both songs' lines may sing at once: LyricFy's pane lights both (sculpt.
LyricsJoin, overlap). A text without timings joins too, its lines spread over its song (LyricsJoin.spread: LyricFy's
pane scrolls through them unlit, as it scrolls such a text). The last song's lines go as soon as they are out of
sight: scrolled away above, the lyrics closed, another tab, the player hidden (BroNik 2026-12-13: a queue changed
meanwhile is not worth following). When the new song has no text at all, the last song's lines drift slowly up and
away from the moment their last line ends."""

import threading

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger, Long as JLong

from .common import CONFIG, MEDIA_CONTROLLER, _java_class, _log, sculpt_method
from . import devmode
from .lyrics_more import REPOSITORY, TRACK_QUERY, _flag

PAST_WATCH_MS = 500  # how often the last song's lines are looked at while they are on the list
STATE_LOADING = 2  # LyricsView.STATE_LOADING
AHEAD_MS = 15000  # how long into a song the next one's text is looked for: the playing song's own search goes first
STATE_READY = 3  # LyricsView.STATE_READY
LEAVE_MS, LEAVE_RISE = 8000, 0.6  # as sculpt.LyricsJoin.leave
QUICK_MS, QUICK_RISE = 900, 1.0  # the last song's lines someone looked at fly off once the look is over
SHOW_IN_MS = 600  # the client's own state ("not found") comes in after the last song's lines drifted away
SHEET = "com.exteragram.messenger.player.MusicPlayerSheet"
LYRICS = "com.exteragram.messenger.player.lyrics.Lyrics"
LYRICS_VIEW = "com.exteragram.messenger.player.ui.LyricsView"

AHEAD_KEY = "lyrics_ahead"
ENDLESS_KEY = "lyrics_endless"
ENDLESS_OFF, ENDLESS_AUTOMIX, ENDLESS_MIXES, ENDLESS_ALWAYS = 0, 1, 2, 3
ENDLESS_DEFAULT = ENDLESS_AUTOMIX  # BroNik 2026-12-13
# LyricFy's pane takes the marker for the line between songs; the client's own screen shows the rest as it is
DIVIDER_MARK = "⁣"
PLAIN_MARK = "⁤"  # a line of a text without timings: LyricFy's pane shows it unlit
PAST_MARK = "⁢"  # a line of the last song: LyricFy's pane lets no tap go back to it
RULE = "─" * 4

_callback_class = []
_spread = {}  # (text's hash, length) -> the spread text: the same object each time, so the screen is not shown again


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


def _playing():
    return jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()


def _timed(lyrics):
    return lyrics is not None and _flag(lyrics, "synced") and not _flag(lyrics, "instrumental")


def divider_text(message):
    query = jclass(TRACK_QUERY).forMessage(message) if message is not None else None
    title = str(query.title() or "") if query is not None else ""
    artist = str(query.artist() or "") if query is not None else ""
    name = "%s · %s" % (title, artist) if title and artist else (title or artist or "...")
    return "%s%s %s %s" % (DIVIDER_MARK, RULE, name, RULE)


def _duration_ms(plugin, message):
    """The song's length: the player's own for the playing one, else the message's."""
    controller = jclass(MEDIA_CONTROLLER).getInstance()
    if message is not None and _identity(message) == _identity(_playing()):
        try:
            player = plugin.media_fields.get(controller, "audioPlayer")
            duration = int(player.getDuration()) if player is not None else 0
            if duration > 0:
                return duration
        except Exception:
            pass
    return int(message.getDuration() or 0) * 1000 if message is not None else 0


def text_of(plugin, message, lyrics):
    """The song's text as the endless text takes it: timed as it is, a text without timings spread over the song;
    None for no text (or an instrumental)."""
    if lyrics is None or _flag(lyrics, "instrumental"):
        return None
    if _timed(lyrics):
        return lyrics
    duration = _duration_ms(plugin, message)
    key = (int(lyrics.hashCode()), duration // 1000)
    if key in _spread:
        return _spread[key]
    method = sculpt_method("sculpt.LyricsJoin", "spread")
    if method is None or duration <= 0 or int(lyrics.lines.size()) == 0:
        return None
    spread = method.invoke(None, lyrics, JLong(duration), PLAIN_MARK)
    if len(_spread) >= 8:
        _spread.clear()
    _spread[key] = spread
    return spread


class Change:
    """How one song's clock lands on the next one's: where the old one is when they switch, where the new one starts,
    its speed, the fade. Milliseconds."""

    def __init__(self, switch_at, new_at, rate, fade_ms):
        self.switch_at, self.new_at, self.rate, self.fade_ms = int(switch_at), int(new_at), float(rate), int(fade_ms)

    def key(self):
        return (self.switch_at // 250, self.new_at // 250, round(self.rate, 3), self.fade_ms // 250)


class Carry:
    """The song that just went: its own text and the change into the song now playing."""

    def __init__(self, song, lyrics, change, divider):
        self.song = song  # identity of the song that came in
        self.lyrics, self.change, self.divider = lyrics, change, divider


class LyricsNext:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.fetched = None  # identity of the song whose text was last looked for ahead
        self.own = None  # (identity, Lyrics): the playing song's own text, as the client showed it
        self.carry = None
        self.made = None  # the joined text last handed to the screen: it passes the hook as it is
        self.made_key = None
        self.composing = 0  # the last text being made off the UI thread
        self.show_method = None
        self.load_method = None
        self.state_method = None
        self.view_fields = None
        self.watching = False
        self.past_only = False  # the screen shows the last song's lines and nothing of the playing song's
        self.past_held = False  # a finger may hold those lines (keep_past)
        self.browsed = False  # someone looked at them: they go quickly
        self.client_state = STATE_READY  # what the client last wanted to show for the playing song

    # -- settings

    def ahead_on(self):
        return bool(self.plugin.get_setting(AHEAD_KEY, True))

    def endless_on(self):
        """Whether the endless text is wanted with the transition chosen now."""
        if not devmode.is_on(self.plugin) or not self.ahead_on():
            return False
        wanted = int(self.plugin.get_setting(ENDLESS_KEY, ENDLESS_DEFAULT))
        if wanted == ENDLESS_ALWAYS:
            return True
        transitions = self.plugin.transitions
        if wanted == ENDLESS_OFF or transitions is None:
            return False
        from .transitions import MIX_AUTOMIX, MIX_CROSSFADE
        mode = transitions.mode()
        return mode == MIX_AUTOMIX or (wanted == ENDLESS_MIXES and mode == MIX_CROSSFADE)

    def overlap(self):
        """LyricFy's pane draws the lines: it lights each by its own time, so two songs' lines may sing at once."""
        modules = self.plugin.modules
        pane = modules.get("lyrics_pane") if modules is not None else None
        try:
            return pane is not None and bool(pane.lyricfy.setting("pane"))
        except Exception:
            return False

    # -- ahead (P-82)

    def song_started(self):
        self.token += 1
        token = self.token
        song = _identity(_playing())
        if self.carry is not None and self.carry.song != song:
            self.carry = None  # another song than the change's: its text is its own
            self.browsed = False
            self.keep_past(False)
        if self.own is not None and self.own[0] != song:
            self.own = None
        self.made_key = None
        run_on_ui_thread(lambda: self.look_ahead(token), AHEAD_MS)

    def look_ahead(self, token):
        """A while into the song (UI thread). Reading the next song's tags held the screen for a third of a second there:
        a thread of its own does it (P-256)."""
        def work():
            try:
                if token != self.token or not self.ahead_on() or not bool(jclass(CONFIG).getLyricsOnline()):
                    return  # off, or the client looks for no text online either
                controller = jclass(MEDIA_CONTROLLER).getInstance()
                playing = controller.getPlayingMessageObject()
                if playing is None or not playing.isMusic():
                    return
                from .transitions import next_song
                following = next_song(self.plugin, controller, playing)
                if following is None or not following.isMusic():
                    return
                tagged = jclass(REPOSITORY).fromTags(following) is not None
                run_on_ui_thread(lambda: token == self.token and self.fetch_ahead(token, following, tagged))
            except Exception as e:
                _log("lyrics ahead: %s" % e)

        threading.Thread(target=work, name="succubus-lyrics", daemon=True).start()

    def fetch_ahead(self, token, following, tagged):
        try:
            self._fetch_ahead(token, following, tagged)
        except Exception as e:
            _log("lyrics ahead: %s" % e)

    def _fetch_ahead(self, token, following, tagged):
        """tagged: the next song's file has its own text. UI thread."""
        song = _identity(following)
        repository = jclass(REPOSITORY)
        query = jclass(TRACK_QUERY).forMessage(following)
        if song == self.fetched or tagged or query is None:
            self.extend()  # the file's own text, or found before: the endless text can take it now
            return
        upgrade = getattr(self.plugin, "lyrics_upgrade", None)
        if upgrade is not None and upgrade.ready() is not None:
            upgrade.step_aside(query)  # a song LyricFy has not looked for yet: its search runs, not the old caches
        if repository.getCached(query) is not None or repository.isKnownMissing(query):
            self.fetched = song
            self.extend()
            return
        self.fetched = song
        title, artist = str(query.title() or ""), str(query.artist() or "")

        def done(lyrics, status):
            _log("lyrics ahead: %s - %s: %s" % (artist, title, "found" if lyrics is not None else "nothing (%d)" % status))
            if lyrics is not None:
                run_on_ui_thread(lambda: token == self.token and self.extend())

        repository.fetch(query, _callback(done))

    # -- the endless text (P-83)

    def next_text(self, playing):
        """(the next song, its timed text) when both are known, else None."""
        from .transitions import next_song
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        following = next_song(self.plugin, controller, playing)
        if following is None or not following.isMusic():
            return None
        repository = jclass(REPOSITORY)
        lyrics = repository.fromTags(following)
        if lyrics is None:
            query = jclass(TRACK_QUERY).forMessage(following)
            lyrics = repository.getCached(query) if query is not None else None
        text = text_of(self.plugin, following, lyrics)
        return (following, text) if text is not None else None

    def change_ahead(self, playing, following):
        """Where this song will hand over to the next one, as the transitions plan it now."""
        duration = _duration_ms(self.plugin, playing)
        if duration <= 0:
            return None
        transitions = self.plugin.transitions
        from .transitions import AUTO_FADE, MIX_AUTOMIX, MIX_CROSSFADE, _identity as pair_identity
        mode = transitions.mode() if transitions is not None else 0
        if mode == MIX_AUTOMIX:
            plan = transitions.plan
            if plan is not None and plan.key == (pair_identity(playing), pair_identity(following)):
                return Change(plan.start * 1000, plan.incoming_start * 1000, plan.rate, plan.duration * 1000)
            fade = min(float(transitions.automix_seconds() or AUTO_FADE) * 1000, duration / 3.0)
            return Change(duration - fade, 0, 1.0, fade)
        if mode == MIX_CROSSFADE:
            fade = min(float(transitions.seconds()) * 1000, duration / 3.0)
            return Change(duration - fade, 0, 1.0, fade)
        return Change(duration, 0, 1.0, 0)

    def join(self, first, second, divider, first_map, second_map, switch_at, fade_end, mark=""):
        method = sculpt_method("sculpt.LyricsJoin", "join")
        if method is None:
            return None
        (a_base, a_from, a_rate), (b_base, b_from, b_rate) = first_map, second_map
        return method.invoke(None, first, second, divider,
                             JLong(int(a_base)), JLong(int(a_from)), JFloat(float(a_rate)),
                             JLong(int(b_base)), JLong(int(b_from)), JFloat(float(b_rate)),
                             JLong(int(switch_at)), JLong(int(fade_end)), JBoolean(self.overlap()), mark)

    def feed(self, song, own):
        """The text to show for the playing song, see compose. UI thread."""
        text, self.past_only, key = self.compose(song, own, self.carry)
        if key is not None:
            self.made_key = key
        return text

    def compose(self, song, own, carry):
        """(text, whether it holds only the last song's lines, what of the next song is in it or None): the last song's
        lines and this one's on this clock (after a change), then the next song's (ahead). No text: the client's own as
        it is. Any thread."""
        carry = carry if carry is not None and carry.song == song else None
        playing = _playing()
        mine = text_of(self.plugin, playing, own) if playing is not None else None
        base = mine
        if carry is not None:
            c = carry.change
            after = ((c.new_at, c.switch_at, c.rate), (0, 0, 1.0), c.new_at, c.new_at + c.rate * c.fade_ms)
            base = self.join(carry.lyrics, mine, carry.divider, *after, mark=PAST_MARK)
            if mine is None:
                return base, base is not None, None  # no text of its own: the old lines stay until they drift away (past_sung)
        if base is None or not self.endless_on():
            return base if carry is not None else None, False, None
        # a text without timings stays spread, as it came in, until its song ends: handed back to the client, LyricFy
        # would draw it its own way, smaller and turning on a drum (BroNik 2026-12-13)
        kept = carry is not None or (mine is not None and not _timed(own) and self.overlap())
        found = self.next_text(playing) if playing is not None else None
        change = self.change_ahead(playing, found[0]) if found is not None else None
        if change is None:
            return base if kept else None, False, None
        following, text = found
        rate = change.rate if change.rate > 0 else 1.0
        joined = self.join(base, text, divider_text(following), (0, 0, 1.0), (change.switch_at, change.new_at, 1.0 / rate),
                           change.switch_at, change.switch_at + change.fade_ms)
        return (joined if joined is not None else base, False,
                (_identity(following), text.hashCode(), change.key(), self.overlap()))

    def extend(self):
        """The next song's text became known, or the change into it moved: the open screen takes the text with it.
        UI thread."""
        try:
            playing = _playing()
            if (self.screen() is None or playing is None or self.own is None or self.own[0] != _identity(playing)
                    or not self.endless_on()):
                return
            self.compose_soon()
        except Exception as e:
            _log("lyrics endless: %s" % e)

    def screen(self):
        """(the player's sheet, its lyrics view) while a text is on the screen, else None."""
        player = self.plugin.player
        sheet = player.sheet if player is not None else None
        view = self.plugin.sheet_fields.get(sheet, "lyricsView") if sheet is not None else None
        if view is None or self.lyrics_view().int(view, "state") != STATE_READY:
            return None
        return sheet, view

    def compose_soon(self, changed=False):
        """The text is made on a thread of its own: looking the next song up and joining the two held the lines on the
        screen for several frames (P-256). changed: it is shown even with the same next song in it."""
        own, carry = self.own, self.carry
        self.composing += 1
        turn = self.composing

        def work():
            ready = None
            try:
                found = text, past_only, key = self.compose(*own, carry)
                if not changed and (key is None or key == self.made_key):
                    return  # nothing new
                pane = self.pane()
                if pane is not None and not past_only:
                    ready = pane.prepare(text if text is not None else own[1], own[1])
            except Exception as e:
                _log("lyrics endless: %s" % e)
                if not changed:
                    return
                found = None, True, None  # shown the long way
            run_on_ui_thread(lambda: self.composed(turn, own, carry, changed, ready, *found))

        threading.Thread(target=work, name="succubus-lyrics", daemon=True).start()

    def pane(self):
        """LyricFy's pane, when it can go on with a text (1.9.8 on), or None."""
        modules = self.plugin.modules
        pane = modules.get("lyrics_pane") if modules is not None else None
        return pane if hasattr(pane, "go_on") else None

    def composed(self, turn, own, carry, changed, ready, text, past_only, key):
        """LyricFy's pane takes the text alone, and the lines it keeps stay as they are; without it (or with an older
        one) the client makes all its lines anew. UI thread."""
        try:
            if turn != self.composing or self.own is not own or self.carry is not carry:
                return  # another text was shown meanwhile
            screen = self.screen()
            if screen is None or not changed and (key is None or key == self.made_key):
                return  # nothing new
            sheet, view = screen
            pane = self.pane()
            if not past_only and pane is not None:
                shown, self.made = self.made, text if text is not None else self.made
                if pane.go_on(view, text if text is not None else own[1], ready):
                    self.past_only = False
                    self.made_key = key
                    return
                self.made = shown
            self.show(sheet, own[1])  # through the hook: the endless text goes on from it, or the client shows it
        except Exception as e:
            _log("lyrics endless: %s" % e)

    def show(self, sheet, lyrics):
        if self.show_method is None:
            method = _java_class(SHEET).getDeclaredMethod("showLyrics", _java_class(LYRICS))
            method.setAccessible(True)
            self.show_method = method
        self.show_method.invoke(sheet, lyrics)

    def lyrics_view(self):
        if self.view_fields is None:
            from .common import Fields
            self.view_fields = Fields(LYRICS_VIEW)
        return self.view_fields

    def plan_changed(self):
        """AutoMix planned the change into the next song (transitions.py): the next song's lines move to it."""
        run_on_ui_thread(self.extend)

    def own_text(self, lyrics):
        """The playing song's own text inside what the screen shows (LyricFy's save button writes it), or None."""
        if lyrics is None or self.made is None or not lyrics.equals(self.made):
            return lyrics
        own = self.own
        return own[1] if own is not None and own[0] == _identity(_playing()) else None

    # -- the last song's lines go once they are out of sight

    def watch_past(self):
        if not self.watching:
            self.watching = True
            run_on_ui_thread(self.look_at_past, PAST_WATCH_MS)

    def look_at_past(self):
        if self.carry is None:
            self.watching = False
            self.keep_past(False)
            return
        try:
            self.keep_past(self.past_only)
            if not self.past_in_sight():
                self.watching = False
                self.drop_past()
                return
            if self.past_only and self.held():
                self.browsed = True
                self.join_call("stop")  # looked at: the lines stay while the look goes on
            elif self.past_sung() and not self.join_call("leaving"):
                self.leave_up(quick=self.browsed)
        except Exception as e:
            _log("lyrics endless: %s" % e)
        run_on_ui_thread(self.look_at_past, PAST_WATCH_MS)

    def keep_past(self, on):
        """While the last song's lines are all the screen shows, a finger holds them: they stay while it scrolls them,
        let go they go back to their line and leave (BroNik 2026-12-13). Also on LyricFy's full screen. UI thread."""
        if not on and not self.past_held:
            return
        self.past_held = bool(on)
        try:
            player = self.plugin.player
            sheet = player.sheet if player is not None else None
            view = self.plugin.sheet_fields.get(sheet, "lyricsView") if sheet is not None else None
            method = sculpt_method("sculpt.LyricsJoin", "past")
            if view is not None and method is not None:
                method.invoke(None, view, JBoolean(self.past_held))
            modules = self.plugin.modules
            pane_past = modules.get("lyrics_past") if modules is not None else None
            if pane_past is not None and view is not None:
                pane_past(view, self.past_held)
            viewer_past = modules.get("lyrics_viewer_past") if modules is not None else None
            if viewer_past is not None:
                viewer_past(self.past_held)
        except Exception as e:
            _log("lyrics endless: %s" % e)

    def held(self):
        """A finger is on the last song's lines (the player's screen or LyricFy's), or they glide back after it."""
        if self.join_call("busy"):
            return True
        modules = self.plugin.modules
        pane_busy = modules.get("lyrics_busy") if modules is not None else None
        view = self.lyrics_on_screen()
        if pane_busy is not None and view is not None and pane_busy(view):
            return True
        viewer_busy = modules.get("lyrics_viewer_busy") if modules is not None else None
        return bool(viewer_busy()) if viewer_busy is not None else False

    def join_call(self, name):
        """sculpt.LyricsJoin.<name>() with no arguments: busy, leaving, stop."""
        method = sculpt_method("sculpt.LyricsJoin", name)
        return method.invoke(None) if method is not None else None

    def lyrics_on_screen(self):
        """The lyrics view, when the lyrics are open on the player's tab and the player is shown (or LyricFy's full
        screen shows them over it: the view sleeps under it, but its text is what the full screen shows); else None."""
        player = self.plugin.player
        sheet = player.sheet if player is not None else None
        gestures = player.gestures if player is not None else None
        view = self.plugin.sheet_fields.get(sheet, "lyricsView") if sheet is not None else None
        if view is None or gestures is None or not gestures.lyrics_open():
            return None
        if not view.isShown() and self.viewer_root() is None:
            return None
        return view

    def viewer_root(self):
        """LyricFy's full screen, while it is open, or None."""
        player = self.plugin.player
        if player is None or not getattr(player, "viewer_open", False):
            return None
        modules = self.plugin.modules
        root = modules.get("lyrics_viewer_root") if modules is not None else None
        return root() if root is not None else None

    def past_in_sight(self):
        view = self.lyrics_on_screen()
        if view is None:
            return False
        modules = self.plugin.modules
        pane = modules.get("lyrics_pane") if modules is not None else None
        host = self.viewer_root() or view  # the full screen scrolls on its own
        if pane is not None and hasattr(pane, "divider_gone") and pane.showing(host):
            return not pane.divider_gone(host)
        fields = self.lyrics_view()
        lyrics, lines = fields.get(view, "lyrics"), fields.get(view, "lineViews")
        if lyrics is None or lines is None:
            return True
        for i in range(min(int(lyrics.lines.size()), int(lines.size()))):
            if str(lyrics.lines.get(i).text or "").startswith(DIVIDER_MARK):
                line = lines.get(i)
                scroll = fields.get(view, "scrollView")
                bottom = line.getBottom() + line.getParent().getTop()
                return scroll is None or bottom > scroll.getScrollY()
        return True

    def past_sung(self):
        """The playing song has no timed text of its own and the last song's last line has been sung."""
        own = self.own
        playing = _playing()
        if own is not None and own[0] == _identity(playing):
            if text_of(self.plugin, playing, own[1]) is not None:
                return False
        method = sculpt_method("sculpt.LyricsJoin", "endOf")
        if self.made is None or method is None:
            return True
        end = int(method.invoke(None, self.made, DIVIDER_MARK))
        player = self.plugin.media_fields.get(jclass(MEDIA_CONTROLLER).getInstance(), "audioPlayer")
        return player is not None and int(player.getCurrentPosition()) >= end

    def leave_up(self, quick=False):
        """The last song's lines drift slowly up and fade (sculpt.LyricsJoin.leave), then the client's own state shows
        (its search spinner while it still looks). quick: someone looked at them, they fly off the screen."""
        view = self.lyrics_on_screen()
        method = sculpt_method("sculpt.LyricsJoin", "leaveIn")
        if view is None or method is None:
            self.drop_past()
            return
        from java.lang import Runnable

        class Done(dynamic_proxy(Runnable)):
            def run(inner):
                try:
                    self.drop_past(fade_in=True)
                except Exception as e:
                    _log("lyrics endless: %s" % e)

        ms, rise = (QUICK_MS, QUICK_RISE) if quick else (LEAVE_MS, LEAVE_RISE)
        method.invoke(None, view, Done(), JLong(ms), JFloat(rise))
        modules = self.plugin.modules
        viewer_leave = modules.get("lyrics_viewer_leave") if modules is not None else None
        if viewer_leave is not None:
            viewer_leave(ms, rise)  # LyricFy's full screen, if open, lets them go the same way

    def drop_past(self, fade_in=False):
        """The screen shows the playing song's text again, without the last song's lines. UI thread. fade_in: the lines
        drifted away on the screen, what comes after them shows in softly."""
        self.carry = None
        self.made_key = None
        self.past_only = False
        self.browsed = False
        self.keep_past(False)
        player = self.plugin.player
        sheet = player.sheet if player is not None else None
        if sheet is None:
            return
        own = self.own
        if own is not None and own[0] == _identity(_playing()) and own[1] is not None:
            if self.screen() is not None:
                self.compose_soon(changed=True)
                return
            self.show(sheet, own[1])  # through the hook: the endless text goes on from it, or the client shows it
            return
        state = self.client_state
        if state is not None and state != STATE_READY:
            # the client said already what it has ("not found", an instrumental, the offer to search) or that it still
            # looks (its spinner; its search goes on and shows what it finds): that state again, not a new search
            if self.state_method is None:
                method = _java_class(SHEET).getDeclaredMethod("showLyricsState", JInteger.TYPE)
                method.setAccessible(True)
                self.state_method = method
            self.state_method.invoke(sheet, JInteger(int(state)))
        else:  # no text of its own on the screen: the client looks for it again and shows its own state
            if self.load_method is None:
                method = _java_class(SHEET).getDeclaredMethod("loadLyrics", JBoolean.TYPE)
                method.setAccessible(True)
                self.load_method = method
            self.load_method.invoke(sheet, JBoolean(True))
        view = self.plugin.sheet_fields.get(sheet, "lyricsView") if fade_in else None
        if view is not None:
            view.setAlpha(0.0)
            view.animate().alpha(1.0).setDuration(SHOW_IN_MS).start()

    # -- the change

    def mix_starting(self, message, following, plan, fade_ms, old_at_ms):
        """Right before a crossfade switches to the next song (UI thread): this song's text goes with the change."""
        self.carry = None
        self.browsed = False
        if following is None or not self.endless_on() or self.lyrics_on_screen() is None:
            return  # nobody sees the lyrics: the next song's text shows on its own
        own = self.own[1] if self.own is not None and self.own[0] == _identity(message) else self.client_text(message)
        own = text_of(self.plugin, message, own)
        if own is None:
            return
        new_at = int(plan.incoming_start * 1000) if plan is not None else 0
        rate = float(plan.rate) if plan is not None else 1.0
        self.carry = Carry(_identity(following), own, Change(old_at_ms, new_at, rate, fade_ms), divider_text(following))
        _log("lyrics endless: %d ms of fade, the old text from %d ms lands at %d ms of the next song" % (fade_ms, old_at_ms, new_at))

    def song_ending(self, message):
        """Before the next song starts after this one ended by itself (no crossfade)."""
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            if message is None or not message.isMusic():
                return
            from .transitions import next_song
            following = next_song(self.plugin, controller, message)
            duration = int(message.getDuration() or 0) * 1000
            self.mix_starting(message, following, None, 0, duration)
        except Exception as e:
            _log("lyrics endless: %s" % e)

    def client_text(self, message):
        """The song's text from its tags or the client's memory, when the screen did not show it."""
        repository = jclass(REPOSITORY)
        lyrics = repository.fromTags(message)
        if lyrics is not None:
            return lyrics
        query = jclass(TRACK_QUERY).forMessage(message)
        return repository.getCached(query) if query is not None else None

    # -- the hooks

    def before_show(self, param):
        """Before MusicPlayerSheet.showLyrics(lyrics): the client's text for the playing song becomes the feed."""
        lyrics = param.args[0] if param.args else None
        if lyrics is None or (self.made is not None and lyrics.equals(self.made)):
            return
        song = _identity(_playing())
        self.own = (song, lyrics)
        self.client_state = STATE_READY
        if self.carry is None and not self.endless_on():
            return
        joined = self.feed(song, lyrics)
        self.keep_past(self.past_only)
        if self.carry is not None and not self.past_only:
            self.join_call("stop")  # its own text came while the last song's lines were leaving: they stay above it
        if joined is not None:
            self.made = joined
            param.args[0] = joined
            if self.carry is not None:
                self.watch_past()

    def before_state(self, param):
        """Before MusicPlayerSheet.showLyricsState(state): while the new song's text loads, or when it has none, the
        last song's lines stay instead of a spinner or "not found"."""
        carry = self.carry
        if param.args:
            self.client_state = int(param.args[0])
        if carry is None or not param.args or int(param.args[0]) == STATE_READY:
            return
        song = _identity(_playing())
        if carry.song != song:
            return
        joined = self.feed(song, None)
        if joined is None:
            return
        self.made = joined
        param.setResult(None)
        self.show(param.thisObject, joined)
        self.keep_past(self.past_only)
        self.watch_past()
