# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Sending local songs to a chat chosen in the client's own DialogsActivity picker (P-62 / P-24 / P-66).

The plugin never picks a chat or sends anything on its own: it opens Telegram's forward picker and only dispatches
SendMessagesHelper once the user explicitly chooses chat(s) in didSelectDialogs. Files stay where they are.
"""

import inspect
import os
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jbyte, jclass, jfloat, jint, jlong
from java.lang import Boolean as JBoolean, Integer as JInteger, Long as JLong
from ui.bulletin import BulletinHelper

from .common import _ctx, _java_class, _log, run_on_work
from .i18n import plural, tr
from .music import songs_label

try:
    import mutagen
except Exception:
    mutagen = None


MIME_BY_EXT = {
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "alac": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/opus",
    "wav": "audio/wav",
    "wma": "audio/x-ms-wma",
    "aif": "audio/aiff",
    "aiff": "audio/aiff",
}

DIALOGS_TYPE_FORWARD_FALLBACK = 3
_send_has_account = {"value": None}
_logged_methods = set()  # delegate methods answered with a default, logged once


def _chats_label(count):
    return "%d %s" % (count, plural(count, tr("чат"), tr("чата"), tr("чатов")))


def _is_theme(path):
    return path.lower().endswith(".css")


def _mime_for(path):
    ext = os.path.splitext(path)[1][1:].lower()
    if _is_theme(path):
        return "text/css"
    return MIME_BY_EXT.get(ext, "audio/" + (ext or "mpeg"))


def _say(say, text):
    if say is not None:
        say(text)
    else:
        BulletinHelper.show_info(text)


def _topic_start_message(account, did, topic_id):
    """Forum topic start message for replyToMsg/replyToTopMsg, modelled on PlayerActions.getTopicStartMessage."""
    if not topic_id:
        return None
    try:
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(account)
        is_mono = getattr(controller, "isMonoForum", None)
        if is_mono is not None and is_mono(jlong(did)):
            return None
        topics = controller.getTopicsController()
        if topics is None:
            return None
        topic = topics.findTopic(jlong(-did), jlong(topic_id))
        if topic is None or topic.topicStartMessage is None:
            return None
        msg = jclass("org.telegram.messenger.MessageObject")(account, topic.topicStartMessage, False, False)
        msg.isTopicMainMessage = True
        return msg
    except Exception as e:
        _log("send_chat topic: %s" % e)
        return None


def _read_metadata(path, hint):
    """(title, artist, duration_sec, cover_bitmap_or_None). Runs off the UI thread."""
    title = (hint or {}).get("title") or ""
    artist = (hint or {}).get("artist") or ""
    duration = int((hint or {}).get("duration") or 0)
    cover = None
    try:
        info = jclass("org.telegram.messenger.audioinfo.AudioInfo").getAudioInfo(jclass("java.io.File")(path))
        if info is not None:
            if not title and info.getTitle():
                title = str(info.getTitle())
            if not artist and info.getArtist():
                artist = str(info.getArtist())
            if not duration and info.getDuration():
                duration = max(0, int(round(float(info.getDuration()) / 1000.0)))
            cover = info.getCover() or info.getSmallCover()
    except Exception as e:
        _log("send_chat audioinfo: %s" % e)
    if (not title or not artist or not duration) and mutagen is not None:
        try:
            easy = mutagen.File(path, easy=True)
            if easy is not None:
                if not title and easy.get("title"):
                    title = str(easy.get("title")[0])
                if not artist and easy.get("artist"):
                    artist = str(easy.get("artist")[0])
                if not duration and getattr(easy, "info", None) is not None and getattr(easy.info, "length", None):
                    duration = max(0, int(round(float(easy.info.length))))
        except Exception as e:
            _log("send_chat mutagen: %s" % e)
    if not title:
        title = os.path.splitext(os.path.basename(path))[0]
    return title, artist, duration, cover


def _document(path):
    """A local TLRPC.TL_document of a file, not sent to Telegram yet; its attributes are up to the caller."""
    doc = jclass("org.telegram.tgnet.TLRPC$TL_document")()
    doc.id = 0
    doc.access_hash = 0
    doc.file_reference = jarray(jbyte)(0)
    doc.date = int(time.time())
    doc.dc_id = 0
    doc.mime_type = _mime_for(path)
    try:
        doc.size = os.path.getsize(path)
    except OSError:
        doc.size = 0
    return doc


def _add_name(doc, path):
    fname = jclass("org.telegram.tgnet.TLRPC$TL_documentAttributeFilename")()
    fname.file_name = os.path.basename(path)
    doc.attributes.add(fname)


def _build_file_document(path):
    """A file sent as it is: a theme of the player (themes_ui.py)."""
    doc = _document(path)
    _add_name(doc, path)
    return doc


def _build_audio_document(plugin, path, about=None):
    """Builds a local TLRPC.TL_document with audio tags, filename and cover thumbnail. Runs off the UI thread.
    about: what a service said of the song (title, artist, duration, cover_url); it wins over the file, whose tags a
    quick download may lack (YouTube Music gives "Artist - Title" and no cover)."""
    music = getattr(plugin, "music", None)
    hint = about or (music.by_path.get(path) if music is not None else None)
    title, artist, duration, cover = _read_metadata(path, hint)
    if cover is None and about and about.get("cover_url"):
        cover = _cover_from_url(about["cover_url"])
    if cover is None and music is not None and getattr(music, "covers", None) is not None:
        try:
            _, jpg = music.covers.cached(path)
            if jpg and os.path.isfile(jpg):
                cover = jclass("android.graphics.BitmapFactory").decodeFile(jpg)
        except Exception as e:
            _log("send_chat cached cover: %s" % e)

    doc = _document(path)
    audio = jclass("org.telegram.tgnet.TLRPC$TL_documentAttributeAudio")()
    is_double = str(audio.getClass().getField("duration").getType().getName()) == "double"
    audio.duration = float(duration) if is_double else int(duration)
    audio.title = title
    audio.performer = artist
    flags = 0
    if title:
        flags |= 1
    if artist:
        flags |= 2
    audio.flags = flags
    doc.attributes.add(audio)

    _add_name(doc, path)

    if cover is not None:
        try:
            thumb = jclass("org.telegram.messenger.ImageLoader").scaleAndSaveImage(
                cover, jfloat(320.0), jfloat(320.0), jint(80), False)
            if thumb is not None:
                doc.thumbs.add(thumb)
        except Exception as e:
            _log("send_chat thumb: %s" % e)
        finally:
            try:
                cover.recycle()
            except Exception:
                pass
    return doc


def _dispatch_send(account, params):
    """Sends one message dict via client_utils.send_message (compatible with both 13.2 and 13.1 SDKs)."""
    from client_utils import send_message
    has_account = _send_has_account["value"]
    if has_account is None:
        try:
            has_account = "account" in inspect.signature(send_message).parameters
        except Exception:
            has_account = False
        _send_has_account["value"] = has_account
    if has_account:
        send_message(params, account=account)
    else:
        send_message(params)


def _short_chat_name(did):
    try:
        name = jclass("org.telegram.messenger.DialogObject").getShortName(jlong(did))
        if name:
            return str(name)
    except Exception as e:
        _log("send_chat dialog name: %s" % e)
    return ""


def _show_sent_bulletin(account, targets, file_count):
    try:
        self_id = int(jclass("org.telegram.messenger.UserConfig").getInstance(account).getClientUserId())
    except Exception:
        self_id = 0
    if len(targets) == 1:
        did = targets[0][0]
        if did == self_id:
            if file_count == 1:
                text = tr("Отправлено в «Избранное».")
            else:
                text = tr("Отправлено в «Избранное»: %s.") % songs_label(file_count)
        else:
            name = _short_chat_name(did)
            if name:
                if file_count == 1:
                    text = tr("Отправлено в «%s».") % name
                else:
                    text = tr("Отправлено в «%s»: %s.") % (name, songs_label(file_count))
            else:
                text = tr("Отправлено в чат.") if file_count == 1 else tr("Отправлено в чат: %s.") % songs_label(file_count)
    else:
        if file_count == 1:
            text = tr("Отправлено в %s.") % _chats_label(len(targets))
        else:
            text = tr("Отправлено %s в %s.") % (songs_label(file_count), _chats_label(len(targets)))
    BulletinHelper.show_success(text)


class _DialogsDelegate(dynamic_proxy(jclass("java.lang.reflect.InvocationHandler"))):
    """Proxy handler for DialogsActivity$DialogsActivityDelegate across client versions.

    exteraGram 13.2.2 passes 8 args to didSelectDialogs (including scheduleRepeatPeriod); older Telegram/AyuGram 13.1
    bases may pass 7 args without scheduleRepeatPeriod, and the interface may carry default methods (e.g.
    canSelectStories) that Chaquopy's direct dynamic_proxy cannot implement.
    """

    def __init__(self, on_selected, plugin):
        super().__init__()
        self.on_selected = on_selected
        self.plugin = plugin

    def invoke(self, proxy, method, args):
        name = str(method.getName())
        if name == "didSelectDialogs":
            try:
                return JBoolean(bool(self._handle_select(method, args)))
            except Exception as e:
                self.plugin.report("send_chat", e)
                return JBoolean(False)
        if name == "equals":
            other = args[0] if args is not None and len(args) > 0 else None
            System = jclass("java.lang.System")
            same = other is not None and int(System.identityHashCode(proxy)) == int(System.identityHashCode(other))
            return JBoolean(same)
        if name == "hashCode":
            return JInteger(int(jclass("java.lang.System").identityHashCode(proxy)))
        if name == "toString":
            return "SculptDialogsDelegate"
        try:
            if method.isDefault():
                return jclass("java.lang.reflect.InvocationHandler").invokeDefault(proxy, method, args)
        except Exception:
            pass
        ret = str(method.getReturnType().getName())
        if name not in _logged_methods:
            _logged_methods.add(name)  # asked on every redraw of the picker: once is enough
            _log("send_chat delegate method %s -> %s" % (name, ret))
        if ret in ("boolean", "java.lang.Boolean"):
            return JBoolean(False)
        if ret in ("int", "java.lang.Integer"):
            return JInteger(0)
        if ret in ("long", "java.lang.Long"):
            return JLong(0)
        return None

    def _handle_select(self, method, args):
        if args is None or len(args) < 2:
            return False
        fragment = args[0]
        dids = args[1]
        message = args[2] if len(args) > 2 else None
        text = str(message).strip() if message is not None else ""
        bools = []
        ints = []
        topics_fragment = None
        param_types = method.getParameterTypes()
        for i in range(3, len(param_types)):
            tname = str(param_types[i].getName())
            val = args[i] if i < len(args) else None
            if tname in ("boolean", "java.lang.Boolean"):
                bools.append(bool(val))
            elif tname in ("int", "java.lang.Integer"):
                ints.append(int(val) if val is not None else 0)
            elif val is not None and ("TopicsFragment" in tname or "BaseFragment" in tname):
                topics_fragment = val
        notify = bools[1] if len(bools) >= 2 else True
        schedule_date = ints[0] if len(ints) >= 1 else 0
        schedule_repeat = ints[1] if len(ints) >= 2 else 0
        cb, self.on_selected = self.on_selected, None
        if cb is not None:
            cb(fragment, dids, text, notify, schedule_date, schedule_repeat, topics_fragment)
        return True


def _make_delegate(on_selected, plugin):
    iface = _java_class("org.telegram.ui.DialogsActivity$DialogsActivityDelegate")
    handler = _DialogsDelegate(on_selected, plugin)
    Proxy = jclass("java.lang.reflect.Proxy")
    Class = jclass("java.lang.Class")
    return Proxy.newProxyInstance(_ctx().getClassLoader(), jarray(Class)([iface]), handler)


def _dismiss_player(plugin):
    """Closes the player BottomSheet so LaunchActivity's DialogsActivity fragment is visible above it.

    MusicPlayerSheet is a Dialog window layered above LaunchActivity; presenting a fragment under it leaves the
    picker hidden (same reason PlayerActions.forward calls host.dismissPlayer() and B5 ShareInHook dismisses it).
    """
    player = getattr(plugin, "player", None)
    if player is None:
        return
    try:
        if not player.sheet.isDismissed():
            player.sheet.dismiss()
    except Exception as e:
        _log("send_chat dismiss player: %s" % e)


class Choice:
    """The chats the user picked in the client's picker, and how to send there (text, silent, scheduled)."""

    def __init__(self, account, targets, text, notify, schedule_date, schedule_repeat):
        self.account = account
        self.targets = targets  # [(dialog_id, topic start message or None)]
        self.text = text
        self.notify = notify
        self.schedule_date = schedule_date
        self.schedule_repeat = schedule_repeat


