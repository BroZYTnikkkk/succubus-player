# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Songs that are Telegram messages, kept across restarts as references: enough to show them at once and to get the
messages again when they are needed: from Telegram's own database on the phone, and only those it has not from the
servers. A deleted message simply does not come back."""

import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jclass
from java.lang import Integer as JInteger, Runnable

from .common import _log

TLRPC = "org.telegram.tgnet.TLRPC$"
BATCH = 100  # message ids in one request; after two in a row Telegram holds the next ones back for about 15 seconds


class Reply(dynamic_proxy(jclass("org.telegram.tgnet.RequestDelegate"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self, response, error):
        self.action(response, error)


class Task(dynamic_proxy(Runnable)):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        self.action()


def ref_of(message):
    """What is kept of a song from a chat."""
    title, author = message.getMusicTitle(), message.getMusicAuthor()
    account = int(message.currentAccount)
    ref = {"account": account, "dialog": int(message.getDialogId()), "id": int(message.getId()), "title": str(title) if title else "",
           "artist": str(author) if author else "", "duration": int(float(message.getDuration() or 0)), "channel": 0, "hash": 0}
    peer = message.messageOwner.peer_id
    channel = int(peer.channel_id) if peer is not None else 0
    if channel:
        chat = jclass("org.telegram.messenger.MessagesController").getInstance(account).getChat(jclass("java.lang.Long")(channel))
        ref["channel"] = channel
        ref["hash"] = int(chat.access_hash) if chat is not None else 0
    return ref


def key_of(ref):
    return ref["dialog"], ref["id"]


def track_of(ref, message=None):
    """The song as the lists of songs to choose from keep it (selection.py): a key in place of a file's path."""
    return {"path": "tg:%d:%d" % key_of(ref), "title": ref["title"], "artist": ref["artist"], "album": "",
            "duration": ref["duration"], "chat": ref, "message": message}


def file_of(message):
    """The song's file when Telegram has it on the phone already, else None."""
    try:
        path = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount).getPathToMessage(message.messageOwner)
        return str(path.getAbsolutePath()) if path is not None and path.exists() else None
    except Exception:
        return None


def _request(batch):
    if batch[0]["channel"]:
        request = jclass(TLRPC + "TL_channels_getMessages")()
        channel = jclass(TLRPC + "TL_inputChannel")()
        channel.channel_id = batch[0]["channel"]
        channel.access_hash = batch[0]["hash"]
        request.channel = channel
    else:
        request = jclass(TLRPC + "TL_messages_getMessages")()
    for ref in batch:
        request.id.add(JInteger(ref["id"]))
    return request


def load(refs, done):
    """done({(dialog, id): MessageObject}) on the UI thread: the messages the phone keeps, then the rest from Telegram."""
    refs = [ref for ref in refs if int(ref.get("id") or 0) > 0]
    accounts = {}
    for ref in refs:
        accounts.setdefault(ref["account"], []).append(ref)
    started = time.time()
    found = {}

    def finish(asked):
        if len(refs) > 1:
            _log("chat songs: %d of %d, %d asked of Telegram, %d ms" % (len(found), len(refs), asked, (time.time() - started) * 1000))
        done(found)

    def read(left):
        if not left:
            missing = [ref for ref in refs if key_of(ref) not in found]
            ask(missing, found, lambda: finish(len(missing)))
            return
        account, own = left[0]

        def work():
            try:
                _read_storage(account, own, found)
            except Exception as e:
                _log("chat songs, storage: %s: %s" % (type(e).__name__, e))  # Telegram is asked for them instead
            read(left[1:])

        jclass("org.telegram.messenger.MessagesStorage").getInstance(account).getStorageQueue().postRunnable(Task(work))

    read(list(accounts.items()))


def _read_storage(account, refs, found):
    """The messages out of Telegram's database, as the client reads a chat's music (MediaDataController.loadMusic): no
    network and no waiting. On its storage queue."""
    storage = jclass("org.telegram.messenger.MessagesStorage").getInstance(account)
    controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
    user = jclass("org.telegram.messenger.UserConfig").getInstance(account).clientUserId
    Message, MessageObject = jclass(TLRPC + "Message"), jclass("org.telegram.messenger.MessageObject")
    JLong = jclass("java.lang.Long")
    dialogs = {}
    for ref in refs:
        dialogs.setdefault(ref["dialog"], []).append(ref)
    for dialog, own in dialogs.items():
        wanted = {ref["id"] for ref in own}
        for table in ("media_v4", "messages_v2"):  # every chat's music, then the messages read in the chats
            if not wanted:
                break
            cursor = storage.getDatabase().queryFinalized("SELECT data, mid FROM %s WHERE uid = %d AND mid IN(%s)"
                                                          % (table, dialog, ",".join(map(str, wanted))), [])
            try:
                while cursor.next():
                    data = cursor.byteBufferValue(0)
                    if data is None:
                        continue
                    message = Message.TLdeserialize(data, data.readInt32(False), False)
                    if message is not None:
                        message.readAttachPath(data, user)
                    data.reuse()
                    number = int(cursor.intValue(1))
                    if message is None or number not in wanted or not MessageObject.isMusicMessage(message):
                        continue
                    message.id = number
                    message.dialog_id = dialog
                    found[dialog, number] = MessageObject(account, message, False, True)
                    wanted.discard(number)
            finally:
                cursor.dispose()
        # the chat itself comes with Telegram's answer; without one the client may not know it yet after a start
        channel = own[0]["channel"]
        if channel and controller.getChat(JLong(channel)) is None:
            chat = storage.getChat(channel)
            if chat is not None:
                run_on_ui_thread(lambda chat=chat: controller.putChat(chat, True))


def ask(refs, found, done):
    """Asks Telegram for the messages, adds them to found; done() on the UI thread, once every part has answered."""
    groups = {}
    for ref in refs:
        groups.setdefault((ref["account"], ref["channel"]), []).append(ref)
    batches = [(account, chunk[i:i + BATCH]) for (account, _), chunk in groups.items() for i in range(0, len(chunk), BATCH)]
    if not batches:
        run_on_ui_thread(done)
        return
    lock = threading.Lock()
    left = [len(batches)]

    def part_done():
        with lock:
            left[0] -= 1
            finished = left[0] == 0
        if finished:
            run_on_ui_thread(done)

    def send(account, batch):
        by_id = {ref["id"]: ref for ref in batch}

        def answered(response, error):
            try:
                if response is not None:
                    controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
                    users, chats = response.users, response.chats
                    run_on_ui_thread(lambda: (controller.putUsers(users, False), controller.putChats(chats, False)))
                    MessageObject = jclass("org.telegram.messenger.MessageObject")
                    messages = response.messages
                    for i in range(messages.size()):
                        message = messages.get(i)
                        ref = by_id.get(int(message.id))
                        if ref is not None and message.media is not None:
                            with lock:
                                found[key_of(ref)] = MessageObject(account, message, False, True)
                elif error is not None:
                    _log("chat songs: %s" % error.text)
            except Exception as e:
                _log("chat songs: %s" % type(e).__name__)
            part_done()

        jclass("org.telegram.tgnet.ConnectionsManager").getInstance(account).sendRequest(_request(batch), Reply(answered))

    for account, batch in batches:
        send(account, batch)
