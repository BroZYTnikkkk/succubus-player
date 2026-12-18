# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The choice of songs follows Mornye's Autoplay (https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""The endless playlist: when the last song of the queue starts, a few similar songs from the phone join its end,
so the music goes on. Similar to the last few songs heard (the one playing counts most): the same or a related author
(heard together on one song), genre, album, decade, and, for songs with a passport (passport.py), a near tempo (half
and double too) and energy. Loved songs, the authors heard most and songs not heard for a while rise; songs heard
lately and songs skipped stay out. The songs it added are marked in the queue (added).

Songs from Telegram join the choice too (P-129): the ones saved to the library and, a little less often, the songs
of the chosen channels and chats (tg_sources.py). They have no tags beyond the title and author and no history, so
mostly the author brings them; the ones the playlist added lately are not picked again."""

import math
import random
import re
import time

from android_utils import run_on_ui_thread
from java import jclass, jint

from .common import MEDIA_CONTROLLER, UNKNOWN_ARTIST, _log, run_on_work
from .music import local_path, sort_text, split_artists

BATCH = 5  # songs added at a time
PER_AUTHOR = 2  # at most this many of one author in a batch
RECENT = 40  # the last songs heard are not picked again
MIN_LIBRARY = 8
SEEDS = (1.0, 0.7, 0.5, 0.4, 0.3)  # weights of the song playing and the songs heard before it
SKIP_SECONDS = 30.0  # a song left before this (and before half of it) was skipped
SKIPS_FILE = "skips.json"
SKIPS_MAX = 3000
STALE_DAYS = 21  # a song not heard for this long is welcome again
DAY = 86400.0
HEARD_CAP = 2.3  # log1p of about 9 plays: past it a song is not pushed further down
POOL_MOST = 1500  # songs of the chosen chats looked at for one batch, a random part of a bigger pool
POOL_PENALTY = 0.4  # a song only in a chosen chat comes a little less often than one saved to the library
SAVED_BONUS = 0.5  # a song from Telegram saved to the library
TG_RECENT = 120  # songs from Telegram the playlist added lately are not picked again
# mixing into ordinary queues too (BroNik 2026-12-18): one song of the chosen chats after this many of the queue's own
MIX_QUEUES_KEY = "mix_queues"
MIX_EVERY = (0, 15, 10, 5)  # off, rarely, sometimes, often
MIX_DEFAULT = 2


def _genres(track):
    return {sort_text(g) for g in re.split(r"\s*[;,/]\s*", track.get("genre") or "") if g.strip()}


def _authors(text):
    return {sort_text(a) for a in split_artists(text or "") if a and a != UNKNOWN_ARTIST}


def _decade(track):
    found = re.search(r"(19|20)\d\d", str(track.get("year") or ""))
    return int(found.group(0)) // 10 if found else None


def tempo_near(a, b):
    """1 for the same tempo (or half, or double), 0 from 8 % apart."""
    apart = abs(math.log2(b / a))
    apart = min(abs(apart - k) for k in (-1, 0, 1))
    return max(0.0, 1.0 - apart / 0.111)  # log2(1.08)


class Sound:
    """What the picking needs from a passport: a sure tempo (or None) and the energy of the main part (0..1)."""

    def __init__(self, passport):
        from .transitions import Profile
        profile = Profile(passport)
        sure = passport.get("conf", 0) >= 0.2 and passport.get("agree", 0) >= 0.5
        self.bpm = float(passport.get("bpm") or 0) if sure and passport.get("bpm") else None
        self.energy = profile.energy(profile.body, max(profile.body + 1.0, profile.outro_at))


class Endless:
    def __init__(self, plugin):
        self.plugin = plugin
        self.added = set()  # paths this feature put into the queue
        self.busy = False
        self.extended_for = None  # the song whose start last added songs: one batch per song
        self.skips = None  # path -> [times skipped, when last, times skipped after this feature added it]
        self.skipped_authors = set()  # authors of added songs skipped since the plugin started
        self.sounds = {}  # path -> (passport ms, Sound)
        self.tg_recent = []  # keys of the songs from Telegram added lately, the newest last
        self.mix_queue = None  # the queue whose songs mix_into_queue counts
        self.mix_count = 0  # the queue's own songs started since the last one mixed in
        self.mix_last = None  # the song last counted: a resume of it does not count again
        self.mix_busy = False

    @staticmethod
    def chat_key(message):
        """The key a song from a chat has in the lists (chat_songs.track_of), None for the phone's songs."""
        try:
            if message is None or message.getId() < 0:
                return None
            return "tg:%d:%d" % (int(message.getDialogId()), int(message.getId()))
        except Exception:
            return None

    def on(self):
        return bool(self.plugin.get_setting("endless", False))

    # -- skips, told by music.ListenTimer when the song changes

    def _skip_book(self):
        if self.skips is None:
            kept = self.plugin.music._load(SKIPS_FILE, {})
            self.skips = kept if isinstance(kept, dict) else {}
        return self.skips

    def song_left(self, path, heard, length):
        """The song at path gave way to another after `heard` seconds of playing: early, it counts as skipped."""
        if not path or length < 40 or heard >= min(SKIP_SECONDS, length * 0.5):
            return
        music = self.plugin.music
        if music is None:
            return
        book = self._skip_book()
        entry = book.get(path) or [0, 0, 0]
        entry[0] += 1
        entry[1] = int(time.time())
        added = path in self.added
        if added:
            entry[2] += 1
            track = music.by_path.get(path) or {}
            self.skipped_authors |= _authors(track.get("artist"))
        book[path] = entry
        if len(book) > SKIPS_MAX:
            for old in sorted(book, key=lambda k: book[k][1])[:len(book) - SKIPS_MAX]:
                del book[old]
        data = dict(book)
        run_on_work(lambda: music._save(SKIPS_FILE, data))
        _log("endless: skipped after %d s%s" % (heard, ", one of the added songs" if added else ""))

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
        if music is None:
            return
        telegram = self._telegram()
        if len(music.tracks) + len(telegram) < MIN_LIBRARY:
            return
        self.extended_for = identity
        self.busy = True
        seed_path = local_path(message)
        seed = music.by_path.get(seed_path) if seed_path else None
        if seed is None:
            title = message.getMusicAuthor()
            seed = {"path": self.chat_key(message), "artist": str(title) if title else "", "genre": ""}
        queued = self._queued_paths(controller)

        def work():
            try:
                picks = self.pick(seed, queued, telegram)
            except Exception as e:
                picks = []
                self.plugin.report("endless", e)
            run_on_ui_thread(lambda: self._add(picks))

        run_on_work(work)

    def _queued_paths(self, controller):
        paths = set()
        songs = controller.getPlaylist()
        for i in range(songs.size()):
            message = songs.get(i)
            path = local_path(message) or self.chat_key(message)
            if path:
                paths.add(path)
        return paths

    def _telegram(self, pool_only=False):
        """The songs from Telegram to choose from: the library's, then a random part of the chosen chats' (pool)."""
        tracks, seen = [], set()
        library = getattr(self.plugin, "tg_library", None)
        sources = getattr(self.plugin, "sources", None)
        try:
            for track in library.tracks() if library is not None and not pool_only else []:
                if track["path"] not in seen:
                    seen.add(track["path"])
                    tracks.append(track)
            refs = sources.pool() if sources is not None else []
            if len(refs) > POOL_MOST:
                refs = random.sample(refs, POOL_MOST)
            from .chat_songs import track_of
            for ref in refs:
                track = track_of(ref, sources.message(ref))
                if track["path"] not in seen:
                    seen.add(track["path"])
                    track["pool"] = True
                    tracks.append(track)
        except Exception as e:
            self.plugin.report("endless telegram", e)
        return tracks

    def _sound(self, path):
        passports = getattr(self.plugin, "passports", None)
        item = passports.items.get(path) if passports is not None else None
        if item is None or item.get("fail") or item.get("long") or not item.get("curve"):
            return None
        kept = self.sounds.get(path)
        if kept is not None and kept[0] == item.get("ms"):
            return kept[1]
        try:
            sound = Sound(item)
        except Exception as e:
            _log("endless: passport of a song: %s" % type(e).__name__)
            sound = None
        self.sounds[path] = (item.get("ms"), sound)
        return sound

    def taste(self, seed):
        """The weights of the endless playlist's mode (vibes.taste); Auto follows where the queue came from."""
        from .vibes import E_AUTO, endless_mode, taste, auto_taste
        mode = endless_mode(self.plugin)
        if mode != E_AUTO:
            return taste(mode)
        queues = getattr(self.plugin, "queues", None)
        source = queues.active_source() if queues is not None else {}
        want = auto_taste(source)
        _log("endless: auto from %s" % (source.get("kind") or "unknown"))
        return want

    def _seeds(self, seed):
        """The song playing and the ones heard just before it, each with its weight."""
        music = self.plugin.music
        seeds, seen = [], set()
        for track in [seed] + [music.by_path.get(h.get("path")) for h in list(music.history)[:len(SEEDS) * 2]]:
            if track is None or (track.get("path") and track["path"] in seen):
                continue
            seen.add(track.get("path"))
            seeds.append(track)
            if len(seeds) >= len(SEEDS):
                break
        return [(track, SEEDS[i], _authors(track.get("artist")), _genres(track), _decade(track),
                 sort_text(track.get("album") or ""), self._sound(track["path"]) if track.get("path") else None)
                for i, track in enumerate(seeds)]

    @staticmethod
    def _related(tracks):
        """Authors heard together on one song (feat., a shared track) are related."""
        related = {}
        for track in tracks:
            names = _authors(track.get("artist"))
            if len(names) > 1:
                for name in names:
                    related.setdefault(name, set()).update(names - {name})
        return related

    def pick(self, seed, queued, telegram=(), only_telegram=False):
        """BATCH songs like seed (a track of the library) and the songs heard before it, none of them in queued;
        telegram: songs from Telegram that may join (_telegram)."""
        music = self.plugin.music
        tracks = [] if only_telegram else list(music.tracks)
        tg_recent = set(self.tg_recent)
        tracks.extend(t for t in telegram if t["path"] not in tg_recent)
        plays = dict(music.plays)
        favorites = set(music.favorites)
        history = list(music.history)
        recent = {h.get("path") for h in history[:RECENT]}
        last_heard = {h.get("path"): h.get("at", 0) for h in history}
        skips = dict(self._skip_book())
        seeds = self._seeds(seed)
        want = self.taste(seed)  # the mode's weights
        if want.analysed_only and sum(1 for t in tracks if self._sound(t["path"]) is not None) < BATCH * 3:
            want.analysed_only = False  # too few songs analysed yet: rather the others than nothing
        playing_sound = seeds[0][6] if seeds else None
        related = self._related(tracks)
        near = set()  # authors related to the seeds' ones
        for _track, _weight, names, _genres_, _decade_, _album, _sound in seeds:
            for name in names:
                near |= related.get(name, set())
        weights = sum(s[1] for s in seeds)
        author_plays = {}
        for track in tracks:
            count = plays.get(track["path"], 0)
            if count:
                for name in _authors(track.get("artist")):
                    author_plays[name] = author_plays.get(name, 0) + count
        now = time.time()
        rng = random.Random()
        scored = []
        for track in tracks:
            path = track["path"]
            if path == seed.get("path") or path in queued:
                continue
            authors = _authors(track.get("artist"))
            genres = _genres(track)
            decade = _decade(track)
            album = sort_text(track.get("album") or "")
            sound = self._sound(path)
            if sound is None and want.analysed_only:
                continue  # calm and energetic: only songs whose energy is known (P-127)
            like = 0.0
            # a song from Telegram has no genre or year: an average match for them, as for a sound not known yet
            unknown = 0.3 * (want.genre + want.decade) if "chat" in track else 0.0
            for _track, weight, names, seed_genres, seed_decade, seed_album, seed_sound in seeds:
                part = unknown
                if authors & names:
                    part += want.author
                elif authors & near:
                    part += want.related
                if genres and genres & seed_genres:
                    part += want.genre
                if album and album == seed_album:
                    part += want.album
                if decade is not None and decade == seed_decade:
                    part += want.decade
                if sound is not None and seed_sound is not None:
                    if sound.bpm and seed_sound.bpm:
                        part += want.tempo * tempo_near(sound.bpm, seed_sound.bpm)
                    else:
                        part += 0.3 * want.tempo
                    part += want.energy * max(0.0, 1.0 - abs(sound.energy - seed_sound.energy) / 0.25)
                else:
                    # not listened to yet: an average match, so analysed songs are not favoured
                    part += 0.3 * want.tempo + 0.3 * want.energy
                like += weight * part
            score = want.like * like / weights + rng.random() * want.randomness
            if want.spread:
                # Gumbel noise: the top of the list is then a draw with chances exp(score / spread), so over a big
                # library every song can come and a bonus only makes it likelier (plain noise lets the bonus decide)
                score += -want.spread * math.log(-math.log(rng.random() or 1e-9) or 1e-9)
            # the authors heard most rise, but gently: a favourite author must not fill every batch
            score += want.author_plays * math.log1p(max((author_plays.get(a, 0) for a in authors), default=0))
            if path in favorites:
                score += want.favorite
            heard = plays.get(path, 0)
            if "chat" in track:
                # no history for them, so neither new nor known; a song saved to the library was wanted (it makes up
                # for the plays its author has not gathered), a chat's song is a little rarer
                score += want.rarely_heard + (-POOL_PENALTY if track.get("pool") else SAVED_BONUS)
            elif not heard and path not in last_heard and path not in skips:
                score += want.never_heard
            elif heard <= 2:
                score += want.rarely_heard
            # heard a lot: rarer, but never gone (a cap, so a song heard 60 times still comes now and then)
            score += want.heard_often * min(math.log1p(heard), HEARD_CAP)
            if want.calm:
                score += want.calm * ((1.0 - sound.energy) if sound is not None else 0.4)
            if want.no_drop and sound is not None and playing_sound is not None:
                drop = playing_sound.energy - 0.08 - sound.energy
                if drop > 0:
                    score -= min(want.no_drop, want.no_drop * drop * 4.0)
            if path in recent:
                score -= 3.0
            elif path in last_heard and now - last_heard[path] > STALE_DAYS * DAY:
                score += 0.3
            skipped = skips.get(path)
            if skipped:
                fade = 0.5 if now - skipped[1] > 60 * DAY else 1.0
                score -= fade * (0.7 * min(skipped[0], 3) + 0.8 * min(skipped[2], 2))
            if authors & self.skipped_authors:
                score -= 0.8
            if want.match is not None:
                score += want.match(track, authors, genres, decade)
            scored.append((score, track))
        scored.sort(key=lambda s: -s[0])
        picks, per_author = [], {}
        for score, track in scored:
            # every author of the song counts: "A, B" and "B, C" are two songs of B
            keys = _authors(track.get("artist")) or {""}
            if any(per_author.get(key, 0) >= PER_AUTHOR for key in keys):
                continue
            for key in keys:
                per_author[key] = per_author.get(key, 0) + 1
            picks.append(track)
            if len(picks) >= BATCH:
                break
        _log("endless: %d seeds, %d with sound; best scores %s" % (
            len(seeds), sum(1 for s in seeds if s[6] is not None),
            ", ".join("%.1f" % s for s, t in scored[:BATCH])))
        return picks

    def _add(self, picks):
        if not any("chat" in t for t in picks):
            self._queue(picks)
            return
        from .tg_library import with_messages
        # the messages of the songs from Telegram first; the ones Telegram no longer has are left out quietly
        with_messages(self.plugin, picks, self._queue, quiet=True, empty=lambda: self._queue([]))

    def _queue(self, picks):
        self.busy = False
        if not picks:
            return
        try:
            music = self.plugin.music
            for track in picks:
                if "chat" in track:
                    music.insert_message(track["message"], False)
                    self.tg_recent.append(track["path"])
                    del self.tg_recent[:-TG_RECENT]
                else:
                    music.play_last(track)
                if len(self.added) >= 2048:
                    self.added.clear()
                self.added.add(track["path"])
            _log("endless: +%d songs after the queue's end, %d from Telegram" % (
                len(picks), sum(1 for t in picks if "chat" in t)))
            player = self.plugin.player
            if player is not None and player.queue_visible():
                player.queue_screen.refresh_soon()
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.song_started()  # the crossfade into the first added song is planned again
        except Exception as e:
            self.plugin.report("endless", e)

    # -- songs of the chosen chats in ordinary queues (BroNik 2026-12-18: a long "All songs" never reaches its end)

    def mix_every(self):
        try:
            index = int(self.plugin.get_setting(MIX_QUEUES_KEY, MIX_DEFAULT))
        except (TypeError, ValueError):
            index = MIX_DEFAULT
        return MIX_EVERY[index] if 0 <= index < len(MIX_EVERY) else 0

    def mix_into_queue(self):
        """After playMessage: every few songs of a library queue (All songs, a playlist, favourites, an album), one
        song of the chats chosen for mixing goes right after the one playing. Not in a chat's or a profile's queue,
        not on repeat one, not at the queue's end (the endless playlist is there)."""
        sources = getattr(self.plugin, "sources", None)
        queues = getattr(self.plugin, "queues", None)
        music = self.plugin.music
        if self.mix_busy or sources is None or queues is None or music is None or not sources.mixing():
            return
        every = self.mix_every()
        if not every:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        if jclass("org.telegram.messenger.SharedConfig").repeatMode == 2:
            return
        entry = queues.find(queues.active) if queues.active else None
        if entry is None or entry.get("guest") or not (entry.get("kind") == "library" or entry.get("mixed")):
            return
        identity = self.plugin.song_identity(message)
        if identity == self.mix_last:
            return  # a resume of the same song
        self.mix_last = identity
        if entry["key"] != self.mix_queue:
            self.mix_queue = entry["key"]
            self.mix_count = 0
        key = self.chat_key(message)
        if key is not None and key in self.added:
            return  # one mixed in itself: the count starts after it
        self.mix_count += 1
        if self.mix_count < every:
            return
        from .transitions import next_song
        coming = next_song(self.plugin, controller, message)
        if coming is None:
            return  # the end of the queue: the endless playlist's turn
        coming_key = self.chat_key(coming)
        if coming_key is not None and coming_key in self.added:
            return
        if sources.pool_size() == 0:
            return
        self.mix_count = 0
        self.mix_busy = True
        path = local_path(message)
        seed = music.by_path.get(path) if path else None
        if seed is None:
            author = message.getMusicAuthor()
            seed = {"path": key, "artist": str(author) if author else "", "genre": ""}
        queued = self._queued_paths(controller)

        def work():
            picks = []
            try:
                pool = self._telegram(pool_only=True)
                picks = self.pick(seed, queued, pool, only_telegram=True)[:1]
                if not picks and pool:
                    fresh = [t for t in pool if t["path"] not in queued and t["path"] not in set(self.tg_recent)]
                    picks = [random.choice(fresh)] if fresh else []
            except Exception as e:
                self.plugin.report("mix into queue", e)
            run_on_ui_thread(lambda: self._mix_add(picks))

        run_on_work(work)

    def _mix_add(self, picks):
        if not picks:
            self.mix_busy = False
            return
        from .tg_library import with_messages
        with_messages(self.plugin, picks, self._mix_put, quiet=True, empty=lambda: setattr(self, "mix_busy", False))

    def _mix_put(self, picks):
        self.mix_busy = False
        try:
            track = picks[0]
            self.plugin.music.insert_message(track["message"], True)
            self.tg_recent.append(track["path"])
            del self.tg_recent[:-TG_RECENT]
            if len(self.added) >= 2048:
                self.added.clear()
            self.added.add(track["path"])
            _log("endless: one song of the chosen chats mixed in after the one playing (every %d)" % self.mix_every())
            player = self.plugin.player
            if player is not None and player.queue_visible():
                player.queue_screen.refresh_soon()
            transitions = self.plugin.transitions
            if transitions is not None:
                transitions.song_started()  # the crossfade into the song now next is planned again
            next_info = getattr(self.plugin, "next_info", None)
            if next_info is not None:
                next_info.song_started()
        except Exception as e:
            self.plugin.report("mix into queue", e)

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
