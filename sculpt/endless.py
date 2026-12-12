# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The choice of songs follows Mornye's Autoplay (https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""The endless playlist: when the last song of the queue starts, a few similar songs from the phone join its end,
so the music goes on. Similar: the same author, the same genre, the authors heard most, the loved songs; songs heard
lately stay out. The songs it added are marked in the queue (added)."""

import math
import random
import re

from android_utils import run_on_ui_thread
from java import jclass, jint

from .common import MEDIA_CONTROLLER, UNKNOWN_ARTIST, _log, run_on_work
from .music import local_path, sort_text, split_artists

BATCH = 5  # songs added at a time
PER_AUTHOR = 2  # at most this many of one author in a batch
RECENT = 40  # the last songs heard are not picked again
MIN_LIBRARY = 8


def _genres(track):
    return {sort_text(g) for g in re.split(r"\s*[;,/]\s*", track.get("genre") or "") if g.strip()}


def _authors(text):
    return {sort_text(a) for a in split_artists(text or "") if a and a != UNKNOWN_ARTIST}


class Endless:
    def __init__(self, plugin):
        self.plugin = plugin
        self.added = set()  # paths this feature put into the queue
        self.busy = False
        self.extended_for = None  # the song whose start last added songs: one batch per song

    def on(self):
        return bool(self.plugin.get_setting("endless", False))

    def song_started(self):
        """After playMessage: the last song of the queue started, so similar songs join the end."""
        if not self.on() or self.busy:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        config = jclass("org.telegram.messenger.SharedConfig")
        if config.repeatMode != 0:
            return  # the queue repeats: it never ends
        identity = self.plugin.song_identity(message)
        if identity == self.extended_for:
            return  # a resume of the same song
        from .transitions import next_song
        if next_song(self.plugin, controller, message) is not None:
            return
        music = self.plugin.music
        if music is None or len(music.tracks) < MIN_LIBRARY:
            return
        self.extended_for = identity
        self.busy = True
        seed_path = local_path(message)
        seed = music.by_path.get(seed_path) if seed_path else None
        if seed is None:
            title = message.getMusicAuthor()
            seed = {"path": None, "artist": str(title) if title else "", "genre": ""}
        queued = self._queued_paths(controller)

        def work():
            try:
                picks = self.pick(seed, queued)
            except Exception as e:
                picks = []
                self.plugin.report("endless", e)
            run_on_ui_thread(lambda: self._add(picks))

        run_on_work(work)

    def _queued_paths(self, controller):
        paths = set()
        songs = controller.getPlaylist()
        for i in range(songs.size()):
            path = local_path(songs.get(i))
            if path:
                paths.add(path)
        return paths

    def pick(self, seed, queued):
        """BATCH songs like seed (a track of the library), none of them in queued."""
        music = self.plugin.music
        tracks = list(music.tracks)
        plays = dict(music.plays)
        favorites = set(music.favorites)
        recent = {h.get("path") for h in list(music.history)[:RECENT]}
        my_authors = _authors(seed.get("artist"))
        my_genres = _genres(seed)
        author_plays = {}
        for track in tracks:
            count = plays.get(track["path"], 0)
            if count:
                for name in _authors(track.get("artist")):
                    author_plays[name] = author_plays.get(name, 0) + count
        rng = random.Random()
        scored = []
        for track in tracks:
            path = track["path"]
            if path == seed.get("path") or path in queued:
                continue
            authors = _authors(track.get("artist"))
            score = rng.random() * 1.2
            if authors & my_authors:
                score += 1.5
            if my_genres and _genres(track) & my_genres:
                score += 1.0
            score += 0.6 * math.log1p(max((author_plays.get(a, 0) for a in authors), default=0))
            if path in favorites:
                score += 0.7
            if path in recent:
                score -= 3.0
            scored.append((score, track))
        scored.sort(key=lambda s: -s[0])
        picks, per_author = [], {}
        for score, track in scored:
            key = sort_text(split_artists(track.get("artist") or "")[0]) if track.get("artist") else ""
            if per_author.get(key, 0) >= PER_AUTHOR:
                continue
            per_author[key] = per_author.get(key, 0) + 1
            picks.append(track)
            if len(picks) >= BATCH:
                break
        return picks

    def _add(self, picks):
        self.busy = False
        if not picks:
            return
        try:
            music = self.plugin.music
            for track in picks:
                music.play_last(track)
                if len(self.added) >= 2048:
                    self.added.clear()
                self.added.add(track["path"])
            _log("endless: +%d songs after the queue's end" % len(picks))
            player = self.plugin.player
            if player is not None and player.queue_visible():
                player.queue_screen.refresh_soon()
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.song_started()  # the crossfade into the first added song is planned again
        except Exception as e:
            self.plugin.report("endless", e)

    # -- the repeat button: off -> endless -> repeat all -> repeat one -> off

    INFINITY = ("M9.828 9.172a4 4 0 1 0 0 5.656a10 10 0 0 0 2.172 -2.828a10 10 0 0 1 2.172 -2.828a4 4 0 1 1 0 5.656"
                "a10 10 0 0 1 -2.172 -2.828a10 10 0 0 0 -2.172 -2.828")  # Tabler "infinity", MIT

    def set_on(self, on):
        self.plugin.set_setting("endless", bool(on))

    def repeat_pressed(self, sheet):
        """The player's repeat button: the endless playlist is one more of its states, after "off"."""
        config = jclass("org.telegram.messenger.SharedConfig")
        mode = config.repeatMode
        if mode == 0 and not self.on():
            self.set_on(True)
        elif mode == 0:
            self.set_on(False)
            config.setRepeatMode(1)
        else:
            self.set_on(False)
            config.setRepeatMode(2 if mode == 1 else 0)
        sheet.updateOrderButtons(True)
        if self.on():
            self.extended_for = None
            self.song_started()  # the last song may be playing already

    def order_buttons(self, sheet, animated):
        """After MusicPlayerSheet.updateOrderButtons: with the endless playlist on, the repeat button shows it."""
        config = jclass("org.telegram.messenger.SharedConfig")
        if config.repeatMode != 0:
            if self.on():
                self.set_on(False)  # a repeat chosen in the long-press menu: the queue repeats instead
            return
        if not self.on():
            return
        fields = self.plugin.sheet_fields
        button = fields.get(sheet, "repeatButton")
        background = fields.get(sheet, "repeatBackground")
        background.setSelected(True, bool(animated))
        icon = self._icon()
        if icon is not None:
            button.setImageDrawable(icon)
        from .i18n import tr
        button.setContentDescription(tr("Бесконечный плейлист"))
        try:
            self.plugin.sheet_method("updateToggleColors").invoke(sheet)
        except Exception as e:
            _log("endless: toggle colors: %s" % type(e).__name__)

    def _icon(self):
        from .common import _dp, sculpt_method
        parse = sculpt_method("sculpt.SvgPath", "parse")
        if parse is None:
            return None
        path = parse.invoke(None, self.INFINITY)
        shape = jclass("android.graphics.drawable.ShapeDrawable")(jclass("android.graphics.drawable.shapes.PathShape")(path, 24.0, 24.0))
        Paint = jclass("android.graphics.Paint")
        paint = shape.getPaint()
        paint.setAntiAlias(True)
        paint.setStyle(Paint.Style.STROKE)
        paint.setStrokeWidth(2.0)
        paint.setStrokeCap(Paint.Cap.ROUND)
        paint.setStrokeJoin(Paint.Join.ROUND)
        paint.setColor(jint(-16777216))
        shape.setIntrinsicWidth(_dp(24))
        shape.setIntrinsicHeight(_dp(24))
        return shape
