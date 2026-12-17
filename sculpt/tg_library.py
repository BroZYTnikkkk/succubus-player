# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The library's songs from Telegram (P-129, step 2): songs from chats saved as references to their messages (the
list that was "Songs from Telegram", playlists.PlaylistStore.telegram), shown in the library beside the phone's songs
by its switch Phone / Telegram / All. They play straight from Telegram, which loads and caches them itself; the
player saves one to the phone only when asked to (save_to_phone)."""

import random

from android_utils import run_on_ui_thread
from java import jclass

from . import chat_songs
from .common import _log
from .i18n import tr

MODE_KEY = "library_from"
PHONE, TELEGRAM, ALL = "phone", "tg", "all"
SAVE_WAIT_S = 180  # a song asked to be saved is waited for this long while Telegram downloads it


class TelegramLibrary:
    def __init__(self, plugin):
        self.plugin = plugin
        self.found = {}  # (dialog, id) -> MessageObject
        self.loading = False
        self.waiting = []

    def own(self):
        """The songs saved one by one (the song's "To library")."""
        store = getattr(self.plugin, "playlists", None)
        return list(store.telegram) if store is not None else []

    def refs(self):
        """The library's songs from Telegram: the saved ones, then those of the sources made part of the library."""
        refs = self.own()
        sources = getattr(self.plugin, "sources", None)
        if sources is not None:
            seen = {chat_songs.key_of(ref) for ref in refs}
            for ref in sources.library_refs():
                key = chat_songs.key_of(ref)
                if key not in seen:
                    seen.add(key)
                    refs.append(ref)
        return refs

    def count(self):
        return len(self.refs())

    def has(self, message):
        key = (int(message.getDialogId()), int(message.getId()))
        return any(chat_songs.key_of(ref) == key for ref in self.refs())

    # -- the switch

    def mode(self):
        """What the library shows; only the phone's songs while there are none from Telegram."""
        if not self.refs():
            return PHONE
        mode = self.plugin.get_setting(MODE_KEY, ALL)
        return mode if mode in (PHONE, TELEGRAM, ALL) else ALL

    def set_mode(self, mode):
        self.plugin.set_setting(MODE_KEY, mode)

    # -- songs

    def message(self, ref):
        key = chat_songs.key_of(ref)
        message = self.found.get(key)
        if message is None:
            sources = getattr(self.plugin, "sources", None)
            message = sources.message(ref) if sources is not None else None
        return message

    def tracks(self):
        """The saved songs as the library's lists keep songs (chat_songs.track_of), the newest first."""
        return [dict(chat_songs.track_of(ref, self.message(ref)), key=chat_songs.key_of(ref)) for ref in self.refs()]

    def load(self, then=None):
        """Gets the messages of the saved songs (the phone's database first); then() on the UI thread."""
        if then is not None:
            self.waiting.append(then)
        if self.loading:
            return
        missing = [ref for ref in self.refs() if self.message(ref) is None]
        if not missing:
            self._done()
            return
        self.loading = True

        def loaded(found):
            self.loading = False
            self.found.update(found)
            self._done()

        chat_songs.load(missing, loaded)

    def _done(self):
        waiting, self.waiting = self.waiting, []
        for then in waiting:
            try:
                then()
            except Exception as e:
                self.plugin.report("telegram library", e)

    def remove(self, key):
        self.plugin.playlists.remove_telegram(key)
        if not self.refs() and self.plugin.get_setting(MODE_KEY, ALL) != ALL:
            self.set_mode(ALL)  # the switch hides with the last song; the next one starts again from "All"


def with_messages(plugin, tracks, action, quiet=False, empty=None):
    """action(tracks) once every song from a chat among them has its message; the ones Telegram no longer has are
    left out (and said, unless quiet). With none left, empty() if given."""
    missing = [t for t in tracks if "chat" in t and t.get("message") is None]
    if not missing:
        action(list(tracks))
        return
    library = getattr(plugin, "tg_library", None)
    for track in missing:
        message = library.message(track["chat"]) if library is not None else None
        if message is not None:
            track["message"] = message
    missing = [t for t in missing if t.get("message") is None]
    if not missing:
        action(list(tracks))
        return

    def loaded(found):
        if library is not None:
            library.found.update(found)
        for track in missing:
            track["message"] = found.get(chat_songs.key_of(track["chat"]))
        kept = [t for t in tracks if "chat" not in t or t.get("message") is not None]
        gone = len(tracks) - len(kept)
        if gone and not quiet and plugin.player is not None:
            from .music import songs_label
            plugin.bulletin(plugin.player.sheet, "info", tr("Недоступно в Telegram: %s.") % songs_label(gone))
        if kept:
            action(kept)
        elif empty is not None:
            empty()

    chat_songs.load([t["chat"] for t in missing], loaded)


def play_mixed(plugin, tracks, index, title, source=None):
    """A list with songs from Telegram starts at `index`: the songs before it come after the rest."""
    ordered = list(tracks[index:]) + list(tracks[:index])

    def go(kept):
        queues = plugin.queues
        queues.coming_from(source)
        queues.play_tracks(kept, title)

    with_messages(plugin, ordered, go)


def shuffle_mixed(plugin, tracks, title, most=200, source=None):
    picked = random.sample(list(tracks), min(most, len(tracks)))
    play_mixed(plugin, picked, 0, title, source)


def save_to_phone(plugin, message, say):
    """"Save to the phone": the song goes to the phone's Music, downloaded first when Telegram has not yet."""
    player = plugin.player
    actions = plugin.sheet_actions(player.sheet) if player is not None else None
    if actions is None:
        say(tr("Открой плеер, чтобы сохранить песню."))
        return
    from .chat_songs import file_of
    if file_of(message) is not None:
        actions.saveToMusic(message)
        return
    loader = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount)
    loader.loadFile(message.getDocument(), message, 2, 0)  # PRIORITY_NORMAL: asked by the user
    say(tr("Скачиваю песню из Telegram, потом сохраню на телефон…"))

    def check(left):
        try:
            if file_of(message) is not None:
                actions.saveToMusic(message)
            elif left > 0:
                run_on_ui_thread(lambda: check(left - 1), 1000)
            else:
                say(tr("Песня не скачалась. Попробуй ещё раз позже."))
        except Exception as e:
            _log("save to phone: %s" % type(e).__name__)

    run_on_ui_thread(lambda: check(SAVE_WAIT_S), 1000)
