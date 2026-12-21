# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Smart Canvas and "prefer the original" (P-144): moving and web pictures are compared with the song's own cover.

A Canvas that is the same cover in motion plays in the cover's place: it goes to the cover view as the client's own
animated covers do, and the sheet is told the song has no Canvas, so the background stays the usual one. Another video,
or a doubt, stays behind the player. Apple's animated cover wins over a Canvas alike it. A picture unlike the song's
own cover (animated, or found on the web by the title) does not replace it.

The comparing is in Java (sculpt.Likeness), on a thread of its own; every answer is kept by the video's file name.
"""
import json
import os
import re
import threading
import time
import urllib.request

from base_plugin import MethodHook
from android_utils import run_on_ui_thread
from java import jclass, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import _java_class, _log, run_on_work, sculpt_method
from .lyrics_more import TRACK_QUERY
from .music import local_path
from .storage import cache_dir, data_dir

SMART, OWN_PHONE, OWN_CHAT = "smart_canvas", "own_cover_phone", "own_cover_chat"
MOTION = "com.exteragram.messenger.player.motion."
CURRENT = 1
KEPT = 1500  # answers of each sort
WAY = 2  # raise when sculpt.Likeness judges in another way
BACK, COVER, WAIT = "back", "cover", "wait"
LATER = object()  # the song has its own cover, but it is not on the phone yet

class SmartCanvas:
    def __init__(self, plugin):
        self.plugin = plugin
        self.file = os.path.join(data_dir(), "likeness.json")
        # canvas, motion: video's name -> [cover id, 1 or 0]; art: cover id -> 1 or 0; apple: song key -> its animated cover's name
        self.kept = {"canvas": {}, "motion": {}, "art": {}, "apple": {}}
        self.checked = set()  # kept answers whose cover was looked at again since the start
        self.jobs = set()
        self.taken = {}  # song key -> Canvas path kept from the sheet
        self.putting = False
        self.ours = set()
        self.lock = threading.Lock()
        self.methods = {}
        self.options = self.read_options()
        try:
            with open(self.file, encoding="utf-8") as f:
                saved = json.load(f)
                for name, values in saved.items():
                    # answers of an older comparison are asked for again
                    if name in self.kept and isinstance(values, dict) and (name == "apple" or saved.get("way") == WAY):
                        self.kept[name] = values
        except (OSError, ValueError):
            pass

    # -- hooks

    def install(self):
        plugin = self.plugin
        sheet = plugin.sheet_fields.cls
        number = JInteger.TYPE
        for name in ("applyCanvas", "applySpotifyCanvas"):  # 13.2, 13.1
            try:
                self.apply = sheet.getDeclaredMethod(name, number)
                break
            except Exception:
                continue
        else:
            raise ValueError("no applyCanvas")
        self.apply.setAccessible(True)
        message = _java_class("org.telegram.messenger.MessageObject")
        for name in ("loadMotionCover", "loadArtwork"):
            self.methods[name] = sheet.getDeclaredMethod(name, message)
            self.methods[name].setAccessible(True)
        for name in ("video", "picture", "read"):
            self.methods[name] = sculpt_method("sculpt.Likeness", name)
        load = _java_class(MOTION + "ArtworkRepository").getDeclaredMethod(
            "load", _java_class(TRACK_QUERY), _java_class("java.lang.String"))
        load.setAccessible(True)
        self.methods["load"] = load
        plugin.install(sheet, str(self.apply.getName()), (number,), ApplyHook(self))
        plugin.install(plugin.cover_fields.cls, "setMotionCover", (message, _java_class("java.lang.String")), MotionHook(self))

    def read_options(self):
        from .styles import theme_get
        get = lambda k, d=None: theme_get(self.plugin, k, d)
        return (bool(get(SMART, True)) and int(get("canvas_place", 0)) != 1, bool(get(OWN_PHONE, True)), bool(get(OWN_CHAT, True)))

    def prefers_own(self, message):
        return self.options[1 if local_path(message) is not None else 2]

    # -- the Canvas of the songs around the playing one

    def place(self, message, key, path):
        """Where this song's video goes; WAIT while it is being compared."""
        if not self.options[0] or self.methods.get("video") is None or self.plugin.video_cut():
            return BACK
        moving = self.kept["apple"].get(key)
        if moving is not None and bool(jclass("com.exteragram.messenger.ExteraConfig").getPlayerMotionCovers()) and (
                not self.prefers_own(message) or self.kept["motion"].get(moving, ("", 0))[1]):
            return BACK  # Apple's animated cover has the cover's place
        name = os.path.basename(path)
        answer = self.kept["canvas"].get(name)
        if answer is None or name not in self.checked:
            self.compare("canvas", message, path)
        if answer is None:
            return WAIT if ("canvas", name) in self.jobs else BACK
        return COVER if answer[1] else BACK

    def before_apply(self, sheet):
        f = self.plugin.sheet_fields
        keys, messages, paths = f.get(sheet, "canvasKeys"), f.get(sheet, "canvasMessages"), f.get(sheet, "canvasPaths")
        for role in (CURRENT, 2, 0):
            key, message = keys[role], messages[role]
            if key is None or message is None:
                continue
            key = str(key)
            path = paths.get(key)
            if path is None:
                self.taken.pop(key, None)  # not asked for yet, or the service was switched off
                continue
            path = str(path) or self.taken.get(key)
            if not path:
                continue
            if self.place(message, key, path) == BACK:
                if self.taken.pop(key, None) is not None:
                    paths.put(key, path)
            else:
                self.taken[key] = path
                paths.put(key, "")
        if len(self.taken) > 64:
            here = {str(k) for k in keys if k is not None}
            for key in [k for k in self.taken if k not in here]:
                path = self.taken.pop(key)
                paths.put(key, path)

    def after_apply(self, sheet):
        """The playing song's video in its cover's place, or out of it."""
        f = self.plugin.sheet_fields
        key, message = f.get(sheet, "canvasKeys")[CURRENT], f.get(sheet, "canvasMessages")[CURRENT]
        cover = f.get(sheet, "coverView")
        if cover is None or message is None:
            return
        path = self.taken.get(str(key)) if key is not None else None
        if path is not None and self.place(message, str(key), path) != COVER:
            path = None
        cf = self.plugin.cover_fields
        shown = cf.get(cover, "motionPaths")[cf.int(cover, "current")]
        shown = str(shown) if shown is not None else None
        if path == shown or (shown is not None and shown not in self.ours):
            return  # Apple's is there
        if path is not None:
            if len(self.ours) > 200:
                self.ours.clear()
            self.ours.add(path)
        self.putting = True
        try:
            cover.setMotionCover(message, path)
        finally:
            self.putting = False

    def refresh(self):
        player = self.plugin.player
        if player is not None:
            self.apply.invoke(player.sheet, JInteger(0))

    def motion_allowed(self, cover, message, path):
        """Apple's animated cover came for this song: may it take the cover's place?"""
        name = os.path.basename(path)
        if self.prefers_own(message):
            answer = self.kept["motion"].get(name)
            if answer is None or name not in self.checked:
                self.compare("motion", message, path)
            if answer is None or not answer[1]:
                return False
        player = self.plugin.player
        if player is not None:
            key = self.plugin.sheet_fields.get(player.sheet, "canvasKeys")[CURRENT]
            if key is not None and self.kept["apple"].get(str(key)) != name:
                self.keep("apple", str(key), name)
                if str(key) in self.taken:
                    run_on_ui_thread(self.safe(self.refresh))  # the Canvas alike it goes behind the player
        return True

    def artwork_allowed(self, message):
        """The web's cover for a chat's song that has a small one of its own: only when it is the same picture."""
        if not self.options[2] or self.methods.get("picture") is None:
            return True
        thumb = self.thumb(message)
        if thumb is None:
            return True
        answer = self.kept["art"].get(thumb[0])
        if answer is None:
            self.compare("art", message, thumb[0])
        return bool(answer)

    def cover_loaded(self):
        """The playing song's picture is here: a video that had nothing to be compared with is looked at again."""
        player = self.plugin.player
        if player is None:
            return
        f = self.plugin.sheet_fields
        key = f.get(player.sheet, "canvasKeys")[CURRENT]
        path = f.get(player.sheet, "canvasPaths").get(key) if key is not None else None
        name = os.path.basename(str(path)) if path else None
        if name and self.kept["canvas"].get(name, ("",))[0] == "?":
            self.kept["canvas"].pop(name)
            self.refresh()

    def options_changed(self):
        options = self.read_options()
        if options == self.options:
            return
        self.options = options
        player = self.plugin.player
        if player is None:
            return
        cover = player.coverView
        message = cover.getMessageObject()
        if message is not None:
            self.putting = True
            try:
                cover.setMotionCover(message, None)
            finally:
                self.putting = False
            self.refresh()
            self.methods["loadMotionCover"].invoke(player.sheet, message)
            self.methods["loadArtwork"].invoke(player.sheet, message)
            cover.refreshCover()

    # -- comparing

    def thumb(self, message):
        """(id, file or None) of the cover a Telegram song carries; None when it has none."""
        document = message.getDocument()
        if document is None:
            return None
        loader = jclass("org.telegram.messenger.FileLoader")
        size = loader.getClosestPhotoSizeWithSize(document.thumbs, jint(320))
        if size is None or str(size.getClass().getSimpleName()) not in ("TL_photoSize", "TL_photoSizeProgressive"):
            return None
        file = loader.getInstance(message.currentAccount).getPathToAttach(size, True)
        return "t%d" % int(document.id), (str(file.getAbsolutePath()) if file is not None and file.exists() else None)

    def own_cover(self, message):
        """(id, file) of the song's own cover, None when it has none, LATER when it is not here yet."""
        from .hooks import audio_file
        path = audio_file(message)
        if path is not None:
            covers = self.plugin.music.covers
            covers.ensure(path)
            jpg = covers.cached(path)[1]
            if jpg is not None:
                return os.path.basename(jpg), jpg
        if local_path(message) is not None:
            return None
        thumb = self.thumb(message)
        if thumb is None:
            return None
        return thumb if thumb[1] is not None else LATER

    def shown_cover(self, message):
        """A copy of the picture the cover view shows for this song, else None. On the UI thread."""
        player = self.plugin.player
        if player is None:
            return None
        f, cover = self.plugin.cover_fields, player.coverView
        at = f.int(cover, "current")
        shown = f.get(cover, "messages")[at]
        if shown is None or shown.getId() != message.getId() or shown.getDialogId() != message.getDialogId():
            return None
        bitmap = f.get(cover, "receivers")[at].getBitmap()
        if bitmap is None or bitmap.isRecycled():
            return None
        small = jclass("android.graphics.Bitmap").createScaledBitmap(bitmap, jint(160), jint(160), True)
        return small.copy(small.getConfig(), False) if small.hashCode() == bitmap.hashCode() else small

    def compare(self, sort, message, path):
        job = (sort, os.path.basename(path))
        if job in self.jobs:
            return
        self.jobs.add(job)
        shown = self.shown_cover(message) if sort == "canvas" else None
        query = jclass(TRACK_QUERY).forMessage(message) if sort == "art" else None

        def work():
            answer = None
            try:
                jclass("android.os.Process").setThreadPriority(jint(10))
                with self.lock:
                    answer = self.art(message, query) if sort == "art" else self.moving(sort, message, path, shown)
            except Exception as e:
                _log("likeness %s %s: %s" % (sort, job[1][:12], e))
            run_on_ui_thread(self.safe(lambda: self.done(job, message, answer)))

        threading.Thread(target=work, name="sculptLike", daemon=True).start()

    def moving(self, sort, message, path, shown):
        """[cover id, 1 or 0], or None when there is nothing to compare."""
        own = self.own_cover(message)
        for _ in range(3):
            if own is not LATER:
                break
            time.sleep(1.0)
            own = self.own_cover(message)
        if own is LATER or (own is None and sort == "canvas" and shown is None):
            return None
        if own is None and sort == "motion":
            return ["", 1]  # nothing of its own to keep
        name = os.path.basename(path)
        kept = self.kept[sort].get(name)
        cover_id = own[0] if own is not None else "shown"
        if kept is not None and kept[0] == cover_id:
            return kept
        picture = self.methods["read"].invoke(None, own[1]) if own is not None else shown
        if picture is None:
            return None
        began = time.monotonic()
        said = str(self.methods["video"].invoke(None, path, picture, JBoolean(sort == "canvas")))
        _log("likeness: %s of %s: %s (%.0f ms)" % (sort, message.getMusicTitle(), said or "no frames",
                                                  (time.monotonic() - began) * 1000))
        return [cover_id, int(said[0])] if said else None

    def art(self, message, query):
        """1 or 0: is the web's cover the one the song came with?"""
        own = self.thumb(message)
        for _ in range(3):
            if own is None or own[1] is not None:
                break
            time.sleep(1.0)
            own = self.thumb(message)
        if own is None or own[1] is None or query is None:
            return None
        url = self.methods["load"].invoke(None, query, query.key())
        if url is None:
            return None
        small = re.sub(r"/\d+x\d+(\w*\.\w+)$", r"/200x200\1", str(url))
        file = os.path.join(cache_dir(), "likeness.jpg")
        with urllib.request.urlopen(urllib.request.Request(small, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r:
            data = r.read(2000000)
        with open(file, "wb") as f:
            f.write(data)
        a, b = self.methods["read"].invoke(None, own[1]), self.methods["read"].invoke(None, file)
        os.remove(file)
        if a is None or b is None:
            return None
        said = str(self.methods["picture"].invoke(None, a, b))
        _log("likeness: the web's cover of %s: %s" % (message.getMusicTitle(), said))
        return int(said[0])

    def done(self, job, message, answer):
        self.jobs.discard(job)
        sort, name = job
        if answer is None:
            if sort == "canvas":
                self.kept["canvas"].setdefault(name, ["?", 0])  # behind the player this time; asked again after a restart
                self.checked.add(name)
                self.refresh()
            return
        before = self.kept[sort].get(name)
        self.checked.add(name)
        if before != answer:
            self.keep(sort, name, answer)
        player = self.plugin.player
        if player is None or before == answer:
            return
        if sort == "canvas":
            self.refresh()
            return
        playing = player.coverView.getMessageObject()
        if playing is None or playing.getId() != message.getId() or playing.getDialogId() != message.getDialogId():
            return
        if sort == "motion" and answer[1]:
            self.methods["loadMotionCover"].invoke(player.sheet, message)
        elif sort == "art" and answer:
            self.methods["loadArtwork"].invoke(player.sheet, message)
            player.coverView.refreshCover()

    def keep(self, sort, name, value):
        values = self.kept[sort]
        values.pop(name, None)
        values[name] = value
        while len(values) > KEPT:
            values.pop(next(iter(values)))
        text = json.dumps({"way": WAY, **{s: {k: v for k, v in d.items() if not (isinstance(v, list) and v[0] == "?")}
                                         for s, d in self.kept.items()}}, ensure_ascii=False)

        def write():
            try:
                with open(self.file + ".tmp", "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(self.file + ".tmp", self.file)
            except OSError as e:
                _log("likeness: not saved: %s" % e)

        run_on_work(write)

    def safe(self, action):
        def run():
            try:
                action()
            except Exception as e:
                self.plugin.report("smart_canvas", e)
        return run


class ApplyHook(MethodHook):
    """MusicPlayerSheet.applyCanvas: each song's video has just been given its place behind the player."""

    def __init__(self, smart):
        super().__init__()
        self.smart = smart

    def before_hooked_method(self, param):
        try:
            self.smart.before_apply(param.thisObject)
        except Exception as e:
            self.smart.plugin.report("smart_canvas", e)

    def after_hooked_method(self, param):
        try:
            self.smart.after_apply(param.thisObject)
        except Exception as e:
            self.smart.plugin.report("smart_canvas", e)


class MotionHook(MethodHook):
    """PlayerCoverView.setMotionCover: Apple's animated cover, or the Canvas put there by SmartCanvas."""

    def __init__(self, smart):
        super().__init__()
        self.smart = smart

    def before_hooked_method(self, param):
        smart = self.smart
        if smart.putting:
            return
        try:
            message, path = param.args[0], param.args[1]
            if message is None:
                return
            if path is None:
                run_on_ui_thread(smart.safe(smart.refresh))  # animated covers switched off: ours stays
            elif not smart.motion_allowed(param.thisObject, message, str(path)):
                param.setResult(None)
        except Exception as e:
            smart.plugin.report("smart_canvas", e)