def pick_chats(plugin, on_chosen, say=None):
    """Opens the client's own chat picker (the player closes so it shows); on_chosen(Choice) once the user picks.
    Nothing is sent here. Returns False when the picker could not open."""
    activity = jclass("org.telegram.ui.LaunchActivity").instance
    if activity is None:
        _say(say, tr("Не получилось открыть выбор чата."))
        return False
    account = int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
    DialogsActivity = jclass("org.telegram.ui.DialogsActivity")
    Bundle = jclass("android.os.Bundle")
    args = Bundle()
    args.putBoolean("onlySelect", True)
    args.putInt("dialogsType", int(getattr(DialogsActivity, "DIALOGS_TYPE_FORWARD", DIALOGS_TYPE_FORWARD_FALLBACK)))
    args.putBoolean("canSelectTopics", True)
    fragment = DialogsActivity(args)

    def chosen(picker, dids, text, notify, schedule_date, schedule_repeat, topics_fragment):
        targets = []
        if dids is not None:
            for i in range(int(dids.size())):
                entry = dids.get(i)
                if hasattr(entry, "dialogId"):
                    did = int(entry.dialogId)
                    topic_id = int(getattr(entry, "topicId", 0) or 0)
                else:
                    did = int(entry)
                    topic_id = 0
                targets.append((did, _topic_start_message(account, did, topic_id)))
        if topics_fragment is not None:
            try:
                topics_fragment.removeSelfFromStack()
            except Exception as e:
                _log("send_chat close topics: %s" % e)
        if picker is not None:
            try:
                picker.finishFragment()
            except Exception as e:
                _log("send_chat close picker: %s" % e)
        if targets:
            on_chosen(Choice(account, targets, text, notify, schedule_date, schedule_repeat))

    fragment.setDelegate(_make_delegate(chosen, plugin))
    # LaunchActivity.presentFragment(BaseFragment) is void (None in Python); only an explicit False means rejected
    if activity.presentFragment(fragment) is False:
        _say(say, tr("Не получилось открыть выбор чата."))
        return False
    _dismiss_player(plugin)
    return True


