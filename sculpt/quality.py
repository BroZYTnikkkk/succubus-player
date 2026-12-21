# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The playing song's quality on a small pill: "FLAC 24/96", "MP3 320". Under the cover, in the middle, or in the
cover's corner, or not at all (setting quality_pill). A tap tells the details.

The numbers are exteraGram's own (TrackQuality): the format from the document, then the file probed once it is on
the phone, which comes back later through a callback."""

from java import dynamic_proxy, jclass
from java.lang import Float as JFloat, Integer as JInteger

from .i18n import tr
from .common import add_own_view, _dp, sculpt_method

TRACK_QUALITY = "com.exteragram.messenger.player.TrackQuality"
OFF, UNDER, CORNER = 0, 1, 2
HEIGHT = 24
ANCHOR_START, ANCHOR_CENTER, ANCHOR_END = 0, 1, 2  # sculpt.Words

_loaded = {}


def _words_method(name):
    """sculpt.Words.anchor / resize, or None without the DEX."""
    key = "words_" + name
    if key not in _loaded:
        _loaded[key] = sculpt_method("sculpt.Words", name)
    return _loaded[key]


def _callback_class():
    found = _loaded.get("cls")
    if found is None:
        class Loaded(dynamic_proxy(jclass("org.telegram.messenger.Utilities$Callback"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def run(self, info, *more):
                action = self.action
                self.action = None
                if action is not None:
                    action(info)
        found = _loaded["cls"] = Loaded
    return found


class FileInfo:
    """The quality of a song on the phone, read from the file here: exteraGram's TrackQuality keeps its answers
    by the document's id, and every song from the phone has the id 0, so it told the first song's quality for all."""

    FORMATS = {"audio/flac": "FLAC", "audio/mpeg": "MP3", "audio/mp4a-latm": "AAC", "audio/opus": "Opus",
               "audio/vorbis": "Vorbis", "audio/alac": "ALAC", "audio/x-wav": "WAV", "audio/raw": "WAV"}

    def __init__(self, path):
        self.format = None
        self.bitsPerSample = 0
        self.sampleRate = 0
        self.bitrateKbps = 0
        self.probed = True
        extractor = jclass("android.media.MediaExtractor")()
        try:
            extractor.setDataSource(path)
            for i in range(extractor.getTrackCount()):
                fmt = extractor.getTrackFormat(i)
                mime = str(fmt.getString("mime") or "")
                if not mime.startswith("audio/"):
                    continue
                self.format = self.FORMATS.get(mime, mime.split("/")[-1].upper())
                if fmt.containsKey("sample-rate"):
                    self.sampleRate = int(fmt.getInteger("sample-rate"))
                if fmt.containsKey("bitrate"):
                    self.bitrateKbps = int(fmt.getInteger("bitrate")) // 1000
                if fmt.containsKey("bits-per-sample"):
                    self.bitsPerSample = int(fmt.getInteger("bits-per-sample"))
                if not self.bitrateKbps and fmt.containsKey("durationUs"):
                    seconds = fmt.getLong("durationUs") / 1e6
                    if seconds > 0:
                        import os
                        self.bitrateKbps = int(os.path.getsize(path) * 8 / seconds / 1000)
                break
        finally:
            extractor.release()
        if self.format == "FLAC" and not self.bitsPerSample:
            self.bitsPerSample = _flac_bits(path)
        if self.format not in ("FLAC", "WAV", "ALAC"):
            self.bitsPerSample = 0  # a lossy file has no depth of its own: its bitrate says it

    def formatBitDepth(self):
        return tr("%d бит") % self.bitsPerSample if self.bitsPerSample > 0 else None

    def formatSampleRate(self):
        return tr("%s кГц") % ("%g" % (self.sampleRate / 1000.0)) if self.sampleRate > 0 else None

    def formatBitrate(self):
        return tr("%d кбит/с") % self.bitrateKbps if self.bitrateKbps > 0 else None


def _flac_bits(path):
    """Bits per sample from a FLAC file's STREAMINFO block."""
    try:
        with open(path, "rb") as f:
            head = f.read(42)
        if head[:4] != b"fLaC":
            return 0
        info = head[8:42]
        return (((info[12] & 0x01) << 4) | (info[13] >> 4)) + 1
    except Exception:
        return 0


_file_infos = {}


def short_text(info):
    """"FLAC 24/96", "MP3 320", or the format alone."""
    if info is None:
        return None
    name = str(info.format) if info.format is not None else ""
    bits, rate, kbps = int(info.bitsPerSample), int(info.sampleRate), int(info.bitrateKbps)
    if bits > 0 and rate > 0:
        khz = rate / 1000.0
        return ("%s %d/%s" % (name, bits, ("%g" % khz))).strip()
    if kbps > 0:
        return ("%s %d" % (name, kbps)).strip()
    return name or None


def long_text(info):
    parts = [str(info.format)] if info.format is not None else []
    for method in ("formatBitDepth", "formatSampleRate", "formatBitrate"):
        try:
            value = getattr(info, method)()
            if value is not None:
                parts.append(str(value))
        except Exception:
            pass
    return " · ".join(parts)


