# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The popup player (P-140): a small card over every app, opened by the button on the mini player, like a picture in
picture. The player closes and the card stays with the song; a tap on its cover brings the player back.

The window, its drawing and its touches are sculpt.Popup (own DEX). Here: the permission to show over other apps,
the cover's picture when the song changes, and the ways in and out."""

from android_utils import run_on_ui_thread
from java import jclass

from .common import MEDIA_CONTROLLER, _log, sculpt_method
from .i18n import tr
from .library_ui import Run
from .mini_player import SongCover

LAUNCH = "org.telegram.ui.LaunchActivity"


class Popup(SongCover):
    cover_dp = 108  # the cover in the largest card: it can be pulled by its edges to another size

    def __init__(self, plugin):
        self.plugin = plugin
        self.cover = None  # the BackupImageView in the card, None while there is no card
        self.cover_wanted = None
        self.runs = ()  # Java calls them: held while the card is there
        self.asked = False  # the system's page of the permission is open: the card comes when it is given
        self.returning = False  # Telegram is on its way to the front to show the player

    @staticmethod
    def context():
        return jclass("org.telegram.messenger.ApplicationLoader").applicationContext

    def allowed(self):
        return bool(jclass("android.provider.Settings").canDrawOverlays(self.context()))

    # -- in

    def open(self, sheet):
        """The button on the mini player: the card comes out and the player closes."""
        if not self.allowed():
            self.ask(sheet)
            return
        if self.show():
            sheet.dismiss()
        else:
            self.plugin.bulletin(sheet, "error", tr("Не удалось показать попап-плеер"))

    def ask(self, sheet):
        from .sheets import confirm
        context = sheet.getContext()
        # since Android 11 the system shows the list of all apps, whatever the intent names
        name = str(context.getApplicationInfo().loadLabel(context.getPackageManager()))

        def go():
            uri = jclass("android.net.Uri").parse("package:" + str(context.getPackageName()))
            intent = jclass("android.content.Intent")("android.settings.action.MANAGE_OVERLAY_PERMISSION", uri)
            self.asked = True
            try:
                jclass(LAUNCH).instance.startActivity(intent)
            except Exception as e:
                self.asked = False
                self.plugin.report("popup permission", e)

        confirm(context, tr("Плеер поверх других приложений"),
                tr("Чтобы попап-плеер был виден за пределами Telegram, найдите %s в списке, который "
                   "откроется, и включите. Это нужно один раз.") % name,
                tr("Открыть настройки"), go, owner=self.plugin.player)

    def show(self):
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        show = sculpt_method("sculpt.Popup", "show")
        if message is None or show is None:
            return False
        context = self.context()
        self.cover = jclass("org.telegram.ui.Components.BackupImageView")(context)
        self.runs = (Run(self.back), Run(self.ended))
        if not show.invoke(None, context, self.cover, *self.runs):
            self.ended()
            return False
        self.song_started()
        return True

    # -- the song

    def song_started(self):
        if self.cover is None:
            return
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        self.cover.getImageReceiver().clearImage()
        self.cover_wanted = None
        self.bind_song_cover(message)

    def cover_ready(self, path):
        """A cover was read from its file: the card's, if it waits for this one."""
        if self.cover is not None and path == self.cover_wanted:
            self.bind_song_cover(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject())

    # -- out

    def ended(self):
        """The card is gone: thrown on the cross, no song any more, or the player is open."""
        self.cover = None
        self.cover_wanted = None
        self.runs = ()

    def hide(self):
        if self.cover is None:
            return
        method = sculpt_method("sculpt.Popup", "hide")
        if method is not None:
            method.invoke(None)
        self.ended()

    def back(self):
        """A tap on the cover: Telegram comes to the front and its player opens on the song."""
        self.ended()
        self.returning = True
        try:
            context = self.context()
            intent = jclass("android.content.Intent")(context, jclass(LAUNCH))
            intent.addFlags(0x10000000)  # FLAG_ACTIVITY_NEW_TASK
            context.startActivity(intent)
        except Exception as e:
            self.plugin.report("popup back", e)
        run_on_ui_thread(self.return_now, 700)  # Telegram was in front already: no onResume comes

    def return_now(self):
        if self.returning and jclass(LAUNCH).instance is not None:
            self.returning = False
            self.plugin.open_from_menu(home=False)

    def resumed(self):
        """LaunchActivity.onResume."""
        if self.returning:
            run_on_ui_thread(self.return_now, 60)
        elif self.asked:
            self.asked = False
            if not self.allowed():
                return
            player = self.plugin.player
            if player is not None:
                self.open(player.sheet)
            else:
                self.show()
            _log("popup: allowed over other apps")
