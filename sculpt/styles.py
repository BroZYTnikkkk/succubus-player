# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Designs of the player: where every view of the player's page goes, and how the shared controls look.

A style owns the player's own page only (cover, text, icon row, progress, transport). The tab bar, the tabs'
screens, the swipe hints and the quality pill stay with Player, which calls the style from its layout hooks:
computeGeometry -> geometry, onMeasure -> measure_page, onLayout -> place_page, applyTransitions -> recenter and
lyrics_layout. Every style sets all it changes in apply(), so switching styles live leaves nothing behind.

Sources for the designs are listed in REDESIGN.md next to the plugin.
"""

import math

from java import jarray, jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .i18n import tr
from .looks import AppleMusicLook, ClassicLook, ExpressiveLook, Look, MornyeLook, MornyeWebLook, SpotifyLook, SuccubusLook, YouTubeMusicLook
from .common import (ALBUM_H, ALBUM_OFFSET, ARTIST_OFFSET, BUTTON, HEADER_H, LYRICS_SHIFT, MARGIN, SEEK_APPLE, SEEK_H, SEEK_LINE,
                     SEEK_COMET, STEP, TEXT_BLOCK, TIME_WIDTH, TITLE_H, TRANSPORT_H, Fields, _dp, fit_line, sculpt_method)

SWITCHER = "org.telegram.ui.Components.AudioPlayerAlert$ClippingTextViewSwitcher"
TEXT_TAB_H = 40  # dp: a word of text_tabs
VOLUME_H = 36  # dp: the volume line's row
TIMES_H, TIMES_HALF = 18, 9  # dp: the times beside the line
LEAST_COVER = 96  # dp
OVER_FIRST = 8.0  # dp from the header to a block over the cover
IN_MENU = (("queue_tool", "queue"), ("lyricsButton", "lyrics"), ("add", "add"), ("speedButton", "speed"), ("equalizer", "equalizer"))

# what Player.backdrop draws: by the style, or one picked in "Вид плеера"
BACKDROP_STYLE, BACKDROP_GLOW, BACKDROP_GAUSS, BACKDROP_VIVID, BACKDROP_FROST, BACKDROP_LIQUID, BACKDROP_COLOROS, BACKDROP_GRADIENT, \
    BACKDROP_MUTED, BACKDROP_LIVE = range(10)
BACKDROPS_FIXED = (BACKDROP_GLOW, BACKDROP_MUTED)  # the blur's strength changes nothing in them
# the Russian words are the keys of tr(): the screen translates them when it shows them
BACKDROP_LABELS = ("По дизайну", "Свечение exteraGram", "Размытие по Гауссу", "Яркое размытие (Mornye)",
                   "Матовое стекло", "Жидкое стекло", "Стекло ColorOS", "Градиент из обложки (Spotify)",
                   "Приглушённый градиент (Mornye)", "Живой фон (Apple Music)")

# the numbers are what the setting player_design keeps: 1 was "Sculpt 0.52 (как было)", gone in 0.72 (Sculpt now)
DESIGN_SCULPT, DESIGN_CLASSIC, DESIGN_M3E, DESIGN_MORNYE, DESIGN_SPOTIFY, DESIGN_YTMUSIC, DESIGN_APPLE, DESIGN_SUCCUBUS = range(8)
# the designs in the order "Дизайн" lists them: (setting value, label)
DESIGN_CHOICES = ((DESIGN_SCULPT, "Sculpt"), (DESIGN_SUCCUBUS, "Succubus"), (DESIGN_M3E, "Material 3 Expressive"),
                  (DESIGN_MORNYE, "Mornye"), (DESIGN_SPOTIFY, "Как в Spotify"), (DESIGN_YTMUSIC, "Как в YouTube Music"),
                  (DESIGN_APPLE, "Как в Apple Music"))

_switcher_fields = None


def _switchers():
    global _switcher_fields
    if _switcher_fields is None:
        _switcher_fields = Fields(SWITCHER)
    return _switcher_fields


def _title_face(bold):
    """exteraGram's bold face, or a heavier weight of it for a display title (Android 9+)."""
    face = jclass("org.telegram.messenger.AndroidUtilities").bold()
    if bold:
        try:
            return jclass("android.graphics.Typeface").create(face, 800, False)
        except Exception:
            pass
    return face


