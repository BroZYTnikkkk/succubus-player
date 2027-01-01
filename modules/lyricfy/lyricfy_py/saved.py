"""Lyrics files the user keeps in Saved Messages (the old LFy Importer): .lrc, .ttml, .krc, .qrc, .yrc, .lys and
Musixmatch .json, matched to the song by file name. Looked at before the internet; the newest best match wins."""

import os
import re
import threading
import time

from . import model

EXTENSIONS = ("lrc", "ttml", "krc", "qrc", "yrc", "lys", "json")
PAGE = 100
PAGES = 4
PAGE_TIMEOUT = 8.0
DOWNLOAD_TIMEOUT = 15.0
LIST_TTL = 120.0  # the list of files is read again at most this often

_EXT = re.compile(r"\.(%s)$" % "|".join(EXTENSIONS), re.IGNORECASE)
_listed = {"at": 0.0, "files": [], "busy": False, "done": None, "seen": False}
_lock = threading.Lock()


def _norm(text):
    text = (text or "").lower().replace("ё", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-zа-я]+", " ", text)).strip()


def score(filename, title, artist):
    """3: "artist title", "title artist" or the title alone; 2: the title as whole words inside; 0: no."""
    name, t, a = _norm(_EXT.sub("", filename or "")), _norm(title), _norm(artist)
    if not name or not t:
        return 0
    if a and name in ("%s %s" % (a, t), "%s %s" % (t, a)):
        return 3
    if name == t:
        return 3
    if " %s " % t in " %s " % name:
        return 2
    return 0


def _on_ui(fn):
    from android_utils import run_on_ui_thread
    done = threading.Event()
    box = {}

    def run():
        try:
            box["value"] = fn()
        except Exception as e:
            box["error"] = e
        done.set()

    run_on_ui_thread(run)
    done.wait(5.0)
    if "error" in box:
        raise box["error"]
    return box.get("value")


_listener_class = []


def _listener(Delegate):
    """One proxy class for every page: NotificationCenter's messagesDidLoad for one classGuid."""
    if not _listener_class:
        from java import dynamic_proxy

        class Listener(dynamic_proxy(Delegate)):
            def __init__(self, guid, dialog):
                super().__init__()
                self.guid, self.dialog = guid, dialog
                self.got, self.ready = {}, threading.Event()

            def didReceivedNotification(self, nid, nacc, args):
                try:
                    if int(args[10]) != self.guid or int(args[0]) != self.dialog:
                        return
                    self.got["objects"] = args[2]
                    self.got["end"] = bool(args[9])
                except Exception:
                    pass
                self.ready.set()

        _listener_class.append(Listener)
    return _listener_class[0]


def _list_files(log):
    """[(file name, date, MessageObject, document)] of the lyrics files in Saved Messages, newest pages first."""
    from java import jclass
    UserConfig = jclass("org.telegram.messenger.UserConfig")
    account = int(UserConfig.selectedAccount)
    dialog = int(UserConfig.getInstance(account).getClientUserId())
    Center = jclass("org.telegram.messenger.NotificationCenter")
    Delegate = jclass("org.telegram.messenger.NotificationCenter$NotificationCenterDelegate")
    controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
    center = Center.getInstance(account)
    FileLoader = jclass("org.telegram.messenger.FileLoader")
    found = []
    for from_cache in (True, False):
        max_id = 0
        for page in range(PAGES):
            guid = int(jclass("org.telegram.tgnet.ConnectionsManager").generateClassGuid())
            listener = _listener(Delegate)(guid, dialog)
            got, ready = listener.got, listener.ready
            _on_ui(lambda: center.addObserver(listener, Center.messagesDidLoad))
            try:
                _on_ui(lambda: controller.loadMessages(dialog, 0, False, PAGE, max_id, 0, from_cache, 0, guid, 0, 0, 0,
                                                       0, 0, page, False))
                ready.wait(PAGE_TIMEOUT)
            finally:
                _on_ui(lambda: center.removeObserver(listener, Center.messagesDidLoad))
            objects = got.get("objects")
            if objects is None:
                break
            lowest = None
            for i in range(objects.size()):
                message = objects.get(i)
                owner = message.messageOwner
                msg_id = int(owner.id)
                if msg_id > 0:
                    lowest = msg_id if lowest is None else min(lowest, msg_id)
                media = owner.media
                document = getattr(media, "document", None) if media is not None else None
                if document is None:
                    continue
                name = str(FileLoader.getDocumentFileName(document) or "")
                if _EXT.search(name):
                    found.append((name, int(owner.date), message, document))
            if got.get("end") or lowest is None:
                break
            max_id = lowest
        if found:
            break
    log("saved messages: %d lyrics files" % len(found))
    return found


