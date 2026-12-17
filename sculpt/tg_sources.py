# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Channels and chats the user chose as a source of music (P-129, step 1), found with Telegram's own search for
music only. Each has a role (BroNik 2026-12-17): LIBRARY, its songs are part of the library (tg_library), or MIX,
its songs are mixed into the endless playlist and some mixes, and only while the switch "Mix in" is on (off at
first, like an "enhance"). A source can be switched off without being removed, like a module (P-132). A song the
person does not want is left out of its source for good (skip), and a song the library already has (on the phone or
saved from Telegram) is not taken again (P-133, same_song). Only
references to the messages are kept (chat_songs.ref_of); nothing is downloaded. Telegram holds back many requests in a row, so a
source is read in pages with a pause between them, and its new songs come with the client's updates."""

import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass

from .chat_songs import TLRPC, Reply
from .common import _log, run_on_work

FILE = "tg_sources.json"
VERSION = 1
PAGE = 100  # songs in one answer, Telegram's most
GAP_MS = 2500  # between two pages: Telegram answers "wait" to requests that come quicker
STALE_S = 6 * 3600  # a source is looked at for new songs this often, besides the updates
OPEN_STALE_S = 10 * 60  # ... and when its screen opens
MIX, LIBRARY = "mix", "library"  # a source's role
MIX_KEY = "sources_mix"  # the setting: songs of MIX sources are mixed in
SAME_LENGTH_S = 3  # two songs of one name are one song when their lengths differ by this much at most
NEAR_LENGTH_S = 1  # ... and so are names one inside the other ("Song" and "Song (prod. X)") when this close
KEEP_MESSAGES = 1500  # messages kept in memory from the search, so a song of the pool plays without asking again


def _now():
    return int(time.time())


