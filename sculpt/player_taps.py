# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""What a tap on the player does: the title opens the song's info, the author and the album open in the library
(or in the Search tab when the library has none of them), the cover does the chosen action, a long press on the
cover opens its menu.

The cover view has no click of its own: a tap that does not move ends its touch with nothing done. Its touches
are read here through a GestureDetector, fed from PlayerCoverView.dispatchTouchEvent (CoverTouchHook), so a swipe
stays a swipe and a tap or a long press is told apart the way Android tells them apart everywhere.
"""

import re
import threading

from android_utils import OnClickListener, run_on_ui_thread
from java import dynamic_proxy, jclass

from .i18n import tr
from .common import MEDIA_CONTROLLER, MODE_LYRICS, PANEL_SEARCH, _dp, _log
from .music import find_group, local_path

COVER_ACTIONS = (tr("Ничего"), tr("Посмотреть обложку"), tr("Открыть текст песни"), tr("Плей/пауза"))
COVER_DEFAULT = 1
GALLERY_FOLDER = "Pictures/Succubus Player"


def cover_action(plugin):
    try:
        value = int(plugin.get_setting("cover_tap", COVER_DEFAULT))
    except (TypeError, ValueError):
        value = COVER_DEFAULT
    return value if 0 <= value < len(COVER_ACTIONS) else COVER_DEFAULT


class Run(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        action, self.action = self.action, None
        if action is not None:
            action()


class Dismissed(dynamic_proxy(jclass("android.content.DialogInterface$OnDismissListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onDismiss(self, dialog):
        action, self.action = self.action, None
        if action is not None:
            action()


class Gestures(dynamic_proxy(jclass("android.view.GestureDetector$OnGestureListener"))):
    def __init__(self, taps):
        super().__init__()
        self.taps = taps

    def onDown(self, event):
        return True

    def onShowPress(self, event):
        pass

    def onSingleTapUp(self, event):
        taps = self.taps
        if taps is not None:
            taps.guarded(taps.cover_tapped)
        return False

    def onScroll(self, first, event, dx, dy):
        return False

    def onLongPress(self, event):
        taps = self.taps
        if taps is not None:
            taps.guarded(taps.cover_pressed)

    def onFling(self, first, event, vx, vy):
        return False


class TextTouch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
    """Where a press on a name went down: on its letters or beside them (the label is as wide as the sheet)."""

    def __init__(self):
        super().__init__()
        self.inside = True

    def onTouch(self, view, event):
        if event.getActionMasked() == 0:  # down
            try:
                self.inside = on_letters(view, float(event.getX()))
            except Exception:
                self.inside = True
        return False  # the press goes on as it would


def on_letters(view, x):
    """Whether x (in the view) is on its text, give or take 12 dp."""
    layout = view.getLayout()
    if layout is None or layout.getLineCount() == 0:
        return True
    left = min(float(layout.getLineLeft(i)) for i in range(layout.getLineCount()))
    right = max(float(layout.getLineRight(i)) for i in range(layout.getLineCount()))
    offset = view.getTotalPaddingLeft() - view.getScrollX()
    slack = _dp(12)
    return left + offset - slack <= x <= right + offset + slack


class Taps:
    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.views = []
        self.gestures = None
        self.detector = None
        self.inside = False

    def guarded(self, action, *args):
        try:
            action(*args)
        except Exception as e:
            self.plugin.report("player taps", e)

    def attach(self):
        player = self.player
        for switcher, action in ((player.titleView, self.song_info), (player.artistView, self.open_artist)):
            for label in (switcher.getTextView(), switcher.getNextTextView()):
                if label is not None:
                    self.listen(label, action)
        self.listen(player.album, self.open_album)
        self.gestures = Gestures(self)
        self.detector = jclass("android.view.GestureDetector")(player.context, self.gestures)

    def listen(self, view, action):
        """A tap on the name's letters opens it; beside them is empty space (BroNik 2026-12-11)."""
        touch = TextTouch()
        view.setOnTouchListener(touch)
        view.setOnClickListener(OnClickListener(lambda _: self.guarded(action) if touch.inside else None))
        self.views.append(view)

    def detach(self):
        for view in self.views:
            try:
                view.setOnClickListener(None)
                view.setOnTouchListener(None)
            except Exception:
                pass
        self.views = []
        if self.gestures is not None:
            self.gestures.taps = None
        self.gestures = None
        self.detector = None

    # -- the cover's touches, from CoverTouchHook

    def cover_touch(self, cover, event):
        """Every touch of the cover view, before it handles it; a touch outside the cover itself is not ours."""
        if self.detector is None:
            return
        action = event.getActionMasked()
        if action == 0:  # down
            player = self.player
            mode = self.plugin.sheet_fields.float(player.sheet, "modeProgress")
            # over a Spotify Canvas video the cover stays big and see-through (CanvasLayoutHook): taps as always
            self.inside = (cover.getCoverRect().contains(event.getX(), event.getY()) and mode < 0.01
                           and not (player.library_visible() or player.queue_visible()))
        if self.inside:
            self.detector.onTouchEvent(event)
        if action in (1, 3):  # up, cancel
            self.inside = False

    def cover_tapped(self):
        if float(self.player.coverView.getPageOffset()) != 0.0:
            return  # the end of a small swipe
        action = cover_action(self.plugin)
        if action == 1:
            self.view_cover()
        elif action == 2:
            self.player.set_mode(MODE_LYRICS)
        elif action == 3:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            playing = controller.getPlayingMessageObject()
            if playing is None:
                return
            if controller.isMessagePaused():
                controller.playMessage(playing)
            else:
                controller.pauseMessage(playing)

    def cover_pressed(self):
        CoverMenu(self).show()

    # -- what plays

    @staticmethod
    def playing():
        return jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()

    @staticmethod
    def file_of(message):
        path = local_path(message)
        if path is not None:
            return path
        try:
            loaded = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount).getPathToMessage(message.messageOwner)
            if loaded is not None and loaded.exists():
                return str(loaded.getAbsolutePath())
        except Exception:
            pass
        return None

    def say(self, text, icon="info"):
        self.plugin.bulletin(self.player.sheet, icon, text)

    # -- the title, the author, the album

    def song_info(self):
        message = self.playing()
        if message is None:
            return
        from .song_info import SongInfo
        fallback = {"title": str(message.getMusicTitle() or ""), "artist": str(message.getMusicAuthor() or ""),
                    "album": str(self.player.album.getText() or ""), "seconds": message.getDuration()}
        SongInfo(self.player, self.file_of(message), local_path(message), fallback).show()

    def open_artist(self):
        message = self.playing()
        if message is None:
            return
        name = str(message.getMusicAuthor() or "").strip()
        if not name:
            self.say(tr("У этой песни не указан исполнитель."))
            return
        if find_group(self.plugin.music, "artists", name) is not None:
            self.player.open_group("artists", name)
        else:
            self.search_online(name)

    def open_album(self):
        album = str(self.player.album.getText() or "").strip()
        if not album:
            return
        if find_group(self.plugin.music, "albums", album) is not None:
            self.player.open_group("albums", album)
            return
        message = self.playing()
        artist = str(message.getMusicAuthor() or "").strip() if message is not None else ""
        self.search_online(("%s %s" % (artist, album)).strip())

    def search_online(self, query):
        """Not in the library: the Search tab looks for it through the services."""
        player = self.player
        player.show_tab(PANEL_SEARCH)
        tab = player.search_tab
        if tab is None or not tab.stack:
            return
        if len(tab.stack) > 1:
            tab.to_root()
        screen = tab.stack[0]
        if getattr(screen, "field", None) is None:
            return
        screen.field.setText(query)
        screen.field.setSelection(len(query))
        screen.search()

    # -- the cover

    def cover_bitmap(self):
        """The playing song's cover at its full size: the file's own picture, else what the cover view shows."""
        message = self.playing()
        try:
            info = jclass(MEDIA_CONTROLLER).getInstance().getAudioInfo()
            if info is not None and info.getCover() is not None:
                return info.getCover()
        except Exception:
            pass
        bitmap = self.player.coverView.getImageReceiver().getBitmap()
        if bitmap is not None:
            return bitmap
        path = local_path(message)
        if path is not None:
            jpg = self.plugin.music.covers.cached(path)[1]
            if jpg is not None:
                return jclass("android.graphics.BitmapFactory").decodeFile(jpg)
        return None

    def view_cover(self):
        bitmap = self.cover_bitmap()
        if bitmap is None:
            self.say(tr("У этой песни нет обложки."))
            return
        message = self.playing()
        name = ""
        if message is not None:
            name = " - ".join(p for p in (str(message.getMusicAuthor() or ""), str(message.getMusicTitle() or "")) if p)
        viewer = CoverViewer(self, bitmap, name)
        viewer.show()
        from .hooks import audio_file
        path = audio_file(message)
        if path is not None:
            threading.Thread(target=lambda: full_cover(path, bitmap.getWidth(), viewer), name="sculpt-full-cover",
                             daemon=True).start()

    def edit_cover(self):
        path = local_path(self.playing())
        if path is None:
            self.say(tr("Обложку можно изменить только у песни с телефона."))
            return
        self.player.edit_tags(path)
        window = getattr(self.player, "tag_window", None)
        screen = window.screen if window is not None else None
        if screen is not None:
            screen.choose_cover()  # the picture is asked for at once; the editor shows it and writes it with "Save"


