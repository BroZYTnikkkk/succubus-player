# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Several queues, as in Musicolet: every list the music was started from keeps its own song and place.

A queue from the media library is known by the list it came from ("Все песни", an album, an author) and is
saved with the plugin's files. A queue from a chat is known by the chat; its songs are Telegram messages, kept as
references and asked of Telegram again after a restart.

Under queue_guard (default on), a chat's music is a guest first (BroNik 2026-12-15, after Player Resume's playlist
protection by Rooni): a friend's song heard for a moment must not leave a queue behind. The guest shows among the
queues but is not saved and pushes nothing out. It becomes a queue of its own once ONE of its songs plays on for
queue_guard_seconds (default GUEST_SECONDS) or is heard to its end (BroNik 2026-12-15: seconds of songs only peeked at
are not added up), or once the listener picks or moves a song of it in the Queue tab; until then
becomes a queue of its own. Stopped before that (Telegram's cross, or the chat's music over), it goes, and the queue
it broke into comes back paused where it was (PlayerResume).
Chats' queues are kept apart from the library's: at most CHAT_QUEUES_MAX of them, pushing out only each other.

The music of a profile has the profile's person as its chat, the same as the chat with them (and one's own profile
the same as Saved Messages), so it is a queue of its own, "profile:<dialog>" (chat_key; B29: it took the place of
that chat's queue). Its songs have the client's local ids, not messages that can be asked again, so it lives until
a restart only. The client starts a profile's music without setPlaylist (it fills its list itself and plays), so
before_play / after_play, from the playMessage hook, do for it what before_playlist / after_playlist do for a chat
(B29: "All songs" seemed replaced by the profile's songs, and the endless playlist added library songs to them).
"""

import os
import random
import time

from java import jarray, jclass

from .i18n import source, tr
from . import chat_songs
from android_utils import run_on_ui_thread

from .common import CHAT_QUEUES_MAX, MEDIA_CONTROLLER, QUEUES_MAX, _log, sculpt_method, run_on_work
from .music import local_path

LIBRARY_TITLE = tr("Медиатека")
GUARD_KEY = "queue_guard"
GUARD_SECONDS_KEY = "queue_guard_seconds"
GUARD_SECONDS_VALUES = (30, 60, 120, 300)
HEARD_OUT = 0.9  # a song's share that counts as heard to its end (as a play in the statistics)
GUEST_SECONDS = 60.0  # default listening time that makes a chat's music a queue of its own (BroNik: a minute)
GUEST_STEP_MS = 5000


class QueueStore:
    """The queues, oldest first, and which of them is playing."""

    def __init__(self, plugin):
        self.plugin = plugin
        self.entries = []
        self.active = None
        self.on_change = None
        # set while this plugin itself hands a queue to MediaController, so the hook does not count it twice
        self.starting = False
        self.guest_back = None  # the key of the queue a guest broke into: it comes back if the guest goes soon
        self.guest_played = 0.0  # seconds the guest's current song has played
        self.guest_seen = 0.0
        self.guest_song = None  # that song's message id, its last seen place and its length (guest_heard_out)
        self.guest_progress = 0.0
        self.guest_length = 0.0
        self.guest_token = 0
        self._apply(plugin.music._load("queues.json", {}))

    def _apply(self, saved):
        self.entries = []
        self.active = None
        for entry in saved.get("entries", []) if isinstance(saved, dict) else []:
            if (entry.get("kind") == "library" and entry.get("paths")) or (entry.get("kind") == "telegram" and entry.get("songs")):
                self.entries.append(entry)
        if self.find(saved.get("active") if isinstance(saved, dict) else None) is not None:
            self.active = saved["active"]

    def reload(self, saved=None):
        """Replaces in-memory queues (e.g. after restoring a backup) and refreshes the queue screen."""
        self._apply(self.plugin.music._load("queues.json", {}) if saved is None else saved)
        callback = self.on_change
        if callback is not None:
            callback()

    # -- state ----------------------------------------------------------------------

    def find(self, key):
        for entry in self.entries:
            if entry["key"] == key:
                return entry
        return None

    def save(self):
        def work():
            for entry in list(self.entries):
                java = entry.get("java")
                # made only when the chat's queue changed in size: every song is several calls into Java
                if entry["kind"] == "telegram" and java is not None and len(entry.get("songs") or []) != java.size():
                    try:
                        entry["songs"] = [self.ref_of(java.get(i)) for i in range(java.size())]
                    except Exception as e:
                        _log("queue refs: %s" % type(e).__name__)  # the other queues are still saved
            # a guest is not kept: after a restart the queue it broke into is the one that comes back
            active = self.guest_back if self.guest_on() else self.active
            kept = [e for e in self.entries if not e.get("guest") and not e.get("profile")]
            if not any(e["key"] == active for e in kept):
                active = None
            data = {"active": active, "entries": [{k: v for k, v in e.items() if k not in ("java", "loading", "tried")}
                                                  for e in kept]}
            self.plugin.music._save("queues.json", data)

        run_on_work(work)

    @staticmethod
    def from_profile(message):
        """A song of a profile's music: the client made the message itself, under a local (negative) id."""
        return int(message.getId()) < 0 and local_path(message) is None

    def chat_key(self, message):
        """The queue of a chat's song: the chat's own, or the profile's (B29)."""
        return ("profile:%d" if self.from_profile(message) else "tg:%d") % message.getDialogId()

    @staticmethod
    def ref_of(message):
        """A chat's song as kept; a phone's song among them (a mixed queue) with its file."""
        ref = chat_songs.ref_of(message)
        path = local_path(message)
        if path is not None:
            ref["path"] = path
        return ref

    def find_files(self, refs):
        """Before 0.92 a phone's song in a chat's queue was kept without its file: found by its name in the library."""
        lost = [ref for ref in refs if int(ref.get("id") or 0) < 0 and not ref.get("path")]
        if lost:
            named = {(t["title"], t["artist"]): path for path, t in list(self.plugin.music.by_path.items())}
            for ref in lost:
                path = named.get((ref.get("title"), ref.get("artist")))
                if path is not None:
                    ref["path"] = path

    def file_message(self, entry, ref):
        """A phone's song of a mixed queue, made again after a restart under a new id."""
        if not os.path.isfile(ref["path"]):
            return None
        message = self.plugin.music.message_for(ref)
        if entry.get("current") == ref["id"]:
            entry["current"] = message.getId()
        ref["id"] = message.getId()
        return message

    def ensure_java(self, entry, done):
        """A chat's queue saved before a restart: its messages are asked of Telegram once; done() when they answered."""
        if entry.get("java") is not None or entry.get("loading") or entry.get("tried") or not entry.get("songs"):
            return
        entry["loading"] = True

        def loaded(found):
            entry["loading"] = False
            self.find_files(entry["songs"])
            entry["tried"] = True  # all of them deleted: not asked again and again
            kept = []
            for ref in entry["songs"]:
                message = found.get(chat_songs.key_of(ref)) if not ref.get("path") else self.file_message(entry, ref)
                if message is not None:
                    kept.append(message)
            if kept:
                java = jclass("java.util.ArrayList")()
                for message in kept:
                    java.add(message)
                entry["java"] = java
            done()

        chat_songs.load(entry["songs"], loaded)

    def changed(self):
        self.save()
        fab = getattr(self.plugin, "fab", None)
        if fab is not None:
            fab.queue_changed()
        callback = self.on_change
        if callback is not None:
            callback()

    def put(self, entry):
        """A started queue becomes the active one, in the place it had if it was there before."""
        for index, old in enumerate(self.entries):
            if old["key"] == entry["key"]:
                if "source" not in entry and old.get("source"):
                    entry["source"] = old["source"]  # the same queue started again (switched to, reordered)
                self.entries[index] = entry
                break
        else:
            self.entries.append(entry)
        self.entries = [e for e in self.entries if not e.get("guest") or e is entry]  # one guest at most: the one playing
        if not entry.get("guest"):
            self.guest_back = None
            self.guest_token += 1
        self.trim()
        self.active = entry["key"]
        self.changed()

    @staticmethod
    def is_chat(entry):
        return entry["kind"] == "telegram" and not entry.get("mixed")

    def trim(self):
        """The oldest queues go: chats' ones past CHAT_QUEUES_MAX, the rest past QUEUES_MAX. A guest is not counted."""
        chats = [e for e in self.entries if self.is_chat(e) and not e.get("guest")]
        others = [e for e in self.entries if not self.is_chat(e)]
        for group, most in ((chats, CHAT_QUEUES_MAX), (others, QUEUES_MAX)):
            for entry in group[:max(0, len(group) - most)]:
                self.entries.remove(entry)
                if self.active == entry["key"]:
                    self.active = None

    def remove(self, key):
        """Lets a queue go; returns what restore() needs to bring it back, or None when there was no such queue."""
        for index, entry in enumerate(self.entries):
            if entry["key"] == key:
                break
        else:
            return None
        was_active = self.active == key
        del self.entries[index]
        if was_active:
            self.active = None
        self.changed()
        return index, entry, was_active

    def restore(self, removed):
        """Undo of remove(): the queue comes back at its place, active again if it was."""
        if removed is None:
            return
        index, entry, was_active = removed
        if self.find(entry["key"]) is not None:
            return  # started again from its list in the meantime: that one is newer
        self.entries.insert(min(index, len(self.entries)), entry)
        self.trim()
        if was_active and self.active is None:
            self.active = entry["key"]
        self.changed()

    def snapshot(self):
        """The active queue remembers the song playing now and how far into it, before something replaces it."""
        entry = self.find(self.active)
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if entry is None or message is None:
            return
        path = local_path(message)
        if entry["kind"] == "library":
            if path is None:
                return  # a chat's song plays: this queue was left before
            entry["current"] = path
            self.keep_order(entry, controller)
        else:
            if entry.get("mixed"):
                if controller.getPlaylist().indexOf(message) < 0:
                    return
            elif path is not None or message.getDialogId() != entry["dialog"] or \
                    self.from_profile(message) != bool(entry.get("profile")):
                return
            entry["current"] = message.getId()
            # the chat's queue may have grown since it started: Telegram loads more of its music as it plays
            playlist = controller.getPlaylist()
            if playlist is not None and not playlist.isEmpty():
                entry["java"] = jclass("java.util.ArrayList")(playlist)
            if not entry.get("mixed"):
                self.keep_chat_order(entry, controller)
        try:
            progress = float(message.audioProgress or 0.0)
        except Exception:
            progress = 0.0
        entry["progress"] = max(0.0, min(1.0, progress)) if progress == progress else 0.0

    # -- the order a mixed queue plays in ---------------------------------------------

    @staticmethod
    def shuffle_on():
        return jclass("org.telegram.messenger.SharedConfig").shuffleMusic is True

    def keep_order(self, entry, controller):
        """With shuffle on, the active library queue remembers the order it plays in, as places in its list."""
        if not self.shuffle_on():
            entry.pop("played", None)
            return
        reader = sculpt_method("sculpt.Queue", "paths")
        mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
        if reader is None or mixed is None or mixed.isEmpty():
            return
        text = reader.invoke(None, mixed)
        if text is None:
            return
        place = {path: i for i, path in enumerate(entry["paths"])}
        order, seen = [], set()
        # the mixed list is walked towards index 0: its last song plays first
        for path in reversed(str(text).split("\n")):
            i = place.get(path)
            if i is not None and i not in seen:
                seen.add(i)
                order.append(i)
        if len(order) == len(entry["paths"]):  # not while the queue is still being built
            entry["played"] = order

    def keep_chat_order(self, entry, controller):
        """With shuffle on, a chat's queue remembers the order it plays in, as message ids (after_shuffle)."""
        if not self.shuffle_on():
            entry.pop("shuffled", None)
            return
        mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
        if mixed is not None and not mixed.isEmpty():
            entry["shuffled"] = [int(mixed.get(i).getId()) for i in range(mixed.size())]

    def after_shuffle(self):
        """After MediaController.buildShuffledPlayList (BroNik 2026-12-15: "the chat's queue rebuilds itself").

        Telegram mixes a chat's queue anew when it starts and every time it loads more of the chat's music, the
        current song put last (the one playing first). A chat's queue mixed before keeps its order: the songs it knew
        stay where they were, the ones just loaded go at random among those not played yet."""
        if not self.shuffle_on():
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        fields = self.plugin.media_fields
        mixed = fields.get(controller, "shuffledPlaylist")
        if mixed is None or mixed.size() < 2:
            return
        at = fields.int(controller, "currentPlaylistNum")
        if not 0 <= at < mixed.size():
            return
        message = mixed.get(at)  # not getPlayingMessageObject: inside setPlaylist that is still the song before
        if message is None or local_path(message) is not None:
            return
        entry = self.find(self.chat_key(message))
        if entry is None or entry.get("mixed"):
            return
        by_id = {}
        for i in range(mixed.size()):
            song = mixed.get(i)
            by_id[int(song.getId())] = song
        saved = entry.get("shuffled")
        if not saved:
            entry["shuffled"] = list(by_id)
            return
        playing = int(message.getId())
        order = [i for i in saved if i in by_id]
        if playing not in order:
            order.append(playing)  # started from a song the old order did not have: it plays first, the rest after it
        known = set(order)
        current = order.index(playing)
        for song_id in by_id:
            if song_id not in known:
                # the list is walked towards index 0: below the current song is what is still to play
                order.insert(random.randint(0, current), song_id)
                current += 1
        mixed.clear()
        for song_id in order:
            mixed.add(by_id[song_id])
        fields.set_int(controller, "currentPlaylistNum", current)
        entry["shuffled"] = order
        _log("queues: chat order kept (%d songs, %d new)" % (len(order), len(order) - len(saved)))

    def play_order(self, entry):
        """The paths of a library queue in the order it plays with shuffle on; None when it plays as listed.

        A queue that has none yet is mixed here once: what the Queue tab shows is then what plays."""
        if entry["kind"] != "library" or not self.shuffle_on():
            return None
        paths = entry["paths"]
        played = entry.get("played")
        if not (isinstance(played, list) and len(played) == len(paths) and sorted(played) == list(range(len(paths)))):
            played = list(range(len(paths)))
            random.shuffle(played)
            entry["played"] = played
        return [paths[i] for i in played]

    # -- where queues come from -------------------------------------------------------

    def coming_from(self, source):
        """The queue about to start comes from here ({"kind": ..., "value": ...}); library_started keeps it."""
        self.next_source = (source, time.time()) if source else None

    def take_source(self):
        coming, self.next_source = getattr(self, "next_source", None), None
        if coming is None or time.time() - coming[1] > 5.0:
            return None  # told for a queue that never started
        return coming[0]

    def active_source(self):
        """Where the queue playing came from, or {} (a chat, an old queue)."""
        entry = self.find(self.active) if self.active else None
        source = entry.get("source") if entry is not None else None
        return source if isinstance(source, dict) else {}

    def library_started(self, title, tracks, index, progress=0.0, played=None):
        self.snapshot()
        title = source(title or LIBRARY_TITLE)  # saved in one language, so a queue stays the same one when the language changes
        entry = {"key": "lib:" + title, "kind": "library", "title": title, "paths": [t["path"] for t in tracks],
                 "current": tracks[index]["path"], "progress": float(progress)}
        if played is not None:
            entry["played"] = list(played)
        coming = self.take_source()
        if coming:
            entry["source"] = coming
        self.put(entry)

    def play_tracks(self, tracks, title):
        """Songs from the phone and from chats (chat_songs.track_of, their messages at hand) as one queue, in their
        order. It has a place of its own: the chats' queues stay as they are."""
        music = self.plugin.music
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        files = [t for t in tracks if "chat" not in t]
        built = music._messages(files)[0] if files else None
        songs, at = [], 0
        for track in tracks:
            if "chat" not in track:
                songs.append(built.get(at))
                at += 1
                continue
            message = track["message"]
            if playing is not None and playing == message:
                # MediaController keeps its old list when it is given the very message it plays
                message = jclass("org.telegram.messenger.MessageObject")(message.currentAccount, message.messageOwner, False, True)
            songs.append(message)
        self.snapshot()
        java = jclass("java.util.ArrayList")()
        for message in songs if jclass("org.telegram.messenger.SharedConfig").playOrderReversed else reversed(songs):
            java.add(message)  # the player walks its list towards the start
        music.queue_settling = False
        music.queue_generation += 1  # the parts of a library queue still being built are dropped
        music.covers.warm([t["path"] for t in files[:8]], first=True)
        # before the music: the player's header names the queue as the song starts
        self.put({"key": "mix:" + source(title), "kind": "telegram", "mixed": True, "title": source(title), "dialog": 0,
                  "current": songs[0].getId(), "progress": 0.0, "java": java})
        self.starting = True
        try:
            controller.setPlaylist(java, songs[0], 0, False, None)
        finally:
            self.starting = False
        self.plugin.media_fields.field("forceLoopCurrentPlaylist").setBoolean(controller, False)
        self.arrange(controller, java, songs[0])
        self.changed()

    def arrange(self, controller, java, message):
        """setPlaylist sorts by message id; a mixed queue goes back into its own order."""
        playlist = controller.getPlaylist()
        playlist.clear()
        playlist.addAll(java)
        active = playlist
        if self.shuffle_on():
            mixed = self.plugin.media_fields.get(controller, "shuffledPlaylist")
            if mixed is not None and not mixed.isEmpty():
                active = mixed
        index = active.indexOf(message)
        if index >= 0:
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)

    def profile_start(self, message):
        """The client is starting a profile's music while another queue is the active one."""
        if message is None or not self.from_profile(message):
            return False
        try:
            if jclass(MEDIA_CONTROLLER).getInstance().currentSavedMusicList is None:
                return False
        except Exception:
            return False
        return self.active != self.chat_key(message)

    def before_play(self, message):
        """Before MediaController.playMessage: a profile's music is about to start, the queue it breaks into keeps
        its song and place. Only those: the client has put the profile's songs in its list already."""
        if self.starting or not self.profile_start(message):
            return
        entry = self.find(self.active)
        playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if entry is None or playing is None or playing == message:
            return
        path = local_path(playing)
        if entry["kind"] == "library":
            if path is None:
                return
            entry["current"] = path
        elif path is None and playing.getDialogId() == entry.get("dialog"):
            entry["current"] = playing.getId()
        else:
            return
        try:
            progress = float(playing.audioProgress or 0.0)
        except Exception:
            progress = 0.0
        entry["progress"] = max(0.0, min(1.0, progress)) if progress == progress else 0.0

    def after_play(self):
        """After MediaController.playMessage: a profile's music that started is a queue (a guest first), as a chat's."""
        if self.starting:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if self.profile_start(message):
            self.mix_profile(controller)
            self.after_playlist()

    def mix_profile(self, controller):
        """The client fills its list with the profile's music but leaves the mixed list as it was (B30): with shuffle
        on it went on with the songs of the queue before, and the Queue tab showed those. Mixed anew, as setPlaylist
        does."""
        if not self.shuffle_on():
            return
        for method in controller.getClass().getDeclaredMethods():
            if method.getName() == "buildShuffledPlayList" and len(method.getParameterTypes()) == 0:
                method.setAccessible(True)
                method.invoke(controller, jarray(jclass("java.lang.Object"))([]))
                return
        _log("queues: no buildShuffledPlayList, the profile's music plays from the old mixed list")

    def before_playlist(self):
        """Before MediaController.setPlaylist from anywhere: the queue it replaces keeps its place."""
        if not self.starting:
            self.snapshot()

    def after_playlist(self):
        """After MediaController.setPlaylist from a chat: that chat's music is a queue of its own."""
        if self.starting:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if message is None or local_path(message) is not None or not message.isMusic():
            return
        dialog = message.getDialogId()
        key = self.chat_key(message)
        entry = {"key": key, "kind": "telegram", "title": self.chat_title(message), "dialog": dialog,
                 "current": message.getId(), "progress": 0.0, "java": jclass("java.util.ArrayList")(controller.getPlaylist())}
        if self.from_profile(message):
            entry["profile"] = True
            entry["title"] = self.profile_title(message)
        old = self.find(key)
        if self.guard_enabled() and old is not None and old.get("guest") and self.guest_heard_out():
            entry.pop("guest", None)  # another song of the guest chat started after one was heard to its end
            _log("queues: %s kept, a song was heard to its end" % key)
        elif self.guard_enabled() and (old is None or old.get("guest")):
            entry["guest"] = True
            current = self.find(self.active)
            if current is not None and not current.get("guest"):
                self.guest_back = self.active
            # a guest after a guest: the queue to come back to stays the one the first broke into
            self.put(entry)
            self.watch_guest()
            return
        self.put(entry)

    # -- a chat's music as a guest ------------------------------------------------------

    def guard_enabled(self):
        return bool(self.plugin.get_setting(GUARD_KEY, True))

    def guard_seconds(self):
        try:
            value = int(self.plugin.get_setting(GUARD_SECONDS_KEY, int(GUEST_SECONDS)))
        except (TypeError, ValueError):
            return GUEST_SECONDS
        return float(value) if value in GUARD_SECONDS_VALUES else GUEST_SECONDS

    def guest_on(self):
        entry = self.find(self.active)
        return entry is not None and bool(entry.get("guest"))

    def watch_guest(self):
        self.guest_song = None  # the guest's song being listened to, its seconds, how far it got
        self.guest_progress = 0.0
        self.guest_length = 0.0
        self.guest_token += 1
        token = self.guest_token
        self.guest_seen = time.monotonic()
        run_on_ui_thread(lambda: self.guest_tick(token), GUEST_STEP_MS)

    def guest_tick(self, token):
        """Counts the seconds the guest really plays (not paused, its own chat's song)."""
        if token != self.guest_token or not self.guest_on():
            return
        if not self.guard_enabled():
            self.keep_guest()
            return
        entry = self.find(self.active)
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        now = time.monotonic()
        if playing is not None and local_path(playing) is None and playing.getDialogId() == entry["dialog"]:
            song = int(playing.getId())
            if song != self.guest_song:
                # the song before went: heard to its end, it keeps the queue; else this one counts from zero
                if self.guest_heard_out(now):
                    self.keep_guest()
                    return
                self.guest_song, self.guest_played = song, 0.0
                try:
                    self.guest_length = float(playing.getDuration() or 0.0)
                except Exception:
                    self.guest_length = 0.0
            elif not controller.isMessagePaused():
                self.guest_played += now - self.guest_seen
            try:
                self.guest_progress = float(playing.audioProgress or 0.0)
            except Exception:
                pass
        self.guest_seen = now
        if self.guest_played >= self.guard_seconds() or self.guest_progress >= HEARD_OUT:
            self.keep_guest()
            return
        run_on_ui_thread(lambda: self.guest_tick(token), GUEST_STEP_MS)

    def guest_heard_out(self, now=None):
        """The guest's last song reached its end: its last seen place plus what played since the last look."""
        if self.guest_song is None or self.guest_length <= 0:
            return False
        since = (now if now is not None else time.monotonic()) - self.guest_seen
        return self.guest_progress + since / self.guest_length >= HEARD_OUT

    def keep_guest(self):
        """Listened to long enough: the chat's music is a queue of its own now."""
        entry = self.find(self.active)
        if entry is None or not entry.get("guest"):
            return
        entry.pop("guest", None)
        self.guest_back = None
        self.guest_token += 1
        self.trim()
        _log("queues: %s kept after %.0f s" % (entry["key"], self.guest_played))
        self.changed()

    def guest_stopped(self):
        """After Telegram stopped the music for good (cleanupPlayer): a guest goes, and the queue it broke into is
        active again. True when there is one to bring back."""
        if not self.guest_on():
            return False
        if self.guest_heard_out():
            self.keep_guest()  # the chat's last song was heard to its end: that was no peek
            return False
        back = self.guest_back
        self.entries = [e for e in self.entries if not e.get("guest")]
        self.guest_back = None
        self.guest_token += 1
        self.active = back if self.find(back) is not None else None
        _log("queues: the guest went after %.0f s, back to %s" % (self.guest_played, self.active))
        self.changed()
        return self.active is not None

    @staticmethod
    def chat_title(message):
        account = message.currentAccount
        dialog = message.getDialogId()
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        Long = jclass("java.lang.Long")
        try:
            if dialog > 0:
                user = controller.getUser(Long(dialog))
                if user is not None:
                    if user.self:
                        return str(jclass("org.telegram.messenger.LocaleController").getString(
                            jclass("org.telegram.messenger.R$string").SavedMessages))
                    return str(jclass("org.telegram.messenger.UserObject").getUserName(user))
            else:
                chat = controller.getChat(Long(-dialog))
                if chat is not None and chat.title:
                    return str(chat.title)
        except Exception:
            pass
        return tr("Чат")

    @staticmethod
    def profile_title(message):
        try:
            user = jclass("org.telegram.messenger.MessagesController").getInstance(message.currentAccount).getUser(
                jclass("java.lang.Long")(message.getDialogId()))
            if user is not None:
                if user.self:
                    return tr("Музыка моего профиля")
                return tr("Профиль: %s") % jclass("org.telegram.messenger.UserObject").getUserName(user)
        except Exception:
            pass
        return tr("Музыка профиля")

    def gone(self):
        self.plugin.bulletin(self.plugin.player.sheet, "info", tr("Песни этой очереди больше недоступны в Telegram."))

    # -- switching ---------------------------------------------------------------------

    def switch(self, key):
        """The chosen queue plays again from the song and the place it was left at."""
        entry = self.find(key)
        if entry is None:
            return
        self.snapshot()
        progress = float(entry.get("progress") or 0.0)
        if entry["kind"] == "library":
            by_path = self.plugin.music.by_path
            tracks = [by_path[p] for p in entry["paths"] if p in by_path]
            if not tracks:
                self.plugin.bulletin(self.plugin.player.sheet, "info", tr("Песен этой очереди больше нет на телефоне."))
                return
            index = next((i for i, t in enumerate(tracks) if t["path"] == entry.get("current")), 0)
            if tracks[index]["path"] != entry.get("current"):
                progress = 0.0
            order = self.play_order(entry)
            self.plugin.music.play_in_place(tracks, index, tr(entry["title"]), progress,
                                            order=None if order is None else [by_path[p] for p in order if p in by_path])
            return
        java = entry.get("java")
        if java is None and entry.get("songs"):
            if entry.get("tried"):
                self.gone()
            else:
                self.ensure_java(entry, lambda: self.switch(key))
            return
        if java is None or java.isEmpty():
            return
        message = java.get(0)
        for i in range(java.size()):
            if java.get(i).getId() == entry.get("current"):
                message = java.get(i)
                break
        else:
            progress = 0.0
        if progress > 0.0:
            message.forceSeekTo = progress
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        self.starting = True
        try:
            if entry.get("mixed"):
                java = jclass("java.util.ArrayList")(java)
                self.active = key
                controller.setPlaylist(java, message, 0, False, None)
                self.plugin.media_fields.field("forceLoopCurrentPlaylist").setBoolean(controller, False)
                self.arrange(controller, java, message)
            else:
                controller.setPlaylist(java, message, entry["dialog"])
        finally:
            self.starting = False
        self.entries = [e for e in self.entries if not e.get("guest") or e["key"] == key]
        if not entry.get("guest"):
            self.guest_back = None
            self.guest_token += 1
        self.active = key
        self.changed()