def _read(message, document, account):
    from java import jclass
    loader = jclass("org.telegram.messenger.FileLoader").getInstance(account)
    path = loader.getPathToMessage(message.messageOwner)
    if path is None or not path.exists() or path.length() == 0:
        def _start_download():
            try:
                loader.loadFile(document, message, 1, 0)
            except Exception:
                loader.loadFile(document, message.messageOwner, 1, 0)

        _on_ui(_start_download)
        deadline = time.time() + DOWNLOAD_TIMEOUT
        while time.time() < deadline:
            path = loader.getPathToMessage(message.messageOwner)
            if path is not None and path.exists() and path.length() > 0:
                break
            time.sleep(0.25)
        else:
            return None
    with open(str(path.getAbsolutePath()), "rb") as f:
        return f.read()


def _decode(data, ext):
    if ext == "krc":
        return model.krc_decrypt(data)
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _current_account():
    try:
        from java import jclass
        return int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
    except Exception:
        return -1


def refresh(log=lambda text: None, wait=False):
    """Reads the list of files again in the background when it is older than LIST_TTL. wait: also wait for it, when
    there is no list yet at all (the first look-up after start)."""
    account = _current_account()
    with _lock:
        if _listed.get("account") not in (None, account):
            _listed["files"] = []
            _listed["at"] = 0.0
            _listed["seen"] = False
        stale = time.time() - _listed["at"] > LIST_TTL and not _listed.get("busy")
        if stale:
            _listed["busy"] = True
            _listed["done"] = threading.Event()
        done = _listed.get("done")
        seen = bool(_listed.get("seen"))

    def work():
        try:
            files = _list_files(log)
            with _lock:
                _listed["files"], _listed["at"], _listed["account"] = files, time.time(), account
        except Exception as e:
            log("saved messages: %s" % e)
            with _lock:
                _listed["at"] = time.time()  # not again at once: the next try after LIST_TTL
        finally:
            with _lock:
                _listed["busy"] = False
                ev = _listed.get("done")
            if ev is not None:
                ev.set()

    if stale:
        threading.Thread(target=work, name="lyricfy-saved", daemon=True).start()
    if wait and done is not None and not seen:
        done.wait(PAGE_TIMEOUT * 2)


def find(track, log=lambda text: None):
    """The song's lyrics from a file in Saved Messages, or None. The list of files is read in the background
    (refresh): a look-up waits for it only the first time."""
    refresh(log, wait=True)
    with _lock:
        _listed["seen"] = True
        files = list(_listed["files"])
    best = None
    for name, date, message, document in files:
        value = score(name, track.title, track.artist)
        if value >= 2 and (best is None or (value, date) > (best[0], best[1])):
            best = (value, date, name, message, document)
    if best is None:
        return None
    from java import jclass
    account = int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
    data = _read(best[3], best[4], account)
    if not data:
        return None
    ext = _EXT.search(best[2]).group(1).lower()
    text = _decode(data, ext)
    song = model.parse_any(text, "" if ext == "lrc" else ext, title=track.title, artist=track.artist) if text else None
    if song is None:
        return None
    song.source, song.title, song.artist = "Избранное", track.title, track.artist
    return song


def forget():
    """A new file may have been saved: the list is read again at the next look-up."""
    with _lock:
        _listed["at"] = 0.0


def close():
    """Releases retained Java MessageObject/Document references on module teardown."""
    with _lock:
        _listed["files"] = []
        _listed["at"] = 0.0
        _listed["seen"] = False
        _listed["account"] = None