# -- the full-screen cover ------------------------------------------------------------------------------------

def full_cover(path, shown, viewer):
    """The picture in the song's file at its own size, read while the viewer already shows the client's copy (the
    client cuts every cover to 1280 px, the player to the screen): it takes the viewer's place when it is bigger."""
    try:
        from .common import FULL_COVER_MAX
        from .music import decode_picture
        bitmap = decode_picture(path, FULL_COVER_MAX)
        if bitmap is not None and bitmap.getWidth() > shown:
            run_on_ui_thread(lambda: viewer.sharpen(bitmap))
    except Exception as e:
        _log("full cover: %s" % e)



class TouchListener(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer

    def onTouch(self, view, event):
        viewer = self.viewer
        if viewer is None:
            return False
        try:
            return viewer.touched(event)
        except Exception as e:
            viewer.taps.plugin.report("cover viewer", e)
            return True


class Pinch(dynamic_proxy(jclass("android.view.ScaleGestureDetector$OnScaleGestureListener"))):
    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer

    def onScaleBegin(self, detector):
        return True

    def onScale(self, detector):
        if self.viewer is not None:
            self.viewer.zoom(detector.getScaleFactor(), detector.getFocusX(), detector.getFocusY())
        return True

    def onScaleEnd(self, detector):
        pass


class Pan(dynamic_proxy(jclass("android.view.GestureDetector$OnGestureListener"),
                        jclass("android.view.GestureDetector$OnDoubleTapListener"))):
    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer

    def onDown(self, event):
        return True

    def onShowPress(self, event):
        pass

    def onSingleTapUp(self, event):
        return False

    def onScroll(self, first, event, dx, dy):
        if self.viewer is not None:
            self.viewer.move(-dx, -dy)
        return True

    def onLongPress(self, event):
        pass

    def onFling(self, first, event, vx, vy):
        return False

    def onSingleTapConfirmed(self, event):
        if self.viewer is not None:
            self.viewer.toggle_controls()
        return True

    def onDoubleTap(self, event):
        if self.viewer is not None:
            self.viewer.double_tap(event.getX(), event.getY())
        return True

    def onDoubleTapEvent(self, event):
        return False


class CoverViewer:
    """The cover across the screen: pinch or double tap to zoom, drag to look around, "Save to gallery" under it.
    A single tap hides and shows the buttons; left alone, they fade by themselves (immersive_delay, as over the
    lyrics)."""

    MAX_ZOOM = 6.0

    def guarded(self, action):
        """A tap or a posted Runnable can arrive after release() (the viewer closed first): then it does nothing."""
        taps = self.taps
        if taps is not None:
            taps.guarded(action)

    def __init__(self, taps, bitmap, name):
        self.taps = taps
        self.bitmap = bitmap
        self.name = name
        self.context = taps.player.context
        self.dialog = None
        self.image = None
        self.matrix = jclass("android.graphics.Matrix")()
        self.base = 1.0
        self.scale = 1.0
        self.listeners = []
        self.controls = []
        self.hider = None  # the pending fade of the buttons
        self.pinch = None
        self.pan = None
        self.scaler = None
        self.mover = None

    def show(self):
        context = self.context
        FrameLayout = jclass("android.widget.FrameLayout")
        Frame = jclass("android.widget.FrameLayout$LayoutParams")
        root = FrameLayout(context)
        root.setBackgroundColor(-16777216)
        self.image = jclass("android.widget.ImageView")(context)
        self.image.setScaleType(jclass("android.widget.ImageView$ScaleType").MATRIX)
        self.image.setImageBitmap(self.bitmap)
        root.addView(self.image, Frame(-1, -1))
        self.pinch = Pinch(self)
        self.pan = Pan(self)
        self.scaler = jclass("android.view.ScaleGestureDetector")(context, self.pinch)
        self.mover = jclass("android.view.GestureDetector")(context, self.pan)
        self.mover.setOnDoubleTapListener(self.pan)
        touch = TouchListener(self)
        self.image.setOnTouchListener(touch)
        self.listeners.append((self.image, "touch", touch))

        close = jclass("android.widget.ImageView")(context)
        resources = context.getResources()
        close.setImageResource(resources.getIdentifier("ic_close_white", "drawable", context.getPackageName()))
        close.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        close.setContentDescription(tr("Закрыть"))
        close.setBackground(rounded(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(-16777216, 120), 22))
        self.on_click(close, self.close)
        top = Frame(_dp(44), _dp(44), 8388659)  # top start
        top.setMargins(_dp(12), jclass("org.telegram.messenger.AndroidUtilities").statusBarHeight + _dp(8), 0, 0)
        root.addView(close, top)

        save = jclass("android.widget.TextView")(context)
        save.setText(tr("Сохранить в галерею"))
        save.setTextSize(2, 16.0)
        save.setTextColor(-16777216)
        save.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        save.setGravity(17)
        save.setPadding(_dp(24), 0, _dp(24), 0)
        save.setBackground(rounded(-1, 24))
        self.on_click(save, self.save)
        bottom = Frame(-2, _dp(48), 81)  # bottom center
        bottom.setMargins(0, 0, 0, _dp(36))
        root.addView(save, bottom)
        self.controls = [close, save]

        style = jclass("android.R$style").Theme_Black_NoTitleBar_Fullscreen
        self.dialog = jclass("android.app.Dialog")(context, style)
        self.dialog.setContentView(root)
        self.dialog.setOnDismissListener(Dismissed(self.release))
        self.dialog.show()
        self.image.post(Run(lambda: self.guarded(self.fit)))
        self.hide_later()

    def sharpen(self, bitmap):
        """The file's own bigger picture in place of the shown one, at the same place and zoom on the screen."""
        if self.image is None or bitmap.getWidth() <= self.bitmap.getWidth():
            return
        k = float(bitmap.getWidth()) / self.bitmap.getWidth()
        self.matrix.preScale(1.0 / k, 1.0 / k)
        self.base /= k
        self.scale /= k
        self.bitmap = bitmap
        self.image.setImageBitmap(bitmap)
        self.apply()
        _log("cover viewer: the file's picture, %dx%d" % (bitmap.getWidth(), bitmap.getHeight()))

    def on_click(self, view, action):
        listener = OnClickListener(lambda _: self.guarded(action))
        view.setOnClickListener(listener)
        self.listeners.append((view, "click", listener))

    # -- zoom and pan

    def fit(self):
        if self.image is None:
            return
        width, height = self.image.getWidth(), self.image.getHeight()
        bw, bh = self.bitmap.getWidth(), self.bitmap.getHeight()
        if width <= 0 or height <= 0 or bw <= 0 or bh <= 0:
            return
        self.base = min(float(width) / bw, float(height) / bh)
        self.scale = self.base
        self.matrix.reset()
        self.matrix.postScale(self.base, self.base)
        self.matrix.postTranslate((width - bw * self.base) / 2.0, (height - bh * self.base) / 2.0)
        self.apply()

    def touched(self, event):
        self.scaler.onTouchEvent(event)
        if not self.scaler.isInProgress():
            self.mover.onTouchEvent(event)
        return True

    def zoom(self, factor, x, y):
        target = max(self.base, min(self.base * self.MAX_ZOOM, self.scale * factor))
        factor = target / self.scale
        if abs(factor - 1.0) < 1e-4:
            return
        self.scale = target
        self.matrix.postScale(factor, factor, x, y)
        self.apply()

    def move(self, dx, dy):
        if self.scale <= self.base * 1.001:
            return
        self.matrix.postTranslate(dx, dy)
        self.apply()

    def double_tap(self, x, y):
        if self.scale > self.base * 1.05:
            self.fit()
        else:
            self.zoom(2.5, x, y)

    def apply(self):
        """Keeps the picture on the screen: never a gap at an edge while it is larger than the screen."""
        rect = jclass("android.graphics.RectF")(0.0, 0.0, float(self.bitmap.getWidth()), float(self.bitmap.getHeight()))
        self.matrix.mapRect(rect)
        width, height = float(self.image.getWidth()), float(self.image.getHeight())
        dx = dy = 0.0
        if rect.width() <= width:
            dx = (width - rect.width()) / 2.0 - rect.left
        elif rect.left > 0:
            dx = -rect.left
        elif rect.right < width:
            dx = width - rect.right
        if rect.height() <= height:
            dy = (height - rect.height()) / 2.0 - rect.top
        elif rect.top > 0:
            dy = -rect.top
        elif rect.bottom < height:
            dy = height - rect.bottom
        self.matrix.postTranslate(dx, dy)
        self.image.setImageMatrix(self.matrix)

    def toggle_controls(self):
        shown = any(view.getVisibility() == 0 for view in self.controls)
        if shown:
            self.hide_controls()
            return
        for view in self.controls:
            view.animate().cancel()
            view.setAlpha(0.0)
            view.setVisibility(0)
            view.animate().alpha(1.0).setDuration(130).start()
        self.hide_later()

    def hide_controls(self):
        """The buttons fade, then are gone: an invisible button would still take a tap."""
        if self.image is None:
            return
        for view in self.controls:
            if view.getVisibility() != 0:
                continue
            view.animate().cancel()
            view.animate().alpha(0.0).setDuration(260).withEndAction(Run(lambda v=view: v.setVisibility(8))).start()

    def hide_later(self):
        from .immersive import DELAY, DEFAULT
        if self.image is None:
            return
        if self.hider is not None:
            self.image.removeCallbacks(self.hider)
        try:
            seconds = int(self.taps.player.plugin.get_setting(DELAY, DEFAULT))
        except Exception:
            seconds = DEFAULT
        if seconds <= 0:
            self.hider = None
            return
        self.hider = Run(lambda: self.guarded(self.hide_controls))
        self.image.postDelayed(self.hider, seconds * 1000)

    # -- saving

    def save(self):
        bitmap, name, context = self.bitmap, self.name, self.context

        def work():
            try:
                saved = save_to_gallery(context, bitmap, name)
                text = tr("Обложка сохранена в Галерею: %s") % GALLERY_FOLDER if saved else tr("Не получилось сохранить обложку.")
            except Exception as e:
                _log("save cover: %s" % e)
                text = tr("Не получилось сохранить обложку.")
            run_on_ui_thread(lambda: jclass("android.widget.Toast").makeText(context, text, 0).show())

        threading.Thread(target=work, name="sculpt-save-cover", daemon=True).start()

    def close(self):
        if self.dialog is not None:
            self.dialog.dismiss()

    def release(self):
        for view, kind, listener in self.listeners:
            try:
                if kind == "click":
                    view.setOnClickListener(None)
                else:
                    view.setOnTouchListener(None)
            except Exception:
                pass
            if hasattr(listener, "viewer"):
                listener.viewer = None
        self.listeners = []
        for proxy in (self.pinch, self.pan):
            if proxy is not None:
                proxy.viewer = None
        if self.image is not None and self.hider is not None:
            self.image.removeCallbacks(self.hider)
        self.hider = None
        self.image = None
        self.dialog = None
        self.bitmap = None
        self.controls = []
        self.pinch = None
        self.pan = None
        self.scaler = None
        self.mover = None
        self.taps = None


def rounded(color, radius):
    shape = jclass("android.graphics.drawable.GradientDrawable")()
    shape.setColor(color)
    shape.setCornerRadius(float(_dp(radius)))
    return shape


def save_to_gallery(context, bitmap, name):
    """Into Pictures/Succubus Player through MediaStore: no permission is needed for a picture an app adds."""
    MediaStore = jclass("android.provider.MediaStore")
    values = jclass("android.content.ContentValues")()
    clean = re.sub(r'[\\/:*?"<>|]+', " ", name or "").strip() or tr("Обложка")
    values.put("_display_name", "%s.jpg" % clean[:80])
    values.put("mime_type", "image/jpeg")
    values.put("relative_path", GALLERY_FOLDER)
    resolver = context.getContentResolver()
    uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
    if uri is None:
        return False
    stream = resolver.openOutputStream(uri)
    try:
        return bool(bitmap.compress(jclass("android.graphics.Bitmap$CompressFormat").JPEG, 95, stream))
    finally:
        stream.close()


# -- the long press: what to do with the cover, and what a tap on it does -------------------------------------


class CoverMenu:
    """Two things to do with the cover, then what a tap on it does; "Save" keeps that choice, "Cancel" does not.
    A sheet of the player's own (sculpt/sheets.py), in the colors of the cover."""

    def guarded(self, action):
        """A tap or a posted Runnable can arrive after release() (the viewer closed first): then it does nothing."""
        taps = self.taps
        if taps is not None:
            taps.guarded(action)

    def __init__(self, taps):
        self.taps = taps
        self.context = taps.player.context
        self.sheet = None
        self.chosen = cover_action(taps.plugin)
        self.marks = []
        self.choices = []

    def row(self, column, icon_names, title, action, tint=None, choice=False):
        from .sheets import drawable, pressable, rounded as _rounded, with_alpha
        colors = self.sheet.colors
        context = self.context
        m3e_on = bool(self.sheet.m3e)
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(16), 0, _dp(16), 0)
        icon = jclass("android.widget.ImageView")(context)
        image = drawable(context, icon_names)
        if m3e_on and not choice:
            if image is not None:
                image.setTint(tint if tint is not None else colors.on_secondary_container)
                icon.setImageDrawable(image)
            icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
            icon.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
            icon.setBackground(_rounded(colors.secondary_container, _dp(18)))
            row.addView(icon, Params(_dp(36), _dp(36)))
        else:
            if image is not None:
                image.setTint(tint if tint is not None else (colors.on_primary_container if m3e_on else colors.accent))
                icon.setImageDrawable(image)
            row.addView(icon, Params(_dp(24), _dp(24)))
        name = self.sheet.label(16, colors.text)
        name.setText(title)
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(14 if m3e_on else 16))
        row.addView(name, at)
        row.setContentDescription(title)
        pressable(row, colors.plate, _dp(20 if m3e_on else 14), with_alpha(colors.text, 40))
        self.sheet.click(row, lambda: self.guarded(action))
        at = Params(-1, _dp(56 if (m3e_on and not choice) else 52))
        at.topMargin = _dp(8) if column.getChildCount() else 0
        column.addView(row, at)
        return row

    def show(self):
        from .sheets import Sheet
        self.sheet = Sheet(self.context, self.taps.player, on_close=self.release)
        sheet = self.sheet
        context = self.context
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        sheet.icon(("msg_photos", "msg_gallery", "msg_media"))
        sheet.title(tr("Обложка"))
        column = jclass("android.widget.LinearLayout")(context)
        column.setOrientation(1)
        self.row(column, ("msg_photos", "msg_gallery", "msg_media"), tr("Посмотреть обложку"),
                 lambda: (self.close(), self.taps.view_cover()))
        self.row(column, ("msg_edit", "menu_tag_edit"), tr("Изменить обложку альбома"),
                 lambda: (self.close(), self.taps.edit_cover()))
        head = sheet.label(14, sheet.colors.accent, True)
        head.setText(tr("Нажатие на обложку"))
        head.setPadding(_dp(4), _dp(18), _dp(4), _dp(2))
        column.addView(head, Params(-1, -2))
        for index, title in enumerate(COVER_ACTIONS):
            row = self.row(column, ("msg_text_check", "msg_check"), title, lambda i=index: self.choose(i), choice=True)
            self.marks.append(row.getChildAt(0))
            self.choices.append(row)
        self.paint()
        sheet.view(column, top=16)
        sheet.button(tr("Сохранить"), self.save)
        sheet.button(tr("Отмена"), None, kind="tonal")
        sheet.show()

    def choose(self, index):
        self.chosen = index
        self.paint()

    def paint(self):
        from .sheets import pressable, with_alpha
        colors = self.sheet.colors
        m3e_on = bool(self.sheet.m3e)
        for index, mark in enumerate(self.marks):
            on = index == self.chosen
            mark.setVisibility(0 if on else 4)  # invisible keeps the room
            row = self.choices[index]
            if m3e_on:
                fg = colors.on_primary_container if on else colors.text
                if row.getChildCount() > 1:
                    row.getChildAt(1).setTextColor(fg)
                pressable(row, colors.primary_container if on else colors.plate, _dp(20), with_alpha(fg, 40))
            else:
                pressable(row, with_alpha(colors.accent, 34) if on else colors.plate, _dp(14),
                          with_alpha(colors.text, 40))

    def save(self):
        plugin = self.taps.plugin
        if self.chosen != cover_action(plugin):
            plugin.set_setting("cover_tap", self.chosen)
            self.taps.say(tr("Нажатие на обложку: %s") % COVER_ACTIONS[self.chosen].lower())

    def close(self):
        if self.sheet is not None:
            self.sheet.close()

    def release(self):
        self.marks = []
        self.choices = []
        self.sheet = None
