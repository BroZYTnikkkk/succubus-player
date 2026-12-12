# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The title of the song a swipe brings in, over its cover.

PlayerCoverView draws the neighbor itself while a finger drags the cover (drawSide: placed a page away, 0.86 of
the size at that distance, full size in the middle). This draws only that song's title over it, moving with it.
The neighbor comes from the sheet's own getNeighborMessage, which NeighborHook teaches the shuffled order.
"""

from java import jclass
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import _dp, sculpt_method

SIDE_SCALE = 0.86  # PlayerCoverView.drawSide
TITLE_SP = 14.0


def shuffled_neighbor(media_fields, direction, new_round=None):
    """The song a swipe brings in when the queue plays mixed: MediaController walks shuffledPlaylist towards index 0
    for the next song (getNextTrackDirection is -1 then), so the next one is a step down and the previous a step up.
    After the last song comes the first one of the next round (NewRound), mixed anew."""
    controller = jclass("org.telegram.messenger.MediaController").getInstance()
    mixed = media_fields.get(controller, "shuffledPlaylist")
    if mixed is None:
        return None
    count = mixed.size()
    number = controller.getPlayingMessageObjectNum()
    if count < 2 or number < 0 or number >= count:
        return None
    index = number - 1 if direction > 0 else number + 1
    if index < 0:
        coming = new_round.first(controller, mixed.get(number)) if new_round is not None else None
        if coming is not None:
            return coming
        index = count - 1
    elif index >= count:
        index = 0
    return mixed.get(index)


class Peeks:
    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.side = 0
        self.key = None
        self.title = ""
        self.shown = ""
        self.shown_width = 0
        self.text = jclass("android.text.TextPaint")(1)  # ANTI_ALIAS_FLAG
        self.text.setTextSize(float(_dp(TITLE_SP)))
        self.text.setTextAlign(jclass("android.graphics.Paint$Align").CENTER)
        self._draw_peek = None
        self._margin_j = JFloat(float(_dp(16)))
        self._gap_j = JFloat(float(_dp(10)))
        self._pad_j = JFloat(float(_dp(8)))

    def dispose(self):
        self.title = ""

    def neighbor_title(self, side):
        """Asked once per swipe and side: the same delegate the cover view asks for that cover."""
        cover = self.player.coverView
        playing = cover.getMessageObject()
        key = (side, None if playing is None else (playing.getDialogId(), playing.getId()))
        if key == self.key:
            return self.title
        self.key = key
        delegate = self.plugin.cover_fields.get(cover, "delegate")
        message = delegate.getNeighbor(side) if delegate is not None and playing is not None else None
        self.title = str(message.getMusicTitle() or "") if message is not None else ""
        self.shown_width = 0
        return self.title

    def draw(self, canvas, colors):
        cover = self.player.coverView
        offset = float(cover.getPageOffset())
        if offset == 0.0 or colors is None:
            return
        side = 1 if offset < 0.0 else -1  # dragging left brings the next song: PlayerCoverView.setDragOffset
        title = self.neighbor_title(side)
        if not title:
            return
        method = self._draw_peek
        if method is None:
            method = self._draw_peek = sculpt_method("sculpt.Backdrop", "drawPeek") or False
        if method:
            method.invoke(
                None, canvas, self.player.sheet, self.player.layout, cover, self.text, title,
                JInteger(int(colors.text)),
                JBoolean.TRUE if getattr(self.player, "landscape", False) else JBoolean.FALSE,
                JBoolean.TRUE if self.player.landing else JBoolean.FALSE,
                self._margin_j, self._gap_j, self._pad_j)
            return
        f = self.plugin.layout_fields
        lay = self.player.layout
        mode = max(0.0, min(1.0, self.plugin.sheet_fields.float(self.player.sheet, "modeProgress")))
        if mode >= 0.99:
            return
        size = f.float(lay, "coverSize")
        page = float(cover.getPageWidth())
        if size <= 0 or page <= 0:
            return
        # where the cover view draws that neighbor: a page away, moved by the finger, shrinking with the distance
        center = f.float(lay, "coverLeft") + size / 2.0 + side * page + offset
        distance = min(1.0, abs(side * page + offset) / page)
        scale = 1.0 + (SIDE_SCALE - 1.0) * distance
        width = size * scale
        top = f.float(lay, "coverTop") + (size - width) / 2.0
        if getattr(self.player, "landscape", False):
            pane_left = float(f.int(lay, "stageLeft"))
            pane_width = float(f.int(lay, "stageWidth"))
        else:
            pane_left = float(f.int(lay, "paneLeft"))
            pane_width = float(f.int(lay, "paneWidth"))
        margin = float(_dp(16))
        room = min(width, pane_width * 0.6) - _dp(8)
        if int(room) != self.shown_width:
            self.shown = str(jclass("android.text.TextUtils").ellipsize(title, self.text, float(room),
                                                                       jclass("android.text.TextUtils$TruncateAt").END))
            self.shown_width = int(room)
        # the cover comes in from off the screen: the title stays whole on it, at the edge it comes from,
        # and follows the cover's middle once that is in view
        half = self.text.measureText(self.shown) / 2.0
        center = max(pane_left + margin + half, min(pane_left + pane_width - margin - half, center))
        away = abs(offset)
        if self.player.landing:
            away = min(away, max(0.0, page - away))  # it becomes the playing song's cover: no title over it there
        alpha = (1.0 - mode) * min(1.0, away / (page * 0.25))
        color = int(colors.text)
        # setARGB: a Python int would pick Paint.setColor(long), which reads it as a packed color with a color space
        self.text.setARGB(int(230 * alpha), (color >> 16) & 255, (color >> 8) & 255, color & 255)
        canvas.drawText(self.shown, center, top - _dp(10) - self.text.descent(), self.text)
        lay.postInvalidateOnAnimation()
