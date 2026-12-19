"""The closed player as a floating button on the chat list (P-166).

While a song is on, Telegram's bar shows it and there is no button. Closed (the cross or a swipe, or a restart), the song
waits in the button; a tap brings it back paused where it was (resume.py). The button, its place and its motion are
sculpt.Fab in Java; here are its settings, the song's cover, the way back and the menu of a long press. Settings:
"chat_fab" (PLACES, 0: off), "chat_fab_tap" (TAPS), "chat_fab_style" (LOOKS), "chat_fab_ring"; "chat_fab_gone": put away
from its menu, until the next song."""
import time

from android_utils import run_on_ui_thread
from java import jclass
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import MEDIA_CONTROLLER, _java_class, _log, sculpt_method
from .i18n import tr
from .mini_player import SongCover
from .music import local_path

PLACES = ("Нет", "В углу слева", "Слева от кнопки Telegram", "Под кнопкой Telegram", "Вместо кнопки Telegram")
UNDER, INSTEAD = 3, 4
TAPS = ("Открывает плеер", "Возвращает полоску")
WAIT = 2.0  # s for a queue that is read from the phone's storage after a restart
LOOKS = ("Круглая обложка", "Квадратная обложка", "Как кнопка Telegram")
LIST = "org.telegram.ui.DialogsActivity"
BAR = "org.telegram.ui.Components.FragmentContextView"
LAUNCH = "org.telegram.ui.LaunchActivity"


def _call(name, *args):
    method = sculpt_method("sculpt.Fab", name)
    return method.invoke(None, *args) if method is not None else None


