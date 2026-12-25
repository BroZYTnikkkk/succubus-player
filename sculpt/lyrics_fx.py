# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The lyrics screen: lines blurred by their distance from the current one, their alignment, and the cover growing
into a blurred backdrop behind them. The work done every frame is in the DEX (sculpt.LyricsFx); here it is only
decided when something changed."""

import threading
import time

from android_utils import OnClickListener, run_on_ui_thread
from java import jclass
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from . import m3e, tags
from .common import MEDIA_CONTROLLER, Fields, _dp, _log, sculpt_method
from .i18n import tr
from .music import local_path

LYRICS_VIEW = "com.exteragram.messenger.player.ui.LyricsView"
STATE_READY = 3  # LyricsView.STATE_READY
FROM_FILE = 0  # Lyrics.source: read from the song's own tags
SCRIM = 0.36  # how dark the backdrop gets, so words read on a light cover
ALIGN_LABELS = (tr("Слева"), tr("По центру"), tr("Справа"))


class LyricsEffects:
    def __init__(self, plugin, player):
        self.plugin = plugin
        self.player = player
        self.fields = Fields(LYRICS_VIEW)
        self.lyrics_fields = Fields("com.exteragram.messenger.player.lyrics.Lyrics")
        self.last = None
        self.cover_key = None
        self.backdrop = None
        self.density = float(player.context.getResources().getDisplayMetrics().density)
        self.clock = jclass("android.os.SystemClock")
        self.save_button = None
        self.pane_tried = 0  # hashCode of the lyrics the pane was last offered from position()
        self.full = None  # the corner button that opens LyricFy's full-screen viewer
        self._m3e_state = None
        self._m3e_cuts = None
        self._missing_fields = set()

    def view(self):
        try:
            return self.plugin.sheet_fields.get(self.player.sheet, "lyricsView")
        except Exception:
            return None

    # -- guarded reflection helpers (13.1.1 / 13.2.2 safe)

    def _field_get(self, view, name, default=None):
        if view is None or name in self._missing_fields:
            return default
        try:
            return self.fields.get(view, name)
        except Exception:
            self._missing_fields.add(name)
            return default

    def _field_int(self, view, name, default=-1):
        if view is None or name in self._missing_fields:
            return default
        try:
            return self.fields.int(view, name)
        except Exception:
            self._missing_fields.add(name)
            return default

    def _field_long(self, view, name, default=0):
        if view is None or name in self._missing_fields:
            return default
        try:
            return int(self.fields.field(name).getLong(view))
        except Exception:
            self._missing_fields.add(name)
            return default

    def _lyrics_bool(self, lyrics, name, default=False):
        if lyrics is None:
            return default
        key = "lyrics:" + name
        if key in self._missing_fields:
            return default
        try:
            return bool(self.lyrics_fields.bool(lyrics, name))
        except Exception:
            self._missing_fields.add(key)
            return default

    def _secondary_color(self, view):
        color = self._field_int(view, "secondaryColor", 0)
        if color != 0:
            return color
        color = self._field_int(view, "textColor", 0)
        return color if color != 0 else -1

    # -- M3 Expressive lyrics sync

    def sync_m3e(self, view=None, colors=None, force=False):
        """Pushes M3E progressive focus/blur, typography, and color options to sculpt.LyricsFx.

        Zero impact on non-M3E themes or LyricFy's Pane: when M3E is inactive, options are cleared once."""
        active = m3e.has(self.plugin, "lines")
        power = getattr(self.plugin, "power", None)
        cut_blur = bool(getattr(power, "cut_blur", False))
        cut_motion = bool(getattr(power, "cut_motion", False))
        cuts = (cut_blur, cut_motion)
        if force or cuts != self._m3e_cuts:
            set_cuts = sculpt_method("sculpt.LyricsFx", "setM3ePowerCuts")
            if set_cuts is not None:
                try:
                    set_cuts.invoke(None, JBoolean(cut_blur), JBoolean(cut_motion))
                    self._m3e_cuts = cuts
                except Exception as e:
                    _log("lyrics m3e cuts: %s" % e)

        if active:
            c = m3e.cfg(self.plugin)
            if colors is None:
                try:
                    colors = self.plugin.sheet_fields.get(self.player.sheet, "colors")
                except Exception:
                    colors = None
            pal = m3e.tonal_palette(colors, area="controls") if colors is not None else None
            primary = int(pal["primary"]) if pal is not None else 0
            on_surface = int(pal["on_surface"]) if pal is not None else 0
            on_surface_var = int(pal["on_surface_var"]) if pal is not None else 0
            state = (
                True,
                bool(c["m3e_lyrics_blur"]),
                bool(c["m3e_lyrics_sweep"]),
                int(c["m3e_lyrics_align"]) == m3e.ALIGN_CENTER,
                float(c["m3e_lyrics_size"]),
                primary,
                on_surface,
                on_surface_var,
            )
        else:
            state = (False, False, False, False, 22.0, 0, 0, 0)

        was_active = self._m3e_state[0] if self._m3e_state is not None else False
        changed = force or state != self._m3e_state
        if not changed:
            return active

        set_end = sculpt_method("sculpt.LyricsFx", "setM3eEnd")
        if set_end is not None:
            set_end.invoke(None, JBoolean(bool(active) and self._align_mode() == 2))
        setter = sculpt_method("sculpt.LyricsFx", "setM3eOptions")
        if setter is not None:
            try:
                setter.invoke(
                    None,
                    JBoolean(state[0]),
                    JBoolean(state[1]),
                    JBoolean(state[2]),
                    JBoolean(state[3]),
                    JFloat(state[4]),
                    JInteger(state[5]),
                    JInteger(state[6]),
                    JInteger(state[7]),
                )
                self._m3e_state = state
            except Exception as e:
                _log("lyrics m3e options: %s" % e)
                return active
        else:
            self._m3e_state = state

        target_view = view if view is not None else self.view()
        if target_view is not None and (active or was_active):
            pane = self.pane()
            pane_active = False
            if pane is not None:
                try:
                    pane_active = bool(pane.showing(target_view))
                except Exception:
                    pane_active = False
            if not pane_active:
                apply_view = sculpt_method("sculpt.LyricsFx", "applyM3eLyricsView")
                if apply_view is not None:
                    try:
                        apply_view.invoke(None, target_view)
                    except Exception as e:
                        _log("lyrics m3e view: %s" % e)
                if was_active and not active:
                    self.align(target_view)
            if active != was_active:
                self.full_button(target_view)
            self.last = None
        return active

    # -- the lines

    def pane(self):
        """A module's own lyrics view drawn over the client's lines (LyricFy's), or None."""
        modules = self.plugin.modules
        return modules.get("lyrics_pane") if modules is not None else None

    def state(self, view):
        """After LyricsView.setState: loading, not found and the rest are the client's; a module's pane steps aside."""
        pane = self.pane()
        if pane is not None:
            pane.state(view)
        m3e_lyrics = getattr(self.player, "m3e_lyrics", None)
        if m3e_lyrics is not None:
            try:
                m3e_lyrics.on_lyrics_state(view)
            except Exception as e:
                _log("m3e lyrics state: %s" % e)

    def position(self, view):
        """After every LyricsView.setPosition: the blur moves only when the current line or the scrolling changed."""
        if getattr(self.player, "viewer_open", False):
            return  # LyricFy's full-screen viewer covers the player: its lines are not seen
        pane = self.pane()
        lyrics = self._field_get(view, "lyrics")
        if pane is not None:
            if pane.showing(view):
                return  # the module's pane draws the lines; the client's are hidden under it
            # lyrics set before this object existed (the sheet opened on a song whose lyrics were loaded) never went
            # through lyrics_set: the pane takes them here, once per lyrics
            key = lyrics.hashCode() if lyrics is not None else 0
            if key and key != self.pane_tried and self._field_int(view, "state") == STATE_READY:
                self.pane_tried = key
                pane.show(view)
                m3e_lyrics = getattr(self.player, "m3e_lyrics", None)
                if m3e_lyrics is not None:
                    try:
                        m3e_lyrics.on_lyrics_state(view)
                    except Exception as e:
                        _log("m3e lyrics pane show: %s" % e)
                if pane.showing(view):
                    return
        is_m3e_now = self.sync_m3e(view)
        user_scrolls = self._field_long(view, "userScrollUntil", 0) > self.clock.elapsedRealtime()
        # by reflection: Lyrics also has a static synced(), and on a Java object Python finds the method, always true
        power = self.plugin.power
        synced = lyrics is not None and self._lyrics_bool(lyrics, "synced", False)
        blur = not power.cut_motion and not power.cut_blur and synced and not user_scrolls
        m3e_blur = bool(m3e.get(self.plugin, "m3e_lyrics_blur")) if is_m3e_now else False
        index = self._field_int(view, "currentIndex", -1)
        state = (index, blur, lyrics.hashCode() if lyrics is not None else 0, is_m3e_now, m3e_blur)
        if state == self.last:
            return
        self.last = state
        focus = sculpt_method("sculpt.LyricsFx", "focus")
        lines = self._field_get(view, "lineViews")
        if focus is not None and lines is not None:
            focus.invoke(None, lines, JInteger(index), JBoolean(blur), JFloat(self.density))

    def lyrics_set(self, view):
        """New lines were made: they take the alignment, and the blur is worked out again."""
        self.last = None
        if getattr(self.plugin, "frame", None) is not None:
            self.plugin.frame.lyrics_set()
        self.align(view)
        pane = self.pane()
        if pane is not None:
            self.pane_tried = 0
            pane.show(view)  # before the corner button, which stays above it
        self.sync_m3e(view, force=True)
        self.offer_save(view)
        self.full_button(view)
        if getattr(self.player, "immersive", None) is not None:
            self.player.immersive.restart()  # new buttons start shown, the old faded ones come back with them
        m3e_lyrics = getattr(self.player, "m3e_lyrics", None)
        if m3e_lyrics is not None:
            try:
                m3e_lyrics.on_lyrics_state(view)
            except Exception as e:
                _log("m3e lyrics set: %s" % e)

    def _align_mode(self):
        if m3e.is_m3e(self.plugin) and m3e.theme() is None:
            return 1 if int(m3e.get(self.plugin, "m3e_lyrics_align")) == m3e.ALIGN_CENTER else 0
        from .styles import theme_get
        mode = int(theme_get(self.plugin, "lyrics_align", 0))
        return mode if 0 <= mode < len(ALIGN_LABELS) else 0

    def align(self, view=None):
        align = sculpt_method("sculpt.LyricsFx", "align")
        if align is None:
            return
        view = view if view is not None else self.view()
        if view is None:
            return
        mode = self._align_mode()
        lines = self._field_get(view, "lineViews")
        if lines is not None:
            align.invoke(None, lines, JInteger(mode))
        gravity = self.gravity()
        credit = self._field_get(view, "creditView")
        if credit is not None:
            try:
                credit.setGravity(gravity)
            except Exception:
                pass
        if self.save_button is not None:
            try:
                place = self.save_button.getLayoutParams()
                place.gravity = gravity
                self.save_button.setLayoutParams(place)
            except Exception:
                pass

    def gravity(self):
        mode = self._align_mode()
        return 1 if mode == 1 else 8388613 if mode == 2 else 8388611

    def dispose(self):
        """The listener holds this object and through it the player: it goes with the sheet."""
        if self.full is not None:
            self.full.setOnClickListener(None)
            self.full = None
        if self.save_button is not None:
            self.save_button.setOnClickListener(None)
            self.save_button = None
        self.backdrop = None
        self._m3e_state = None
        self._m3e_cuts = None
        release = sculpt_method("sculpt.LyricsFx", "release")
        if release is not None:
            try:
                release.invoke(None)
            except Exception:
                pass

    # -- LyricFy's full-screen viewer

    def full_button(self, view):
        """A round button in the lyrics' top corner that opens LyricFy full screen, while the module is on and the
        player's own screen shows the lyrics (Settings -> Lyrics -> LyricFy: В плеере)."""
        from .lyrics_more import MODE_PLAYER, mode
        modules = self.plugin.modules
        wanted = modules is not None and modules.get("lyrics_viewer") is not None and mode(self.plugin) == MODE_PLAYER
        # only over a text (BroNik 2026-12-11): not while it loads, not over "not found"
        wanted = wanted and self._field_int(view, "state") == STATE_READY and self._field_get(view, "lyrics") is not None
        # In M3E the full-screen LyricFy action lives in the M3E lyrics top-bar overflow menu instead of a corner circle
        if m3e.has(self.plugin, "screen"):
            wanted = False
        if self.full is not None and self.full.getParent() is None:
            self.full = None
        if not wanted:
            if self.full is not None:
                self.full.setVisibility(8)
            return
        color = self._secondary_color(view)
        if self.full is None:
            button = jclass("android.widget.ImageView")(self.player.context)
            button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            button.setContentDescription(tr("Открыть текст в LyricFy на весь экран"))
            sculpt_method("sculpt.Glyph", "apply").invoke(None, button, JInteger(4), JFloat(20.0))
            button.setOnClickListener(OnClickListener(lambda _: self.open_full()))
            place = jclass("android.widget.FrameLayout$LayoutParams")(_dp(40), _dp(40), 8388661)  # top | end
            place.setMargins(0, _dp(4), _dp(12), 0)
            view.addView(button, place)
            self.full = button
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        plate.setShape(1)
        plate.setColor((color & 0x00ffffff) | 0x22000000)
        self.full.setBackground(plate)
        self.full.setColorFilter(color)
        self.full.setVisibility(0)
        self.full.bringToFront()

    def open_full(self):
        viewer = self.plugin.modules.get("lyrics_viewer") if self.plugin.modules is not None else None
        if viewer is not None:
            viewer()

    # -- keeping a text found online

    def offer_save(self, view):
        """Under a text that came from the network, for a song that is a file on the phone: it can be kept in the file."""
        if self.save_button is not None:
            self.save_button.setOnClickListener(None)
            self.save_button = None
        lyrics = self._field_get(view, "lyrics")
        lines = self._field_get(view, "lineViews")
        playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        path = local_path(playing) if playing is not None else None
        source = -1
        if lyrics is not None:
            try:
                source = int(lyrics.source)
            except Exception:
                source = -1
        # an instrumental never gets here: exteraGram shows it as a state of its own, without setLyrics
        if lyrics is None or lines is None or lines.isEmpty() or path is None or source == FROM_FILE:
            return
        # exteraGram credits most services under the text, but not lrcmux: then the button stands right under the last line
        credit = self._field_get(view, "creditView")
        above = credit if credit is not None else lines.get(lines.size() - 1)
        column = self._field_get(view, "linesLayout")
        if column is None:
            return
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        color = self._secondary_color(view)
        button = jclass("android.widget.TextView")(self.player.context)
        button.setText(tr("Сохранить текст в файл"))
        button.setContentDescription(tr("Сохранить этот текст в файл песни"))
        button.setTextSize(2, 14.0)
        button.setGravity(17)
        button.setPadding(_dp(16), _dp(8), _dp(16), _dp(8))
        button.setMinHeight(_dp(36))
        frame = jclass("android.graphics.drawable.GradientDrawable")()
        frame.setCornerRadius(float(_dp(18)))
        if m3e.has(self.plugin, "screen"):
            try:
                colors = self.plugin.sheet_fields.get(self.player.sheet, "colors")
            except Exception:
                colors = None
            pal = m3e.tonal_palette(colors, area="controls") if colors is not None else None
            if pal is not None:
                from .common import jint
                bg_c = int(pal["secondary_container"])
                fg_c = int(pal["on_secondary_container"])
                bg_s = bg_c - 0x100000000 if bg_c >= 0x80000000 else bg_c
                fg_s = fg_c - 0x100000000 if fg_c >= 0x80000000 else fg_c
                frame.setColor(bg_s)
                frame.setStroke(0, 0)
                button.setTextColor(fg_s)
            else:
                frame.setColor((color & 0x00ffffff) | 0x24000000)
                button.setTextColor(color)
        else:
            frame.setStroke(_dp(1), color)
            button.setTextColor(color)
        button.setBackground(frame)
        button.setOnClickListener(OnClickListener(lambda _: self.save_text(button, path, lyrics)))
        place = Params(-2, -2)
        place.setMargins(0, _dp(12 if credit is not None else 28), 0, 0)
        place.gravity = self.gravity()
        column.addView(button, column.indexOfChild(above) + 1, place)
        self.save_button = button

    def save_text(self, button, path, lyrics):
        from .lyrics_save import shown_text, with_source
        found = shown_text(lyrics) or {}
        service = str(lyrics.provider or "")
        text = with_source(found.get("lrc") or found.get("plain") or "",
                           "" if service.startswith("LyricFy") else service)  # LyricFy saves its own (it knows whose)
        if not text:
            return
        button.setText(tr("Сохраняю…"))
        button.setEnabled(False)

        def finish(result):
            run_on_ui_thread(lambda: self.saved(button, path, result))

        def work():
            try:
                tags.save(path, {"lyrics": text})
                finish("saved")
            except PermissionError:
                finish("permission")
            except Exception as e:
                _log("lyrics save: %s" % type(e).__name__)
                finish("failed")

        threading.Thread(target=work, name="sculpt-lyrics-save", daemon=True).start()

    def saved(self, button, path, result):
        sheet = self.player.sheet
        if result == "saved":
            button.setVisibility(8)
            self.plugin.bulletin(sheet, "saved_messages", tr("Текст записан в файл песни."))
            return
        button.setText(tr("Сохранить текст в файл"))
        button.setEnabled(True)
        if result == "permission" and tags.request_access(path):
            self.plugin.bulletin(sheet, "info", tr("Android спрашивает разрешение. После него нажми кнопку ещё раз."))
        else:
            self.plugin.bulletin(sheet, "info", tr("Не получилось записать текст в файл."))

    # -- the backdrop

    def refresh_backdrop(self, force=False):
        # read four times a second, not on every frame: four calls into Java each time
        now = time.monotonic()
        if not force and self.backdrop is not None and now - getattr(self, "backdrop_checked", 0.0) < 0.25:
            return
        self.backdrop_checked = now
        cover = self.player.coverView
        message = cover.getMessageObject()
        bitmap = cover.getImageReceiver().getBitmap()
        key = (None if message is None else message.getId(), None if bitmap is None else bitmap.hashCode())
        if key == self.cover_key or bitmap is None:
            return
        make = sculpt_method("sculpt.LyricsFx", "backdrop")
        if make is not None:
            self.backdrop = make.invoke(None, bitmap)
            self.cover_key = key

    def draw(self, canvas, progress):
        if self.plugin.power.cut_blur:
            return
        draw = sculpt_method("sculpt.LyricsFx", "draw")
        if draw is None:
            return
        self.refresh_backdrop()
        lay = self.player.layout
        draw.invoke(None, canvas, self.backdrop, JInteger(lay.getWidth()), JInteger(lay.getHeight()),
                    JFloat(float(progress)), JFloat(SCRIM))
