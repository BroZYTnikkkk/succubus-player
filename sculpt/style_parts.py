# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""The details of the designs that a person's theme may put into any other (P-243, asked for by BroNik on 2026-12-25): the
tools' row with buttons, names and plates of its own, the volume line, the words at the bottom, the drag handle, the button
in the corner, the album's line, the round disc of the ⋯, and Material 3 Expressive's buttons that change their shape.

ClassicStyle grows from Parts, so every design has all of it and draws only what its class or the theme says. Lying down
the row is the design's own again, with every button: there is no room to choose."""

from java import dynamic_proxy, jarray, jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import BUTTON, _dp, sculpt_method
from .i18n import tr

# a word of the theme's file -> the button's name in the player, what stands under it
TOOLS = {"like": ("like", "Лайк"), "add": ("add", "Добавить"), "lyrics": ("lyricsButton", "Текст"), "queue": ("queue_tool", "Очередь"),
         "speed": ("speedButton", "Скорость"), "volume": ("volume", "Громкость"), "equalizer": ("equalizer", "Звук"),
         "repeat": ("repeatButton", "Повтор"), "shuffle": ("shuffleButton", "Вперемешку"), "more": ("moreButton", "Ещё")}
MOST_TOOLS = 7  # in the row: more would stand over each other on a narrow screen
IN_MENU = {"queue": "queue", "lyrics": "lyrics", "add": "add", "speed": "speed", "equalizer": "equalizer", "volume": "sound",
           "repeat": "repeat", "shuffle": "shuffle"}  # a word -> its line in the ⋯ (PlayerSongMenu.tool_items); the heart is always there
# under the buttons: height, gap, corners outside, inside, inside when lit (dp)
PLATES = {"joined": (48.0, 4.0, 24, 6, 18), "pills": (40.0, 8.0, 20, 20, 12)}
CLIENTS_OWN = ("lyricsButton", "speedButton")  # the client draws their state itself, with a color and a background


