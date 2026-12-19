"""The closed player as a floating button on the chat list, in place of Telegram's bar over the chats (P-166).

The button, its place and its motion are sculpt.Fab in Java; here are its settings, the song's cover, the opening of the
player and the menu of a long press. Settings: "chat_fab" (PLACES, 0: off), "chat_fab_style" (LOOKS), "chat_fab_ring"."""
from android_utils import run_on_ui_thread
from java import jclass
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import MEDIA_CONTROLLER, _java_class, _log, sculpt_method
from .i18n import tr
from .mini_player import SongCover

PLACES = ("Нет", "В углу слева", "Слева от кнопки Telegram", "Под кнопкой Telegram", "Вместо кнопки Telegram")
INSTEAD = 4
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
            self.look_again()

    def settings_changed(self):
        if not self.ready:
            return
        from .library_ui import Run
        get = self.plugin.get_setting
        place = int(get("chat_fab", 0))
        moving = bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled())
        self.runs = (Run(self.plugin.morph.dressed_tap) if moving else None, Run(self.open), Run(self.song_changed), Run(self.menu))
        _call("listen", *self.runs)
        _call("configure", JInteger(place if 0 <= place < len(PLACES) else 0), JInteger(int(get("chat_fab_style", 0))),
              JBoolean(bool(get("chat_fab_ring", True))), self.window())
        self.look_again()

    @staticmethod
    def window():
        activity = jclass(LAUNCH).instance
        return activity.getWindow().getDecorView() if activity is not None else None

    def look_again(self):
        """The bars over the chats go away or come back."""
        refresh = sculpt_method("sculpt.ChatBar", "refresh")
        if refresh is not None:
            refresh.invoke(None, self.window())

    # -- what the button asks for, on the UI thread

    def song_changed(self):
        try:
            self.cover = _call("cover")
            if self.cover is None:
                return
            self.cover.getImageReceiver().clearImage()
            self.cover_wanted = None
            self.bind_song_cover(self.controller().getPlayingMessageObject())
        except Exception as e:
            self.plugin.report("chat fab cover", e)

    def cover_ready(self, path):
        """A cover was read from its file: the button's, if it waits for this one."""
        if self.cover is not None and path == self.cover_wanted:
            self.bind_song_cover(self.controller().getPlayingMessageObject())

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
            button, owner = _call("button"), _call("list")
            if button is None or owner is None:
                return
            controller = self.controller()
            message = controller.getPlayingMessageObject()
            menu = jclass("org.telegram.ui.Components.ItemOptions").makeOptions(owner, button)
            runs = []

            def add(icons, text, action):
                run = Run(lambda: self.act(text, action))
                runs.append(run)
                menu.add(self.icon(button, icons), text, run)

            paused = bool(controller.isMessagePaused())
            if paused:
                add(("msg_round_play_m", "msg_played"), tr("Играть"), lambda: controller.playMessage(message))
            else:
                add(("msg_round_pause_m", "msg_pause"), tr("Пауза"), lambda: controller.pauseMessage(message))
            add(("player_new_next", "msg_arrowright"), tr("Следующая песня"), controller.playNextMessage)
            if int(self.plugin.get_setting("chat_fab", 0)) == INSTEAD:
                add(("msg_edit",), tr("Новое сообщение"), lambda: self.write(owner))
            add(("msg_cancel", "msg_close"), tr("Закрыть песню"), lambda: controller.cleanupPlayer(True, True))
            release_on_dismiss(menu, runs)
            menu.show()
        except Exception as e:
            self.plugin.report("chat fab menu", e)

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
    def icon(view, names):
        for name in names:
            found = view.getResources().getIdentifier(name, "drawable", view.getContext().getPackageName())
            if found:
                return found
        return 0