class ClassicStyle:
    """Sculpt 0.52.7 as it was: centered text with the ⋯ beside it, the icon row under the text, the progress in one
    line with the times at its ends, the transport between the volume and the equalizer."""

    key = DESIGN_CLASSIC
    margin = MARGIN
    # the page's blocks, top to bottom (P-242): the title with its row's buttons, the tools, the line with the times, the
    # transport, and where the design has them the volume line and the words of text_tabs. A theme gives another order;
    # a block left out of it is hidden. Those in KEPT always stay (whole_order)
    blocks = ("cover", "title", "tools", "seek", "play")
    KEPT = ("cover", "title", "seek", "play")
    under = 4.0  # dp under the last block
    cover_gap = 12.0  # between the cover and what stands next to it
    over_title, over_tools, over_seek, over_play = 12.0, 8.0, 24.0, 11.0  # dp over a block that is not the first; the
    over_volume, over_words = 6.0, 8.0  # seek line's is counted to the line itself
    TIMES_GAP = None  # dp from the line down to the times; None: they stand at its ends
    TOOLS_H = (BUTTON,)  # the tools' height, in dp
    FREED = {"tools": BUTTON, "title": ALBUM_H}  # dp of a block that go with the lyrics open: those over them drop as far
    FADES = ("tools",)  # the blocks that go as a whole then
    PLAY_ROW = ("controlsView", "volume", "equalizer")
    ROW = ("like", "add", "lyricsButton", "speedButton", "repeatButton", "shuffleButton")  # the tools' buttons
    strip_shift = LYRICS_SHIFT  # with the lyrics open the visualizer's strip stands this far under the title's top
    strip_over = 0.0  # dp between that strip's floor and the text under it, more than usual
    page_top = 0  # px: where the first block under the cover begins
    volume_top = words_top = None
    lyrics_more = 0  # px: the lyrics reach this much further down than the cover's place
    lyrics_there = False  # the lyrics button is out, in a page whose tools are hidden (park_lyrics)
    lyrics_follows = False  # whether place_mode_buttons moves the lyrics button with the mode change
    lyrics_edges = None  # (top, bottom) dp: the lyrics fade out over these at their ends instead of a hard cut
    centered = True
    title_sp = 20.0  # exteraGram's own sizes
    artist_sp = 15.0
    title_bold = False  # True: the heavier weight of a display title
    shows_album = True
    containers = False  # True: the player's own tonal containers stay under the transport and the toggles
    add_ringed = True  # the add button's thin ring
    _ringed = None  # the ring already put on
    wave = None  # None: the "Ровная линия" switch decides; True / False: the style does
    seek = None  # the progress line when "seek_style" is by design: a SEEK_STYLES value, None for the wave above
    backdrop = BACKDROP_GLOW
    cover_shadow = False
    more_in_header = False
    artist_bleed = 6.0  # the centered author line is a little wider than the title, on both sides
    # the rest of the interface (the tabs' screens and the tab bar) follows these
    shape_scale = 1.0  # corners of cards, tiles and covers in the tabs' screens, times their own radius
    tab_labels = False  # names under the tab bar's icons
    tab_marker = "line"  # how the open tab shows: "line" under it, "pill" behind its icon, "none" (its color only),
    # "floor" (a warm light rising from the panel's bottom edge under it, sculpt.TabLight; the main tab stands out)
    look = ClassicLook  # the tabs' screens: headers, rows, chips, buttons, the queue (looks.py)
    shade = False  # a dark shade over the blurred backdrop, heavier toward the bottom (backdrop.py)
    round_play = False  # the play button as a circle with a shadow under it (RoundPlayHook), not the client's pill
    now_playing = False  # the header says "Сейчас играет" in small capitals over the name of the list
    tool_names = ()  # names under the bottom row's buttons: (attribute, label), start to end
    lyrics_backdrop = True  # the lyrics draw the cover blurred behind them (lyrics_fx); False: the player's backdrop stays
    pill_in_lyrics = False  # the quality pill stays with the lyrics open (where the style puts it) instead of fading
    queue_tool = False  # the player's own Queue button in the bottom row; the other designs have it with no Player button
    header_queue = False  # that button stands in the header's corner instead, Mornye Link's remote moves left of it
    TIGHT = 4.0  # dp between the bottom row's buttons: with less, the speed goes to the ⋯ when the Queue button comes
    menu_tools = ()  # tools that live in the ⋯ instead of the page (PlayerSongMenu.tool_items): "add", "speed", "equalizer"
    words_lit = False  # the lyrics are open: their word in text_tabs is brighter
    text_tabs = ()  # words in a row at the page's bottom that open a place (YouTubeMusicStyle): (key, label); keys in text_tab()
    deep_pause = False  # the paused cover shrinks to 0.73 instead of the client's 0.94 (Frame.DEEP_PAUSE)
    time_left = False  # the time left instead of the length, until the person chooses (setting time_left)
    volume_slider = False  # a volume line under the transport (sculpt.VolumeLine, AppleMusicStyle places it)
    big_transport = False  # bare double-triangle skips and a larger play (Frame.BIG_TRANSPORT)
    shadow_pause = False  # the cover's shadow fades as the paused cover shrinks (Backdrop.SHADOW_PAUSE)
    more_disc = False  # the ⋯ in a faint round disc (AppleMusicStyle.decorate); else the client's own background
    handle_only = False  # centered sheet drag pill instead of collapseButton / headerTitle / headerSubtitle
    keep_collapse = False  # keeps top-left collapseButton visible alongside centered drag handle (MornyeStyle)
    always_remote = False  # shows remote_button in bottom row even before Mornye Link pairing (MornyeStyle)
    pause_scale = 0.0  # >0 overrides Frame paused cover scale (0 = DEEP_PAUSED if deep_pause else client 0.94)
    inline_quality_pill = False  # QualityPill centered in timesTop between timeView and durationView
    HANDLE_W = 36.0  # dp: centered top drag handle pill
    HANDLE_H = 5.0
    # landscape.player_geometry flags: controls stay in the portrait order in the right pane
    land_tools_above_seek = True
    land_inline_times = True
    land_tool_labels = False

    def __init__(self, player):
        self.p = player
        self.stood = {}  # a button's name -> whether the row has it now (stand)
        self._drops = (None, {})
        self.spots = {}  # a block's name -> its top, px (put_numbers)

    # -- the blocks' order

    def order(self):
        """The blocks on the page, top to bottom."""
        return self.blocks

    def under_cover(self):
        order = self.order()
        return order[order.index("cover") + 1:]

    def tools_gone(self):
        """A theme hid the tools' row. Lying down the page has its own order, with every button."""
        return not self.p.landscape and "tools" not in self.order()

    def drop(self, name):
        """dp a block goes down with the lyrics open: what fades under it leaves its place (FREED)."""
        order = self.order()
        if self._drops[0] is not order:
            drops, freed = {}, 0.0
            for block in reversed(self.under_cover()):
                freed += self.FREED.get("title", 0.0) if block == "title" else 0.0  # the author goes into the album's line
                drops[block] = freed
                freed += self.FREED.get(block, 0.0) if block != "title" else 0.0
            self._drops = (order, drops)
        return self._drops[1].get(name, 0.0)

    def title_h(self):
        """dp of the title's line: letters larger than 24 sp make it taller."""
        return max(TITLE_H, math.ceil(self.title_sp * TITLE_H / 24.0))

    def grown(self):
        return self.title_h() - TITLE_H

    def author_top(self):
        """px from the title's top to the author."""
        return _dp(ARTIST_OFFSET + self.grown())

    def album_top(self):
        return _dp(ALBUM_OFFSET + self.grown())

    def beside_title(self, size):
        """The top of a button size px high in the title's row: level with the title and the author."""
        return self.p.plugin.layout_fields.int(self.p.layout, "titleTop") + (self.author_top() + _dp(TITLE_H) - size) // 2

    def tools_in_menu(self):
        """What the ⋯ has instead of the page: the design's own choice, and the buttons of a hidden row."""
        had = tuple(self.menu_tools)
        if self.tools_gone():
            row = self.ROW + (("queue_tool",) if (self.queue_tool or self.p.fold.on) and not self.header_queue else ())
            had += tuple(key for name, key in IN_MENU if name in row and key not in had)
        return had

    # -- what the style sets on the views

    def apply(self):
        """Alignment, text sizes and the album line: everything another style may have changed."""
        p = self.p
        fields = _switchers()
        for switcher, size, title in ((p.titleView, self.title_sp, True), (p.artistView, self.artist_sp, False)):
            try:
                fields.field("isCenter").setBoolean(switcher, bool(self.centered))
                for label in fields.get(switcher, "textViews"):
                    if label is None:
                        continue
                    label.setTextSize(1, float(size))
                    if title:
                        label.setTypeface(_title_face(self.title_bold))
                    fit_line(label, _dp(self.title_h() if title else TITLE_H))
                switcher.setTranslationX(0.0)
                switcher.requestLayout()
            except Exception as e:
                p.plugin.report("style.apply", e)
        p.album.setTextSize(2, 14.0)
        fit_line(p.album, _dp(ALBUM_H))
        p.album.setGravity(17 if self.centered else 8388627)  # the middle; the start, in the middle of its height
        p.album.setVisibility(0 if self.shows_album else 8)
        p.album.setTranslationX(0.0)
        p.album.setTranslationY(0.0)
        quality = getattr(p, "quality", None)
        if quality is not None and quality.view is not None:
            quality.view.setTranslationX(0.0)
            quality.view.setTranslationY(0.0)
        for view in (p.like, p.add, p.speedButton, p.volume, p.equalizer, p.shuffleButton, p.repeatButton):
            if view is not None:
                view.setVisibility(0)  # MornyeStyle and SuccubusStyle hide them with the lyrics open
                view.setTranslationY(0.0)
                view.setAlpha(1.0)
        if not self.handle_only or self.keep_collapse:
            targets = (p.collapseButton,) if self.handle_only else (p.collapseButton, p.headerTitle)
            for view in targets:
                if view is not None:
                    if view.getVisibility() != 0:
                        view.setVisibility(0)
                    view.setTranslationX(0.0)
                    view.setTranslationY(0.0)
                    view.setAlpha(1.0)
                    view.requestLayout()
        if not self.handle_only:
            if p.headerSubtitle is not None:
                p.headerSubtitle.setTranslationX(0.0)
                p.headerSubtitle.setTranslationY(0.0)
                p.headerSubtitle.setAlpha(1.0)
                if p.headerSubtitle.getVisibility() != 0 and str(p.headerSubtitle.getText() or ""):
                    p.headerSubtitle.setVisibility(0)
                p.headerSubtitle.requestLayout()
            if p.layout is not None:
                p.layout.requestLayout()
        p.moreButton.setAlpha(1.0)  # the design before may have faded it over the open lyrics (recenter)
        p.moreButton.setEnabled(True)
        p._more_alpha = None
        p.lyricsButton.setAlpha(1.0)  # YouTubeMusicStyle shows it only with the lyrics open
        p.lyricsButton.setEnabled(True)
        tool = getattr(p, "queue_tool", None)
        if tool is not None:
            tool.setVisibility(4)  # a view of no size still draws its icon; place_page brings it up (stand)
            tool.layout(0, 0, 0, 0)
            tool.setTranslationY(0.0)
            tool.setAlpha(1.0)
            tool.setEnabled(True)
        self.stood = {}
        for view in (p.moreButton, p.seekBar, p.timeView, p.durationView, p.shuffleButton, p.repeatButton,
                     p.controlsView):
            view.setTranslationY(0.0)  # SuccubusStyle lowers them with the lyrics open
        self.edge_fade()
        try:
            self.show_tool_names()
            self.show_text_tabs()
            self.show_volume_line()
            self.show_drag_handle()
            self.dress_more()
            self.dress_header()
        except Exception as e:
            p.plugin.report("style.apply", e)
        p.controlsView.invalidate()  # round_play

    def edge_fade(self):
        """The lyrics' soft ends (lyrics_edges), or the hard cut back."""
        p = self.p
        method = sculpt_method("sculpt.EdgeFade", "lines")  # the lines fade, the buttons over them stay sharp
        if method is None:
            return
        top, bottom = self.lyrics_edges or (0.0, 0.0)
        try:
            method.invoke(None, p.lyricsView, jclass("java.lang.Float")(float(_dp(top))),
                          jclass("java.lang.Float")(float(_dp(bottom))))
        except Exception as e:
            p.plugin.report("EdgeFade", e)

    # -- the player's own Queue button: without the Player button (fold.py) the tab bar is not under the player

    def queue_shown(self):
        p = self.p
        if getattr(p, "queue_tool", None) is None or not self.header_queue and self.tools_gone():
            return False
        return self.queue_tool or (p.fold.on and not self.text_tabs_shown())

    def queue_in_header(self):
        return self.header_queue and self.queue_shown()

    def place_header_tools(self, put, first=0):
        """The header's right end from its first free place on: the Queue where the design has it there, the remote."""
        p = self.p
        if self.queue_in_header():
            put(p.queue_tool, *self.header_spot(first))
            first += 1
        put(p.remote_button, *self.header_spot(first))

    def stand(self, name, shown):
        """A button that the row has or not (the mode, the width): it comes up or goes away. place_page has put it in
        its place already, and with the lyrics open it may be hidden there: only a change shows it."""
        view = getattr(self.p, name, None)
        if view is None:
            return
        if not shown:
            self.stow((view,))
        elif not self.stood.get(name):
            view.setVisibility(0)
        self.stood[name] = shown

    def crowded(self, count):
        """Whether a row of count buttons over the width would stand closer than TIGHT."""
        left, right, _ = self.edges()
        return right > left and (right - left - _dp(BUTTON)) / float(count - 1) < _dp(BUTTON + self.TIGHT)

    def show_tool_names(self):
        """The names under the bottom row's buttons: made the first time a design wants them, hidden in the rest."""
        p = self.p
        labels = getattr(p, "tool_labels", None)
        wanted = dict(self.tool_names)
        if labels is None:
            if not wanted:
                return
            labels = p.tool_labels = {}
        TextView = jclass("android.widget.TextView")
        for name, text in self.tool_names:
            label = labels.get(name)
            if label is None:
                label = TextView(p.context)
                label.setTextSize(1, 11.0)
                label.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
                fit_line(label, _dp(self.NAME_H))
                label.setSingleLine(True)
                label.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
                label.setGravity(17)  # center
                label.setImportantForAccessibility(2)  # the button says it already
                p.add_own(label)
                p.listeners.append(label)  # Player._let_go_buttons: a listener left on kept the closed player in memory
                labels[name] = label
                self._tool_text_color = None
            label.setText(tr(text))
            target = getattr(p, name, None)
            if target is not None:
                from android_utils import OnClickListener
                def _tap_tool(_v, n=name):
                    btn = getattr(p, n, None)
                    if btn is not None and btn.getVisibility() == 0:
                        btn.performClick()
                label.setClickable(True)
                label.setOnClickListener(OnClickListener(_tap_tool))
        for name, label in labels.items():
            label.setVisibility(0 if name in wanted else 8)
        colors = p.plugin.sheet_fields.get(p.sheet, "colors")
        if colors is not None:
            self.color_tool_names(colors)

    def color_tool_names(self, colors):
        text_c = int(colors.text)
        if getattr(self, "_tool_text_color", None) == text_c:
            return
        self._tool_text_color = text_c
        color = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 153)  # 60 %
        for label in (getattr(self.p, "tool_labels", None) or {}).values():
            label.setTextColor(color)

    def show_volume_line(self):
        """The volume line (volume_slider): made the first time a design wants it, hidden in the rest; the design
        places it (and hides it lying down)."""
        p = self.p
        line = getattr(p, "volume_line", None)
        if line is None:
            if not self.volume_slider:
                return
            line = p.volume_line = jclass("android.view.View")(p.context)
            line.setContentDescription(tr("Громкость"))
            line.setTag("succubus_drag")
            line.setClickable(True)
            p.add_own(line)
        self._volume_color = None
        if not self.volume_slider:
            self.stow((line,))
            return
        line.setTag("succubus_drag")
        line.setClickable(True)
        line.setVisibility(0)
        colors = p.plugin.sheet_fields.get(p.sheet, "colors")
        if colors is not None:
            self.color_volume_line(colors)

    def color_volume_line(self, colors):
        line = getattr(self.p, "volume_line", None)
        text_c = int(colors.text)
        if getattr(self, "_volume_color", None) == text_c:
            return
        attach = sculpt_method("sculpt.VolumeLine", "attach")
        if attach is None:
            return
        try:
            attach.invoke(None, line, JInteger(text_c))
            self._volume_color = text_c
        except Exception as e:
            self.p.plugin.report("volume line", e)

    def show_drag_handle(self):
        """Top sheet drag handle pill (handle_only), or restores and hides it for header styles."""
        p = self.p
        handle = getattr(p, "mornye_handle", None)
        if handle is None:
            if not self.handle_only:
                return
            handle = p.mornye_handle = jclass("android.view.View")(p.context)
            handle.setContentDescription(tr("Закрыть плеер"))
            pill = jclass("android.graphics.drawable.GradientDrawable")()
            pill.setShape(0)
            pill.setCornerRadius(float(_dp(self.HANDLE_H / 2.0)))
            p.mornye_handle_pill = pill
            handle.setBackground(jclass("android.graphics.drawable.InsetDrawable")(
                pill, _dp(10), _dp(10), _dp(10), _dp(9)))
            from android_utils import OnClickListener
            handle.setOnClickListener(OnClickListener(
                lambda _v: p.collapseButton.performClick() if getattr(p, "collapseButton", None) is not None else None))
            p.listeners.append(handle)
            p.add_own(handle)
        self._handle_color = None
        if not self.handle_only:
            self.stow((handle,))
            return
        handle.setVisibility(0)
        colors = p.plugin.sheet_fields.get(p.sheet, "colors")
        if colors is not None:
            self.color_drag_handle(colors)

    def color_drag_handle(self, colors):
        handle = getattr(self.p, "mornye_handle", None)
        pill = getattr(self.p, "mornye_handle_pill", None)
        text_c = int(colors.text)
        if handle is None or pill is None or not self.handle_only or getattr(self, "_handle_color", None) == text_c:
            return
        self._handle_color = text_c
        color = int(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 102))
        pill.setColors(jarray(jint)([color, color]))

    def _hide_header_views(self):
        p = self.p
        if self.keep_collapse:
            self.stow((p.headerTitle, p.headerSubtitle))
            if p.collapseButton is not None:
                if p.collapseButton.getVisibility() != 0:
                    p.collapseButton.setVisibility(0)
                p.collapseButton.setAlpha(1.0)
        else:
            self.stow((p.collapseButton, p.headerTitle, p.headerSubtitle))

    def place_inline_quality_pill(self, put):
        """Centers the quality pill between timeView and durationView in the times row (or corner if chosen)."""
        p = self.p
        quality = getattr(p, "quality", None)
        if quality is None or quality.view is None:
            return
        if quality.where() == 2:
            f = p.plugin.layout_fields
            lay = p.layout
            quality.place(put, f.float(lay, "coverLeft"), f.float(lay, "coverTop"), f.float(lay, "coverSize"), self.page_top)
            return
        pill = quality.view
        left, right, _ = self.edges()
        times_top = p.plugin.layout_fields.int(p.layout, "timesTop")
        avail = max(0, (right - left) - 2 * _dp(TIME_WIDTH + 6))
        pill_w = pill.getMeasuredWidth()
        pill_h = pill.getMeasuredHeight() or _dp(24)
        if avail > 0 and pill_w > avail:
            spec = jclass("android.view.View$MeasureSpec")
            pill.measure(spec.makeMeasureSpec(avail, spec.AT_MOST), spec.makeMeasureSpec(pill_h, spec.EXACTLY))
            pill_w = pill.getMeasuredWidth()
        mid_x = (left + right) / 2.0
        px = int(round(mid_x - pill_w / 2.0))
        py = times_top + (_dp(18) - pill_h) // 2
        put(pill, px, py)
        quality.pin(1, mid_x)  # Words.ANCHOR_CENTER

    def dress_more(self):
        """The ⋯ gets the client's own background back from a design that put its disc there (more_disc)."""
        p = self.p
        if self.more_disc or not getattr(p, "more_disc_on", False):
            return
        p.more_disc_on = False
        try:
            p.moreButton.setBackground(p.plugin.sheet_fields.get(p.sheet, "moreBackground"))
        except Exception as e:
            p.moreButton.setBackground(None)
            p.plugin.report("more background", e)

    def show_text_tabs(self):
        """The words at the page's bottom (text_tabs): made the first time a design wants them, hidden in the rest."""
        p = self.p
        tabs = getattr(p, "text_tabs", None)
        wanted = dict(self.text_tabs)
        if tabs is None:
            if not wanted:
                return
            tabs = p.text_tabs = {}
            p.text_tab_listeners = []
        from android_utils import OnClickListener
        TextView = jclass("android.widget.TextView")
        for key, text in self.text_tabs:
            view = tabs.get(key)
            if view is None:
                view = TextView(p.context)
                view.setTextSize(1, 14.0)
                view.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
                view.setSingleLine(True)
                view.setAllCaps(True)  # after setSingleLine, which drops it
                view.setLetterSpacing(0.04)
                view.setGravity(17)  # center
                listener = OnClickListener(lambda _view, k=key: p.style.text_tab(k))
                p.text_tab_listeners.append(listener)
                p.listeners.append(view)  # let go with the others when the player closes
                view.setOnClickListener(listener)
                p.add_own(view)
                tabs[key] = view
            view.setText(tr(text))
        for key, view in tabs.items():
            shown = key in wanted and self.text_tabs_shown()
            view.setVisibility(0 if shown else 4)  # a view of no size still draws its words
            view.setAlpha(1.0)
            view.setEnabled(True)
            if not shown:
                view.layout(0, 0, 0, 0)
        self._text_tabs_color = None
        colors = p.plugin.sheet_fields.get(p.sheet, "colors")
        if colors is not None:
            self.color_text_tabs(colors)

    def text_tabs_shown(self):
        return bool(self.text_tabs)

    def text_tab_views(self):
        """The words of text_tabs on the page now, start to end."""
        if not self.text_tabs_shown():
            return ()
        tabs = getattr(self.p, "text_tabs", None) or {}
        return tuple(tabs[key] for key, _ in self.text_tabs if key in tabs)

    def color_text_tabs(self, colors):
        views = self.text_tab_views()
        text_c = int(colors.text)
        if not views or getattr(self, "_text_tabs_color", None) == text_c:
            return
        self._text_tabs_color = text_c
        utils = jclass("androidx.core.graphics.ColorUtils")
        theme = jclass("org.telegram.ui.ActionBar.Theme")
        for view in views:
            lit = self.words_lit and view.equals(self.p.text_tabs.get("lyrics"))
            view.setTextColor(utils.setAlphaComponent(text_c, 255 if lit else 191))  # 75 %
            view.setBackground(theme.createRadSelectorDrawable(utils.setAlphaComponent(text_c, 40), _dp(12), _dp(12)))

    def text_tab(self, key):
        """A word of text_tabs pressed: the queue opens its tab, the lyrics come and go as with their button."""
        p = self.p
        if key == "queue":
            from .common import PANEL_QUEUE
            p.tab_pressed(PANEL_QUEUE)
        elif key == "lyrics":
            p.lyricsButton.performClick()

    def stow(self, views):
        """Buttons this design keeps elsewhere (the ⋯): past the screen's edge and not shown. A turned phone shows them
        again (Player.measure_page), so place_page calls this every time; and the client does after the lyrics
        (setPanel), where one of no size at 0,0 drew a corner of its icon at the screen's top left."""
        size = _dp(BUTTON)
        for view in views:
            if view is not None:
                view.layout(-2 * size, 0, -size, size)
                if view.getVisibility() != 4:
                    view.setVisibility(4)

    def dress_header(self):
        """The header's two lines: the client's own sizes, or small capitals over the list's name (now_playing).
        The client writes the header again, and HeaderHook hands it to header()."""
        p = self.p
        if self.handle_only:
            self._hide_header_views()
            return
        if p.collapseButton is not None and p.collapseButton.getVisibility() != 0:
            p.collapseButton.setVisibility(0)
        if p.headerTitle is not None and p.headerTitle.getVisibility() != 0:
            p.headerTitle.setVisibility(0)
        caps = bool(self.now_playing)
        title, subtitle = p.headerTitle, p.headerSubtitle
        title.setTextSize(1, 12.0 if caps else 16.0)
        title.setLetterSpacing(0.1 if caps else 0.0)
        title.setAllCaps(caps)
        title.setAlpha(0.7 if caps else 1.0)
        subtitle.setTextSize(1, 11.5 if caps else 13.0)
        utilities = jclass("org.telegram.messenger.AndroidUtilities")
        subtitle.setTypeface(utilities.bold() if caps else utilities.regular())
        subtitle.setAlpha(0.85 if caps else 1.0)
        p.plugin.sheet_method("updateHeader").invoke(p.sheet)
        self.header()

    def header(self):
        """After the client's updateHeader (and the library's names, Plugin.library_header)."""
        if self.handle_only:
            self._hide_header_views()
            return
        if not self.now_playing:
            return
        p = self.p
        title, subtitle = p.headerTitle, p.headerSubtitle
        label = tr("Сейчас играет")
        source = title.getText()
        if source is not None and str(source) == label:
            return
        subtitle.setText(source)
        title.setText(label)
        if subtitle.getVisibility() != 0:
            subtitle.setVisibility(0)
            p.layout.requestLayout()

    def text_start(self):
        """Where a title at the start begins: the quality pill over it starts there too."""
        left, right, _ = self.edges()
        return left + (right - left - self.text_width(right - left)) // 2

    def cover_radius(self, chosen):
        """The big cover's corners in dp: the user's slider, or the one the design is drawn with."""
        return chosen

    def carousel(self):
        """The covers of the songs before and after stand beside this one: for a person's theme to say (P-243)."""
        theme = getattr(self, "theme", None)
        return theme is not None and bool(theme.setting("cover_carousel", False))

    def lyrics_background(self, colors):
        """The lyrics button's background. exteraGram's ExpressiveStateDrawable keeps its M3E shape (a dark square
        behind the quotes) even with its colors taken away, so the designs without containers put a plain round
        ripple there instead; the button's tint still shows when the lyrics are open (ModeSegmentColorsHook)."""
        p = self.p
        if self.containers:
            if getattr(self, "_lyrics_bg", None) != "client":
                self._lyrics_bg = "client"
                p.lyricsButton.setBackground(p.plugin.sheet_fields.get(p.sheet, "lyricsBackground"))
            return
        text_c = int(colors.text)
        if getattr(self, "_lyrics_bg", None) == text_c:
            return
        self._lyrics_bg = text_c
        ripple = jclass("org.telegram.ui.ActionBar.Theme").createSelectorDrawable(
            jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 40), 1)
        p.lyricsButton.setBackground(ripple)

    def decorate(self, colors):
        """After the player's colors: containers or none on the buttons this plugin added."""
        p = self.p
        if p.add is not None and p.add_ring is not None:
            if not self.add_ringed:
                if not getattr(self, "_add_cleared", False):
                    self._add_cleared = True
                    p.add.setBackground(None)
            elif self._ringed is not p.add_ring:  # put on once: a background put on anew asks for a whole layout
                self._ringed = p.add_ring
                p.add.setBackground(jclass("android.graphics.drawable.InsetDrawable")(p.add_ring, _dp((BUTTON - 28.0) / 2.0)))
        if not getattr(self, "_bare_cleared", False):
            self._bare_cleared = True
            for view in (p.like, p.volume, p.equalizer, p.queue_tool):
                if view is not None:
                    view.setBackground(None)

    def halo_color(self, colors):
        """The breathing halo under the play button (sculpt.PlayHalo): 0 for none."""
        return 0

    def controls_colors(self, args, colors):
        """PlayerControlsView.setColors(tonal, onTonal, accent, onAccent): only the icons, no containers."""
        icon = int(args[1])
        args[0] = JInteger(0)
        args[2] = JInteger(0)
        args[3] = JInteger(icon)

    # -- layout

    def geometry(self, height):
        """All the numbers PlayerLayout.onLayout and applyTransitions read: the blocks under the cover from the page's
        floor up, those over it from the header down, and the cover in what is left."""
        order = self.order()
        at = order.index("cover")
        content_top = self.p.plugin.layout_fields.int(self.p.layout, "contentTop")
        for air in (1.0, 0.75, 0.5, 0.25, 0.0):  # gaps a theme made too large give way: the cover stays to be seen
            spots, floor = self.stack_up(order[at + 1:], air)
            header, stage = self.stack_down(order[:at], content_top + _dp(HEADER_H), spots, air)
            if floor - header - _dp(8) - _dp(self.cover_gap * air) >= _dp(LEAST_COVER):
                break
        self.put_numbers(spots, header, stage, floor, _dp(self.cover_gap * air))

    def block_h(self, name):
        """A block's height in dp, in the parts it is made of. The line has its own rule (stack_up)."""
        if name == "title":
            return ((TEXT_BLOCK if self.shows_album else ARTIST_OFFSET + TITLE_H) + self.grown(),)
        return {"tools": self.TOOLS_H, "play": (TRANSPORT_H,), "volume": (VOLUME_H,), "words": (TEXT_TAB_H,)}[name]

    def span(self, name):
        """(top, bottom) of a block as it stands on the page, px; None for a hidden one."""
        if name not in self.spots:
            return None
        if name == "seek":
            half = _dp(TIMES_HALF)
            return self.spots["seek"] - half, max(self.spots["seek"] + half, self.spots["times"] + _dp(TIMES_H))
        return self.spots[name], self.spots[name] + sum(_dp(part) for part in self.block_h(name))

    def stack_up(self, blocks, air):
        """({block: its top}, the top of the first) of the blocks under the cover; seek: the line's middle."""
        spots, below, gap = {}, self.p.page_floor, self.under
        for name in reversed(blocks):
            if name != "seek":
                below -= _dp(gap * air) + sum(_dp(part) for part in self.block_h(name))
            elif self.TIMES_GAP is None:
                below -= _dp(gap * air + TIMES_HALF)
                spots["times"] = below - _dp(TIMES_HALF)
            else:
                spots["times"] = below - _dp(gap * air) - _dp(TIMES_H)
                below = spots["times"] - _dp(self.TIMES_GAP)
            spots[name] = below
            gap = getattr(self, "over_" + name)
        if not blocks:
            return spots, below - _dp(self.under)
        return spots, below - (_dp(TIMES_HALF) if blocks[0] == "seek" else 0)

    def stack_down(self, blocks, header, spots, air):
        """The blocks over the cover, into spots. (where they end, where the lyrics may begin: over what fades)."""
        end = stage = header
        for name in blocks:
            gap = getattr(self, "over_" + name) if end != header else OVER_FIRST
            if name != "seek":
                spots[name] = end + _dp(gap * air)
                end = spots[name] + sum(_dp(part) for part in self.block_h(name))
            else:
                spots[name] = end + _dp(max(gap * air, TIMES_HALF))
                spots["times"] = spots[name] + (-_dp(TIMES_HALF) if self.TIMES_GAP is None else _dp(self.TIMES_GAP))
                end = spots["times"] + _dp(TIMES_H)
            if name not in self.FADES:
                stage = end
        return end, stage

    def landscape_geometry(self, height):
        """Two-pane landscape numbers: cover in the client's left stage pane, controls in the right pane."""
        from . import landscape
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        content_top = f.int(lay, "contentTop")
        stage_left = f.int(lay, "stageLeft")
        stage_width = f.int(lay, "stageWidth")
        pane_left = f.int(lay, "paneLeft")
        pane_width = f.int(lay, "paneWidth")
        quality = getattr(p, "quality", None)
        visualizer = getattr(p, "visualizer", None)
        g = landscape.player_geometry(
            content_top, height, stage_left, stage_width, pane_left, pane_width,
            shows_album=self.shows_album,
            tools_above_seek=self.land_tools_above_seek,
            inline_times=self.land_inline_times,
            has_tool_labels=self.land_tool_labels,
            pill=False if self.inline_quality_pill else (quality is not None and quality.where() == 1),
            bars=visualizer.wanted_rows() if visualizer is not None else (0, 0),
            dock_h=None if p.dock_side == "bottom" and not p.fold.on else 0,
            # beside a bar at a side the visualizer may use the strip of the system's gestures too
            bars_floor=None if p.dock_side == "bottom" and not p.fold.on else height + p.nav_bottom(),
            text_grown=self.grown(),
            dp=_dp,
        )
        p.land = g
        p.panel_top = g["panel_top"]
        p.panel_h = g["panel_h"]
        f.set_int(lay, "headerBottom", g["header_bottom"])
        f.set_int(lay, "stageTop", g["stage_top"])
        f.set_float(lay, "coverSize", g["cover_size"])
        f.set_float(lay, "coverLeft", g["cover_left"])
        f.set_float(lay, "coverTop", g["cover_top"])
        f.set_int(lay, "titleTop", g["title_top"])
        f.set_int(lay, "toolbarTop", g["toolbar_top"])
        f.set_int(lay, "lineCenter", g["line_center"])
        f.set_int(lay, "timesTop", g["times_top"])
        f.set_int(lay, "transportTop", g["transport_top"])
        self.page_top = g["title_top"]
        if not f.bool(lay, "keyboardLayout"):
            # the visualizer's bars stand under the lyrics here, not over their last line and LyricFy's buttons
            strip = g["strip_h"] if p.bars_under_lyrics() else 0
            f.set_int(lay, "stageBottom", g["stage_bottom"] - strip)

    def put_numbers(self, spots, header, stage, floor, cover_gap):
        """The cover takes what is left between the header (or the blocks over it, down to header) and the blocks under it,
        whose first begins at floor."""
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        content_left = f.int(lay, "contentLeft")
        content_width = f.int(lay, "contentWidth")
        space = floor - cover_gap - (header + _dp(8))
        size = float(max(0, min(content_width - 2 * _dp(self.margin), space)))
        f.set_int(lay, "headerBottom", header)  # the visualizer's bars stay under it: the blocks over the cover count
        f.set_int(lay, "stageTop", stage + _dp(8))
        f.set_float(lay, "coverSize", size)
        f.set_float(lay, "coverLeft", content_left + (content_width - size) / 2.0)
        f.set_float(lay, "coverTop", header + _dp(8) + (space - size) / 2.0)
        f.set_int(lay, "titleTop", spots["title"])
        f.set_int(lay, "toolbarTop", spots.get("tools", p.page_floor))
        f.set_int(lay, "lineCenter", spots["seek"])
        f.set_int(lay, "timesTop", spots["times"])
        f.set_int(lay, "transportTop", spots["play"])
        self.spots = spots
        self.page_top, self.volume_top, self.words_top = floor, spots.get("volume"), spots.get("words")
        # with the lyrics open: they end over the first block that does not fade, where it stands then
        stays = next((name for name in self.under_cover() if name not in self.FADES), None)
        first = floor if stays is None or stays == self.under_cover()[0] else spots[stays] - (_dp(TIMES_HALF) if stays == "seek" else 0)
        self.lyrics_more = first - floor + _dp(self.drop(stays))
        self.strip_shift = (first - spots["title"]) * 1000.0 / _dp(1000) + self.drop(stays) - self.strip_over
        if not f.bool(lay, "keyboardLayout"):
            f.set_int(lay, "stageBottom", floor - _dp(16))

    def edges(self):
        f = self.p.plugin.layout_fields
        lay = self.p.layout
        pane_left = f.int(lay, "paneLeft")
        pane = f.int(lay, "paneWidth")
        if self.p.landscape:
            from . import landscape
            margin = landscape.side_margin(pane, self.margin, dp=_dp)
        else:
            margin = _dp(self.margin)
        return pane_left + margin, pane_left + pane - margin, pane

    def text_width(self, full):
        """The title block leaves room for the ⋯ on its right, and as much on its left, so it stays centered."""
        return full - 2 * _dp(BUTTON)

    def measure_page(self, measure):
        p = self.p
        left, right, _ = self.edges()
        full = right - left
        text = self.text_width(full)
        p.plugin.layout_fields.set_int(p.layout, "textWidth", text)
        measure(p.titleView, text, _dp(self.title_h()))
        measure(p.artistView, text + 2 * _dp(self.artist_bleed), _dp(TITLE_H))
        measure(p.album, text, _dp(ALBUM_H))
        measure(p.seekBar, self.seek_width(full), _dp(SEEK_H))
        measure(p.timeView, _dp(TIME_WIDTH), _dp(18))
        measure(p.durationView, _dp(TIME_WIDTH), _dp(18))
        for button in (p.like, p.add, p.lyricsButton, p.queueButton, p.moreButton, p.speedButton,
                       p.repeatButton, p.shuffleButton, p.volume, p.equalizer, p.remote_button,
                       getattr(p, "queue_tool", None)):
            if button is not None:
                measure(button, _dp(BUTTON), _dp(BUTTON))
        tabs = self.text_tab_views()
        if tabs:
            for view in tabs:
                measure(view, full // len(tabs), _dp(TEXT_TAB_H))
        controls = self.controls_width(full)
        if controls is not None:
            measure(p.controlsView, controls, _dp(TRANSPORT_H))
        if not p.landscape:
            measure(p.lyricsView, p.lyricsView.getMeasuredWidth(), p.lyricsView.getMeasuredHeight() + self.lyrics_more)

    def seek_width(self, full):
        return full - 2 * _dp(TIME_WIDTH + 4)

    def controls_width(self, full):
        """None: the width the player measured it with, between the volume and the equalizer."""
        return None

    def step(self):
        left, right, _ = self.edges()
        # the row is laid out for seven buttons (heart, plus, lyrics, a free place, speed, repeat, shuffle), so
        # the spacing stays the one it had with the queue button, which is a tab now
        return min(_dp(STEP), (right - left - _dp(BUTTON)) // 6)

    def lyrics_x(self):
        left, _, _ = self.edges()
        return left + 2 * self.step()

    def park_lyrics(self):
        """The tools are hidden: the lyrics button is there only with the lyrics open, as the way back."""
        p = self.p
        size = _dp(BUTTON)
        x, top = p.lyrics_slot = self.lyrics_home()
        if not self.lyrics_there:
            x = -2 * size  # past the edge: the client keeps it visible, and one of no size still draws its icon's corner
        p.lyricsButton.layout(x, top, x + size, top + size)
        p.queueButton.layout(0, 0, 0, 0)

    def lyrics_home(self):
        x, top = self.lyrics_back_spot()
        return x, top + _dp(self.drop("title"))

    def hide_tools(self):
        """A hidden row's buttons, at the end of place_page."""
        if self.tools_gone():
            self.stow(tuple(getattr(self.p, name, None) for name in self.ROW if name != "lyricsButton"))

    def place_mode_buttons(self):
        if self.tools_gone():
            self.park_lyrics()
            return
        p = self.p
        top = p.plugin.layout_fields.int(p.layout, "toolbarTop")
        size = _dp(BUTTON)
        x = self.lyrics_x()
        p.lyricsButton.layout(x, top, x + size, top + size)
        p.lyrics_slot = (x, top)
        # the queue is the first tab of the bottom panel now
        p.queueButton.layout(0, 0, 0, 0)

    def more_spot(self):
        """Where the ⋯ belongs: beside the title and the author (Musicolet's place for it)."""
        _, right, _ = self.edges()
        size = _dp(BUTTON)
        return right - size, self.beside_title(size)

    def lyrics_back_spot(self):
        """Where the lyrics button waits with the lyrics open: it is the way back."""
        return self.more_spot()

    def header_spot(self, index):
        """The header's right end, level with the arrow that closes the player; index 0 is the outermost."""
        p = self.p
        _, right, _ = self.edges()
        size = _dp(BUTTON)
        header_h = p.land["header_h"] if p.landscape and p.land is not None else _dp(HEADER_H)
        top = p.plugin.layout_fields.int(p.layout, "contentTop") + (header_h - size) // 2
        return right - size - index * (size + _dp(4)), top

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")
        size = _dp(BUTTON)
        inset = _dp(BUTTON)
        put(p.titleView, left + inset, title_top)
        put(p.artistView, left + inset - _dp(6), title_top + self.author_top())
        if p.landscape and p.land is not None and not p.land["show_album"]:
            p.album.layout(0, 0, 0, 0)
        else:
            put(p.album, left + inset, title_top + self.album_top())
        put(p.moreButton, *self.more_spot())
        step = self.step()
        self.place_header_tools(put)
        p.profileButton.layout(0, 0, 0, 0)  # the player's own heart adds to the profile: a line in the plus's menu here
        put(p.like, left, toolbar_top)
        put(p.add, left + step, toolbar_top)
        self.place_mode_buttons()
        if self.queue_shown() and not self.header_queue:
            put(p.queue_tool, left + 3 * step, toolbar_top)
        self.stand("queue_tool", self.queue_shown())
        put(p.speedButton, right - size - 2 * step, toolbar_top)
        put(p.repeatButton, right - size - step, toolbar_top)
        put(p.shuffleButton, right - size, toolbar_top)
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        put(p.seekBar, left + _dp(TIME_WIDTH + 4), line_center - _dp(SEEK_LINE))
        center_y = transport_top + (p.controlsView.getMeasuredHeight() - size) // 2
        put(p.volume, left, center_y)
        put(p.equalizer, right - size, center_y)
        put(p.controlsView, left + size + _dp(8), transport_top)
        self.hide_tools()

    # -- the lyrics transition

    def fades_more(self):
        """The ⋯ beside the title gives way to the lyrics button."""
        return not self.more_in_header

    def recenter(self, progress=None):
        """Beside the small cover in queue and lyrics: the text keeps close to the middle of the screen.

        Its center sits halfway between the screen's right edge and the point halfway across the cover's left
        margin. A long title moves right just enough to clear the cover.
        """
        p = self.p
        sf, f = p.plugin.sheet_fields, p.plugin.layout_fields
        if progress is None:
            progress = sf.float(p.sheet, "modeProgress")
        if p.landscape:
            # In landscape lyrics sit in the left stage pane: keep the right-pane title full width and unshifted.
            p.moreButton.setAlpha(1.0)
            p.moreButton.setEnabled(True)
            p._more_alpha = 1.0
            if progress > 0.0:
                text_w = f.int(p.layout, "textWidth")
                for switcher, bleed in ((p.titleView, 0), (p.artistView, 2 * _dp(self.artist_bleed))):
                    lp = switcher.getLayoutParams()
                    if lp is not None and text_w > 0 and lp.width != text_w + bleed:
                        lp.width = text_w + bleed
                        switcher.setLayoutParams(lp)
                    switcher.setTranslationX(0.0)
            else:
                for switcher in (p.titleView, p.artistView):
                    switcher.setTranslationX(0.0)
            return
        if self.fades_more():
            alpha = max(0.0, 1.0 - 2.0 * progress)
            if alpha != getattr(p, "_more_alpha", None):
                p._more_alpha = alpha
                p.moreButton.setAlpha(alpha)
                p.moreButton.setEnabled(progress < 0.5)
        if progress <= 0.0:
            return
        lay = p.layout
        pane_left = f.int(lay, "paneLeft")
        left = pane_left + _dp(self.margin) + _dp(BUTTON)
        shift = (f.int(lay, "compactCoverSize") + _dp(16)) * progress
        width = f.int(lay, "textWidth") - round(shift)
        wanted = (pane_left + f.int(lay, "paneWidth") + pane_left + _dp(10)) / 2.0
        center = left + shift + width / 2.0
        for switcher in (p.titleView, p.artistView):
            label = switcher.getTextView()
            text = label.getText()
            text_width = min(float(width), label.getPaint().measureText(str(text))) if text is not None else 0.0
            target = max(wanted, left + shift + text_width / 2.0)
            switcher.setTranslationX(float(shift + min(0.0, target - center)))

    def faded_in_lyrics(self):
        p = self.p
        return (p.like, p.add, p.speedButton, p.repeatButton, p.shuffleButton) + self.queue_faded()

    def queue_faded(self):
        return (self.p.queue_tool,) if self.queue_shown() and not self.header_queue else ()

    def lyrics_layout(self, progress):
        """With the lyrics open the icon row goes, what stands over it drops into its place (drop), and the lyrics
        button stays where lyrics_back_spot says. Runs after applyTransitions, which has just set these views."""
        p = self.p
        if p.landscape:
            # Two-pane landscape: lyrics replace the cover on the left while all controls stay in place on the right.
            for view in (p.titleView, p.artistView):
                view.setTranslationY(0.0)
            for view in self.faded_in_lyrics():
                if view is not None:
                    view.setAlpha(1.0)
                    view.setEnabled(True)
            self.lyrics_button(progress)
            return
        shift = _dp(self.drop("title"))
        if shift:
            for view in (p.titleView, p.artistView):
                view.setTranslationY(view.getTranslationY() + shift * progress)
        for name, views in (("seek", ("seekBar", "timeView", "durationView")), ("play", self.PLAY_ROW)):
            shift = _dp(self.drop(name))
            if shift:
                for view in views:
                    getattr(p, view).setTranslationY(float(shift * progress))
        fading = max(0.0, 1.0 - progress * 1.6)
        hidden = progress >= 0.5
        gone = getattr(self, "_lyrics_hid", None)
        if gone is None:
            gone = self._lyrics_hid = []
        for view in self.faded_in_lyrics():
            if view is None:
                continue
            view.setAlpha(view.getAlpha() * fading)
            view.setEnabled(not hidden)
            # faded out of touch too: a disabled button still takes the tap, and the lyrics button may wait in its
            # place (Apple Music: the heart's); only what was shown is hidden, and only that comes back
            if hidden and view.getVisibility() == 0:
                view.setVisibility(4)
                if view not in gone:
                    gone.append(view)
            elif not hidden and view in gone:
                gone.remove(view)
                if view.getVisibility() == 4:
                    view.setVisibility(0)
        self.lyrics_button(progress)

    def lyrics_button(self, progress):
        """The lyrics button's offset from its slot in the icon row toward lyrics_back_spot. Alone, so a layout pass
        can set it again without the rest of lyrics_layout (which works on the values applyTransitions has just set)."""
        lyrics = self.p.lyricsButton
        if self.tools_gone():
            if (progress > 0.0) != self.lyrics_there:
                self.lyrics_there = progress > 0.0
                getattr(self.p, "place_mode_buttons", self.place_mode_buttons)()  # the player's own tells Java too
            lyrics.setTranslationX(0.0)
            lyrics.setTranslationY(0.0)
            lyrics.setAlpha(max(0.0, 2.0 * progress - 1.0))
            return
        dx, dy = self.lyrics_offset()
        lyrics.setTranslationX(dx * progress)
        lyrics.setTranslationY(dy * progress)

    def lyrics_offset(self):
        """How far the lyrics button goes from its slot with the lyrics open; lying down it stays."""
        p = self.p
        if p.landscape or self.tools_gone():
            return 0.0, 0.0
        lyrics = p.lyricsButton
        shift = _dp(self.drop("title"))
        # counted from the places worked out here, not read from the views: on the first opening the player's own
        # layout still holds the ⋯ in the header, and the button would follow it there
        x, top = getattr(p, "lyrics_slot", (lyrics.getLeft(), lyrics.getTop()))
        back_x, back_top = self.lyrics_back_spot()
        return float(back_x - x), float(back_top + shift - top)


class SculptStyle(ClassicStyle):
    """The plugin's design, refined: the same order of things on an even rhythm, the icon row spread over the whole
    width without its empty place, a larger title, a soft shadow under the cover."""
    look = Look

    key = DESIGN_SCULPT
    title_sp = 22.0
    cover_shadow = True
    header_queue = True
    under = 8.0
    cover_gap = 16.0

    def row_x(self, index, count=6):
        """Six buttons from edge to edge with equal gaps: heart, plus, lyrics | speed, repeat, shuffle."""
        left, right, _ = self.edges()
        gap = (right - left - _dp(BUTTON)) / float(count - 1)
        return int(round(left + index * gap))

    def lyrics_x(self):
        return self.row_x(2)

    def place_page(self, put):
        ClassicStyle.place_page(self, put)
        p = self.p
        top = p.plugin.layout_fields.int(p.layout, "toolbarTop")
        for index, view in ((0, p.like), (1, p.add), (3, p.speedButton), (4, p.repeatButton), (5, p.shuffleButton)):
            put(view, self.row_x(index), top)
        self.hide_tools()


class _BaseStartStyle(ClassicStyle):
    """Shared base for start-aligned player layouts (Mornye, Succubus, Spotify, YouTube Music, Apple Music) so
    ExpressiveStyle can evolve independently without altering other designs."""

    margin = 20.0
    blocks = ("cover", "title", "seek", "play", "tools")
    under, cover_gap = 12.0, 20.0
    over_tools, over_play = 16.0, 10.0
    TIMES_GAP = 14.0
    FREED, FADES = {}, ()  # nothing moves with the lyrics open: they end over the text
    PLAY_ROW = ("controlsView", "shuffleButton", "repeatButton")
    centered = False
    title_sp = 22.0
    artist_sp = 16.0
    title_bold = True
    shows_album = False
    artist_bleed = 3.0
    shape_scale = 1.25
    tab_labels = True
    tab_marker = "pill"
    land_tools_above_seek = False
    land_inline_times = False

    def text_width(self, full):
        return full - _dp(BUTTON) - _dp(8)

    def text_start(self):
        return self.edges()[0]

    def seek_width(self, full):
        return full

    def controls_width(self, full):
        return full

    def recenter(self, progress=None):
        """No small cover beside the text in start-aligned designs: the title stays at the start."""
        p = self.p
        sf, f = p.plugin.sheet_fields, p.plugin.layout_fields
        if progress is None:
            progress = sf.float(p.sheet, "modeProgress")
        if p.landscape:
            p.moreButton.setAlpha(1.0)
            p.moreButton.setEnabled(True)
            p._more_alpha = 1.0
            if progress > 0.0:
                text_w = f.int(p.layout, "textWidth")
                for switcher, bleed in ((p.titleView, 0), (p.artistView, 2 * _dp(self.artist_bleed))):
                    lp = switcher.getLayoutParams()
                    if lp is not None and text_w > 0 and lp.width != text_w + bleed:
                        lp.width = text_w + bleed
                        switcher.setLayoutParams(lp)
            for switcher in (p.titleView, p.artistView):
                switcher.setTranslationX(0.0)
            return
        if self.fades_more():
            alpha = max(0.0, 1.0 - 2.0 * progress)
            if alpha != getattr(p, "_more_alpha", None):
                p._more_alpha = alpha
                p.moreButton.setAlpha(alpha)
                p.moreButton.setEnabled(progress < 0.5)
        if progress > 0.0:
            for switcher in (p.titleView, p.artistView):
                switcher.setTranslationX(0.0)


class _ClassOrInst:
    """Descriptor returning a safe class-level default when accessed on the Style class
    (e.g. STYLES[design].seek in popup.py/backdrop.py) and a live value on an instance."""

    def __init__(self, default, getter):
        self._default = default
        self._getter = getter

    def __get__(self, obj, owner=None):
        return self._default if obj is None else self._getter(obj)


class ExpressiveStyle(_BaseStartStyle):
    """Material 3 Expressive (m3.material.io, May 2025): tonal surface hierarchy (zero borders/outlines),
    bare top bar with configurable action and landscape P-138 collapse flip, 28 dp cover (12..36 dp) with optional
    real-cover radial glow and pause scale, title row with 44 dp spring-morph lyrics button and optional centered
    alignment, M3E wavy seek bar with inline quality pill, reactive transport button group, and 4-button Connected
    Button Group action tray."""
    look = ExpressiveLook

    key = DESIGN_M3E
    margin = 20.0  # exteraGram's own player gutter
    KEPT = ClassicStyle.KEPT + ("tools",)  # the ⋯ is in the tray
    under = 16.0
    over_seek, over_play = 20.0, 12.0
    strip_shift = 0.0
    title_sp = 22.0  # Title Large
    artist_sp = 16.0  # Body Large
    title_bold = True
    shows_album = False
    containers = True
    cover_shadow = False
    now_playing = True
    wave = True
    artist_bleed = 3.0  # the author's label has 6 dp of padding on its left: the box starts that much earlier
    shape_scale = 1.25  # M3E rounds harder
    tab_marker = "pill"  # the active indicator is a pill behind the icon
    wave = True
    land_tools_above_seek = False
    land_inline_times = False
    MENU_TOOLS = ("add", "volume", "equalizer", "speed")

    @property
    def menu_tools(self):
        """With no Player button and another action in the header's corner, the Queue is in the ⋯."""
        from . import m3e
        if self.p.fold.on and self.m3e_top_right_action() != m3e.TOP_QUEUE:
            return ("queue",) + self.MENU_TOOLS
        return self.MENU_TOOLS

    LYRICS_BTN = 44.0  # dp: lyrics toggle on the right of the metadata row
    TITLE_CENTER_PAD = 52.0  # dp: symmetric horizontal padding when title is centered (clears 44 dp lyrics button)
    TRAY_H = 48.0  # dp: 4-button Connected Button Group height
    TOOLS_H = (TRAY_H,)
    TRAY_GAP = 4.0  # dp: gap between tray segments
    _m3e_refs = {}

    # -- M3E declarative config & palette helpers

    def _m3e_cfg(self):
        from . import m3e
        return m3e.cfg(self.p.plugin)

    def _m3e_palette(self, colors=None):
        from . import m3e
        if colors is None:
            try:
                colors = self.p.plugin.sheet_fields.get(self.p.sheet, "colors")
            except Exception:
                colors = None
        return m3e.tonal_palette(colors, area="controls")

    def _src_in_mode(self):
        mode = self._m3e_refs.get("src_in")
        if mode is None:
            mode = self._m3e_refs["src_in"] = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        return mode

    def _tint_view(self, key, view, color):
        """Applies SRC_IN tint without skipping on cache so client applyColors/updateOrderButtons never leave stale tints."""
        if view is None:
            return
        view.setColorFilter(jint(int(color)), self._src_in_mode())

    def _is_p138(self):
        p = self.p
        val = getattr(p, "no_player_tab", None)
        if val is not None:
            return bool(val() if callable(val) else val)
        fold = getattr(p, "fold", None)
        if fold is not None:
            return bool(getattr(fold, "on", False))
        from .common import no_player_tab
        return no_player_tab(p.plugin)

    def _is_favorite(self):
        p = self.p
        try:
            from .music import local_path
            path = local_path(p.playing())
            return path is not None and bool(p.plugin.music.is_favorite(path))
        except Exception:
            return False

    def _lyrics_open(self):
        p = self.p
        try:
            from .common import MODE_LYRICS
            if p.mode() == MODE_LYRICS:
                return True
            return p.plugin.sheet_fields.float(p.sheet, "modeProgress") >= 0.5
        except Exception:
            return False

    def _tray_h(self):
        p = self.p
        if not p.landscape:
            return _dp(self.TRAY_H)
        try:
            top = p.plugin.layout_fields.int(p.layout, "toolbarTop")
            room = int(p.panel_top) - int(top) - _dp(4)
            if room > 0:
                return max(_dp(40), min(_dp(self.TRAY_H), room))
        except Exception:
            pass
        return _dp(44)

    @property
    def centered(self):
        from . import m3e
        return self._m3e_cfg()["m3e_title_align"] == m3e.ALIGN_CENTER

    # BACKDROP_GLOW skips Backdrop bitmap blur; Frame.setM3eSurface suppresses RhythmBackground for flat
    # surface and draws real-cover radial glow from pal["cover_glow"] when m3e_cover_glow is True.
    # What is asked of the class too (STYLES[design].x: morph, popup, settings) must not be a property there.
    backdrop = BACKDROP_GLOW

    def _own_seek(self):
        # 0 = native animated WavySeekBar (no custom SeekLine), 2 = SeekLine.THIN, 3 = SeekLine.CAPSULE.
        line = self.m3e_seek_line()
        return 0 if line == 0 else line + 1

    seek = _ClassOrInst(0, _own_seek)

    @property
    def tab_labels(self):
        c = self._m3e_cfg()
        return bool(c["m3e_dock_labels"]) and not bool(c["m3e_dock_compact"])

    def cover_radius(self, chosen):
        return float(self._m3e_cfg()["m3e_cover_radius"])

    def carousel(self):
        """True when m3e_cover_style is Carousel (0), False for Single (1)."""
        from . import m3e
        return self._m3e_cfg()["m3e_cover_style"] == m3e.COVER_CAROUSEL

    def m3e_cover_scale(self):
        """True when paused cover shrinks 1.0 -> 0.92 (m3e_cover_scale)."""
        return bool(self._m3e_cfg()["m3e_cover_scale"])

    def m3e_cover_glow(self):
        """True when soft real-cover radial glow is shown behind the player (m3e_cover_glow)."""
        return bool(self._m3e_cfg()["m3e_cover_glow"])

    def m3e_seek_line(self):
        """Returns 0 for native animated WavySeekBar, 1 for SeekLine.THIN, or 2 for SeekLine.CAPSULE."""
        from . import m3e
        chosen = self._m3e_cfg()["m3e_seek_style"]
        if chosen == m3e.SEEK_THIN:
            return 1
        if chosen == m3e.SEEK_CAPSULE:
            return 2
        return 0

    def m3e_top_right_action(self):
        """Returns configured top-right action enum (0=Queue, 1=Lyrics, 2=Like, 3=Equalizer, 4=Track info)."""
        return int(self._m3e_cfg()["m3e_top_right"])

    def m3e_trigger_top_right(self):
        """Executes the configured top-right header action and refreshes active indicators."""
        from . import m3e
        from .common import PANEL_QUEUE
        p = self.p
        action = self.m3e_top_right_action()
        try:
            if action == m3e.TOP_QUEUE:
                p.tab_pressed(PANEL_QUEUE)
            elif action == m3e.TOP_LYRICS:
                if p.lyricsButton is not None:
                    p.lyricsButton.performClick()
            elif action == m3e.TOP_LIKE:
                p.like_pressed()
            elif action == m3e.TOP_EQUALIZER:
                p.open_sound_sheet()
            elif action == m3e.TOP_INFO:
                taps = getattr(p, "taps", None)
                if taps is not None:
                    taps.song_info()
                else:
                    p.open_song_menu()
        except Exception as e:
            p.plugin.report("m3e.top_right", e)
        self.m3e_update_top_right()
        self.m3e_apply_tray()

    def _save_client_bg(self, key, view):
        if view is None:
            return
        saved = getattr(self.p, "_m3e_saved_bgs", None)
        if saved is None:
            saved = self.p._m3e_saved_bgs = {}
        if key not in saved:
            saved[key] = view.getBackground()

    def _strip_collapse_disc(self):
        """Removes background, foreground, and CombinedDrawable circular disc from collapseButton for bare M3E top bar."""
        p = self.p
        btn = p.collapseButton
        if btn is None:
            return
        if btn.getBackground() is not None:
            self._save_client_bg("collapseButton", btn)
            btn.setBackground(None)
        try:
            fg = btn.getForeground()
            if fg is not None:
                saved_fg = getattr(p, "_m3e_saved_fgs", None)
                if saved_fg is None:
                    saved_fg = p._m3e_saved_fgs = {}
                if "collapseButton" not in saved_fg:
                    saved_fg["collapseButton"] = fg
                btn.setForeground(None)
        except Exception:
            pass
        try:
            drawable = btn.getDrawable()
            if drawable is not None and hasattr(drawable, "getIcon"):
                icon = drawable.getIcon()
                if icon is not None:
                    saved_dr = getattr(p, "_m3e_saved_drawables", None)
                    if saved_dr is None:
                        saved_dr = p._m3e_saved_drawables = {}
                    if "collapseButton" not in saved_dr:
                        saved_dr["collapseButton"] = drawable
                    btn.setImageDrawable(icon)
        except Exception:
            pass

    def _apply_title_align(self):
        p = self.p
        want = bool(self.centered)
        if getattr(self, "_m3e_last_centered", None) == want:
            return
        self._m3e_last_centered = want
        fields = _switchers()
        for switcher in (p.titleView, p.artistView):
            if switcher is None:
                continue
            try:
                fields.field("isCenter").setBoolean(switcher, want)
                switcher.setTranslationX(0.0)
                switcher.requestLayout()
            except Exception as e:
                p.plugin.report("m3e.align", e)

    def _ensure_top_right_btn(self):
        p = self.p
        btn = getattr(p, "m3e_top_right_btn", None)
        if btn is not None:
            return btn
        from android_utils import OnClickListener
        btn = jclass("android.widget.ImageView")(p.context)
        btn.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        btn.setBackground(None)
        listener = OnClickListener(lambda _v: getattr(p.style, "m3e_trigger_top_right", lambda: None)())
        btn.setOnClickListener(listener)
        p.listeners.append(btn)
        p.m3e_top_right_listener = listener
        p.add_own(btn)
        btn.setLayoutParams(jclass("android.widget.FrameLayout$LayoutParams")(_dp(BUTTON), _dp(BUTTON)))
        p.m3e_top_right_btn = btn
        return btn

    def _set_btn_icon(self, btn, candidates, fallback_drawable=None):
        p = self.p
        if fallback_drawable is not None:
            try:
                state = fallback_drawable.getConstantState()
                if state is not None:
                    btn.setImageDrawable(state.newDrawable().mutate())
                    return
            except Exception:
                pass
        from .icons import drawn as drawn_icon
        res = p.context.getResources()
        pkg = p.context.getPackageName()
        for name in candidates:
            own = drawn_icon(name)
            if own is not None:
                btn.setImageDrawable(own)
                return
            rid = res.getIdentifier(name, "drawable", pkg)
            if rid:
                btn.setImageResource(rid)
                return

    def m3e_update_top_right(self, colors=None):
        """Updates the top-right configurable button icon, description, and bare-at-rest / tonal-active styling."""
        from . import m3e
        p = self.p
        if p.context is None:
            return
        btn = self._ensure_top_right_btn()
        pal = self._m3e_palette(colors)
        action = self.m3e_top_right_action()
        fav = self._is_favorite() if action == m3e.TOP_LIKE else False
        lyrics_on = self._lyrics_open() if action == m3e.TOP_LYRICS else False
        active = (action == m3e.TOP_LYRICS and lyrics_on) or (action == m3e.TOP_LIKE and fav)

        icon_key = (action, fav)
        if getattr(self, "_m3e_tr_icon_key", None) != icon_key:
            self._m3e_tr_icon_key = icon_key
            if action == m3e.TOP_QUEUE:
                self._set_btn_icon(btn, ("player_new_queue", "msg_list"))
                btn.setContentDescription(tr("Очередь"))
            elif action == m3e.TOP_LYRICS:
                src = p.lyricsButton.getDrawable() if p.lyricsButton is not None else None
                self._set_btn_icon(btn, ("player_new_lyrics", "msg_message", "msg_text_outline", "msg_list"), src)
                btn.setContentDescription(tr("Текст песни"))
            elif action == m3e.TOP_LIKE:
                self._set_btn_icon(btn, ("media_like_active", "media_like") if fav else ("media_like", "msg_fave"))
                btn.setContentDescription(tr("Убрать из любимых") if fav else tr("В любимые"))
            elif action == m3e.TOP_EQUALIZER:
                self._set_btn_icon(btn, ("msg_photo_settings", "msg_settings"))
                btn.setContentDescription(tr("Эквалайзер"))
            else:
                self._set_btn_icon(btn, ("msg_info", "menu_info"))
                btn.setContentDescription(tr("О треке"))

        act_bg = int(pal["primary_container"])
        morph_state = (0, act_bg, bool(active))
        if not getattr(p, "_m3e_tr_morph_attached", False):
            attach = sculpt_method("sculpt.M3eControls", "attachPressMorph")
            if attach is not None:
                try:
                    attach.invoke(None, btn, JInteger(20), JInteger(12), JInteger(20),
                                  JInteger(0), JInteger(act_bg), JBoolean(bool(active)))
                    p._m3e_tr_morph_attached = True
                    self._m3e_tr_morph_state = morph_state
                except Exception as e:
                    p.plugin.report("m3e.top_right.morph", e)
        elif getattr(self, "_m3e_tr_morph_state", None) != morph_state:
            setter = sculpt_method("sculpt.M3eControls", "setPressMorphState")
            if setter is not None:
                try:
                    setter.invoke(None, btn, JInteger(0), JInteger(act_bg), JBoolean(bool(active)))
                    self._m3e_tr_morph_state = morph_state
                except Exception as e:
                    p.plugin.report("m3e.top_right.state", e)

        fg = int(pal["on_primary_container"] if active else pal["on_surface"])
        self._tint_view("m3e_top_right", btn, fg)

    def m3e_decorate_transport(self, colors=None):
        """Pushes M3E reactive transport config (play shape + tonal container palette) to sculpt.M3eControls."""
        p = self.p
        cfg = self._m3e_cfg()
        pal = self._m3e_palette(colors)
        play_shape = int(cfg["m3e_play_shape"])
        pc = int(pal["primary_container"])
        on_pc = int(pal["on_primary_container"])
        sc = int(pal["secondary_container"])
        on_sc = int(pal["on_secondary_container"])
        state = (True, play_shape, pc, on_pc, sc, on_sc)
        if getattr(self, "_m3e_transport_state", None) != state:
            setter = sculpt_method("sculpt.M3eControls", "setTransportConfig")
            if setter is not None:
                try:
                    setter.invoke(None, JBoolean(True), JInteger(play_shape), JInteger(pc), JInteger(on_pc),
                                  JInteger(sc), JInteger(on_sc))
                    self._m3e_transport_state = state
                    if p.controlsView is not None:
                        p.controlsView.invalidate()
                except Exception as e:
                    p.plugin.report("m3e.transport", e)
        set_playing = sculpt_method("sculpt.M3eControls", "setTransportPlaying")
        if set_playing is not None:
            try:
                mc = jclass("org.telegram.messenger.MediaController").getInstance()
                playing = mc.getPlayingMessageObject() is not None and not bool(mc.isMessagePaused())
                set_playing.invoke(None, JBoolean(playing))
            except Exception:
                pass

    def _touch_forward_cls(self):
        cls = self._m3e_refs.get("tray_touch")
        if cls is None:
            from android_utils import run_on_ui_thread
            from java import dynamic_proxy

            class _TrayTouchForward(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
                def __init__(self, player, index):
                    super().__init__()
                    self.player = player
                    self.index = index

                def onTouch(self, view, event):
                    try:
                        p = self.player
                        style = getattr(p, "style", None)
                        if getattr(style, "key", None) != DESIGN_M3E:
                            return False
                        action = event.getActionMasked()
                        if action in (0, 1, 2, 3):  # ACTION_DOWN, ACTION_UP, ACTION_MOVE, ACTION_CANCEL
                            tray = getattr(p, "m3e_tray", None)
                            if tray is not None and self.index < tray.getChildCount():
                                seg = tray.getChildAt(self.index)
                                if seg is not None:
                                    seg.dispatchTouchEvent(event)
                            if action == 1 and self.index in (0, 1, 2):
                                def refresh():
                                    st = getattr(p, "style", None)
                                    if getattr(st, "key", None) == DESIGN_M3E and p.layout.isAttachedToWindow():
                                        st.m3e_apply_tray()
                                        st.m3e_update_top_right()
                                run_on_ui_thread(refresh, 60)
                    except Exception:
                        pass
                    return False

            cls = self._m3e_refs["tray_touch"] = _TrayTouchForward
        return cls

    def _tray_buttons(self):
        p = self.p
        return (p.shuffleButton, p.like, p.repeatButton, p.moreButton)

    def _ensure_m3e_tray(self):
        p = self.p
        tray = getattr(p, "m3e_tray", None)
        if tray is not None:
            return tray
        LinearLayout = jclass("android.widget.LinearLayout")
        View = jclass("android.view.View")
        tray = LinearLayout(p.context)
        tray.setOrientation(0)  # HORIZONTAL
        tray.setBackground(None)
        tray.setClipChildren(False)
        tray.setClipToPadding(False)
        gap = _dp(self.TRAY_GAP)
        for i in range(4):
            seg = View(p.context)
            lp = LinearLayout.LayoutParams(0, -1, 1.0)
            if i < 3:
                lp.rightMargin = gap
            tray.addView(seg, lp)
        p.add_own(tray)
        tray.setLayoutParams(jclass("android.widget.FrameLayout$LayoutParams")(-1, _dp(self.TRAY_H)))
        # Keep the connected pill segments directly behind the 4 interactive tray buttons in PlayerLayout Z-order.
        try:
            indices = [p.layout.indexOfChild(b) for b in self._tray_buttons() if b is not None]
            indices = [idx for idx in indices if idx >= 0]
            if indices:
                target_idx = min(indices)
                cur_idx = p.layout.indexOfChild(tray)
                if cur_idx > target_idx:
                    lp = tray.getLayoutParams()
                    p.layout.removeView(tray)
                    p.layout.addView(tray, target_idx, lp)
        except Exception as e:
            p.plugin.report("m3e.tray.zorder", e)
        p.m3e_tray = tray
        p._m3e_tray_attached = False
        return tray

    def _tray_active_mask(self):
        p = self.p
        shuffle_on = False
        repeat_on = False
        try:
            config = jclass("org.telegram.messenger.SharedConfig")
            shuffle_on = bool(config.shuffleMusic)
            repeat_on = int(config.repeatMode) != 0
        except Exception:
            pass
        if not repeat_on:
            try:
                endless = getattr(p.plugin, "endless", None)
                if endless is not None and endless.on():
                    repeat_on = True
            except Exception:
                pass
        like_on = self._is_favorite()
        return (1 if shuffle_on else 0) | (2 if like_on else 0) | (4 if repeat_on else 0)

    def m3e_apply_tray(self, colors=None):
        """Wires and updates the 4-button Connected Button Group action tray (shuffle, like, repeat, more)."""
        p = self.p
        if p.context is None:
            return
        from . import m3e
        tray = self._ensure_m3e_tray()
        pal = self._m3e_palette(colors)
        bg = int(pal["surface_high"])
        act_bg = int(pal["primary_container"])
        fg = int(m3e._ensure_contrast(pal["on_surface_var"], bg, min_ratio=4.5))
        act_fg = int(m3e._ensure_contrast(pal["on_primary_container"], act_bg, min_ratio=4.5))
        mask = self._tray_active_mask()

        if not getattr(p, "_m3e_tray_attached", False):
            attach = sculpt_method("sculpt.M3eControls", "attachConnectedGroup")
            if attach is not None:
                try:
                    attach.invoke(None, tray, JInteger(24), JInteger(6), JInteger(18),
                                  JInteger(bg), JInteger(act_bg), JInteger(0), JInteger(0), JBoolean(False))
                    p._m3e_tray_attached = True
                    self._m3e_tray_state = None
                except Exception as e:
                    p.plugin.report("m3e.tray.attach", e)
        tray_state = (mask, bg, act_bg)
        if getattr(p, "_m3e_tray_attached", False) and getattr(self, "_m3e_tray_state", None) != tray_state:
            upd = sculpt_method("sculpt.M3eControls", "updateConnectedGroup")
            if upd is not None:
                try:
                    upd.invoke(None, tray, JInteger(mask), JInteger(bg), JInteger(act_bg), JInteger(0), JInteger(0))
                    self._m3e_tray_state = tray_state
                except Exception as e:
                    p.plugin.report("m3e.tray.update", e)

        buttons = self._tray_buttons()
        names = ("shuffleButton", "like", "repeatButton", "moreButton")
        forward_cls = self._touch_forward_cls()
        listeners = getattr(p, "_m3e_tray_touch", None)
        if listeners is None:
            listeners = p._m3e_tray_touch = {}
        for idx, (name, btn) in enumerate(zip(names, buttons)):
            if btn is None:
                continue
            if name == "shuffleButton":  # the smart shuffle's star is our own drawable: Python cannot hold it
                star = sculpt_method("sculpt.DotStar", "apply")
                if star is not None:
                    star.invoke(None, btn, JBoolean(False))
            self._save_client_bg(name, btn)
            if btn.getBackground() is not None:
                btn.setBackground(None)
                if name == "moreButton":
                    p.more_disc_on = True  # ClassicStyle.dress_more restores moreBackground on style switch
            listener = listeners.get(idx)
            if listener is None:
                listener = listeners[idx] = forward_cls(p, idx)
            # Re-bind on moreButton too: sheet_menu clears OnTouchListener on its anchor when closed.
            if name == "moreButton" or not getattr(self, "_m3e_tray_touch_bound", False):
                btn.setOnTouchListener(listener)
        self._m3e_tray_touch_bound = True

        # Tint the 4 tray button icons for high contrast on surface_high / primary_container.
        is_local = False
        try:
            from .music import local_path
            is_local = local_path(p.playing()) is not None
        except Exception:
            pass
        dim_fg = int(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(fg, 128))
        for idx, (name, btn) in enumerate(zip(names, buttons)):
            if btn is None:
                continue
            is_act = (mask & (1 << idx)) != 0
            if name == "like" and not is_act and not is_local:
                tint = dim_fg
            else:
                tint = act_fg if is_act else fg
            self._tint_view("tray_" + name, btn, tint)

    def _apply_lyrics_button(self, pal):
        p = self.p
        btn = p.lyricsButton
        if btn is None:
            return
        self._save_client_bg("lyricsButton", btn)
        lyrics_on = self._lyrics_open()
        bg = int(pal["surface_high"])
        act_bg = int(pal["primary_container"])
        state = (bg, act_bg, bool(lyrics_on))
        if not getattr(p, "_m3e_lyrics_morph_attached", False):
            attach = sculpt_method("sculpt.M3eControls", "attachPressMorph")
            if attach is not None:
                try:
                    attach.invoke(None, btn, JInteger(22), JInteger(12), JInteger(14),
                                  JInteger(bg), JInteger(act_bg), JBoolean(bool(lyrics_on)))
                    p._m3e_lyrics_morph_attached = True
                    self._m3e_lyrics_morph_state = state
                except Exception as e:
                    p.plugin.report("m3e.lyrics.morph", e)
        elif getattr(self, "_m3e_lyrics_morph_state", None) != state:
            setter = sculpt_method("sculpt.M3eControls", "setPressMorphState")
            if setter is not None:
                try:
                    setter.invoke(None, btn, JInteger(bg), JInteger(act_bg), JBoolean(bool(lyrics_on)))
                    self._m3e_lyrics_morph_state = state
                except Exception as e:
                    p.plugin.report("m3e.lyrics.state", e)
        from . import m3e
        fg = int(
            m3e._ensure_contrast(pal["on_primary_container"], act_bg, min_ratio=4.5)
            if lyrics_on
            else m3e._ensure_contrast(pal["on_surface"], bg, min_ratio=4.5)
        )
        self._tint_view("m3e_lyrics_btn", btn, fg)

    def m3e_style_quality_pill(self, colors=None):
        """Styles the quality pill on surface_high (zero outline) and toggles visibility via m3e_quality_pill."""
        p = self.p
        quality = getattr(p, "quality", None)
        if quality is None or quality.view is None:
            return
        show = bool(self._m3e_cfg()["m3e_quality_pill"])
        if not show:
            if quality.view.getVisibility() != 4:
                quality.view.setVisibility(4)
            return
        pal = self._m3e_palette(colors)
        bg = int(pal["surface_high"])
        fg = int(pal["on_surface_var"])
        if quality.plate is not None:
            quality.plate.setStroke(0, 0)
            quality.plate.setColor(bg)
            quality.plate.setCornerRadius(float(_dp(11)))
        quality.view.setTextColor(fg)
        if str(quality.view.getText() or "") and not quality.faded and quality.view.getVisibility() != 0:
            quality.view.setVisibility(0)

    def m3e_place_quality_pill(self, put):
        """Centers the quality pill between timeView and durationView in the times row (or hides if disabled)."""
        p = self.p
        quality = getattr(p, "quality", None)
        if quality is None or quality.view is None:
            return
        pill = quality.view
        if not bool(self._m3e_cfg()["m3e_quality_pill"]):
            pill.setVisibility(4)
            pill.layout(0, 0, 0, 0)
            return
        left, right, _ = self.edges()
        times_top = p.plugin.layout_fields.int(p.layout, "timesTop")
        avail = max(0, (right - left) - 2 * _dp(TIME_WIDTH + 6))
        pill_w = pill.getMeasuredWidth()
        pill_h = pill.getMeasuredHeight() or _dp(24)
        if avail > 0 and pill_w > avail:
            spec = jclass("android.view.View$MeasureSpec")
            pill.measure(spec.makeMeasureSpec(avail, spec.AT_MOST), spec.makeMeasureSpec(pill_h, spec.EXACTLY))
            pill_w = pill.getMeasuredWidth()
        mid_x = (left + right) / 2.0
        px = int(round(mid_x - pill_w / 2.0))
        py = times_top + (_dp(18) - pill_h) // 2
        put(pill, px, py)
        quality.pin(1, mid_x)  # Words.ANCHOR_CENTER

    def _sync_frame_surface(self, pal):
        from . import theme_colors
        glow = self.m3e_cover_glow() and theme_colors.use_cover(self.p.plugin, "backdrop")
        mode = 2 if glow else 1  # Frame.M3E_SURFACE_GLOW : Frame.M3E_SURFACE_FLAT
        glow_c = int(pal["cover_glow"]) if glow else 0
        state = (mode, glow_c)
        if getattr(self, "_m3e_surface_state", None) != state:
            method = sculpt_method("sculpt.Frame", "setM3eSurface")
            if method is not None:
                try:
                    method.invoke(None, JInteger(mode), JInteger(glow_c))
                    self._m3e_surface_state = state
                except Exception as e:
                    self.p.plugin.report("m3e.surface", e)
        pause_scale = 0.92 if self.m3e_cover_scale() else 1.0
        if getattr(self, "_m3e_pause_scale", None) != pause_scale:
            method = sculpt_method("sculpt.Frame", "setM3ePauseScale")
            if method is not None:
                try:
                    method.invoke(None, JFloat(float(pause_scale)))
                    self._m3e_pause_scale = pause_scale
                except Exception as e:
                    self.p.plugin.report("m3e.pause_scale", e)

    def m3e_sync_config(self, colors=None, force=False):
        """Pushes all live M3E settings to Java DEX (Spring1D, Frame surface/pause, Transport, Tray, Top-Right)."""
        from . import m3e
        p = self.p
        m3e.apply_java(p.plugin, force=force)
        cfg = m3e.cfg(p.plugin)
        pal = self._m3e_palette(colors)
        self._apply_title_align()
        self._sync_frame_surface(pal)
        self.m3e_decorate_transport(colors)
        self.m3e_update_top_right(colors)
        self.m3e_apply_tray(colors)
        self.m3e_style_quality_pill(colors)
        self._apply_lyrics_button(pal)
        seek_line = self.m3e_seek_line()
        if getattr(self, "_m3e_last_seek", None) != seek_line:
            self._m3e_last_seek = seek_line
            try:
                p.apply_wave()
            except Exception:
                pass
        return cfg

    def m3e_cleanup(self):
        """Releases M3E Java spring animators and restores client backgrounds when leaving M3E or detaching."""
        p = self.p
        tray = getattr(p, "m3e_tray", None)
        if tray is not None:
            rel = sculpt_method("sculpt.M3eControls", "releaseConnectedGroup")
            if rel is not None:
                try:
                    rel.invoke(None, tray)
                except Exception:
                    pass
            tray.setVisibility(4)
            tray.layout(0, 0, 0, 0)
            p._m3e_tray_attached = False
        rel_morph = sculpt_method("sculpt.M3eControls", "releasePressMorph")
        for view, flag in ((p.lyricsButton, "_m3e_lyrics_morph_attached"),
                           (getattr(p, "m3e_top_right_btn", None), "_m3e_tr_morph_attached")):
            if view is not None and rel_morph is not None:
                try:
                    rel_morph.invoke(None, view)
                except Exception:
                    pass
            setattr(p, flag, False)
        top_btn = getattr(p, "m3e_top_right_btn", None)
        if top_btn is not None:
            top_btn.setVisibility(4)
            top_btn.layout(0, 0, 0, 0)
        for btn in self._tray_buttons():
            if btn is not None:
                try:
                    btn.setOnTouchListener(None)
                except Exception:
                    pass
        # the client tints its toggles again only when its own color changed or there is no tint (setIconTint)
        for view in (p.shuffleButton, p.repeatButton, p.lyricsButton, p.moreButton, p.collapseButton):
            if view is not None:
                view.clearColorFilter()
        saved = getattr(p, "_m3e_saved_bgs", None) or {}
        for name, view in (("collapseButton", p.collapseButton), ("lyricsButton", p.lyricsButton),
                           ("shuffleButton", p.shuffleButton), ("like", p.like),
                           ("repeatButton", p.repeatButton), ("moreButton", p.moreButton)):
            if view is not None and name in saved:
                try:
                    view.setBackground(saved[name])
                except Exception:
                    pass
        smart = getattr(p.plugin, "smart", None)
        if smart is not None:
            try:
                smart.order_buttons(p.sheet)  # its star again, on the background given back
            except Exception as e:
                p.plugin.report("m3e star", e)
        saved_fg = getattr(p, "_m3e_saved_fgs", None) or {}
        if p.collapseButton is not None and "collapseButton" in saved_fg:
            try:
                p.collapseButton.setForeground(saved_fg["collapseButton"])
            except Exception:
                pass
        saved_dr = getattr(p, "_m3e_saved_drawables", None) or {}
        if p.collapseButton is not None and "collapseButton" in saved_dr:
            try:
                p.collapseButton.setImageDrawable(saved_dr["collapseButton"])
            except Exception:
                pass
        if p.headerTitle is not None and p.headerTitle.getVisibility() == 4:
            p.headerTitle.setVisibility(0)
        if p.headerSubtitle is not None and p.headerSubtitle.getVisibility() == 4 and str(p.headerSubtitle.getText() or ""):
            p.headerSubtitle.setVisibility(0)
        set_tr = sculpt_method("sculpt.M3eControls", "setTransportConfig")
        if set_tr is not None:
            try:
                set_tr.invoke(None, JBoolean(False), JInteger(0), JInteger(0), JInteger(0), JInteger(0), JInteger(0))
            except Exception:
                pass
        reset_tr = sculpt_method("sculpt.M3eControls", "resetTransport")
        if reset_tr is not None:
            try:
                reset_tr.invoke(None)
            except Exception:
                pass
        set_surf = sculpt_method("sculpt.Frame", "setM3eSurface")
        if set_surf is not None:
            try:
                set_surf.invoke(None, JInteger(0), JInteger(0))
            except Exception:
                pass
        set_ps = sculpt_method("sculpt.Frame", "setM3ePauseScale")
        if set_ps is not None:
            try:
                set_ps.invoke(None, JFloat(0.0))
            except Exception:
                pass

    # -- ClassicStyle / _BaseStartStyle overrides

    def apply(self):
        self._m3e_last_centered = None
        self._m3e_tints = {}
        self._m3e_transport_state = None
        self._m3e_tray_state = None
        self._m3e_tr_icon_key = None
        self._m3e_tr_morph_state = None
        self._m3e_lyrics_morph_state = None
        self._m3e_surface_state = None
        self._m3e_pause_scale = None
        self._m3e_last_seek = None
        self._m3e_tray_touch_bound = False
        _BaseStartStyle.apply(self)
        p = self.p
        self._strip_collapse_disc()
        if p.context is not None:
            top_btn = self._ensure_top_right_btn()
            top_btn.setVisibility(0)
            top_btn.setAlpha(1.0)
            tray = self._ensure_m3e_tray()
            tray.setVisibility(0)
            tray.setAlpha(1.0)
        self.stow((p.add, p.volume, p.equalizer, p.speedButton, getattr(p, "queue_tool", None)))
        self.m3e_sync_config(force=True)

    def dress_header(self):
        """M3E top bar kicker ('Сейчас играет', 13 sp SemiBold) + queue subtitle (11 sp Regular), non-caps."""
        p = self.p
        if p.collapseButton is not None and p.collapseButton.getVisibility() != 0:
            p.collapseButton.setVisibility(0)
            p.collapseButton.requestLayout()
        title, subtitle = p.headerTitle, p.headerSubtitle
        utilities = jclass("org.telegram.messenger.AndroidUtilities")
        if title is not None:
            if title.getVisibility() != 0:
                title.setVisibility(0)
            title.setTextSize(2, 13.0)
            title.setLetterSpacing(0.0)
            title.setAllCaps(False)
            title.setTypeface(utilities.bold())
            title.setAlpha(1.0)
        if subtitle is not None:
            if subtitle.getVisibility() != 0 and str(subtitle.getText() or ""):
                subtitle.setVisibility(0)
            subtitle.setTextSize(2, 11.0)
            subtitle.setTypeface(utilities.regular())
            subtitle.setAlpha(1.0)
        p.plugin.sheet_method("updateHeader").invoke(p.sheet)
        self.header()
        if title is not None:
            title.requestLayout()
        if subtitle is not None:
            subtitle.requestLayout()
        if p.layout is not None:
            p.layout.requestLayout()

    def landscape_geometry(self, height):
        """Two-pane landscape layout without extra pill height above the title (quality pill sits in times row)."""
        from . import landscape
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        content_top = f.int(lay, "contentTop")
        stage_left = f.int(lay, "stageLeft")
        stage_width = f.int(lay, "stageWidth")
        pane_left = f.int(lay, "paneLeft")
        pane_width = f.int(lay, "paneWidth")
        visualizer = getattr(p, "visualizer", None)
        g = landscape.player_geometry(
            content_top, height, stage_left, stage_width, pane_left, pane_width,
            shows_album=False,
            tools_above_seek=False,
            inline_times=False,
            has_tool_labels=False,
            pill=False,
            bars=visualizer.wanted_rows() if visualizer is not None else (0, 0),
            dock_h=None if p.dock_side == "bottom" and not p.fold.on else 0,
            bars_floor=None if p.dock_side == "bottom" and not p.fold.on else height + p.nav_bottom(),
            dp=_dp,
        )
        p.land = g
        p.panel_top = g["panel_top"]
        p.panel_h = g["panel_h"]
        f.set_int(lay, "headerBottom", g["header_bottom"])
        f.set_int(lay, "stageTop", g["stage_top"])
        f.set_float(lay, "coverSize", g["cover_size"])
        f.set_float(lay, "coverLeft", g["cover_left"])
        f.set_float(lay, "coverTop", g["cover_top"])
        f.set_int(lay, "titleTop", g["title_top"])
        f.set_int(lay, "toolbarTop", g["toolbar_top"])
        f.set_int(lay, "lineCenter", g["line_center"])
        f.set_int(lay, "timesTop", g["times_top"])
        f.set_int(lay, "transportTop", g["transport_top"])
        if not f.bool(lay, "keyboardLayout"):
            strip = g["strip_h"] if p.bars_under_lyrics() else 0
            f.set_int(lay, "stageBottom", g["stage_bottom"] - strip)

    def text_width(self, full):
        if self.centered:
            return max(0, full - 2 * _dp(self.TITLE_CENTER_PAD))
        return max(0, full - _dp(self.LYRICS_BTN) - _dp(12))

    def text_start(self):
        left = self.edges()[0]
        return left + _dp(self.TITLE_CENTER_PAD) if self.centered else left

    def seek_width(self, full):
        return full

    def controls_width(self, full):
        return full

    def fades_more(self):
        return False  # moreButton lives in the bottom action tray (handled by faded_in_lyrics)

    def lyrics_spot(self):
        _, right, _ = self.edges()
        size = _dp(self.LYRICS_BTN)
        return right - size, self.beside_title(size)

    def lyrics_back_spot(self):
        return self.lyrics_spot()

    def more_spot(self):
        p = self.p
        left, right, _ = self.edges()
        gap = _dp(self.TRAY_GAP)
        slot_w = max(1, (right - left - 3 * gap) // 4)
        top = p.plugin.layout_fields.int(p.layout, "toolbarTop")
        return left + 3 * (slot_w + gap), top

    def place_mode_buttons(self):
        p = self.p
        size = _dp(self.LYRICS_BTN)
        x, top = self.lyrics_spot()
        p.lyricsButton.layout(x, top, x + size, top + size)
        p.lyrics_slot = (x, top)
        p.queueButton.layout(0, 0, 0, 0)

    def measure_page(self, measure):
        _BaseStartStyle.measure_page(self, measure)
        p = self.p
        left, right, _ = self.edges()
        full = max(0, right - left)
        measure(p.lyricsButton, _dp(self.LYRICS_BTN), _dp(self.LYRICS_BTN))
        top_btn = getattr(p, "m3e_top_right_btn", None)
        if top_btn is not None:
            measure(top_btn, _dp(BUTTON), _dp(BUTTON))
        tray_h = self._tray_h()
        tray = getattr(p, "m3e_tray", None)
        if tray is not None:
            measure(tray, full, tray_h)
        gap = _dp(self.TRAY_GAP)
        slot_w = max(1, (full - 3 * gap) // 4)
        for btn in self._tray_buttons():
            if btn is not None:
                measure(btn, slot_w, tray_h)

    def controls_colors(self, args, colors):
        """M3E reactive transport colors from real cover pixels (secondaryContainer skips, primaryContainer play)."""
        if colors is None:
            return
        pal = self._m3e_palette(colors)
        args[0] = JInteger(int(pal["secondary_container"]))
        args[1] = JInteger(int(pal["on_secondary_container"]))
        args[2] = JInteger(int(pal["primary_container"]))
        args[3] = JInteger(int(pal["on_primary_container"]))

    def lyrics_background(self, colors):
        if colors is None:
            return
        self._apply_lyrics_button(self._m3e_palette(colors))

    def decorate(self, colors):
        """Applies real-cover M3E tonal palette across top bar, metadata lyrics button, quality pill, transport, and tray."""
        if colors is None:
            return
        from . import m3e
        p = self.p
        m3e.apply_java(p.plugin)
        pal = self._m3e_palette(colors)
        self._sync_frame_surface(pal)
        on_surface = int(pal["on_surface"])
        on_surface_var = int(pal["on_surface_var"])
        if p.headerTitle is not None:
            p.headerTitle.setTextColor(on_surface)
        if p.headerSubtitle is not None:
            p.headerSubtitle.setTextColor(on_surface_var)
        if p.collapseButton is not None:
            self._strip_collapse_disc()
            self._tint_view("m3e_collapse", p.collapseButton, on_surface)
        if getattr(p, "remote_button", None) is not None:
            self._tint_view("m3e_remote", p.remote_button, on_surface)
        self.m3e_decorate_transport(colors)
        self.m3e_update_top_right(colors)
        self.m3e_apply_tray(colors)
        self.m3e_style_quality_pill(colors)
        self._apply_lyrics_button(pal)

    def _stow_header(self, lying):
        """Lying down there is no room for the header's two lines. Standing up again they come back once: other code
        hides them too (the open lyrics, a tab over the player), and bringing them back on every layout with a
        requestLayout laid the whole player out again on every frame, 12 times a second on a still screen."""
        p = self.p
        lines = [view for view in (p.headerTitle, p.headerSubtitle) if view is not None]
        if lying:
            p.m3e_header_stowed = True
            for view in lines:
                view.setVisibility(4)
                view.layout(0, 0, 0, 0)
        elif getattr(p, "m3e_header_stowed", False):
            p.m3e_header_stowed = False
            for view in lines:
                if view.getVisibility() == 4 and (view is p.headerTitle or str(view.getText() or "")):
                    view.setVisibility(0)

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        content_left, content_width = p.content_span()
        content_right = content_left + content_width
        content_top = f.int(lay, "contentTop")
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")

        # Top bar: bare collapse + configurable action; landscape hides header label and flips collapse when P-138 OFF.
        size = _dp(BUTTON)
        header_h = p.land["header_h"] if p.landscape and p.land is not None else _dp(HEADER_H)
        top_y = content_top + (header_h - size) // 2
        pad = _dp(self.margin)
        bar_left_x = content_left + pad
        bar_right_x = content_right - pad - size
        top_btn = getattr(p, "m3e_top_right_btn", None)
        flip_top = p.landscape and not self._is_p138()
        if p.collapseButton is not None:
            if p.collapseButton.getVisibility() != 0:
                p.collapseButton.setVisibility(0)
            cw = p.collapseButton.getMeasuredWidth() or size
            ch = p.collapseButton.getMeasuredHeight() or size
            cy = content_top + (header_h - ch) // 2
            cx = (content_right - pad - cw) if flip_top else bar_left_x
            put(p.collapseButton, cx, cy)
        if top_btn is not None:
            if top_btn.getVisibility() != 0:
                top_btn.setVisibility(0)
            put(top_btn, bar_left_x if flip_top else bar_right_x, top_y)
        if getattr(p, "remote_button", None) is not None:
            rx = (bar_left_x + size + _dp(4)) if flip_top else (bar_right_x - size - _dp(4))
            put(p.remote_button, rx, top_y)
        self._stow_header(p.landscape)

        # Metadata row: title & artist respect m3e_title_align; lyricsButton sits on the right (place_mode_buttons).
        centered = self.centered
        text_left = left + _dp(self.TITLE_CENTER_PAD) if centered else left
        put(p.titleView, text_left, title_top)
        artist_x = text_left - _dp(self.artist_bleed if centered else 6)
        put(p.artistView, artist_x, title_top + self.author_top())
        p.album.layout(0, 0, 0, 0)
        p.profileButton.layout(0, 0, 0, 0)

        # Seek bar, times row, inline quality pill, reactive transport.
        put(p.seekBar, left, line_center - _dp(SEEK_LINE))
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        self.m3e_place_quality_pill(put)
        put(p.controlsView, left, transport_top)

        # 4-button Connected Button Group action tray: shuffle, like, repeat, more.
        tray_h = self._tray_h()
        tray = getattr(p, "m3e_tray", None)
        if tray is not None:
            put(tray, left, toolbar_top)
            if p.landscape and tray.getVisibility() != 0 and p.plugin.sheet_fields.float(p.sheet, "modeProgress") < 0.5:
                tray.setVisibility(0)
                tray.setAlpha(1.0)
        gap = _dp(self.TRAY_GAP)
        slot_w = max(1, (right - left - 3 * gap) // 4)
        for idx, btn in enumerate(self._tray_buttons()):
            if btn is None:
                continue
            bx = left + idx * (slot_w + gap)
            bw = slot_w
            if tray is not None and idx < tray.getChildCount():
                seg = tray.getChildAt(idx)
                if seg is not None and seg.getWidth() > 0:
                    bx = left + seg.getLeft()
                    bw = seg.getWidth()
            btn.layout(bx, toolbar_top, bx + bw, toolbar_top + tray_h)
            if p.landscape and btn.getVisibility() != 0:
                btn.setVisibility(0)

        self.stow((p.add, p.volume, p.equalizer, p.speedButton, getattr(p, "queue_tool", None)))
        self.place_mode_buttons()

    def recenter(self, progress=None):
        """Keep title and artist aligned at full textWidth (left or symmetric-padded center), never shifted for compact cover."""
        p = self.p
        sf, f = p.plugin.sheet_fields, p.plugin.layout_fields
        if progress is None:
            progress = sf.float(p.sheet, "modeProgress")
        if progress > 0.0:
            text_w = f.int(p.layout, "textWidth")
            for switcher, bleed in ((p.titleView, 0), (p.artistView, 2 * _dp(self.artist_bleed))):
                if switcher is None:
                    continue
                lp = switcher.getLayoutParams()
                if lp is not None and text_w > 0 and lp.width != text_w + bleed:
                    lp.width = text_w + bleed
                    switcher.setLayoutParams(lp)
        for switcher in (p.titleView, p.artistView):
            if switcher is not None:
                switcher.setTranslationX(0.0)

    def faded_in_lyrics(self):
        return tuple(b for b in self._tray_buttons() if b is not None)

    def lyrics_layout(self, progress):
        _BaseStartStyle.lyrics_layout(self, progress)
        p = self.p
        tray = getattr(p, "m3e_tray", None)
        if p.landscape and progress < 0.5:
            if tray is not None:
                tray.setAlpha(1.0)
                if tray.getVisibility() != 0:
                    tray.setVisibility(0)
        else:  # the lyrics take the whole screen lying down too
            fading = max(0.0, 1.0 - progress * 1.6)
            hidden = progress >= 0.5
            if tray is not None:
                tray.setAlpha(fading)
                if (tray.getVisibility() != 0) != hidden:
                    tray.setVisibility(4 if hidden else 0)
            for btn in self._tray_buttons():
                if btn is not None:
                    btn.setAlpha(fading)
        try:
            pal = self._m3e_palette()
            self._apply_lyrics_button(pal)
            from . import m3e
            if self.m3e_top_right_action() == m3e.TOP_LYRICS:
                self.m3e_update_top_right()
        except Exception:
            pass


class MornyeWebStyle(_BaseStartStyle):
    """Mornye's player as its web prototype drew it (app.html in Mornye Player), kept for Succubus, which grew from it: a big bold title at the start with the heart at the end of
    its row, a thin flat progress line with the times under it, shuffle and repeat at the ends of the transport
    around a solid play button, a row of tools at the bottom, the blurred cover behind it all."""
    look = MornyeWebLook

    key = DESIGN_MORNYE
    margin = 26.0
    title_sp = 23.0
    artist_sp = 16.0
    containers = False
    wave = False
    backdrop = BACKDROP_VIVID
    cover_shadow = True
    more_in_header = True
    under, cover_gap = 8.0, 18.0
    over_tools, over_seek = 12.0, 22.0
    TIMES_GAP = 12.0

    def cover_radius(self, chosen):
        return 22.0

    def controls_width(self, full):
        return full - 2 * (_dp(BUTTON) + _dp(4))

    def decorate(self, colors):
        ClassicStyle.decorate(self, colors)

    def controls_colors(self, args, colors):
        """Mornye's play button is solid in the text's color with the icon in the background's; the skips are bare."""
        icon = int(args[1])
        solid = int(colors.text) if colors is not None else icon
        hole = int(colors.background) if colors is not None else 0
        args[0] = JInteger(0)
        args[2] = JInteger(solid)
        args[3] = JInteger(hole)

    def more_spot(self):
        return self.header_spot(0)

    def like_spot(self):
        _, right, _ = self.edges()
        size = _dp(BUTTON)
        return right - size, self.beside_title(size)

    def lyrics_back_spot(self):
        return self.like_spot()  # the heart fades with the lyrics open: the way back takes its place

    def row_x(self, index, count=5):
        left, right, _ = self.edges()
        gap = (right - left - _dp(BUTTON)) / float(count - 1)
        return int(round(left + index * gap))

    def lyrics_x(self):
        return self.row_x(0)

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        size = _dp(BUTTON)
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")
        put(p.titleView, left, title_top)
        put(p.artistView, left - _dp(6), title_top + self.author_top())
        p.album.layout(0, 0, 0, 0)
        put(p.like, *self.like_spot())
        put(p.moreButton, *self.header_spot(0))
        put(p.remote_button, *self.header_spot(1))
        p.profileButton.layout(0, 0, 0, 0)
        put(p.seekBar, left, line_center - _dp(SEEK_LINE))
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        center_y = transport_top + (p.controlsView.getMeasuredHeight() - size) // 2
        put(p.shuffleButton, left, center_y)
        put(p.repeatButton, right - size, center_y)
        put(p.controlsView, left + size + _dp(4), transport_top)
        for index, view in ((1, p.add), (2, p.speedButton), (3, p.volume), (4, p.equalizer)):
            put(view, self.row_x(index), toolbar_top)
        self.place_mode_buttons()

    def faded_in_lyrics(self):
        return (self.p.like,)

    def lyrics_layout(self, progress):
        _BaseStartStyle.lyrics_layout(self, progress)
        if self.p.landscape:
            if self.p.like is not None and self.p.like.getVisibility() != 0:
                self.p.like.setVisibility(0)
            return
        # the lyrics button waits where the heart was: a disabled heart still takes the taps meant for it
        like = self.p.like
        if like is not None:
            hidden = progress >= 0.6
            if (like.getVisibility() != 0) != hidden:
                like.setVisibility(4 if hidden else 0)


class MornyeStyle(MornyeWebStyle):
    """Mornye's player as the Flutter app draws it (mornye_player_layout.dart, player_playback_controls.dart; ID-16):
    a centered drag handle in the header, 12 dp cover with deep pause shrink, the title (20 sp) and the author
    (18 sp) at the start with heart and ⋯ at the end of their row, a translucent white capsule seek bar with time
    left and the quality pill centered between the times, large bare transport glyphs (shuffle/repeat moved to the
    queue), a volume slider under the transport, and the bottom tools centered over 72-80% of the width."""
    look = MornyeLook

    tab_marker = "none"  # avoid a second pill alongside the centered main button
    margin = 28.0
    title_sp = 20.0
    artist_sp = 18.0
    seek = SEEK_APPLE
    more_in_header = False
    handle_only = True
    keep_collapse = True
    always_remote = True
    inline_quality_pill = True
    pill_in_lyrics = True
    backdrop = BACKDROP_MUTED
    deep_pause = True
    pause_scale = 0.86
    shadow_pause = True
    time_left = True
    big_transport = True
    volume_slider = True
    queue_tool = True
    strip_shift = 0.0  # the title stays with the lyrics open: they end over it
    menu_tools = ("add", "speed")
    ROW_SPAN = 0.72  # of the row's width, centered
    ROW_SPAN_4 = 0.80  # when Mornye Link's remote button joins the bottom row
    ROW = ("lyricsButton", "equalizer", "remote_button", "queue_tool")
    blocks = ("cover", "title", "seek", "play", "volume", "tools")
    cover_gap, over_tools, over_volume = 24.0, 6.0, 4.0

    def controls_width(self, full):
        return full

    def volume_box(self):
        left, right, _ = self.edges()
        return left - _dp(9), right + _dp(6)

    def bottom_tools(self):
        p = self.p
        remote = getattr(p, "remote_button", None)
        if remote is not None:
            return ("lyricsButton", "equalizer", "remote_button", "queue_tool")
        return ("lyricsButton", "equalizer", "queue_tool")

    def tools_x(self, index):
        """Centers the bottom action buttons over ROW_SPAN (or ROW_SPAN_4 with remote) of the width."""
        left, right, _ = self.edges()
        width = right - left
        tools = self.bottom_tools()
        count = len(tools)
        span = width * (self.ROW_SPAN_4 if count >= 4 else self.ROW_SPAN)
        start = left + (width - span) / 2.0
        return int(round(start + index * (span - _dp(BUTTON)) / float(max(1, count - 1))))

    def lyrics_x(self):
        return self.tools_x(0)

    def lyrics_back_spot(self):
        if self.tools_gone():
            return self.like_spot()
        return self.lyrics_x(), self.p.plugin.layout_fields.int(self.p.layout, "toolbarTop")  # the tools stay: so does it

    def faded_in_lyrics(self):
        return (self.p.like,) if self.tools_gone() else ()  # the way back takes the heart's place

    def fades_more(self):
        return False  # the title's row stays with the lyrics open

    def lyrics_layout(self, progress):
        _BaseStartStyle.lyrics_layout(self, progress)  # the heart stays too

    def cover_radius(self, chosen):
        return 12.0

    def text_width(self, full):
        return full - 2 * (_dp(BUTTON) + _dp(4)) - _dp(4)

    def decorate(self, colors):
        MornyeWebStyle.decorate(self, colors)
        self.color_volume_line(colors)
        self.color_drag_handle(colors)

    def controls_colors(self, args, colors):
        ClassicStyle.controls_colors(self, args, colors)  # bare glyphs, play too

    def more_spot(self):
        return MornyeWebStyle.like_spot(self)  # at the row's end

    def like_spot(self):
        x, top = self.more_spot()
        return x - _dp(BUTTON) - _dp(4), top

    def measure_page(self, measure):
        MornyeWebStyle.measure_page(self, measure)
        line = getattr(self.p, "volume_line", None)
        if line is not None:
            start, end = self.volume_box()
            measure(line, end - start, _dp(VOLUME_H))
        handle = getattr(self.p, "mornye_handle", None)
        if handle is not None:
            measure(handle, _dp(self.HANDLE_W + 20), _dp(24))

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")
        self._hide_header_views()
        handle = getattr(p, "mornye_handle", None)
        if handle is not None:
            if handle.getVisibility() != 0:
                handle.setVisibility(0)
            c_left, c_w = p.content_span()
            hx = c_left + (c_w - handle.getMeasuredWidth()) // 2
            hy = f.int(lay, "contentTop") + _dp(8)
            put(handle, hx, hy)
        put(p.titleView, left, title_top)
        put(p.artistView, left - _dp(6), title_top + self.author_top())
        p.album.layout(0, 0, 0, 0)
        put(p.like, *self.like_spot())
        put(p.moreButton, *self.more_spot())
        p.profileButton.layout(0, 0, 0, 0)
        put(p.seekBar, left, line_center - _dp(SEEK_LINE))
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        put(p.controlsView, left, transport_top)
        line = getattr(p, "volume_line", None)
        if line is not None:
            top = self.volume_top
            if p.landscape or top is None:
                self.stow((line,))
            else:
                if line.getVisibility() != 0:
                    line.setVisibility(0)
                put(line, self.volume_box()[0], top)
        tools = self.bottom_tools()
        for index, name in enumerate(tools):
            if name != "lyricsButton":
                view = getattr(p, name, None)
                if view is not None:
                    if name != "queue_tool" and view.getVisibility() != 0:
                        view.setVisibility(0)
                    put(view, self.tools_x(index), toolbar_top)
        self.stand("queue_tool", self.queue_shown())
        self.place_mode_buttons()
        if getattr(p, "remote_button", None) is not None and "remote_button" not in tools:
            p.remote_button.layout(0, 0, 0, 0)
        self.stow((p.add, p.speedButton, p.volume, p.shuffleButton, p.repeatButton))
        self.hide_tools()


class SuccubusStyle(MornyeWebStyle):
    """The player as Succubus drew it in its webview days (app.html of mornye_player), made of the native views:
    the cover's colors blurred behind under a dark shade, "Сейчас играет" in small capitals over the list's name,
    a big cover with 22 dp corners and a deep shadow, the title, the author and the album centered between the
    heart (at the start) and the ⋯ (at the end), the quality pill over them, a thin flat line with the times under
    it, shuffle and repeat at the ends of the transport around a round solid play button with a shadow, and a row
    of tools spread over the width with their names under them. The lyrics keep the player's backdrop and the
    text block where it is. With the lyrics open the lyrics button rises from the bottom row into the heart's
    place, lit, and the rest goes down: the tools fade, the text block and the transport take the tools' place,
    and the lyrics fade out softly at both ends."""

    add_ringed = False  # the icon is a circle already, like the tools beside it
    look = SuccubusLook  # Mornye's screens with Sculpt's tiles for authors, albums and genres (P-34)

    key = DESIGN_SUCCUBUS
    margin = 26.0
    title_sp = 23.0
    artist_sp = 16.0
    centered = True
    shows_album = True
    artist_bleed = 6.0
    backdrop = BACKDROP_VIVID
    shade = True
    round_play = True
    seek = SEEK_COMET  # a comet: the played part fades toward the start, the head glows in the cover's color
    now_playing = True
    lyrics_backdrop = False
    tab_marker = "floor"
    land_tool_labels = True
    NAME_H = 14.0  # a name under its button
    TOOLS_H = (NAME_H, BUTTON)
    # with the lyrics open the line and the transport go down into the tools' row, and the title and the author into the
    # album's line, as far again
    FREED = {"tools": BUTTON + NAME_H - 6.0, "title": ALBUM_H}
    FADES = ("tools",)
    ROW = ("lyricsButton", "add", "speedButton", "volume", "equalizer")
    under = 6.0  # the name hangs 6 dp into the button's box (its icon is 24 dp in 40) and ends 6 dp over the tab bar
    over_tools, over_seek, over_play = 10.0, 18.0, 8.0
    strip_shift, strip_over = LYRICS_SHIFT, 8.0
    lyrics_follows = True  # place_mode_buttons moves the lyrics button with the mode change (lyrics_button)
    LYRICS_ROOM = 12.0  # the lyrics reach this much further down still, over the pill's and the album's place
    LEAVE = 20.0  # dp: what goes with the lyrics open slides this much down as it fades
    lyrics_edges = (44.0, 56.0)  # the top one as tall as the lyrics' corner button: a line at rest stays clear of it
    tool_names = (("lyricsButton", "Текст"), ("add", "Добавить"), ("speedButton", "Скорость"), ("volume", "Громкость"),
                  ("equalizer", "Звук"))
    header_queue = True  # the row keeps its five names
    menu_tools = ()
    NAME_W = 64.0
    SIDE_GAP = 4.0  # between the heart or the ⋯ and the text

    def tool_row(self):
        """The bottom row, start to end."""
        return tuple(name for name, _ in self.tool_names)

    def side(self):
        """Room the heart takes on the left of the text, and the ⋯ on its right."""
        return _dp(BUTTON) + _dp(self.SIDE_GAP)

    def text_width(self, full):
        return full - 2 * self.side()

    def text_start(self):
        return self.edges()[0] + self.side()

    def row_x(self, index):
        """The tools spread with even room around each (flex's space-around in the webview)."""
        left, right, _ = self.edges()
        count = len(self.tool_row())
        center = left + (index + 0.5) * (right - left) / float(count)
        return int(round(center - _dp(BUTTON) / 2.0))

    def title_row_top(self):
        """The heart and the ⋯ stand level with the title and the author's lines."""
        return self.beside_title(_dp(BUTTON))

    def more_spot(self):
        _, right, _ = self.edges()
        return right - _dp(BUTTON), self.title_row_top()

    def lyrics_back_spot(self):
        """The heart's place: the lyrics button takes it with the lyrics open (and drops with the title's row)."""
        return self.edges()[0], self.title_row_top()

    def place_mode_buttons(self):
        if self.tools_gone():
            self.park_lyrics()
            return
        p = self.p
        x = self.row_x(self.tool_row().index("lyricsButton"))
        top = p.plugin.layout_fields.int(p.layout, "toolbarTop")
        size = _dp(BUTTON)
        p.lyricsButton.layout(x, top, x + size, top + size)
        p.lyrics_slot = (x, top)
        p.queueButton.layout(0, 0, 0, 0)  # the queue is the first tab of the bottom panel
        self.lyrics_button(self.progress())

    def progress(self):
        p = self.p
        try:
            return max(0.0, min(1.0, p.plugin.sheet_fields.float(p.sheet, "modeProgress")))
        except Exception:
            return 0.0

    def lyrics_background(self, colors):
        """A soft halo in the accent (the icon's color when open) behind the lyrics button, fading to nothing at its
        edge: it shows while the lyrics are open, under the usual ripple. Not the M3E grey disc."""
        from . import theme_colors
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        p = self.p
        accent = int(theme_colors.accent(colors, plugin=p.plugin, area="controls"))
        text_c = int(colors.text)
        layers = getattr(self, "_lyrics_layers", None)
        if layers is not None and getattr(self, "_ripple_text", None) == text_c:
            if getattr(self, "_glow_accent", None) != accent:
                self._glow_accent = accent
                self.glow.setColors(jarray(jint)([ColorUtils.setAlphaComponent(accent, 120), ColorUtils.setAlphaComponent(accent, 56),
                                                  ColorUtils.setAlphaComponent(accent, 0)]))
                self.dot.setColor(accent)
            return
        self._ripple_text = text_c
        self._glow_accent = accent
        if layers is not None:
            try:
                self._ripple.setColor(jclass("android.content.res.ColorStateList").valueOf(
                    ColorUtils.setAlphaComponent(text_c, 40)))
                self.glow.setColors(jarray(jint)([ColorUtils.setAlphaComponent(accent, 120), ColorUtils.setAlphaComponent(accent, 56),
                                                  ColorUtils.setAlphaComponent(accent, 0)]))
                self.dot.setColor(accent)
                return
            except Exception:
                pass
        Drawable = jclass("android.graphics.drawable.Drawable")
        glow = jclass("android.graphics.drawable.GradientDrawable")()
        glow.setShape(1)  # oval
        glow.setGradientType(1)  # radial, from the middle
        glow.setGradientRadius(float(_dp(BUTTON / 2.0)))
        glow.setColors(jarray(jint)([ColorUtils.setAlphaComponent(accent, 120), ColorUtils.setAlphaComponent(accent, 56),
                                     ColorUtils.setAlphaComponent(accent, 0)]))
        ripple = jclass("org.telegram.ui.ActionBar.Theme").createSelectorDrawable(
            ColorUtils.setAlphaComponent(text_c, 40), 1)
        dot = jclass("android.graphics.drawable.GradientDrawable")()  # "Свечение": a dot under a lit button
        dot.setShape(1)
        dot.setColor(accent)
        layers = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([glow, dot, ripple]))
        layers.setLayerSize(1, _dp(4), _dp(4))
        layers.setLayerGravity(1, 81)  # Gravity.BOTTOM | CENTER_HORIZONTAL
        layers.setLayerInsetBottom(1, _dp(1))
        p.lyricsButton.setBackground(layers)
        self.glow = glow
        self.dot = dot
        self._ripple = ripple
        self._lyrics_layers = layers
        try:
            progress = p.plugin.sheet_fields.float(p.sheet, "modeProgress")
        except Exception:
            progress = 0.0
        self.light(progress)

    def light(self, progress):
        progress = max(0.0, min(1.0, progress))
        for lit in (getattr(self, "glow", None), getattr(self, "dot", None)):
            if lit is not None:
                lit.setAlpha(int(255 * progress))
        label = (getattr(self.p, "tool_labels", None) or {}).get("lyricsButton")
        names = getattr(self, "names", None)
        if label is not None and names is not None:  # its name brightens with it
            color = int(jclass("androidx.core.graphics.ColorUtils").blendARGB(names[0], names[1], progress))
            if getattr(self, "_last_lit_text", None) != color:
                self._last_lit_text = color
                label.setTextColor(color)

    def controls_colors(self, args, colors):
        """The play is a circle in the accent with its icon in the color made for it; the skips are bare."""
        from . import theme_colors
        icon = int(args[1])
        args[0] = JInteger(0)
        if colors is not None:
            tg = theme_colors.palette(colors, plugin=self.p.plugin, area="controls")
            args[2] = JInteger(int(tg["accent"]) if tg is not None else int(colors.accent))
            args[3] = JInteger(int(tg["onAccent"]) if tg is not None else int(colors.onAccent))
        else:
            args[2] = JInteger(icon)
            args[3] = JInteger(0)

    def halo_color(self, colors):
        from . import theme_colors
        return int(theme_colors.accent(colors, plugin=self.p.plugin, area="controls"))

    def decorate(self, colors):
        MornyeWebStyle.decorate(self, colors)
        self.color_tool_names(colors)
        text_c = int(colors.text)
        if getattr(self, "_succ_text", None) != text_c:
            self._succ_text = text_c
            self.names = (jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 153), text_c)
            p = self.p
            p._lyrics_at_zero = False
            try:
                self.light(p.plugin.sheet_fields.float(p.sheet, "modeProgress"))
            except Exception:
                pass

    def measure_page(self, measure):
        MornyeWebStyle.measure_page(self, measure)  # the lyrics already lengthened by lyrics_more
        p = self.p
        for label in (getattr(p, "tool_labels", None) or {}).values():
            measure(label, _dp(self.NAME_W), _dp(self.NAME_H))
        if not p.landscape:
            measure(p.lyricsView, p.lyricsView.getMeasuredWidth(), p.lyricsView.getMeasuredHeight() + _dp(self.LYRICS_ROOM))

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        size = _dp(BUTTON)
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")
        row_top = self.title_row_top()
        put(p.like, left, row_top)
        put(p.moreButton, right - size, row_top)
        text_left = self.text_start()
        put(p.titleView, text_left, title_top)
        put(p.artistView, text_left - _dp(self.artist_bleed), title_top + self.author_top())
        if p.landscape and p.land is not None and not p.land["show_album"]:
            p.album.layout(0, 0, 0, 0)
        else:
            put(p.album, text_left, title_top + self.album_top())
        self.place_header_tools(put)
        p.profileButton.layout(0, 0, 0, 0)
        put(p.seekBar, left, line_center - _dp(SEEK_LINE))
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        center_y = transport_top + (p.controlsView.getMeasuredHeight() - size) // 2
        put(p.shuffleButton, left, center_y)
        put(p.repeatButton, right - size, center_y)
        put(p.controlsView, left + size + _dp(4), transport_top)
        row = self.tool_row()
        for index, name in enumerate(row):
            if name != "lyricsButton":
                put(getattr(p, name), self.row_x(index), toolbar_top)
        self.stand("queue_tool", self.queue_shown())
        self.place_mode_buttons()
        labels = getattr(p, "tool_labels", None) or {}
        self.hide_tools()
        show_tool_labels = not (self.tools_gone() or p.landscape and p.land is not None and not p.land["show_tool_labels"])
        top = toolbar_top + size - _dp(2)
        for name, label in labels.items():
            if show_tool_labels and name in row:
                center = self.row_x(row.index(name)) + size // 2
                put(label, center - _dp(self.NAME_W) // 2, top)
                if label.getVisibility() != 0:
                    label.setVisibility(0)
            else:
                label.layout(0, 0, 0, 0)
                if (name not in row or self.tools_gone()) and label.getVisibility() == 0:
                    label.setVisibility(4)  # a view of no size still draws its words
        self.recenter()

    def recenter(self, progress=None):
        """The title and the author stay in the middle of the row. With the lyrics open the client lays their
        switchers out again, narrower and further left (room for its small cover): the text is moved back."""
        MornyeWebStyle.recenter(self, progress)
        left, right, _ = self.edges()
        middle = (left + right) / 2.0
        for switcher in (self.p.titleView, self.p.artistView):
            label = switcher.getTextView()
            if label is not None and label.getWidth() > 0:
                at = middle - label.getWidth() / 2.0 if self.centered else self.text_start() - label.getPaddingLeft()
                switcher.setTranslationX(float(at - switcher.getLeft() - label.getLeft()))

    def faded_in_lyrics(self):
        if self.tools_gone():
            return (self.p.like,)
        return (self.p.like,) + tuple(getattr(self.p, name) for name in self.tool_row() if name != "lyricsButton")

    def lyrics_layout(self, progress):
        """With the lyrics open only the title, the author, the ⋯, the line, the transport and the lyrics button
        (in the header) stay: the heart, the album, the quality pill and the tools slide down and fade, the line and
        the transport go down into the tools' row, and the text block drops as far and into the album's line, so
        the lyrics get the room."""
        _BaseStartStyle.lyrics_layout(self, progress)  # the blocks' drops
        p = self.p
        if p.landscape:
            # In landscape lyrics sit on the left; keep right-pane controls upright and just light the lyrics button.
            labels = getattr(p, "tool_labels", None) or {}
            for view in self.faded_in_lyrics():
                if view is not None:
                    view.setTranslationY(0.0)
                    view.setAlpha(1.0)
                    if view.getVisibility() != 0:
                        view.setVisibility(0)
            for label in labels.values():
                label.setTranslationY(0.0)
                label.setAlpha(1.0)
            for view in (p.seekBar, p.timeView, p.durationView, p.shuffleButton, p.repeatButton, p.controlsView,
                         p.album, p.moreButton):
                if view is not None:
                    view.setTranslationY(0.0)
            p.album.setAlpha(1.0)
            quality = getattr(p, "quality", None)
            if quality is not None and quality.view is not None:
                quality.view.setTranslationY(0.0)
            self.light(progress)
            return
        leave = float(_dp(self.LEAVE) * progress)
        fading = max(0.0, 1.0 - progress * 1.6)
        hidden = progress >= 0.6  # faded, out of touch as well
        labels = getattr(p, "tool_labels", None) or {}
        for view in self.faded_in_lyrics():
            if view is None:
                continue
            view.setTranslationY(leave)
            view.setAlpha(fading)  # set, not multiplied: the client animates only some of them
            if (view.getVisibility() != 0) != hidden:
                view.setVisibility(4 if hidden else 0)
        for name, label in labels.items():  # the lyrics button's name too: the button goes up without it
            label.setTranslationY(leave)
            label.setAlpha(fading)
        p.album.setTranslationY(leave)  # its alpha follows the lyrics already (TransitionsHook)
        quality = getattr(p, "quality", None)
        if quality is not None and quality.view is not None:
            quality.view.setTranslationY(leave if quality.where() != 2 else 0.0)
        p.moreButton.setTranslationY(float(_dp(self.drop("title")) * progress))  # with the title's line
        self.light(progress)



class _StartRowStyle(_BaseStartStyle):
    """Common to the streaming services' layouts: text at the start, buttons in the title's row, a thin flat line with
    the times under it, shuffle and repeat at the ends of the transport around a solid play button, a row of tools
    at the bottom. Subclasses give the numbers and which buttons go where."""

    containers = False
    wave = False
    cover_shadow = True
    more_in_header = True
    tab_labels = True
    tab_marker = "none"
    title_row = ()  # attribute names of the buttons at the end of the title's row, outermost first
    tools = ()  # attribute names of the bottom row, start to end ("lyricsButton" for the lyrics)
    menu_tools = ()
    spread_tools = True  # the bottom row from edge to edge, or packed at the start
    strip_shift = 0.0  # the title stays with the lyrics open: the visualizer's strip stands on it, over the artist
    STRIP_ROOM = 44.0  # dp: the lyrics end this much higher while the strip is there, so the bars stay clear of them

    def controls_colors(self, args, colors):
        """A solid play button in the text's color with the icon in the background's; the skips bare."""
        icon = int(args[1])
        args[0] = JInteger(0)
        args[2] = JInteger(int(colors.text) if colors is not None else icon)
        args[3] = JInteger(int(colors.background) if colors is not None else 0)

    def decorate(self, colors):
        ClassicStyle.decorate(self, colors)

    def controls_width(self, full):
        return full - 2 * (_dp(BUTTON) + _dp(4))

    def text_width(self, full):
        return full - len(self.title_row) * (_dp(BUTTON) + _dp(4)) - _dp(4)

    def measure_page(self, measure):
        _BaseStartStyle.measure_page(self, measure)
        p = self.p
        visualizer = getattr(p, "visualizer", None)
        if not p.landscape and visualizer is not None and visualizer.strip_under_lyrics():
            lyrics = p.lyricsView
            measure(lyrics, lyrics.getMeasuredWidth(), max(_dp(64), lyrics.getMeasuredHeight() - _dp(self.STRIP_ROOM)))

    def more_spot(self):
        return self.header_spot(0)

    def row_spot(self, index):
        """The index-th button from the end of the title's row."""
        _, right, _ = self.edges()
        size = _dp(BUTTON)
        return right - size - index * (size + _dp(4)), self.beside_title(size)

    def lyrics_back_spot(self):
        if self.tools_gone() and "like" in self.title_row:
            return self.row_spot(self.title_row.index("like"))
        return self.lyrics_x(), self.p.plugin.layout_fields.int(self.p.layout, "toolbarTop")  # the tools stay: so does it

    def tool_x(self, index):
        left, right, _ = self.edges()
        count = len(self.tools)
        if self.spread_tools and count > 1:
            return int(round(left + index * (right - left - _dp(BUTTON)) / float(count - 1)))
        step = _dp(BUTTON) + _dp(8)
        if count > 1:
            step = min(step, max(0, (right - left - _dp(BUTTON)) // (count - 1)))
        return left + index * step

    def lyrics_x(self):
        return self.tool_x(list(self.tools).index("lyricsButton")) if "lyricsButton" in self.tools else -_dp(BUTTON) * 2

    def faded_in_lyrics(self):
        return (self.p.like,) if self.tools_gone() and "like" in self.title_row else ()  # the way back takes its place

    def place_page(self, put):
        p = self.p
        f = p.plugin.layout_fields
        lay = p.layout
        left, right, _ = self.edges()
        size = _dp(BUTTON)
        title_top = f.int(lay, "titleTop")
        toolbar_top = f.int(lay, "toolbarTop")
        line_center = f.int(lay, "lineCenter")
        times_top = f.int(lay, "timesTop")
        transport_top = f.int(lay, "transportTop")
        put(p.titleView, left, title_top)
        put(p.artistView, left - _dp(6), title_top + self.author_top())
        p.album.layout(0, 0, 0, 0)
        for index, name in enumerate(self.title_row):
            put(getattr(p, name), *self.row_spot(index))
        put(p.moreButton, *self.header_spot(0))
        self.place_header_tools(put, 1)
        p.profileButton.layout(0, 0, 0, 0)
        put(p.seekBar, left, line_center - _dp(SEEK_LINE))
        put(p.timeView, left, times_top)
        put(p.durationView, right - _dp(TIME_WIDTH), times_top)
        center_y = transport_top + (p.controlsView.getMeasuredHeight() - size) // 2
        put(p.shuffleButton, left, center_y)
        put(p.repeatButton, right - size, center_y)
        put(p.controlsView, left + size + _dp(4), transport_top)
        for index, name in enumerate(self.tools):
            if name != "lyricsButton":
                put(getattr(p, name), self.tool_x(index), toolbar_top)
        self.stand("queue_tool", self.queue_shown())
        self.place_mode_buttons()
        self.hide_tools()


class SpotifyStyle(_StartRowStyle):
    """After Spotify's Now Playing: the cover's color running down into the dark (a gradient, not a blur), a big
    cover with small corners, a bold title at the start with the plus and the heart at the end of its row, a thin
    line with the times under it, shuffle | prev, a white round play, next | repeat, and small tools at the bottom.
    Corners in the tabs' screens are small, the tab bar has labels and no marker: the open tab is just brighter."""
    look = SpotifyLook

    key = DESIGN_SPOTIFY
    margin = 24.0
    title_sp = 22.0
    artist_sp = 15.0
    backdrop = BACKDROP_GRADIENT
    shape_scale = 0.35
    title_row = ("like", "add")
    ROW = ("lyricsButton", "speedButton", "volume", "equalizer")
    under, cover_gap = 8.0, 28.0
    over_tools, over_seek, over_play = 8.0, 20.0, 6.0
    TIMES_GAP = 10.0

    @property
    def tools(self):
        tools = ("lyricsButton", "speedButton", "volume", "equalizer")
        return tools + ("queue_tool",) if self.queue_shown() else tools

    def cover_radius(self, chosen):
        return 8.0


class YouTubeMusicStyle(_StartRowStyle):
    """After YouTube Music's player: the cover's color running down into the dark, the cover with small corners,
    the title at the start, a row of tonal pills under it (like, add, volume, equalizer), a thin line with the
    times, shuffle | prev, a big round play, next | repeat, and "Далее" and "Текст" as words at the bottom, as
    YouTube Music's "Up next" and "Lyrics". The speed is in the ⋯. Tab bar with labels, medium corners in the tabs.
    Lying down there is no room for the words: the lyrics button comes back into the row."""
    look = YouTubeMusicLook

    key = DESIGN_YTMUSIC
    margin = 24.0
    title_sp = 21.0
    artist_sp = 15.0
    backdrop = BACKDROP_GRADIENT
    shape_scale = 0.5
    title_row = ()
    ROW = CHIPS = ("like", "add", "volume", "equalizer")
    blocks = ("cover", "title", "tools", "seek", "play", "words")
    under = 4.0
    over_title, over_tools, over_seek, over_play = 10.0, 10.0, 20.0, 8.0
    TIMES_GAP = 10.0
    CHIP_W = 56  # dp: a pill, the icon in its middle
    CHIP_H = 36
    spread_tools = False
    menu_tools = ("speed",)
    header_queue = True  # lying down: standing, the words at the bottom open the Queue
    land_tools_above_seek = True
    land_inline_times = False

    @property
    def tools(self):
        return self.CHIPS if self.text_tabs_shown() else self.CHIPS + ("lyricsButton",)

    text_tabs = (("queue", "Далее"), ("lyrics", "Текст"))

    def text_tabs_shown(self):
        return not self.p.landscape and "words" in self.order()

    def cover_radius(self, chosen):
        return 6.0

    def chip_w(self):
        return _dp(self.CHIP_W) if not self.p.landscape else _dp(BUTTON)

    def tool_x(self, index):
        left, right, _ = self.edges()
        step = self.chip_w() + _dp(8)
        count = len(self.tools)
        if count > 1:
            step = min(step, max(0, (right - left - self.chip_w()) // (count - 1)))
        return left + index * step

    def place_mode_buttons(self):
        """Standing, the words open the lyrics and close them: the button has no place. Lying down, or with the words
        hidden, it is in the row."""
        _StartRowStyle.place_mode_buttons(self)
        if self.text_tabs_shown():
            size = _dp(BUTTON)
            self.p.lyricsButton.layout(-2 * size, 0, -size, size)  # past the edge (park_lyrics)
            self.p.lyrics_slot = self.lyrics_back_spot()

    def lyrics_button(self, progress):
        _StartRowStyle.lyrics_button(self, progress)
        lit = progress > 0.5
        colors = self.p.plugin.sheet_fields.get(self.p.sheet, "colors") if lit != self.words_lit else None
        if colors is not None:
            self.words_lit = lit
            self._text_tabs_color = None
            self.color_text_tabs(colors)

    def measure_page(self, measure):
        _StartRowStyle.measure_page(self, measure)
        for name in self.CHIPS:
            view = getattr(self.p, name)
            if view is not None:
                measure(view, self.chip_w(), _dp(BUTTON))

    def place_page(self, put):
        _StartRowStyle.place_page(self, put)
        p = self.p
        self.stow((p.speedButton,))
        tabs = self.text_tab_views()
        if not self.text_tabs_shown():
            self.stow(tuple((getattr(p, "text_tabs", None) or {}).values()))
        for view in tabs:
            if view.getVisibility() != 0:
                view.setVisibility(0)  # back from lying down
        if tabs:
            left, right, _ = self.edges()
            width = (right - left) // len(tabs)
            for index, view in enumerate(tabs):
                put(view, left + index * width, self.words_top)

    def decorate(self, colors):
        """The pills: tonal capsules, as YouTube Music's action buttons under the title."""
        p = self.p
        self.color_text_tabs(colors)
        text_c = int(colors.text)
        if getattr(self, "_chips_text", None) == text_c:
            return
        self._chips_text = text_c
        chip_color = int(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 28))
        pills = getattr(self, "_pills", None)
        if pills is None:
            pills = self._pills = {}
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        Inset = jclass("android.graphics.drawable.InsetDrawable")
        inset = (_dp(BUTTON) - _dp(self.CHIP_H)) // 2
        for name in self.CHIPS:
            view = getattr(p, name)
            if view is None:
                continue
            pill = pills.get(name)
            if pill is None:
                pill = pills[name] = GradientDrawable()
                pill.setCornerRadius(float(_dp(self.CHIP_H) / 2.0))
                pill.setColors(jarray(jint)([chip_color, chip_color]))
                view.setBackground(Inset(pill, 0, inset, 0, inset))
            else:
                pill.setColors(jarray(jint)([chip_color, chip_color]))  # setColor after setColors keeps the old paint


class AppleMusicStyle(_StartRowStyle):
    """After Apple Music's Now Playing: the cover's own colors blurred deep and slowly flowing behind (a living
    backdrop, still while paused), a large cover with small corners that sinks deep on pause and takes its shadow
    with it, the title and the author at nearly one size at the start with the heart and the ⋯ in a faint disc at the
    end of their row, a thin capsule line with no handle that swells under the finger and the time left at its end,
    bare double-triangle skips around a large play, a thin volume line between two speakers, and three buttons at the
    bottom: lyrics, sound (AirPlay's place: the system's panel picks where the sound goes) and the queue. Add, speed
    and the equalizer are in the ⋯; shuffle and repeat stay small at the transport's ends (Apple keeps them in its
    queue, which here has none)."""
    look = AppleMusicLook

    key = DESIGN_APPLE
    margin = 28.0
    title_sp = 20.0
    artist_sp = 19.0
    backdrop = BACKDROP_LIVE
    seek = SEEK_APPLE
    time_left = True
    shape_scale = 0.7
    more_in_header = False
    deep_pause = True
    shadow_pause = True
    big_transport = True
    volume_slider = True
    more_disc = True
    queue_tool = True
    menu_tools = ("add", "speed", "equalizer")
    title_row = ("moreButton", "like")
    ROW = tools = ("lyricsButton", "volume", "queue_tool")
    blocks = ("cover", "title", "seek", "play", "volume", "tools")
    under, cover_gap = 8.0, 24.0
    over_tools, over_volume, over_play, over_seek = 6.0, 2.0, 6.0, 22.0
    TIMES_GAP = 10.0
    ROW_SPAN = 0.8  # of the row's width, centered
    DISC = 30  # dp: the ⋯'s disc

    def cover_radius(self, chosen):
        return 10.0

    def controls_colors(self, args, colors):
        ClassicStyle.controls_colors(self, args, colors)  # bare icons, as Apple draws them

    def tool_x(self, index):
        left, right, _ = self.edges()
        width = right - left
        span = width * self.ROW_SPAN
        start = left + (width - span) / 2.0
        return int(round(start + index * (span - _dp(BUTTON)) / float(len(self.tools) - 1)))

    def more_spot(self):
        return self.row_spot(0)

    def fades_more(self):
        return False  # in the title's row, which stays with the lyrics open

    def volume_box(self):
        """The volume line's place: its speakers line up with the text's edges (VolumeLine draws them 9 dp in)."""
        left, right, _ = self.edges()
        return left - _dp(9), right + _dp(6)

    def measure_page(self, measure):
        _StartRowStyle.measure_page(self, measure)
        line = getattr(self.p, "volume_line", None)
        if line is not None:
            start, end = self.volume_box()
            measure(line, end - start, _dp(VOLUME_H))

    def place_page(self, put):
        _StartRowStyle.place_page(self, put)
        p = self.p
        put(p.moreButton, *self.row_spot(0))
        self.stow((p.add, p.speedButton, p.equalizer))
        line = getattr(p, "volume_line", None)
        if line is not None:
            top = self.volume_top
            if p.landscape or top is None:
                self.stow((line,))  # lying down there is no row for it: the sound button stays
            else:
                if line.getVisibility() != 0:
                    line.setVisibility(0)  # back from lying down
                put(line, self.volume_box()[0], top)

    def decorate(self, colors):
        """The volume line's color and the ⋯'s faint disc, as Apple's round "more" button."""
        _StartRowStyle.decorate(self, colors)
        p = self.p
        self.color_volume_line(colors)
        text_c = int(colors.text)
        if getattr(self, "_disc_text", None) == text_c and getattr(p, "more_disc_on", False):
            return
        self._disc_text = text_c
        disc_c = int(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(text_c, 34))
        disc = getattr(p, "more_disc", None)
        if disc is None:
            disc = p.more_disc = jclass("android.graphics.drawable.GradientDrawable")()
            disc.setShape(1)  # OVAL
        disc.setColors(jarray(jint)([disc_c, disc_c]))  # setColor after setColors keeps the old paint
        if not getattr(p, "more_disc_on", False):
            p.more_disc_on = True
            inset = (_dp(BUTTON) - _dp(self.DISC)) // 2
            p.moreButton.setBackground(jclass("android.graphics.drawable.InsetDrawable")(disc, inset))


# ClassicStyle stays as the others' base, but is no longer a design of its own: its old value falls back to Sculpt
STYLES = {DESIGN_SCULPT: SculptStyle, DESIGN_SUCCUBUS: SuccubusStyle, DESIGN_M3E: ExpressiveStyle, DESIGN_MORNYE: MornyeStyle,
          DESIGN_SPOTIFY: SpotifyStyle, DESIGN_YTMUSIC: YouTubeMusicStyle, DESIGN_APPLE: AppleMusicStyle}


def whole_order(design, wanted):
    """An order of blocks a person wrote, as this design can have it: only its own blocks, each once, and those that have
    to stay put back where the design has them. Without both the words and the tools there is no way to the lyrics."""
    style = STYLES[design]
    order = [name for name in dict.fromkeys(wanted) if name in style.blocks]
    kept = style.KEPT if "words" not in style.blocks or "words" in order or "tools" in order else style.KEPT + ("words",)
    for name in style.blocks:
        if name in kept and name not in order:
            order = with_block(design, order, name)
    return tuple(order)


def with_block(design, order, name):
    """The order with a block back in it: under all that stand over it in the design."""
    blocks = STYLES[design].blocks
    over = [order.index(other) for other in blocks[:blocks.index(name)] if other in order]
    at = max(over) + 1 if over else 0
    return list(order[:at]) + [name] + list(order[at:])


class ReadOnce:
    """with ReadOnce(): design_of and theme_get ask the client for each setting once. One look takes 0.15 ms, a change
    of the player's colors makes a hundred of them. UI thread, for one piece of work: never across frames."""

    kept = None  # {(design or None, key): value} while one is on

    def __enter__(self):
        self.outer = ReadOnce.kept
        if self.outer is None:
            ReadOnce.kept = {}

    def __exit__(self, *_):
        ReadOnce.kept = self.outer


def design_of(plugin):
    kept = ReadOnce.kept
    if kept is not None and "design" in kept:
        return kept["design"]
    try:
        value = int(plugin.get_setting("player_design", DESIGN_SCULPT))
    except Exception:
        value = DESIGN_SCULPT
    value = value if value in STYLES else DESIGN_SCULPT
    if kept is not None:
        kept["design"] = value
    return value


active_theme = None  # the person's own theme in use (themes.Theme): its numbers go over its design's


def style_of(plugin, design=None):
    """The class of the design in use, or of the theme grown from it."""
    design = design_of(plugin) if design is None else design
    return STYLES[design] if active_theme is None or active_theme.base != design else active_theme.style()


def make_style(player):
    return style_of(player.plugin)(player)


THEMED_KEYS = frozenset({
    "backdrop", "blur_strength", "glow_under_tabs",
    "seek_style", "oneui_wave", "flat_seek", "time_left",
    "play_style", "play_glow", "play_motion", "seek_beat", "play_beat",
    "cover_colors_custom", "cover_col_backdrop", "cover_col_controls",
    "cover_col_tabs", "cover_col_mini", "cover_col_vis",
    "cover_radius_dp", "cover_radius", "cover_radius_all", "quality_pill",
    "vis_top", "vis_bottom", "vis_style", "vis_height_dp", "vis_height",
    "vis_bars", "vis_density", "vis_color_mode", "vis_exact",
    "lyrics_vis", "lyrics_align", "cover_carousel",
})

DESIGN_SETTING_DEFAULTS = {
    DESIGN_SCULPT: {"cover_radius_dp": 8},
    DESIGN_SUCCUBUS: {"cover_radius_dp": 22},
    DESIGN_M3E: {"cover_radius_dp": 28, "cover_carousel": True},
    DESIGN_MORNYE: {"cover_radius_dp": 12, "time_left": True},
    DESIGN_SPOTIFY: {"cover_radius_dp": 8},
    DESIGN_YTMUSIC: {"cover_radius_dp": 6},
    DESIGN_APPLE: {"cover_radius_dp": 10, "time_left": True},
}

_SENTINEL = object()


def theme_key(design, key):
    """Per-design storage key for visual settings so each theme stays independent."""
    if key in THEMED_KEYS:
        return "d%d_%s" % (int(design), key)
    return key


def theme_default(design, key, fallback=None):
    """Returns the design's own default for key before any per-theme user override."""
    own = DESIGN_SETTING_DEFAULTS.get(design)
    if own is not None and key in own:
        return own[key]
    if key == "time_left":
        style_cls = STYLES.get(design)
        if style_cls is not None:
            return bool(style_cls.time_left)
    return fallback


def theme_has(plugin, key, design=None):
    """True when the given design has an explicitly saved per-theme override for key."""
    if plugin is None or key not in THEMED_KEYS:
        return False
    d = design_of(plugin) if design is None else int(design)
    d = d if d in STYLES else DESIGN_SCULPT
    if active_theme is not None and active_theme.base == d:
        return active_theme.has_setting(key)
    return plugin.get_setting(theme_key(d, key), _SENTINEL) is not _SENTINEL


def theme_get(plugin, key, default=None, design=None):
    """Reads key scoped to the active (or specified) design, falling back to that design's default."""
    d = design_of(plugin) if (design is None and plugin is not None) else int(design or DESIGN_SCULPT)
    d = d if d in STYLES else DESIGN_SCULPT
    if key not in THEMED_KEYS:
        return default if plugin is None else plugin.get_setting(key, default)
    if plugin is None:
        return theme_default(d, key, default)
    if active_theme is not None and active_theme.base == d:
        return active_theme.setting(key, theme_default(d, key, default))
    kept = ReadOnce.kept
    val = kept.get((d, key), kept) if kept is not None else kept
    if val is kept:
        val = plugin.get_setting(theme_key(d, key), _SENTINEL)
        if kept is not None:
            kept[(d, key)] = val
    return theme_default(d, key, default) if val is _SENTINEL else val


def theme_set(plugin, key, value, design=None):
    """Writes key scoped to the active (or specified) design without altering other themes."""
    if plugin is None:
        return
    d = design_of(plugin) if design is None else int(design)
    d = d if d in STYLES else DESIGN_SCULPT
    if ReadOnce.kept is not None:
        ReadOnce.kept.pop((d, key), None)
    if key in THEMED_KEYS and active_theme is not None and active_theme.base == d:
        from . import themes
        themes.put(plugin, key, value)
    else:
        plugin.set_setting(theme_key(d, key), value)
    if key == "lyrics_align":
        mirror_align(plugin)


def mirror_align(plugin):
    """LyricFy up to 1.9.5 reads the alignment under its old common name: that name follows the design in use."""
    value = int(theme_get(plugin, "lyrics_align", 0) or 0)
    if plugin.get_setting("lyrics_align", None) != value:
        plugin.set_setting("lyrics_align", value)


THEMED_MARK = "adopted_themed"  # the common look settings already moved to the design's own (bookkeeping: "adopted_")


def adopt_common(values):
    """Up to 0.99.1-beta.7 the look settings were common to every design. values: all settings, as a dict. They become
    the own settings of the design in use there, unless it has its own already; the other designs stay as they are
    drawn. Returns a new dict without the common keys."""
    kept = {k: v for k, v in values.items() if k not in THEMED_KEYS}
    try:
        design = int(values.get("player_design", DESIGN_SCULPT))
    except (TypeError, ValueError):
        design = DESIGN_SCULPT
    if design not in STYLES:
        design = DESIGN_SCULPT
    # the corners' slider moved the other designs' covers only with "in every design" on
    corners = design == DESIGN_SCULPT or bool(values.get("cover_radius_all", False))
    for key in THEMED_KEYS:
        if values.get(key) is None or key == "cover_radius_all" or (key in ("cover_radius_dp", "cover_radius") and not corners):
            continue
        kept.setdefault(theme_key(design, key), values[key])
    if design == DESIGN_M3E and corners and values.get("cover_radius_dp") is not None:
        kept.setdefault("m3e_cover_radius", max(12, min(36, int(values["cover_radius_dp"]))))
    return kept