def fetch_to_chat(plugin, item, choice, service=None, quality=None):
    """A service song into the chats of a Choice (BroNik 2026-12-11: the chat first, then the song goes there by
    itself): fetched into the cache (mornye_search's fetch_for_chat), then sent. The player is closed by now, so every
    word goes to the client's own bulletins; the service check is a full-screen page of its own and needs no player."""
    extensions = getattr(plugin, "extensions", None)
    if extensions is None or getattr(extensions, "fetch_for_chat", None) is None:
        BulletinHelper.show_error(tr("Для этого нужен модуль поиска Mornye."))
        return
    name = item.get("name") or tr("песню")
    BulletinHelper.show_info(tr("Скачиваю «%s». Когда скачается, отправлю сам.") % name)

    def done(result):
        _log("to chat: %s, %s" % (name, {k: result.get(k) for k in ("success", "error_type", "error", "service")}))
        if result.get("success") and result.get("file_path"):
            path = result["file_path"]
            send_files(plugin, choice, [path], {path: about_item(item)})
            return
        service = result.get("service")
        if result.get("error_type") == "verification_required" and service \
                and getattr(extensions, "verify_service", None) is not None:
            from .checks import service_name
            label = service_name(extensions, service)
            BulletinHelper.show_with_button(
                tr("«%s» просит пройти проверку, чтобы отдать «%s».") % (label, name),
                _raw("info", "error"), tr("Пройти"),
                on_click=lambda: extensions.verify_service(service, BulletinHelper.show_info,
                                                           lambda: fetch_to_chat(plugin, item, choice, service, quality)))
        elif result.get("error_type") != "cancelled":
            BulletinHelper.show_error(tr("Не получилось скачать «%s». %s") % (name, result.get("error") or ""))

    def failed(text):
        _log("to chat: %s failed: %s" % (name, text))
        BulletinHelper.show_error(tr("Не получилось скачать «%s». %s") % (name, text))

    def guarded(result):
        try:
            done(result)
        except Exception as e:
            plugin.report("send_chat", e)

    def task(manager):
        if service:
            try:
                return extensions.fetch_for_chat(dict(item), service, quality)
            except TypeError:  # mornye_search before 1.0.13 takes no service
                pass
        return extensions.fetch_for_chat(dict(item))

    extensions.work(task, guarded, failed)