class Parts:
    material = False  # Material 3 Expressive's own page: it draws its tray and its corner button itself
    row = ()  # the tools' buttons, start to end (TOOLS)
    named = False  # names under them
    plate = "none"  # what lies under them: "none", "pills" one each, "joined" Material 3's group, whose corners move
    transport = "plain"  # play and the skips: "plain" as the design draws them, "big" bare triangles (Apple Music), "material"
    bar = "own"  # the tab bar and the mini player: "own" by the design, "material" the dock with its capsule
    lists = 0  # the design whose lists, tiles and fields the tabs have: each its own (styles.py)
    lines = "own"  # the lyrics' lines: "material" with the size, the sweep and the blur of Material 3
    screen = "own"  # the lyrics' screen: "material" over the whole player, with the mini player under it
    NAME_H = 14.0  # a name under its button
    NAME_W = 64.0
    _m3e_refs = {}

    @classmethod
    def takes(cls, part):
        """Whether this part of the player is Material 3's: "bar", "lines", "screen" (the mini player under it is the bar's) or
        "lists"."""
        if part == "lists":
            return getattr(cls.look, "key", "") == "m3e"
        return getattr(cls, part) == "material" and (part != "screen" or cls.bar == "material")

    def forget(self):
        """The views are dressed anew: what was last sent to them says nothing."""
        self._m3e_tints = {}
        for name in ("transport_state", "tray_state", "tr_icon_key", "tr_morph_state", "lyrics_morph_state", "surface_state",
                     "pause_scale", "last_seek", "last_centered"):
            setattr(self, "_m3e_" + name, None)
        self._m3e_tray_touch_bound = False
        self._disc_text = None

    def page_views(self):
        """What the plugin put on the page: Material 3's lyrics screen covers it all."""
        p = self.p
        views = [getattr(p, name, None) for name in ("volume_line", "mornye_handle", "album", "add", "volume", "equalizer", "speedButton",
                                                     "queue_tool")]
        views += list((getattr(p, "text_tabs", None) or {}).values()) + list((getattr(p, "tool_labels", None) or {}).values())
        return tuple(view for view in views if view is not None)

    # -- the row a theme put together

    def design_own(self, name):
        """What the design has, whatever the theme says."""
        kind = type(self)
        return getattr(kind.__bases__[0] if getattr(self, "theme", None) is not None else kind, name)

    def own_row(self):
        """The theme changed the row: place_row puts it together, not the design."""
        return not self.p.landscape and any(getattr(self, name) != self.design_own(name) for name in ("row", "named", "plate"))

    def row_words(self):
        words = [word for word in self.row if word in TOOLS]
        if not self.material and "queue" not in words and self.queue_shown() and not self.header_queue:
            words.append("queue")  # no Player button and no tab bar under the player: the way to the Queue
        return words

    def row_views(self):
        return [view for view in (getattr(self.p, TOOLS[word][0], None) for word in self.row_words()) if view is not None]

    def row_spots(self):
        """(left, width) of each button's place in px: joined to its neighbors with a gap between, or an even share."""
        left, right, _ = self.edges()
        count = max(1, len(self.row_words()))
        if self.plate == "none":
            return [(left + index * (right - left) // count, (right - left) // count) for index in range(count)]
        gap = _dp(PLATES[self.plate][1])
        width = max(1, (right - left - (count - 1) * gap) // count)
        return [(left + index * (width + gap), width) for index in range(count)]

    def plate_h(self):
        """dp of a button with what lies under it."""
        return PLATES[self.plate][0] if self.plate != "none" else float(BUTTON)

    def tools_parts(self):
        """The tools' height in dp, in the parts it is made of."""
        if not self.own_row():
            return self.TOOLS_H
        return (self.plate_h(),) + ((self.NAME_H + self.name_gap(),) if self.named else ())

    def name_gap(self):
        """dp between a button's box and its name: the icon ends 8 dp over the box's end, a plate with it."""
        return 3.0 if self.plate != "none" else -2.0

    def tool_spot(self, word):
        """Where a button of the theme's row stands, px."""
        words = self.row_words()
        left, width = self.row_spots()[words.index(word)]
        top = self.p.plugin.layout_fields.int(self.p.layout, "toolbarTop")
        return left + (width - _dp(BUTTON)) // 2, top + (_dp(self.plate_h()) - _dp(BUTTON)) // 2

    def lyrics_in_row(self):
        return self.own_row() and "lyrics" in self.row

    def lyrics_parked(self):
        """The lyrics button has no place on the page: it is there only with the lyrics open, as the way back."""
        return self.tools_gone() or self.own_row() and not self.material and "lyrics" not in self.row

    def heart_by_title(self):
        """The heart is where the design has it, not in the theme's row."""
        return not (self.own_row() and "like" in self.row)

    def plated(self):
        """Whether the buttons of the row are colored and pressed with the plates under them."""
        return self.material or self.own_row() and self.plate != "none" and not self.tools_gone()

    def bare_row(self):
        """The theme took the plates out from under the buttons."""
        return self.own_row() and self.plate == "none"

    def names_now(self):
        """(button, name) of every name that stands under the row now."""
        if not self.named:
            return ()
        return tuple(TOOLS[word] for word in self.row_words()) if self.own_row() else self.tool_names

    def place_row(self, put):
        """The theme's row, over what the design has put in its places."""
        p = self.p
        if not self.own_row() or self.tools_gone():
            if not self.material:
                self.hide_tray()
            if self.tools_gone() or not self.named or not self.tool_names:
                self.hide_names()
            return
        words = self.row_words()
        if "queue" in words:  # it starts hidden: most designs have no such button
            self.stand("queue_tool", True)
        if not self.material:
            for word in words:
                view = getattr(p, TOOLS[word][0], None)
                if view is not None and word != "lyrics":
                    put(view, *self.tool_spot(word))
            self.stow(tuple(getattr(p, TOOLS[word][0], None) for word in self.design_own("row") if word not in words and word != "lyrics"))
            if self.plate != "none":
                tray = self._ensure_m3e_tray()
                put(tray, self.edges()[0], p.plugin.layout_fields.int(p.layout, "toolbarTop"))
                if tray.getVisibility() != 0 and tray.getAlpha() > 0.02:  # not under the open lyrics
                    tray.setVisibility(0)
        if self.bare_row():
            self.hide_tray()
        if self.named:
            self.place_names(put, words)
        else:
            self.hide_names()

    def place_names(self, put, words):
        p = self.p
        names = self.names_now()
        if getattr(self, "_names_made", None) != names:
            self.show_tool_names()
        labels = getattr(p, "tool_labels", None) or {}
        top = p.plugin.layout_fields.int(p.layout, "toolbarTop") + _dp(self.plate_h() + self.name_gap())
        for word, (left, width) in zip(words, self.row_spots()):
            label = labels.get(TOOLS[word][0])
            if label is not None:
                put(label, left + (width - label.getMeasuredWidth()) // 2, top)
                if label.getVisibility() != 0 and label.getAlpha() > 0.02:
                    label.setVisibility(0)
        wanted = dict(names)
        self.hide_names([name for name in labels if name not in wanted])

    def hide_names(self, names=None):
        labels = getattr(self.p, "tool_labels", None) or {}
        for name in labels if names is None else names:
            label = labels[name]
            if label.getVisibility() == 0:
                label.setVisibility(4)  # a view of no size still draws its words
            label.layout(0, 0, 0, 0)

    def hide_tray(self):
        tray = getattr(self.p, "m3e_tray", None)
        if tray is not None and tray.getVisibility() != 4:
            tray.setVisibility(4)
            tray.layout(0, 0, 0, 0)

    def fade_row(self, progress, leave=0.0):
        """What lies under the row and the names go with its buttons as the lyrics open."""
        if not self.own_row() or self.material:
            return
        fading, hidden = max(0.0, 1.0 - progress * 1.6), progress >= 0.6
        tray = getattr(self.p, "m3e_tray", None)
        labels = getattr(self.p, "tool_labels", None) or {}
        views = ([tray] if tray is not None and self.plate != "none" else []) + [labels[name] for name, _ in self.names_now() if name in labels]
        for view in views if "tools" in self.FADES else ():
            view.setAlpha(fading)
            view.setTranslationY(leave)
            if not self.tools_gone() and (view.getVisibility() != 0) != hidden:
                view.setVisibility(4 if hidden else 0)

    # -- what a design of its own draws on its page, for the others

    def measure_extras(self, measure):
        p = self.p
        left, right, _ = self.edges()
        line = getattr(p, "volume_line", None)
        if line is not None:
            from .styles import VOLUME_H
            start, end = self.volume_box()
            measure(line, end - start, _dp(VOLUME_H))
        handle = getattr(p, "mornye_handle", None)
        if handle is not None:
            measure(handle, _dp(self.HANDLE_W + 20), _dp(24))
        corner = getattr(p, "m3e_top_right_btn", None)
        if corner is not None:
            hit = _dp(getattr(self, "HEADER_HIT", BUTTON))
            measure(corner, hit, hit)
        if self.named:
            width = min(_dp(self.NAME_W), (right - left) // max(1, len(self.names_now())) if self.own_row() else _dp(self.NAME_W))
            for label in (getattr(p, "tool_labels", None) or {}).values():
                measure(label, width, _dp(self.NAME_H))
        if self.own_row() and not self.material and self.plate != "none":
            measure(self._ensure_m3e_tray(), right - left, _dp(self.plate_h()))

    def place_extras(self, put):
        """After the design's place_page."""
        self.place_row(put)
        self.place_volume(put)
        self.place_words(put)
        self.place_handle(put)
        if not self.material:
            self.place_corner(put)

    def volume_box(self):
        """The volume line's place: its speakers line up with the text's edges (VolumeLine draws them 9 dp in)."""
        left, right, _ = self.edges()
        return left - _dp(9), right + _dp(6)

    def place_volume(self, put):
        line = getattr(self.p, "volume_line", None)
        if line is None:
            return
        if self.p.landscape or self.volume_top is None:
            self.stow((line,))  # lying down there is no row for it
            return
        if line.getVisibility() != 0:
            line.setVisibility(0)  # back from lying down
        put(line, self.volume_box()[0], self.volume_top)

    def place_words(self, put):
        p = self.p
        tabs = self.text_tab_views()
        if not tabs:
            self.stow(tuple((getattr(p, "text_tabs", None) or {}).values()))
            return
        left, right, _ = self.edges()
        width = (right - left) // len(tabs)
        for index, view in enumerate(tabs):
            if view.getVisibility() != 0:
                view.setVisibility(0)  # back from lying down
            put(view, left + index * width, self.words_top)

    def place_handle(self, put):
        p = self.p
        handle = getattr(p, "mornye_handle", None)
        if handle is None or not self.handle_only:
            return
        self._hide_header_views()
        if handle.getVisibility() != 0:
            handle.setVisibility(0)
        left, width = p.content_span()
        put(handle, left + (width - handle.getMeasuredWidth()) // 2, p.plugin.layout_fields.int(p.layout, "contentTop") + _dp(8))

    def place_corner(self, put):
        """The theme's button at the header's right end: in its first free place."""
        p = self.p
        if self.m3e_top_right_action() < 0:
            corner = getattr(p, "m3e_top_right_btn", None)
            if corner is not None and corner.getVisibility() != 4:
                corner.setVisibility(4)
                corner.layout(0, 0, 0, 0)
            return
        taken = [self.more_spot()] if p.moreButton.getVisibility() == 0 else []
        for view, there in ((p.remote_button, True), (getattr(p, "queue_tool", None), self.queue_in_header())):
            if there and view is not None and view.getVisibility() == 0 and view.getWidth() > 0:
                taken.append((view.getLeft(), view.getTop()))
        spot = next(at for at in (self.header_spot(index) for index in range(4)) if at not in taken)
        corner = self._ensure_top_right_btn()
        if corner.getVisibility() != 0:
            corner.setVisibility(0)
        put(corner, *spot)

    def place_album(self, put, left):
        """The album under the author, where the theme or the design has it."""
        p = self.p
        if not self.shows_album or p.landscape and p.land is not None and not p.land["show_album"]:
            p.album.layout(0, 0, 0, 0)
        else:
            put(p.album, left, p.plugin.layout_fields.int(p.layout, "titleTop") + self.album_top())

    def light_words(self, progress):
        """The word that opened the lyrics is brighter while they are open."""
        lit = progress > 0.5
        colors = self.p.plugin.sheet_fields.get(self.p.sheet, "colors") if lit != self.words_lit else None
        if colors is not None:
            self.words_lit = lit
            self._text_tabs_color = None
            self.color_text_tabs(colors)

    def color_extras(self, colors):
        """After the design's decorate()."""
        if colors is None:
            return
        self.color_volume_line(colors)
        self.color_drag_handle(colors)
        self.color_text_tabs(colors)
        self.color_disc(colors)
        if self.named:
            self.color_tool_names(colors)
        if self.material:
            return  # its decorate() has done the rest
        if self.plated():
            self.m3e_apply_tray(colors)
        if self.m3e_top_right_action() >= 0:
            self.m3e_update_top_right(colors)
        self._sync_frame_surface(self._m3e_palette(colors) if self.m3e_cover_glow() else None)

    def color_disc(self, colors):
        """The faint round disc of the ⋯, as Apple's "more" button (more_disc)."""
        p = self.p
        text_c = int(colors.text)
        if not self.more_disc or getattr(self, "_disc_text", None) == text_c and getattr(p, "more_disc_on", False):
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

    def borrows(self):
        """Whether something of Material 3's is on the page: m3e_cleanup takes it away before another design. By what is
        there, not by what the theme says: in the editor it says the new words already."""
        p = self.p
        return self.material or bool(getattr(p, "_m3e_tray_attached", False) or getattr(p, "_m3e_tr_morph_attached", False)
                                     or getattr(self, "_m3e_transport_state", None) or getattr(self, "_m3e_surface_state", None))

    # -- Material 3 Expressive's buttons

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

    def m3e_cover_glow(self):
        """True when soft real-cover radial glow is shown behind the player (m3e_cover_glow)."""
        if not self.material and getattr(self, "theme", None) is None:
            return False
        return bool(self._m3e_cfg()["m3e_cover_glow"])

    def m3e_top_right_action(self):
        """Returns configured top-right action enum (0=Queue, 1=Lyrics, 2=Like, 3=Equalizer, 4=Track info); -1: no button."""
        if not self.material:
            theme = getattr(self, "theme", None)
            return -1 if theme is None else int(theme.setting("m3e_top_right", -1))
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
        if self.plated():
            self.m3e_apply_tray()

    def _save_client_bg(self, key, view):
        if view is None:
            return
        saved = getattr(self.p, "_m3e_saved_bgs", None)
        if saved is None:
            saved = self.p._m3e_saved_bgs = {}
        if key not in saved:
            saved[key] = view.getBackground()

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
                    radius = JInteger(int(getattr(self, "HEADER_HIT", BUTTON) / 2))
                    attach.invoke(None, btn, radius, JInteger(12), radius,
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
        if self.transport != "material":
            return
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

            class _TrayTouchForward(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
                def __init__(self, player, index):
                    super().__init__()
                    self.player = player
                    self.index = index

                def onTouch(self, view, event):
                    try:
                        p = self.player
                        style = getattr(p, "style", None)
                        if style is None or not style.plated():
                            return False
                        action = event.getActionMasked()
                        if action in (0, 1, 2, 3):  # ACTION_DOWN, ACTION_UP, ACTION_MOVE, ACTION_CANCEL
                            tray = getattr(p, "m3e_tray", None)
                            if tray is not None and self.index < tray.getChildCount():
                                seg = tray.getChildAt(self.index)
                                if seg is not None:
                                    seg.dispatchTouchEvent(event)
                            if action == 1:
                                def refresh():
                                    st = getattr(p, "style", None)
                                    if st is not None and st.plated() and p.layout.isAttachedToWindow():
                                        st.m3e_apply_tray()
                                        if st.m3e_top_right_action() >= 0:
                                            st.m3e_update_top_right()
                                run_on_ui_thread(refresh, 60)
                    except Exception:
                        pass
                    return False

            cls = self._m3e_refs["tray_touch"] = _TrayTouchForward
        return cls

    def _tray_names(self):
        return tuple(TOOLS[word][0] for word in (self.row_words() if self.own_row() else self.design_own("row")))

    def _tray_buttons(self):
        return tuple(getattr(self.p, name, None) for name in self._tray_names())

    def _ensure_m3e_tray(self):
        """The plates under the row: as many as there are buttons, right behind them."""
        p = self.p
        tray = getattr(p, "m3e_tray", None)
        names, plate = self._tray_names(), self.plate if self.own_row() or not self.material else self.design_own("plate")
        if tray is not None and p._m3e_tray_of == (names, plate):
            return tray
        LinearLayout = jclass("android.widget.LinearLayout")
        View = jclass("android.view.View")
        if tray is None:
            tray = LinearLayout(p.context)
            tray.setOrientation(0)  # HORIZONTAL
            tray.setBackground(None)
            tray.setClipChildren(False)
            tray.setClipToPadding(False)
            p.add_own(tray)
            tray.setLayoutParams(jclass("android.widget.FrameLayout$LayoutParams")(-1, _dp(PLATES["joined"][0])))
            p.m3e_tray = tray
        else:
            self._release_tray(tray)
            tray.removeAllViews()
        p._m3e_tray_of = (names, plate)
        gap = _dp(PLATES.get(plate, PLATES["joined"])[1])
        for i in range(len(names)):
            seg = View(p.context)
            lp = LinearLayout.LayoutParams(0, -1, 1.0)
            if i < len(names) - 1:
                lp.rightMargin = gap
            tray.addView(seg, lp)
        # Keep the plates directly behind the interactive buttons in PlayerLayout Z-order.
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
        p._m3e_tray_attached = False
        self._m3e_tray_touch_bound = False
        return tray

    def _release_tray(self, tray):
        rel = sculpt_method("sculpt.M3eControls", "releaseConnectedGroup")
        if rel is not None:
            try:
                rel.invoke(None, tray)
            except Exception:
                pass
        self.p._m3e_tray_attached = False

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
        lit = {"shuffleButton": shuffle_on, "repeatButton": repeat_on, "like": self._is_favorite()}
        return sum(1 << index for index, name in enumerate(self._tray_names()) if lit.get(name))

    def m3e_apply_tray(self, colors=None):
        """Wires and updates the plates under the row (in Material 3 the Connected Button Group: shuffle, like, repeat, more)."""
        p = self.p
        if p.context is None:
            return
        from . import m3e
        tray = self._ensure_m3e_tray()
        _, _, outer, inner, lit = PLATES.get(p._m3e_tray_of[1], PLATES["joined"])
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
                    attach.invoke(None, tray, JInteger(outer), JInteger(inner), JInteger(lit),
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
        names = self._tray_names()
        forward_cls = self._touch_forward_cls()
        listeners = getattr(p, "_m3e_tray_touch", None)
        if listeners is None:
            listeners = p._m3e_tray_touch = {}
        for idx, (name, btn) in enumerate(zip(names, buttons)):
            if btn is None:
                continue
            if name == "shuffleButton":  # the smart shuffle's star is our own drawable: Python cannot hold it after an update
                star = sculpt_method("sculpt.DotStar", "apply")
                if star is not None:
                    star.invoke(None, btn, JBoolean(False))
            if name not in CLIENTS_OWN:
                self._save_client_bg(name, btn)
            if name not in CLIENTS_OWN and btn.getBackground() is not None:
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
            if btn is None or name in CLIENTS_OWN:
                continue
            is_act = (mask & (1 << idx)) != 0
            if name == "like" and not is_act and not is_local:
                tint = dim_fg
            else:
                tint = act_fg if is_act else fg
            self._tint_view("tray_" + name, btn, tint)

    def _sync_frame_surface(self, pal):
        from . import theme_colors
        glow = self.m3e_cover_glow() and theme_colors.use_cover(self.p.plugin, "backdrop")
        glow = glow and (self.material or not self.p.plugin.power.cut_glow)
        if not glow and not self.material and getattr(self, "_m3e_surface_state", None) is None:
            return
        mode = 2 if glow else 1 if self.material else 0  # Frame.M3E_SURFACE_GLOW, _FLAT, _OFF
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
        if not self.material:
            return
        pause_scale = 0.92 if self.m3e_cover_scale() else 1.0
        if getattr(self, "theme", None) is not None and ("cover", "pause-size") in self.theme.values:
            pause_scale = self.pause_scale
        if getattr(self, "_m3e_pause_scale", None) != pause_scale:
            method = sculpt_method("sculpt.Frame", "setM3ePauseScale")
            if method is not None:
                try:
                    method.invoke(None, JFloat(float(pause_scale)))
                    self._m3e_pause_scale = pause_scale
                except Exception as e:
                    self.p.plugin.report("m3e.pause_scale", e)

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
        colored = set(getattr(p, "_m3e_tray_of", ((), None))[0]) if tray is not None else set()  # the theme may say others by now
        for btn in [getattr(p, name, None) for name in sorted(colored)]:
            if btn is not None:
                try:
                    btn.setOnTouchListener(None)
                except Exception:
                    pass
        if not self.material:
            for name in sorted(colored - {"shuffleButton", "repeatButton", "moreButton"} - set(CLIENTS_OWN)):
                view = getattr(p, name, None)
                if view is not None:
                    view.clearColorFilter()
        # the client tints its toggles again only when its own color changed or there is no tint (setIconTint)
        for view in (p.shuffleButton, p.repeatButton, p.lyricsButton, p.moreButton, p.collapseButton):
            if view is not None:
                view.clearColorFilter()
        saved = getattr(p, "_m3e_saved_bgs", None) or {}
        for name in sorted(saved):
            view = getattr(p, name, None)
            if view is not None and (name != "moreButton" or self.material or name in colored):
                try:
                    view.setBackground(saved[name] if name != "moreButton" else p.plugin.sheet_fields.get(p.sheet, "moreBackground"))
                    if name == "moreButton":
                        p.more_disc_on = False  # the next design puts its disc there itself (color_disc)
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
        if self.material and p.headerTitle is not None and p.headerTitle.getVisibility() == 4:
            p.headerTitle.setVisibility(0)
        if self.material and p.headerSubtitle is not None and p.headerSubtitle.getVisibility() == 4 and str(p.headerSubtitle.getText() or ""):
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