class ChatFab(SongCover):
    cover_dp = 56

    def __init__(self, plugin):
        self.plugin = plugin
        self.cover = None  # the BackupImageView of the button that asked last
        self.cover_wanted = None
        self.runs = ()
        self.ready = False
        self.kept = None  # what Java was told last: the song that waits

    def install(self):
        """Once, at the plugin's load, after the hook on the bar."""
        try:
            why = _call("install", _java_class(LIST), _java_class(BAR))
        except Exception as e:
            why = e
        self.ready = why is not None and not str(why)
        if not self.ready:
            _log("chat fab: not here (%s)" % why)
            return
        run_on_ui_thread(self.settings_changed)  # the plugin loads on a thread of its own

    def remove(self):
        self.cover = None
        if self.ready:
            self.ready = False
            _call("uninstall")

    def settings_changed(self):
        if not self.ready:
            return
        from .library_ui import Run
        get = self.plugin.get_setting
        place = int(get("chat_fab", 0))
        moving = bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled())
        self.runs = (Run(self.back), Run(self.plugin.morph.dressed_tap) if moving else None, Run(self.open),
                     Run(self.bind), Run(self.menu))
        _call("listen", *self.runs)
        self.refresh()
        _call("configure", JInteger(place if 0 <= place < len(PLACES) else 0), JInteger(int(get("chat_fab_style", 0))),
              JBoolean(bool(get("chat_fab_ring", True))), self.window())

    @staticmethod
    def window():
        activity = jclass(LAUNCH).instance
        return activity.getWindow().getDecorView() if activity is not None else None

    def on(self):
        return self.ready and int(self.plugin.get_setting("chat_fab", 0)) != 0

    # -- the song that waits

    def closing(self):
        """Before the client stops the music for good: the next button is a new one, also when the last was put away."""
        playing = self.controller().getPlayingMessageObject()
        if playing is not None and playing.isMusic():
            self.put_away(False)

    def queue_changed(self):
        if self.on():
            run_on_ui_thread(self.refresh)

    def put_away(self, away):
        if bool(self.plugin.get_setting("chat_fab_gone", False)) != away:
            self.plugin.set_setting("chat_fab_gone", away)

    def closed(self):
        resume = self.plugin.resume
        return None if resume is None or self.plugin.get_setting("chat_fab_gone", False) else resume.closed_song()

    def refresh(self):
        try:
            if not self.on():
                return
            closed = self.closed()
            if closed is None:
                _call("keep", JBoolean(False), JFloat(0.0), JBoolean(False))
                return
            entry, _, progress = closed
            kept = (entry["key"], entry.get("current"))
            fresh, self.kept = kept != self.kept, kept
            _call("keep", JBoolean(True), JFloat(float(progress)), JBoolean(fresh))
        except Exception as e:
            self.plugin.report("chat fab", e)

    def song(self):
        """(message, file) of the song that waits; its message is not there yet after a restart."""
        closed = self.closed()
        if closed is None:
            return None, None
        entry, message, _ = closed
        current = entry.get("current")
        if message is not None:
            return message, local_path(message)
        if entry["kind"] == "library":
            return None, current
        java = entry.get("java")
        if java is not None:
            message = next((m for m in (java.get(i) for i in range(java.size())) if m.getId() == current), None)
            return message, local_path(message) if message is not None else None
        self.plugin.queues.ensure_java(entry, lambda: run_on_ui_thread(self.paint))
        return None, None

    # -- what the button asks for, on the UI thread

    def bind(self):
        """The cover of the song that waits, into the button that asks."""
        self.cover = _call("cover")
        if self.cover is not None:
            self.cover.getImageReceiver().clearImage()
            self.cover_wanted = None
            self.paint()

    def paint(self):
        try:
            message, path = self.song()
            if self.cover is not None and (message is not None or path is not None):
                self.bind_cover(message, path)
        except Exception as e:
            self.plugin.report("chat fab cover", e)

    def cover_ready(self, path):
        """A cover was read from its file: the button's, if it waits for this one."""
        if self.cover is not None and path == self.cover_wanted:
            self.paint()

    def back(self):
        """A tap: the song comes back paused, with Telegram's bar; the player grows out of the button."""
        if int(self.plugin.get_setting("chat_fab_tap", 0)) == 1:
            self.bring(None)
        else:
            self.bring(self.grow)

    def grow(self):
        if self.controller().getPlayingMessageObject() is not None:
            _call("grow")
        else:
            self.plugin.open_from_menu(False)

    def bring(self, then):
        """The song back, then then(): at once in the run it was closed in, after a moment when its queue is read anew."""
        resume, closed = self.plugin.resume, self.closed()
        until = time.monotonic() + WAIT
        asked = []

        def look():
            playing = self.controller().getPlayingMessageObject() is not None
            if not playing and not asked and not (closed is not None and closed[0].get("loading")):
                asked.append(True)
                resume.bring_closed()
                playing = self.controller().getPlayingMessageObject() is not None
            if not playing and time.monotonic() < until and closed is not None:
                run_on_ui_thread(look, 50)
                return
            if not playing:
                _log("chat fab: no song to bring back")
                self.refresh()
            if then is not None:
                then()

        try:
            look()
        except Exception as e:
            self.plugin.report("chat fab back", e)

    @staticmethod
    def controller():
        return jclass(MEDIA_CONTROLLER).getInstance()

    def open(self):
        """The player, on the tab a tap on Telegram's bar would open."""
        try:
            launcher = jclass("com.exteragram.messenger.player.PlayerLauncher")
            activity = jclass(LAUNCH).instance
            if activity is None or launcher.isShowing():
                return
            self.plugin.morph.arrived("tap")
            launcher.create(activity, None).show()
        except Exception as e:
            self.plugin.report("chat fab open", e)

    def menu(self):
        try:
            from .library_ui import Run, release_on_dismiss
            menu, owner = _call("options"), _call("list")
            if menu is None or owner is None:
                return
            runs = []

            def add(icons, text, action):
                run = Run(lambda: self.act(text, action))
                runs.append(run)
                menu.add(self.icon(icons), text, run)

            add(("msg_round_play_m", "msg_played"), tr("Играть"), lambda: self.bring(self.play))
            if int(self.plugin.get_setting("chat_fab_tap", 0)) == 1:
                add(("msg_openin", "msg_viewreplies"), tr("Открыть плеер"), lambda: self.bring(self.grow))
            else:
                add(("msg_download", "msg_viewreplies"), tr("Вернуть полоску"), lambda: self.bring(None))
            if int(self.plugin.get_setting("chat_fab", 0)) == INSTEAD:
                add(("msg_edit",), tr("Новое сообщение"), lambda: self.write(owner))
            add(("msg_cancel", "msg_close"), tr("Убрать кнопку"), self.dismiss)
            release_on_dismiss(menu, runs)
            menu.show()
        except Exception as e:
            self.plugin.report("chat fab menu", e)

    def play(self):
        controller = self.controller()
        message = controller.getPlayingMessageObject()
        if message is not None and controller.isMessagePaused():
            controller.playMessage(message)

    def dismiss(self):
        self.put_away(True)
        self.refresh()

    def act(self, name, action):
        try:
            action()
        except Exception as e:
            self.plugin.report("chat fab %s" % name, e)

    @staticmethod
    def write(owner):
        method = _java_class(LIST).getDeclaredMethod("openWriteContacts")
        method.setAccessible(True)
        method.invoke(owner)

    @staticmethod
    def icon(names):
        context = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
        for name in names:
            found = context.getResources().getIdentifier(name, "drawable", context.getPackageName())
            if found:
                return found
        return 0