def _raw(*names):
    """The first of the client's raw animations by these names, 0 when it has none of them."""
    try:
        context = _ctx()
        for name in names:
            found = int(context.getResources().getIdentifier(name, "raw", context.getPackageName()))
            if found:
                return found
    except Exception:
        pass
    return 0


def _cover_from_url(url):
    """A cover picture from the net as a Bitmap, or None. Off the UI thread."""
    try:
        import urllib.request
        request = urllib.request.Request(str(url), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=10) as answer:
            data = answer.read(4 * 1024 * 1024)
        return jclass("android.graphics.BitmapFactory").decodeByteArray(data, 0, len(data))
    except Exception as e:
        _log("send_chat cover url: %s" % e)
        return None


def about_item(item):
    """What a service's search item says of a song, for _build_audio_document."""
    return {"title": item.get("name") or "", "artist": item.get("artists") or "",
            "duration": int(item.get("duration_ms") or 0) // 1000, "cover_url": item.get("cover_url") or ""}


def send_files(plugin, choice, files, about=None, messages=()):
    """Sends local audio files as music, and themes as files, to the chats of a Choice: the document is built off the
    UI thread.
    about: {path: what a service said of the song}, see _build_audio_document. messages: songs from chats, sent as the
    documents Telegram has already, downloaded here or not."""

    def prepare():
        try:
            prepared = [(path, _build_file_document(path) if _is_theme(path)
                         else _build_audio_document(plugin, path, (about or {}).get(path)), None)
                        for path in files if os.path.isfile(path)]
            # a document belongs to the account its message came to
            prepared += [(None, m.getDocument(), m) for m in messages if int(m.currentAccount) == int(choice.account)]
        except Exception as e:
            run_on_ui_thread(lambda exc=e: plugin.report("send_chat", exc))
            return
        if not prepared:
            run_on_ui_thread(lambda: BulletinHelper.show_error(tr("Не получилось отправить: файл пропал.")))
            return

        def deliver():
            try:
                text = choice.text
                for did, topic_msg in choice.targets:
                    base = {"peer": did, "notify": bool(choice.notify)}
                    if topic_msg is not None:
                        base["replyToMsg"] = topic_msg
                        base["replyToTopMsg"] = topic_msg
                    if choice.schedule_date:
                        base["scheduleDate"] = int(choice.schedule_date)
                    if choice.schedule_repeat:
                        base["scheduleRepeatPeriod"] = int(choice.schedule_repeat)
                    if text and len(prepared) > 1:
                        note = dict(base)
                        note["message"] = text
                        _dispatch_send(choice.account, note)
                    for path, doc, message in prepared:
                        payload = dict(base)
                        payload["document"] = doc
                        payload["path"] = path
                        if message is not None:
                            payload["parentObject"] = message
                        if text and len(prepared) == 1:
                            payload["caption"] = text
                        _dispatch_send(choice.account, payload)
                _show_sent_bulletin(choice.account, choice.targets, len(prepared))
            except Exception as e:
                plugin.report("send_chat", e)

        run_on_ui_thread(deliver)

    run_on_work(prepare)


def can_forward(message):
    """False for a song of a chat that forbids forwarding."""
    try:
        return not jclass("com.exteragram.messenger.player.PlayerActions").isNoForwards(int(message.currentAccount), message)
    except Exception as e:
        _log("send_chat noforwards: %s" % e)
        return not message.messageOwner.noforwards


def send_files_to_chat(plugin, paths, say=None, on_sent=None, messages=()):
    """Opens the client's chat picker for one or several local audio files (and songs from chats) and sends them after
    the user confirms."""
    files = [p for p in paths if p and os.path.isfile(p)]
    if not files and not messages:
        _say(say, tr("Этих песен нет на телефоне.") if len(paths) > 1 else tr("Этого файла нет на телефоне."))
        return False

    def chosen(choice):
        if on_sent is not None:
            try:
                on_sent()
            except Exception as e:
                _log("send_chat on_sent: %s" % e)
        send_files(plugin, choice, files, messages=messages)

    return pick_chats(plugin, chosen, say)


def forward_message_to_chat(plugin, message, fallback_path=None, say=None):
    """For a song that came from a Telegram chat: uses the client's own PlayerActions.forward, or sends its cached file."""
    if message is None:
        return False
    player = getattr(plugin, "player", None)
    actions = None
    if player is not None:
        try:
            actions = plugin.sheet_actions(player.sheet)
        except Exception as e:
            _log("send_chat actions: %s" % e)
    if actions is not None:
        try:
            PlayerActions = jclass("com.exteragram.messenger.player.PlayerActions")
            if PlayerActions.isNoForwards(int(message.currentAccount), message):
                _say(say, tr("Эту песню нельзя переслать из этого чата."))
                return False
        except Exception as e:
            _log("send_chat noforwards: %s" % e)
        actions.forward(message, False)
        return True
    if fallback_path:
        return send_files_to_chat(plugin, [fallback_path], say=say)
    _say(say, tr("Песня ещё не скачана. Включите её, чтобы она загрузилась, и попробуйте снова."))
    return False


def open_picker(plugin, on_chosen, say=None):
    """The client's chat picker over every chat, channels one only reads included (P-129: a source of songs);
    on_chosen(account, [dialog ids]). Nothing is sent. Returns False when it could not open."""
    activity = jclass("org.telegram.ui.LaunchActivity").instance
    if activity is None:
        _say(say, tr("Не получилось открыть выбор чата."))
        return False
    account = int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
    DialogsActivity = jclass("org.telegram.ui.DialogsActivity")
    args = jclass("android.os.Bundle")()
    args.putBoolean("onlySelect", True)
    args.putBoolean("checkCanWrite", False)  # a channel one cannot post in is a source all the same
    args.putBoolean("allowSwitchAccount", False)
    fragment = DialogsActivity(args)

    def chosen(picker, dids, text, notify, schedule_date, schedule_repeat, topics_fragment):
        dialogs = []
        if dids is not None:
            for i in range(int(dids.size())):
                entry = dids.get(i)
                dialogs.append(int(entry.dialogId) if hasattr(entry, "dialogId") else int(entry))
        for fragment_done in (topics_fragment, picker):
            if fragment_done is not None:
                try:
                    if fragment_done is topics_fragment:
                        fragment_done.removeSelfFromStack()
                    else:
                        fragment_done.finishFragment()
                except Exception as e:
                    _log("source picker close: %s" % e)
        if dialogs:
            on_chosen(account, dialogs)

    fragment.setDelegate(_make_delegate(chosen, plugin))
    if activity.presentFragment(fragment) is False:
        _say(say, tr("Не получилось открыть выбор чата."))
        return False
    _dismiss_player(plugin)
    return True