class QualityPill:
    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.info = None
        self.message_id = None
        self.view = None
        self.plate = None
        self.pressed = None  # (x, y) of a finger that went down on the pill
        self.corner = None  # whether it was last colored for the cover's corner
        self.faded = False  # the lyrics are open: the pill is out of sight and out of touch
        self._last_colors = None
        self._cu = None

    def where(self):
        if self.player._is_m3e():
            from . import m3e
            return UNDER if m3e.get(self.plugin, "m3e_quality_pill") else OFF
        from .styles import theme_get
        return int(theme_get(self.plugin, "quality_pill", UNDER))

    def cornered(self):
        """In the cover's corner: chosen so, or the player lies down on a screen too low for it over the title."""
        if self.player._is_m3e():
            return False
        where = self.where()
        land = self.player.land if getattr(self.player, "landscape", False) else None
        return where == CORNER or (where == UNDER and land is not None and not land["pill"])

    def build(self, layout):
        view = jclass("android.widget.TextView")(self.player.context)
        view.setTextSize(2, 11.0)
        view.setSingleLine(True)
        view.setGravity(17)
        view.setPadding(_dp(10), 0, _dp(10), 0)
        try:
            view.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        except Exception:
            pass
        self.plate = jclass("android.graphics.drawable.GradientDrawable")()
        self.plate.setCornerRadius(float(_dp(HEIGHT // 2)))
        view.setBackground(self.plate)
        view.setMinWidth(_dp(24))  # with no words its text still has room: new words then need no layout pass
        view.setVisibility(4)
        from android_utils import OnClickListener
        self.listener = OnClickListener(lambda _: self.tapped())
        view.setOnClickListener(self.listener)
        add_own_view(layout, view)
        # A fixed size: new words, made invisible, made visible again lay out the pill alone (Words.resize), not the
        # whole player around it, whose layout is Python's (10+ ms right in a song change). quality.measure sizes it.
        view.setLayoutParams(jclass("android.widget.FrameLayout$LayoutParams")(_dp(220), _dp(HEIGHT)))  # PlayerLayout is a FrameLayout
        self.view = view

    def measure(self, measure):
        if self.view is None:
            return
        spec = jclass("android.view.View$MeasureSpec")
        self.view.measure(spec.makeMeasureSpec(_dp(220), spec.AT_MOST), spec.makeMeasureSpec(_dp(HEIGHT), spec.EXACTLY))

    def place(self, put, cover_left, cover_top, size, title_top, over=None):
        """over: (start, end, centered) of the title it stands over, while the player lies down; the cover is in the
        other half of the screen then, so it goes by the title and not by the cover."""
        if self.view is None:
            return
        width = self.view.getMeasuredWidth()
        corner = self.cornered()
        if corner != self.corner:  # the phone was turned: its colors go with the place
            self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))
        if corner:
            x = cover_left + size - width - _dp(10)
            y = cover_top + size - _dp(HEIGHT) - _dp(10)
        else:
            # right above the title: in the middle of the gap the visualizer's bars could cover it
            x = cover_left + (size - width) / 2
            if over is not None:
                start, end, centered = over
                x = (start + end - width) / 2 if centered else start
            y = title_top - _dp(HEIGHT) - _dp(4)
        put(self.view, int(x), int(y))
        if corner:
            self.pin(ANCHOR_END, cover_left + size - _dp(10))
        elif over is not None and not over[2]:
            self.pin(ANCHOR_START, over[0])
        else:
            self.pin(ANCHOR_CENTER, (over[0] + over[1]) / 2 if over is not None else cover_left + size / 2)

    def pin(self, mode, x):
        """Where the pill stands, for Words.resize: its start, middle or end at x."""
        method = _words_method("anchor")
        if method is not None and self.view is not None:
            method.invoke(None, self.view, JInteger(mode), JFloat(float(x)), JInteger(_dp(220)))

    def resize(self):
        """New words: the pill takes their width where it stands."""
        method = _words_method("resize")
        if method is None:
            self.view.requestLayout()
        else:
            method.invoke(None, self.view)

    def hide(self):
        """Nothing to say: no words and out of sight. INVISIBLE, not GONE: that lays out the whole player."""
        self.view.setText("")
        self.view.setVisibility(4)

    def colors(self, colors):
        if self.view is None or colors is None:
            return
        if self.player._is_m3e():
            self._last_colors = None
            self.corner = False
            try:
                self.player.style.m3e_style_quality_pill(colors)
            except Exception:
                pass
            return
        corner = self.cornered()
        self.corner = corner
        if corner:
            key = (True, 0, 0)
            if self._last_colors == key:
                return
            self._last_colors = key
            if self._cu is None:
                self._cu = jclass("androidx.core.graphics.ColorUtils")
            self.plate.setColor(self._cu.setAlphaComponent(0xFF000000 - 0x100000000, 120))
            self.view.setTextColor(0xFFFFFFFF - 0x100000000)
        else:
            from . import theme_colors
            pill = theme_colors.pill_bg(colors, plugin=self.plugin, area="controls")
            sub = theme_colors.text_secondary(colors, plugin=self.plugin, area="controls")
            key = (False, int(pill), int(sub))
            if self._last_colors == key:
                return
            self._last_colors = key
            if self._cu is None:
                self._cu = jclass("androidx.core.graphics.ColorUtils")
            self.plate.setColor(int(pill))
            self.view.setTextColor(int(sub))

    def update(self):
        """The song changed, or its file was probed: the pill says what is known now."""
        if self.view is None:
            return
        message = jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
        if self.where() == OFF or message is None:
            self.hide()
            return
        identity = (message.getDialogId(), message.getId())
        from .music import local_path
        path = local_path(message)
        if path is not None:
            self.message_id = identity
            info = _file_infos.get(path)
            if info is not None:
                self.show(info)
                return
            from . import words
            if not words.capture_pill(self.plugin, "") and not words.moving(self.player):
                self.hide()

            def read():
                try:
                    found = FileInfo(path)
                    if len(_file_infos) >= 512:
                        _file_infos.pop(next(iter(_file_infos)), None)
                    _file_infos[path] = found
                except Exception as e:
                    from .common import _log
                    _log("quality %s: %s" % (path.rsplit("/", 1)[-1], e))
                    return
                from android_utils import run_on_ui_thread
                run_on_ui_thread(lambda: self.probed(identity, found))

            from .common import run_on_work
            run_on_work(read)
            return
        quality = jclass(TRACK_QUALITY)
        info = quality.get(message)
        if identity != self.message_id:
            self.message_id = identity
            if info is None or not info.probed:
                from android_utils import run_on_ui_thread
                quality.load(message, _callback_class()(lambda probed: run_on_ui_thread(lambda: self.probed(identity, probed))))
        self.show(info)

    def probed(self, identity, info):
        if identity == self.message_id and self.view is not None:
            self.show(info)

    def leaves_for(self, message):
        """Whether the pill is in sight and will not say the same for this song, as far as is known."""
        if self.view is None or self.faded or self.view.getVisibility() != 0:
            return False
        from .music import local_path
        path = local_path(message)
        info = _file_infos.get(path) if path is not None else None
        return info is None or short_text(info) != str(self.view.getText() or "")

    def show(self, info):
        self.info = info
        text = short_text(info)
        from . import words
        if not text:
            if not words.capture_pill(self.plugin, ""):
                old = str(self.view.getText() or "") if self.view.getVisibility() == 0 else ""
                if not words.animate_pill(self.plugin, self.player, self.view, old, "", self.faded):
                    self.hide()
            return
        self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))
        self.view.setContentDescription(tr("Качество: %s") % long_text(info))
        if words.capture_pill(self.plugin, text):
            return
        old = str(self.view.getText() or "") if self.view.getVisibility() == 0 else ""
        if words.animate_pill(self.plugin, self.player, self.view, old, text, self.faded):
            return
        self.view.setText(text)
        self.view.setVisibility(4 if self.faded else 0)
        self.resize()

    def mode(self, progress):
        """Toward the lyrics the pill leaves with the big cover. Gone from sight, it is gone from touch too: an
        invisible pill still took the taps meant for the lyrics' button under it ("save the lyrics in the song")."""
        if self.view is None:
            return
        if not self.cornered() and (getattr(getattr(self.player, "style", None), "pill_in_lyrics", False)
                                    or (getattr(self.player, "landscape", False) and not self.player._is_m3e())):
            # the design keeps the pill over the lyrics' title (SuccubusStyle); lying down the title does not move at
            # all, the lyrics open in the other half (on M3E they take the whole screen)
            progress = 0.0
        self.view.setAlpha(max(0.0, 1.0 - progress))
        faded = progress > 0.5
        if faded != self.faded:
            self.faded = faded
            if str(self.view.getText() or ""):  # a pill with nothing to say stays out of sight
                self.view.setVisibility(4 if faded else 0)

    def touch(self, cover, event):
        """From CoverTouchHook: the cover view lies over the pill and takes its touches first, so a tap on the
        pill is found here. True: the touch is the pill's."""
        action = event.getActionMasked()
        if action != 0 and self.pressed is None:
            return False
        view = self.view
        if view is None or view.getVisibility() != 0 or view.getAlpha() < 0.5:
            self.pressed = None
            return False
        x = float(event.getX()) + cover.getLeft()
        y = float(event.getY()) + cover.getTop()
        if action == 0:
            slack = _dp(6)
            inside = (view.getLeft() - slack <= x <= view.getRight() + slack
                      and view.getTop() - slack <= y <= view.getBottom() + slack)
            self.pressed = (x, y) if inside else None
            return inside
        if self.pressed is None:
            return False
        if action == 1:
            near = abs(x - self.pressed[0]) < _dp(12) and abs(y - self.pressed[1]) < _dp(12)
            self.pressed = None
            if near:
                self.tapped()
            return True
        if action == 3:
            self.pressed = None
        return True

    def tapped(self):
        if self.info is not None:
            self.plugin.bulletin(self.player.sheet, "info", long_text(self.info))

    def dispose(self):
        if self.view is not None:
            self.view.setOnClickListener(None)
        self.view = None
        self.listener = None
