# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""A song heard without the queue (BroNik 2026-12-16): a card in the middle of the screen with the cover, the names,
a seek line and the times. It plays through its own MediaPlayer, so the client's player, its playlist and our queues
stay as they are; the song that was playing pauses for it and goes on once the card closes."""

import os

from java import dynamic_proxy, jclass

from .common import MEDIA_CONTROLLER, _dp, _log, on_ui, run_on_work
from .i18n import tr
from .sheets import Sheet, drawable, pressable, rounded, with_alpha

TICK_MS = 200
SKIP_MS = 10000
COVER_DP = 232

PLAY_ICONS = ("pip_play_large", "msg_play", "msg_round_play_m", "player_new_play", "player_play", "ic_play")
PAUSE_ICONS = ("pip_pause_large", "msg_pause", "msg_round_pause_m", "player_new_pause", "player_pause", "ic_pause")


def clock(ms):
    seconds = max(0, int(ms) // 1000)
    if seconds >= 3600:
        return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)
    return "%d:%02d" % (seconds // 60, seconds % 60)


def can_preview(path):
    return bool(path) and not str(path).startswith("tg:") and os.path.isfile(path)


_Seek = None


def _seek_listener():
    global _Seek
    if _Seek is None:
        class Seek(dynamic_proxy(jclass("android.widget.SeekBar$OnSeekBarChangeListener"))):
            def __init__(self, owner):
                super().__init__()
                self.owner = owner

            def onProgressChanged(self, bar, progress, from_user, *more):
                if self.owner is not None and from_user:
                    self.owner.dragged(int(progress))

            def onStartTrackingTouch(self, bar, *more):
                if self.owner is not None:
                    self.owner.dragging = True

            def onStopTrackingTouch(self, bar, *more):
                if self.owner is not None:
                    self.owner.dropped(int(bar.getProgress()))
        _Seek = Seek
    return _Seek


class Preview:
    def __init__(self, player, path, title, artist, play_next=None):
        self.play_next = play_next  # puts the song after the current one: offered under the controls
        self.player = player
        self.plugin = player.plugin
        self.path = path
        self.title = title or os.path.splitext(os.path.basename(path))[0]
        self.artist = artist or ""
        self.media = None
        self.length = 0
        self.dragging = False
        self.closed = False
        self.ended = False
        self.held = None  # the client's song paused for this one
        self.sheet = None
        self.seek = self.now = self.total = self.button = self.icon = self.cover = None
        self.listener = None

    # -- the card

    def show(self):
        context = self.player.context
        sheet = Sheet(context, self.player, center=True, on_close=self.gone)
        self.sheet = sheet
        colors = sheet.colors
        LinearLayout = jclass("android.widget.LinearLayout")

        head = sheet.label(12, colors.gray, bold=True, center=True)
        head.setText(tr("Предпросмотр"))
        head.setAllCaps(True)
        head.setLetterSpacing(0.12)
        sheet.column.addView(head, sheet.params(-1, -2))

        self.cover = jclass("android.widget.ImageView")(context)
        self.cover.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_CROP)
        if sheet.m3e:
            self.cover.setBackground(rounded(colors.plate, _dp(24)))
            self.cover.setClipToOutline(True)
            self.cover.setElevation(float(_dp(6)))
        else:
            self.cover.setBackground(rounded(with_alpha(colors.text, 20), _dp(22)))
            self.cover.setClipToOutline(True)
            self.cover.setElevation(float(_dp(10)))
        note = drawable(context, ("msg_filled_data_music", "files_music", "msg_round_play_m"))
        if note is not None:
            note.setTint(colors.gray if sheet.m3e else with_alpha(colors.text, 90))
            self.cover.setImageDrawable(note)
            self.cover.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        at = sheet.params(_dp(COVER_DP), _dp(COVER_DP), top=14)
        at.bottomMargin = _dp(4)
        sheet.column.addView(self.cover, at)

        name = sheet.label(20, colors.text, bold=True, center=True)
        name.setText(self.title)
        name.setSingleLine(True)
        name.setEllipsize(jclass("android.text.TextUtils$TruncateAt").MARQUEE)
        name.setMarqueeRepeatLimit(-1)
        name.setSelected(True)
        sheet.column.addView(name, sheet.params(-1, -2, top=18))
        if self.artist:
            who = sheet.label(15, colors.soft, center=True)
            who.setText(self.artist)
            who.setSingleLine(True)
            who.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
            sheet.column.addView(who, sheet.params(-1, -2, top=3))

        States = jclass("android.content.res.ColorStateList")
        self.seek = jclass("android.widget.SeekBar")(context)
        self.seek.setMax(1000)
        self.seek.setProgressTintList(States.valueOf(colors.accent))
        self.seek.setThumbTintList(States.valueOf(colors.accent))
        self.seek.setProgressBackgroundTintList(
            States.valueOf(colors.surface_highest if sheet.m3e else with_alpha(colors.text, 70))
        )
        self.seek.setPadding(_dp(6), _dp(8), _dp(6), _dp(8))
        self.listener = _seek_listener()(self)
        self.seek.setOnSeekBarChangeListener(self.listener)
        sheet.column.addView(self.seek, sheet.params(-1, -2, top=14))

        times = LinearLayout(context)
        times.setOrientation(0)
        times.setPadding(_dp(6), 0, _dp(6), 0)
        self.now = sheet.label(12, colors.gray)
        self.now.setText("0:00")
        self.total = sheet.label(12, colors.gray)
        self.total.setGravity(5)
        self.total.setText("–:––")
        times.addView(self.now, LinearLayout.LayoutParams(0, -2, 1.0))
        times.addView(self.total, LinearLayout.LayoutParams(0, -2, 1.0))
        sheet.column.addView(times, sheet.params(-1, -2))

        FrameLayout = jclass("android.widget.FrameLayout")
        controls = LinearLayout(context)
        controls.setOrientation(0)
        controls.setGravity(17)
        self.button = FrameLayout(context)
        if sheet.m3e:
            pressable(self.button, colors.primary_container, _dp(20), with_alpha(colors.on_primary_container, 50), shine=False)
        else:
            pressable(self.button, colors.accent, _dp(32), with_alpha(colors.on_accent, 60), shine=True)
        self.icon = jclass("android.widget.ImageView")(context)
        self.icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        self.button.addView(self.icon, FrameLayout.LayoutParams(-1, -1))
        self.button.setContentDescription(tr("Пауза"))
        sheet.click(self.button, self.toggle)
        controls.addView(self.skip_button(True), LinearLayout.LayoutParams(_dp(52), _dp(52)))
        at = LinearLayout.LayoutParams(_dp(64), _dp(64))
        at.leftMargin = at.rightMargin = _dp(22)
        controls.addView(self.button, at)
        controls.addView(self.skip_button(False), LinearLayout.LayoutParams(_dp(52), _dp(52)))
        at = sheet.params(-2, -2, top=10)
        at.bottomMargin = _dp(6 if self.play_next is not None else 12)
        sheet.column.addView(controls, at)
        self.paint_button(True)
        if self.play_next is not None:
            if sheet.m3e:
                later = sheet.label(14, colors.on_secondary_container, bold=True, center=True)
                later.setText(tr("Играть следующей"))
                later.setPadding(_dp(20), _dp(10), _dp(20), _dp(10))
                pressable(later, colors.secondary_container, _dp(22), with_alpha(colors.on_secondary_container, 45))
            else:
                later = sheet.label(14, colors.text, bold=True, center=True)
                later.setText(tr("Играть следующей"))
                later.setPadding(_dp(18), _dp(9), _dp(18), _dp(9))
                pressable(later, colors.plate, _dp(18), with_alpha(colors.text, 40))
            sheet.click(later, self.queue_it)
            at = sheet.params(-2, -2, top=8)
            at.bottomMargin = _dp(10)
            sheet.column.addView(later, at)

        self.hold_client()
        sheet.show()
        self.load_cover()
        self.start()
        return self

    def skip_button(self, back):
        from .icons import drawn
        context = self.sheet.context
        colors = self.sheet.colors
        FrameLayout = jclass("android.widget.FrameLayout")
        box = FrameLayout(context)
        if self.sheet.m3e:
            fg = colors.on_secondary_container
            pressable(box, colors.secondary_container, _dp(26), with_alpha(fg, 45))
        else:
            fg = colors.text
            pressable(box, 0, _dp(26), with_alpha(colors.text, 40))
        mark = drawn("sculpt_back10" if back else "sculpt_ahead10")
        if mark is not None:
            mark.setTint(fg)
            image = jclass("android.widget.ImageView")(context)
            image.setImageDrawable(mark)
            image.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
            box.addView(image, FrameLayout.LayoutParams(_dp(30), _dp(30), 17))
        ten = self.sheet.label(9, fg, bold=True, center=True)
        ten.setText("10")
        box.addView(ten, FrameLayout.LayoutParams(-1, -1, 17))
        box.setContentDescription(tr("Назад на 10 секунд") if back else tr("Вперёд на 10 секунд"))
        self.sheet.click(box, lambda: self.skip(-SKIP_MS if back else SKIP_MS))
        return box

    def skip(self, by):
        media = self.media
        if media is None:
            return
        at = max(0, min(self.length - 500, int(media.getCurrentPosition()) + by))
        media.seekTo(at)
        self.seek.setProgress(at)
        self.now.setText(clock(at))
        if self.ended and at < self.length - 400:
            self.ended = False
            media.start()
            self.paint_button(True)

    def queue_it(self):
        action = self.play_next
        self.close()
        try:
            action()
        except Exception as e:
            self.plugin.report("preview next", e)

    def paint_button(self, playing):
        icon = drawable(self.sheet.context, PAUSE_ICONS if playing else PLAY_ICONS)
        colors = self.sheet.colors
        if self.sheet.m3e:
            pressable(self.button, colors.primary_container, _dp(20 if playing else 32),
                      with_alpha(colors.on_primary_container, 50), shine=False)
        if icon is not None:
            icon.setTint(colors.on_primary_container if self.sheet.m3e else colors.on_accent)
            self.icon.setImageDrawable(icon)
        self.button.setContentDescription(tr("Пауза") if playing else tr("Играть"))

    def load_cover(self):
        covers = getattr(getattr(self.plugin, "music", None), "covers", None)
        path = self.path

        def work():
            bitmap = None
            Factory = jclass("android.graphics.BitmapFactory")
            try:
                if covers is not None:
                    covers.ensure(path)
                    _known, jpg = covers.cached(path)
                    if jpg:
                        bitmap = Factory.decodeFile(jpg)
                if bitmap is None:
                    from .tag_ui import embedded_picture
                    data = embedded_picture(path)
                    if data is not None and len(data):
                        bitmap = Factory.decodeByteArray(data, 0, len(data))
            except Exception as e:
                _log("preview cover: %s" % e)
            if bitmap is None:
                return

            def put():
                if self.closed:
                    return
                self.cover.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_CROP)
                self.cover.setImageBitmap(bitmap)
                self.cover.setAlpha(0.0)
                self.cover.animate().alpha(1.0).setDuration(220).start()
            on_ui(put)
        run_on_work(work)

    # -- the sound

    def hold_client(self):
        """The client's song pauses while this one plays."""
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            message = controller.getPlayingMessageObject()
            if message is not None and not controller.isMessagePaused():
                controller.pauseMessage(message)
                self.held = message
        except Exception as e:
            _log("preview hold: %s" % e)

    def start(self):
        path = self.path

        def work():
            media = jclass("android.media.MediaPlayer")()
            try:
                Attributes = jclass("android.media.AudioAttributes$Builder")
                media.setAudioAttributes(Attributes().setUsage(1).setContentType(2).build())  # MEDIA, MUSIC
                media.setDataSource(path)
                media.prepare()
            except Exception as e:
                media.release()
                self.plugin.report("preview", e)
                on_ui(self.close)
                return

            def go():
                if self.closed:
                    media.release()
                    return
                self.media = media
                self.length = max(1, int(media.getDuration()))
                self.seek.setMax(self.length)
                self.total.setText(clock(self.length))
                media.start()
                self.tick()
            on_ui(go)
        run_on_work(work)

    def tick(self):
        media = self.media
        if self.closed or media is None:
            return
        try:
            at = int(media.getCurrentPosition())
            playing = bool(media.isPlaying())
            if not playing and not self.ended and at >= self.length - 400:
                self.ended = True
                at = self.length
                self.paint_button(False)
            if not self.dragging:
                self.seek.setProgress(at, True)
                self.now.setText(clock(at))
        except Exception as e:
            _log("preview tick: %s" % e)
            return
        from android_utils import run_on_ui_thread
        run_on_ui_thread(self.tick, TICK_MS)

    def toggle(self):
        media = self.media
        if media is None:
            return
        if media.isPlaying():
            media.pause()
            self.paint_button(False)
            return
        if self.ended:
            media.seekTo(0)
            self.ended = False
        media.start()
        self.paint_button(True)

    def dragged(self, at):
        self.now.setText(clock(at))

    def dropped(self, at):
        self.dragging = False
        media = self.media
        if media is None:
            return
        media.seekTo(int(at))
        if self.ended and at < self.length - 400:
            self.ended = False
            media.start()
            self.paint_button(True)

    def close(self):
        if self.sheet is not None:
            self.sheet.close()

    def gone(self):
        """The card has closed (a tap around it, back): the sound stops, the client's song goes on."""
        self.closed = True
        media, self.media = self.media, None
        if media is not None:
            try:
                media.stop()
            except Exception:
                pass
            media.release()
        if self.seek is not None:
            self.seek.setOnSeekBarChangeListener(None)
        if self.listener is not None:
            self.listener.owner = None
        held, self.held = self.held, None
        if held is not None:
            try:
                controller = jclass(MEDIA_CONTROLLER).getInstance()
                now = controller.getPlayingMessageObject()
                if now is not None and now.equals(held) and controller.isMessagePaused():
                    controller.playMessage(held)
            except Exception as e:
                _log("preview resume: %s" % e)


def open_preview(player, path, title=None, artist=None, play_next=None):
    if not can_preview(path):
        player.plugin.bulletin(player.sheet, "info", tr("Предпросмотр есть только у песен с телефона."))
        return
    from android_utils import run_on_ui_thread
    # a beat after the menu has gone: the blur behind the card is taken from the screen as it is when it opens
    run_on_ui_thread(lambda: Preview(player, path, title, artist, play_next).show(), 220)