class Sources:
    def __init__(self, plugin):
        self.plugin = plugin
        saved = plugin.music._load(FILE, {})
        self.items = [item for item in (saved.get("items") or []) if isinstance(item, dict) and item.get("dialog")] \
            if isinstance(saved, dict) else []
        for item in self.items:
            item.setdefault("songs", [])
            item["phase"] = None
        self.messages = {}  # (dialog, id) -> MessageObject, from the search and the updates
        self.running = False
        self.stopped = False
        self.dirty = False
        self.observers = []
        self.listeners = []  # screens told when a source changes: callable()
        self.library_cache = None
        self.kept_cache = {}  # dialog -> the source's songs that count (kept)
        self.index_key = None  # what the library index below was built from
        self.index = {}

    # -- the list

    def find(self, dialog):
        return next((item for item in self.items if item["dialog"] == dialog), None)

    def add(self, account, dialog, role=MIX):
        """A chat or channel as a source; False when it is one already or cannot be one."""
        if self.find(dialog) is not None:
            return False
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        title, channel, access = "", 0, 0
        JLong = jclass("java.lang.Long")
        if dialog < 0:
            chat = controller.getChat(JLong(-dialog))
            if chat is None:
                return False
            title = str(chat.title or "")
            if jclass("org.telegram.messenger.ChatObject").isChannel(chat):
                channel, access = int(chat.id), int(chat.access_hash)
        else:
            user = controller.getUser(JLong(dialog))
            if user is None:
                return False
            if dialog == int(jclass("org.telegram.messenger.UserConfig").getInstance(account).getClientUserId()):
                from .i18n import tr
                title = tr("Избранное")
            else:
                title = str(jclass("org.telegram.messenger.UserObject").getUserName(user))
        self.items.insert(0, {"account": int(account), "dialog": int(dialog), "channel": channel, "hash": access,
                              "title": title, "songs": [], "top": 0, "bottom": 0, "full": False, "checked": 0,
                              "count": -1, "phase": "old", "added": _now(), "role": role})
        self.save()
        self.changed()
        self.listen()
        self.kick()
        return True

    def remove(self, dialog):
        self.items = [item for item in self.items if item["dialog"] != dialog]
        self.save()
        self.changed()

    def refs(self, item):
        """The source's songs as chat_songs keeps them, the newest first; not the ones left out (skip) or already in
        the library (kept)."""
        base = {"account": item["account"], "dialog": item["dialog"], "channel": item["channel"], "hash": item["hash"]}
        return [dict(base, id=song["id"], title=song.get("title") or "", artist=song.get("artist") or "",
                     duration=song.get("duration") or 0) for song in self.kept(item)]

    def kept(self, item):
        """The songs of a source that count: not left out, not ones the library already has."""
        self._check_index()
        dialog = item["dialog"]
        songs = self.kept_cache.get(dialog)
        if songs is None:
            skipped = set(item.get("skipped") or ())
            index = self.index
            songs = [song for song in item["songs"] if song["id"] not in skipped
                     and not same_song(index, song.get("title"), song.get("artist"), song.get("duration"))]
            self.kept_cache[dialog] = songs
        return songs

    def doubles(self, item):
        """How many songs of a source the library already has."""
        skipped = set(item.get("skipped") or ())
        return len(item["songs"]) - len(skipped & {song["id"] for song in item["songs"]}) - len(self.kept(item))

    def _check_index(self):
        """The library's songs by author, built again when the library or the saved Telegram songs change."""
        music = getattr(self.plugin, "music", None)
        store = getattr(self.plugin, "playlists", None)
        own = list(getattr(store, "telegram", None) or ())
        tracks = getattr(music, "all_tracks", None) or ()
        key = (getattr(music, "revision", 0), len(tracks), len(own))
        if key == self.index_key:
            return
        self.index_key = key
        self.kept_cache = {}
        self.library_cache = None
        index = {}
        for track in tracks:
            _index_add(index, track.get("title"), track.get("artist"), track.get("duration"))
        for ref in own:
            _index_add(index, ref.get("title"), ref.get("artist"), ref.get("duration"))
        self.index = index

    def has(self, ref):
        """True for a song of a chosen chat that is not left out."""
        item = self.find(ref.get("dialog"))
        return item is not None and ref.get("id") not in set(item.get("skipped") or ()) and any(
            song["id"] == ref.get("id") for song in item["songs"])

    def skip(self, ref):
        """The person does not want this song: the chat stays a source, the song leaves the pool for good (BroNik)."""
        item = self.find(ref.get("dialog"))
        if item is None:
            return
        skipped = item.setdefault("skipped", [])
        if ref["id"] not in skipped:
            skipped.append(ref["id"])
        self.save()
        self.changed()

    @staticmethod
    def active(item):
        """Switched on: a source switched off gives no songs but keeps its role and left-out songs (P-132)."""
        return not item.get("off")

    def set_active(self, dialog, on):
        item = self.find(dialog)
        if item is None or self.active(item) == bool(on):
            return
        if on:
            item.pop("off", None)
        else:
            item["off"] = True
        self.save()
        self.changed()
        if on:
            self.kick(STALE_S)

    @staticmethod
    def role(item):
        return LIBRARY if item.get("role") == LIBRARY else MIX

    def set_role(self, dialog, role):
        item = self.find(dialog)
        if item is None or self.role(item) == role:
            return
        item["role"] = role
        self.save()
        self.changed()

    def mixing(self):
        return bool(self.plugin.get_setting(MIX_KEY, False))

    def set_mixing(self, on):
        self.plugin.set_setting(MIX_KEY, bool(on))
        self.changed()

    def mixed_items(self):
        """The sources whose songs are mixed in now: MIX ones while the switch is on."""
        return [item for item in self.items if self.role(item) == MIX and self.active(item)] if self.mixing() else []

    def pool(self):
        """The songs to mix in, for random picks."""
        refs = []
        for item in self.mixed_items():
            refs.extend(self.refs(item))
        return refs

    def pool_size(self):
        return sum(len(self.kept(item)) for item in self.mixed_items())

    def library_refs(self):
        """The songs of LIBRARY sources: part of the library (tg_library.refs)."""
        self._check_index()
        if self.library_cache is None:
            refs, seen = [], {}
            for item in self.items:
                if self.role(item) == LIBRARY and self.active(item):
                    for ref in self.refs(item):
                        # the same song in two sources of the library counts once
                        if not same_song(seen, ref["title"], ref["artist"], ref["duration"]):
                            _index_add(seen, ref["title"], ref["artist"], ref["duration"])
                            refs.append(ref)
            self.library_cache = refs
        return self.library_cache

    def total(self):
        return sum(len(self.kept(item)) for item in self.items if self.active(item))

    def busy(self, item):
        return item.get("phase") is not None

    # -- keeping

    def save(self):
        self.dirty = False
        self.library_cache = None
        self.kept_cache = {}
        data = {"version": VERSION, "items": [{k: v for k, v in item.items() if k not in ("phase", "cursor", "new", "pages")}
                                              for item in self.items]}
        run_on_work(lambda: self.plugin.music._save(FILE, data))

    def changed(self):
        self.library_cache = None
        self.kept_cache = {}
        for listener in list(self.listeners):
            try:
                listener()
            except Exception as e:
                _log("sources listener: %s" % type(e).__name__)

    # -- reading the sources

    def kick(self, stale=None):
        """Starts reading what needs it: sources never read to their end, and those not looked at for `stale` s."""
        now = _now()
        for item in self.items:
            if item.get("phase") is not None or not self.active(item):
                continue
            if not item.get("full"):
                item["phase"] = "old"
            elif stale is not None and now - item.get("checked", 0) > stale:
                item["phase"] = "new"
                item["cursor"] = 0
        if not self.running and any(item.get("phase") for item in self.items):
            self.running = True
            self.changed()
            run_on_ui_thread(self._next)

    def _job(self):
        for item in self.items:
            if item.get("phase"):
                return item
        return None

    def _next(self):
        if self.stopped:
            self.running = False
            return
        item = self._job()
        if item is None:
            self.running = False
            if self.dirty:
                self.save()
            self.changed()
            return
        try:
            self._ask(item)
        except Exception as e:
            item["phase"] = None
            self.plugin.report("sources", e)
            run_on_ui_thread(self._next, GAP_MS)

    def _ask(self, item):
        account = item["account"]
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        peer = controller.getInputPeer(item["dialog"])
        if peer is None:
            _log("sources: no peer for a source")
            item["phase"] = None
            run_on_ui_thread(self._next)
            return
        request = jclass(TLRPC + "TL_messages_search")()
        request.peer = peer
        request.q = ""
        request.filter = jclass(TLRPC + "TL_inputMessagesFilterMusic")()
        request.limit = PAGE
        request.offset_id = item["bottom"] if item["phase"] == "old" else item.get("cursor", 0)
        phase = item["phase"]

        def answered(response, error):
            run_on_ui_thread(lambda: self._answered(item, phase, response, error))

        jclass("org.telegram.tgnet.ConnectionsManager").getInstance(account).sendRequest(request, Reply(answered))

    def _answered(self, item, phase, response, error):
        wait = GAP_MS
        try:
            if item not in self.items:
                pass  # removed while it was read
            elif error is not None:
                text = str(error.text or "")
                if text.startswith("FLOOD_WAIT_"):
                    wait = (int(text[len("FLOOD_WAIT_"):] or 30) + 1) * 1000
                    _log("sources: Telegram asks to wait %d s" % (wait // 1000))
                else:
                    _log("sources: %s" % text)
                    item["phase"] = None
                    item["error"] = text
            else:
                self._page(item, phase, response)
        except Exception as e:
            item["phase"] = None
            self.plugin.report("sources", e)
        self.changed()
        run_on_ui_thread(self._next, wait)

    def _page(self, item, phase, response):
        account = item["account"]
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        controller.putUsers(response.users, False)
        controller.putChats(response.chats, False)
        try:
            item["count"] = int(response.count)
        except Exception:
            pass
        messages = response.messages
        MessageObject = jclass("org.telegram.messenger.MessageObject")
        known = {song["id"] for song in item["songs"]}
        fresh, lowest, highest = [], None, 0
        for i in range(messages.size()):
            message = messages.get(i)
            number = int(message.id)
            lowest = number if lowest is None else min(lowest, number)
            highest = max(highest, number)
            if number in known or message.media is None:
                continue
            obj = MessageObject(account, message, False, False)
            if not obj.isMusic():
                continue
            self._keep(obj)
            fresh.append(self._song(obj))
            known.add(number)
        short = messages.size() < PAGE or lowest is None
        if phase == "old":
            item["songs"].extend(sorted(fresh, key=lambda s: -s["id"]))
            if lowest is not None:
                item["bottom"] = lowest
            item["top"] = max(item.get("top", 0), highest)
            item["pages"] = item.get("pages", 0) + 1
            if short:
                item["full"] = True
                item["phase"] = None
                item["checked"] = _now()
                item.pop("error", None)
                item.pop("pages", None)
                _log("sources: a source read to its end, %d songs" % len(item["songs"]))
                self.save()
            elif item["pages"] % 5 == 0:
                self.save()  # now and then while a big source is read
        else:
            top = item.get("top", 0)
            newer = [song for song in fresh if song["id"] > top]
            item.setdefault("new", []).extend(newer)
            if short or lowest <= top:
                found = sorted(item.pop("new", []), key=lambda s: -s["id"])
                item["songs"][0:0] = found
                item["top"] = max(top, highest)
                item["phase"] = None
                item["checked"] = _now()
                item.pop("cursor", None)
                if found:
                    _log("sources: %d new songs in a source" % len(found))
                    self.save()
                else:
                    self.dirty = True
            else:
                item["cursor"] = lowest

    @staticmethod
    def _song(message):
        title, author = message.getMusicTitle(), message.getMusicAuthor()
        return {"id": int(message.getId()), "title": str(title) if title else "", "artist": str(author) if author else "",
                "duration": int(float(message.getDuration() or 0))}

    def _keep(self, message):
        if len(self.messages) >= KEEP_MESSAGES:
            for key in list(self.messages)[:KEEP_MESSAGES // 4]:
                del self.messages[key]
        self.messages[int(message.getDialogId()), int(message.getId())] = message

    def message(self, ref):
        return self.messages.get((ref["dialog"], ref["id"]))

    # -- new songs as they come

    def listen(self):
        """The client's updates: a new song in a source joins it at once."""
        if self.observers or not self.items:
            return
        Center = jclass("org.telegram.messenger.NotificationCenter")
        Delegate = jclass("org.telegram.messenger.NotificationCenter$NotificationCenterDelegate")
        sources = self

        class NewMessages(dynamic_proxy(Delegate)):
            def didReceivedNotification(self, number, account, args):
                try:
                    sources._arrived(int(account), args)
                except Exception as e:
                    _log("sources, new messages: %s" % type(e).__name__)

        topic = Center.didReceiveNewMessages
        for account in {item["account"] for item in self.items}:
            observer = NewMessages()
            center = Center.getInstance(account)
            center.addObserver(observer, topic)
            self.observers.append((center, observer, topic))

    def _arrived(self, account, args):
        if args is None or len(args) < 2:
            return
        if len(args) > 2 and args[2] is not None and bool(args[2]):
            return  # scheduled messages
        dialog = int(args[0])
        item = self.find(dialog)
        if item is None or item["account"] != account:
            return
        messages = args[1]
        known = {song["id"] for song in item["songs"]}
        fresh = []
        for i in range(messages.size()):
            message = messages.get(i)
            if message.isMusic() and int(message.getId()) > 0 and int(message.getId()) not in known:
                self._keep(message)
                fresh.append(self._song(message))
        if fresh:
            item["songs"][0:0] = sorted(fresh, key=lambda s: -s["id"])
            item["top"] = max(item.get("top", 0), max(song["id"] for song in fresh))
            _log("sources: %d new songs came to a source" % len(fresh))
            self.save()
            self.changed()

    def stop(self):
        self.stopped = True
        for center, observer, topic in self.observers:
            try:
                center.removeObserver(observer, topic)
            except Exception:
                pass
        self.observers = []
        if self.dirty:
            self.save()


def _name(title, artist):
    """(author, title) folded for comparing: no "(Official Audio)", "feat.", track number or file extension; a title
    "Author - Title" without an author gives both."""
    from .cover_search import clean, fold
    title, artist = clean(title or "", artist or "")
    return fold(artist), fold(title)


def _index_add(index, title, artist, duration):
    artist, title = _name(title, artist)
    if title:
        index.setdefault(artist, []).append((title, int(duration or 0)))


def same_song(index, title, artist, duration):
    """The index (_index_add) holds this song (BroNik 2026-12-17): the same author and name and nearly the same
    length. One name with another length is another song (NF "The Search" and its edit without the intro); names one
    inside the other ("Song", "Song (prod. X)") are one song when the lengths agree to a second."""
    artist, title = _name(title, artist)
    if not title:
        return False
    duration = int(duration or 0)
    for other, length in index.get(artist, ()):
        apart = abs(duration - length) if duration and length else None
        if other == title:
            if apart is None or apart <= SAME_LENGTH_S:
                return True
        elif apart is not None and apart <= NEAR_LENGTH_S:
            short, long_ = (title, other) if len(title) < len(other) else (other, title)
            if len(short) >= 4 and long_.startswith(short):
                return True
    return False
