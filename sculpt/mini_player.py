# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The mini player: a strip over the tab bar while a tab other than the player is open. The playing song's cover,
title and artist, pause and next, a thin progress line; a tap on the strip brings the player tab back.

Its views are plain Android views inside one FrameLayout added to the player's layout, so Python may hold them. It
belongs to the tab bar (Player.panel_views): a tab covering the player leaves it in place. While shown it reads the
song and its progress twice a second; hidden, it reads nothing."""

from android_utils import OnClickListener, run_on_ui_thread
from java import jclass

from .i18n import tr
from .common import MEDIA_CONTROLLER, PANEL_ACTIVE, _dp
from .music import local_path

HEIGHT = 56.0  # dp, the strip itself
GAP = 6.0  # dp between the strip and the tab bar, and at its sides
COVER = 40.0
TICK_MS = 500
FADE_MS = 160


def room():
    """How much of a tab's screen the strip covers above the tab bar, in px."""
    return _dp(HEIGHT + GAP)


class MiniPlayer:
    def __init__(self, player):
        self.player = player
        self.plugin = player.plugin
        self.root = None
        self.plate = None
        self.cover = None
        self.title = None
        self.artist = None
        self.pause = None
        self.next = None
        self.line = None
        self.line_back = None
        self.listeners = []
        self.runs = []
        self.shown = False
        self.ticking = False
        self.disposed = False
        self.song = None  # (dialog id, message id, path) of the song shown, to know when another one plays
        self.cover_wanted = None  # a file whose cover is being read; the next tick looks again
        self.paused = None
        self.progress = -1.0

    def enabled(self):
        return bool(self.plugin.get_setting("mini_player", True))

    # -- views

    def build(self, context):
        FrameLayout = jclass("android.widget.FrameLayout")
        LinearLayout = jclass("android.widget.LinearLayout")
        TextView = jclass("android.widget.TextView")
        View = jclass("android.view.View")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        Linear = jclass("android.widget.LinearLayout$LayoutParams")
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")

        self.root = FrameLayout(context)
        self.root.setClipToOutline(True)
        self.plate = jclass("android.graphics.drawable.GradientDrawable")()
        self.root.setBackground(self.plate)
        self.root.setVisibility(8)
        self.root.setAlpha(0.0)
        self.root.setContentDescription(tr("Открыть плеер"))
        self.click(self.root, self.open_player)

        row = LinearLayout(context)
        row.setOrientation(0)
        row.setGravity(16)  # center_vertical
        row.setPadding(_dp(8), 0, _dp(4), 0)
        self.root.addView(row, Params(-1, -1))

        self.cover = jclass("org.telegram.ui.Components.BackupImageView")(context)
        row.addView(self.cover, Linear(_dp(COVER), _dp(COVER)))

        texts = LinearLayout(context)
        texts.setOrientation(1)
        texts.setPadding(_dp(10), 0, _dp(6), 0)
        weight = Linear(0, -2)
        weight.weight = 1.0
        row.addView(texts, weight)
        self.title = TextView(context)
        self.title.setTextSize(1, 14.0)
        self.title.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        self.artist = TextView(context)
        self.artist.setTextSize(1, 12.0)
        for view in (self.title, self.artist):
            view.setSingleLine(True)
            view.setEllipsize(TruncateAt.END)
            texts.addView(view, Linear(-1, -2))

        self.pause = self.button(context, row, tr("Пауза"), self.toggle_pause)
        self.next = self.button(context, row, tr("Следующая"), self.play_next)
        self.icon(self.next, ("player_new_next", "pip_next", "msg_seek_forward"))

        # the progress: a hairline along the strip's bottom edge
        self.line_back = View(context)
        self.root.addView(self.line_back, Params(-1, max(1, _dp(2)), 80))  # gravity bottom
        self.line = View(context)
        self.line.setPivotX(0.0)
        self.line.setScaleX(0.0)
        self.root.addView(self.line, Params(-1, max(1, _dp(2)), 80))

        self.player.layout.addOwnView(self.root)
        self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))

    def button(self, context, row, description, action):
        button = jclass("android.widget.ImageView")(context)
        button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        button.setContentDescription(description)
        self.click(button, action)
        size = _dp(44)
        row.addView(button, jclass("android.widget.LinearLayout$LayoutParams")(size, size))
        return button

    def click(self, view, action):
        def pressed(v):
            try:
                action()
            except Exception as e:
                self.plugin.report("mini player", e)
        self.listeners.append(view)
        view.setOnClickListener(OnClickListener(pressed))

    @staticmethod
    def icon(view, names):
        res = view.getContext().getResources()
        package = view.getContext().getPackageName()
        for name in names:
            resource = res.getIdentifier(name, "drawable", package)
            if resource:
                view.setImageResource(resource)
                return

    def colors(self, colors):
        if self.root is None or colors is None:
            return
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        from .library_ui import shaped
        try:
            surface = colors.surfaceContainer
        except Exception:
            surface = ColorUtils.blendARGB(colors.background, colors.tonal, 0.5)
        self.plate.setColor(ColorUtils.setAlphaComponent(surface, 245))
        self.plate.setCornerRadius(float(shaped(_dp(16))))
        self.title.setTextColor(colors.text)
        self.artist.setTextColor(colors.textSecondary)
        Filter = jclass("android.graphics.PorterDuffColorFilter")
        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        for button in (self.pause, self.next):
            button.setColorFilter(Filter(colors.icon, mode))
        self.line_back.setBackgroundColor(ColorUtils.setAlphaComponent(colors.text, 28))
        self.line.setBackgroundColor(colors.accent)
        radius = shaped(_dp(10))
        self.cover.setRoundRadius(int(radius))
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        plate.setColor(ColorUtils.setAlphaComponent(colors.text, 24))
        plate.setCornerRadius(float(radius))
        self.cover.setBackground(plate)

    # -- size and place (Player.measure / Player.place)

    def measure(self, measure, pane):
        if self.root is not None:
            measure(self.root, pane - 2 * _dp(GAP), _dp(HEIGHT))

    def place(self, put, pane_left, panel_top):
        if self.root is not None:
            put(self.root, pane_left + _dp(GAP), panel_top - room())

    # -- shown with every tab but the player

    def tab_changed(self, index):
        self.show(index != PANEL_ACTIVE and self.enabled() and self.message() is not None)

    def show(self, shown):
        if self.root is None or shown == self.shown:
            return
        self.shown = shown
        root = self.root
        root.animate().cancel()
        if shown:
            root.setVisibility(0)
            root.bringToFront()
            self.update(force=True)
            root.setTranslationY(float(_dp(8)))
            root.animate().alpha(1.0).translationY(0.0).setDuration(FADE_MS).start()
            if not self.ticking:
                self.ticking = True
                run_on_ui_thread(self.tick, TICK_MS)
        else:
            from .library_ui import Run
            end = Run(lambda: root.setVisibility(8) if not self.shown else None)
            self.runs = [end]  # held until the fade ends
            root.animate().alpha(0.0).setDuration(FADE_MS).withEndAction(end).start()

    def raise_up(self):
        """A tab's screen was just added to the layout, over the strip: the strip goes back on top."""
        if self.root is not None and self.shown:
            self.root.bringToFront()

    def tick(self):
        if self.disposed or not self.shown:
            self.ticking = False
            return
        try:
            self.update()
        except Exception as e:
            self.ticking = False
            self.plugin.report("mini player", e)
            return
        run_on_ui_thread(self.tick, TICK_MS)

    # -- the song

    @staticmethod
    def controller():
        return jclass(MEDIA_CONTROLLER).getInstance()

    def message(self):
        try:
            return self.controller().getPlayingMessageObject()
        except Exception:
            return None

    def update(self, force=False):
        if self.disposed or self.root is None:
            return
        message = self.message()
        if message is None:
            self.show(False)
            return
        path = local_path(message)
        key = (message.getDialogId(), message.getId(), path)
        if force or key != self.song:
            self.song = key
            self.bind_song(message, path)
        elif self.cover_wanted is not None:
            self.bind_cover(message, self.cover_wanted)
        paused = bool(self.controller().isMessagePaused())
        if force or paused != self.paused:
            self.paused = paused
            self.icon(self.pause, ("player_new_play", "pip_play_large", "msg_play") if paused else
                      ("player_new_pause", "pip_pause_large", "msg_pause"))
            self.pause.setContentDescription(tr("Играть") if paused else tr("Пауза"))
        progress = max(0.0, min(1.0, float(message.audioProgress)))
        if force or abs(progress - self.progress) > 0.001:
            self.progress = progress
            self.line.setScaleX(progress)

    def bind_song(self, message, path):
        music = self.plugin.music
        track = music.by_path.get(path) if path is not None and music is not None else None
        title = (track or {}).get("title") or message.getMusicTitle() or ""
        artist = (track or {}).get("artist") or message.getMusicAuthor() or ""
        self.title.setText(str(title))
        self.artist.setText(str(artist))
        self.artist.setVisibility(0 if str(artist) else 8)
        self.cover.getImageReceiver().clearImage()
        self.cover_wanted = None
        self.bind_cover(message, path)

    def bind_cover(self, message, path):
        size = "%d_%d" % (int(COVER), int(COVER))
        if path is not None:
            covers = self.plugin.music.covers
            known, jpg = covers.cached(path)
            if jpg is not None:
                self.cover.setImage(jpg, size, None)
                self.cover_wanted = None
            elif not known:
                if self.cover_wanted != path:
                    covers.warm([path], first=True)
                self.cover_wanted = path  # read on the covers' thread; a later tick picks it up
            else:
                self.cover_wanted = None  # the file has no cover: the plain tile stays
            return
        self.cover_wanted = None
        try:
            document = message.getDocument()
            thumbs = document.thumbs if document is not None else None
            if thumbs is None or thumbs.isEmpty():
                return
            thumb = jclass("org.telegram.messenger.FileLoader").getClosestPhotoSizeWithSize(thumbs, 90)
            location = jclass("org.telegram.messenger.ImageLocation").getForDocument(thumb, document)
            self.cover.setImage(location, size, None, 0, message)  # the (location, filter, Drawable, int, parent) one
        except Exception as e:
            self.plugin.report("mini player cover", e)

    # -- buttons

    def open_player(self):
        self.player.show_tab(PANEL_ACTIVE)

    def toggle_pause(self):
        message = self.message()
        if message is None:
            return
        controller = self.controller()
        if controller.isMessagePaused():
            controller.playMessage(message)
        else:
            controller.pauseMessage(message)
        self.update()

    def play_next(self):
        self.controller().playNextMessage()
        run_on_ui_thread(self.update, 150)

    def dispose(self):
        self.disposed = True
        self.shown = False
        for view in self.listeners:
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.listeners = []
        self.runs = []
