# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Choosing several songs at once. A long press on a song's row starts it; while songs are chosen, a tap chooses or
lets go instead of playing. The choice is one for every list: songs chosen in an album stay chosen in "All songs".

A panel takes the mini player's place while songs are chosen: how many and how long, an arrow that unfolds the chosen
songs upwards (each with "−"), and "Options", "Advanced selection", "Cancel". Options is a sheet of what can be done
with all of them at once; under it a box says whether the choice ends after an option (on unless turned off).

The panel's views are plain Android views held by Python; it is measured and placed by the player, as the mini player
is (Player.measure / Player.place), and like it belongs to the tab bar."""

import os
import random

from android_utils import OnClickListener, run_on_ui_thread
from java import jclass

from .i18n import tr
from .common import add_own_view, PANEL_ACTIVE, _dp
from .music import format_time, songs_label

SIDE = 20.0  # dp from the screen's sides
GAP = 8.0  # dp between the panel and the tab bar
CARD = 108.0  # dp, the panel itself
LIST_MAX = 300.0  # dp the unfolded list of chosen songs may take
LIST_ROW = 52.0
FADE_MS = 160
CLOSE_AFTER = "select_close_after"  # setting: an option ends the choice (default on)
SHUFFLE_THEN = "select_shuffle_then"  # setting: "Shuffle, then:" ticked


def _icon_id(context, names):
    res = context.getResources()
    package = context.getPackageName()
    for name in names:
        found = res.getIdentifier(name, "drawable", package)
        if found:
            return found
    return 0


class Selection:
    """The chosen songs, path -> track, in the order they were chosen."""

    def __init__(self, player):
        self.player = player
        self.plugin = player.plugin
        self.items = {}
        self.screens = []  # song lists shown now: they mark the chosen rows again on every change
        self.owner = None  # the library stack the last song was chosen in: covers, menus and pushes go through it
        self.panel = None
        self.context = None

    # -- the choice

    def active(self):
        return bool(self.items)

    def has(self, path):
        return path in self.items

    def tracks(self):
        return list(self.items.values())

    def seconds(self):
        return sum(int(t.get("duration") or 0) for t in self.items.values())

    def toggle(self, track, owner=None):
        path = track.get("path")
        if not path:
            return
        if owner is not None:
            self.owner = owner
        if path in self.items:
            del self.items[path]
        else:
            self.items[path] = track
        self.changed()

    def choose(self, tracks, chosen=True):
        for track in tracks:
            path = track.get("path")
            if not path:
                continue
            if chosen:
                self.items.setdefault(path, track)
            else:
                self.items.pop(path, None)
        self.changed()

    def clear(self):
        if self.items:
            self.items = {}
            self.changed()

    def changed(self):
        try:
            self.player.choosing_changed()  # before the panel comes: it stands on the tab bar
        except Exception as e:
            self.plugin.report("selection tabs", e)
        for screen in list(self.screens):
            try:
                screen.selection_changed()
            except Exception as e:
                self.plugin.report("selection", e)
        if self.items:
            try:
                self.ensure_panel()
            except Exception as e:
                self.plugin.report("selection panel", e)
        if self.panel is not None:
            self.panel.update()

    def watch(self, screen):
        if screen not in self.screens:
            self.screens.append(screen)

    def unwatch(self, screen):
        self.screens = [s for s in self.screens if s is not screen]

    # -- the player's calls

    def build(self, context):
        self.context = context  # the panel itself is made with the first chosen song: most openings never need it

    def ensure_panel(self):
        if self.panel is None and self.context is not None:
            panel = Panel(self)
            panel.build(self.context)
            self.panel = panel
            self.player.layout.requestLayout()

    def measure(self, measure, pane):
        if self.panel is not None:
            self.panel.measure(measure, pane)

    def place(self, put, pane_left, panel_top):
        if self.panel is not None:
            self.panel.place(put, pane_left, panel_top)

    def colors(self, colors):
        if self.panel is not None:
            self.panel.colors(colors)

    def tab_changed(self, index):
        if self.panel is not None:
            self.panel.update()

    def raise_up(self):
        if self.panel is not None and self.panel.shown:
            self.panel.root.bringToFront()

    def room(self):
        """px the tabs' lists keep free at their ends while the panel is over them."""
        return _dp(CARD) + _dp(GAP) if self.panel is not None and self.panel.shown else 0

    def root(self):
        return getattr(self.panel, "root", None)

    def dispose(self):
        self.screens = []
        self.context = None
        if self.panel is not None:
            self.panel.dispose()
            self.panel = None

    # -- what the panel acts on

    def current_list(self):
        """The song list open in the tab shown now, None when the tab shows something else."""
        player = self.player
        for index, stack in player.stacks():
            if index == player.active_tab and stack is not None and stack.stack:
                top = stack.stack[-1]
                if hasattr(top, "selection_changed") and hasattr(top, "tracks"):
                    return top
        return None

    def say(self, text, animation="info"):
        self.plugin.bulletin(self.player.sheet, animation, text)


class _RowsSource:
    """What library_ui.RowsAdapter asks of a screen, for the unfolded list."""

    def __init__(self, panel):
        self.panel = panel
        self.owner = panel

    def count(self):
        return len(self.panel.listed)

    def row_view(self, position, convert):
        return self.panel.row_view(position, convert)


class Panel:
    def __init__(self, selection):
        self.selection = selection
        self.player = selection.player
        self.plugin = selection.plugin
        self.root = None
        self.card = None
        self.list_card = None
        self.list = None
        self.adapter = None
        self.source = None
        self.title = None
        self.time = None
        self.arrow = None
        self.pills = []
        self.listeners = []
        self.holders = {}
        self.listed = []  # the chosen songs as the unfolded list shows them
        self.colors_now = None
        self.colors_dirty = False  # new colors came while it was hidden
        self.shown = False
        self.unfolded = False
        self.runs = []

    # -- views

    def build(self, context):
        FrameLayout = jclass("android.widget.FrameLayout")
        LinearLayout = jclass("android.widget.LinearLayout")
        Frame = jclass("android.widget.FrameLayout$LayoutParams")
        Linear = jclass("android.widget.LinearLayout$LayoutParams")
        bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        self.context = context

        # the root takes no touch: over the card, where the list is folded away, touches reach the screen under it
        self.root = FrameLayout(context)
        self.root.setClipChildren(False)
        self.root.setVisibility(8)
        self.root.setAlpha(0.0)

        self.list_card = FrameLayout(context)
        self.list_card.setClipToOutline(True)
        self.list_card.setVisibility(8)
        self.list_card.setClickable(True)
        self.list = jclass("android.widget.ListView")(context)
        self.list.setDivider(None)
        self.list.setDividerHeight(0)
        self.list.setVerticalScrollBarEnabled(False)
        self.list.setOverScrollMode(2)
        self.list.setClipToPadding(False)
        self.list.setPadding(0, _dp(6), 0, _dp(6))
        self.list.setSelector(jclass("android.graphics.drawable.ColorDrawable")(0))
        from .library_ui import RowsAdapter
        self.source = _RowsSource(self)
        self.adapter = RowsAdapter(self.source)
        self.list.setAdapter(self.adapter)
        self.list_card.addView(self.list, Frame(-1, -1))
        at = Frame(-1, _dp(LIST_ROW), 80)
        at.bottomMargin = _dp(CARD) + _dp(GAP)
        self.root.addView(self.list_card, at)

        self.card = LinearLayout(context)
        self.card.setOrientation(1)
        self.card.setClipToOutline(True)
        self.card.setClickable(True)  # a tap between the buttons stays on the card
        self.card.setTag("succubus_drag")  # gestures.DRAG_TAG: the player's tab swipes leave it alone
        self.card.setPadding(_dp(8), _dp(8), _dp(10), _dp(10))
        self.root.addView(self.card, Frame(-1, _dp(CARD), 80))

        top = LinearLayout(context)
        top.setOrientation(0)
        top.setGravity(16)
        self.card.addView(top, Linear(-1, _dp(44)))
        self.arrow = jclass("android.widget.ImageView")(context)
        self.arrow.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        arrow = _icon_id(context, ("arrow_more", "ic_ab_back"))
        if arrow:
            self.arrow.setImageResource(arrow)
        self.arrow_base = 180.0 if _icon_id(context, ("arrow_more",)) else 90.0  # pointing up
        self.arrow.setRotation(self.arrow_base)
        self.arrow.setContentDescription(tr("Показать выбранные песни"))
        self.click(self.arrow, self.fold)
        top.addView(self.arrow, Linear(_dp(40), _dp(40)))
        texts = LinearLayout(context)
        texts.setOrientation(1)
        texts.setPadding(_dp(6), 0, _dp(4), 0)
        top.addView(texts, Linear(0, -2, 1.0))
        TruncateAt = jclass("android.text.TextUtils$TruncateAt")
        self.title = jclass("android.widget.TextView")(context)
        self.title.setTextSize(2, 15.0)
        self.title.setTypeface(bold)
        self.time = jclass("android.widget.TextView")(context)
        self.time.setTextSize(2, 12.0)
        for view in (self.title, self.time):
            view.setSingleLine(True)
            view.setEllipsize(TruncateAt.END)
            texts.addView(view, Linear(-1, -2))
        self.click(texts, self.fold)

        buttons = LinearLayout(context)
        buttons.setOrientation(0)
        at = Linear(-1, _dp(40))
        at.topMargin = _dp(6)
        self.card.addView(buttons, at)
        # icons, not words (BroNik 2026-12-11): the words stay as the buttons' descriptions. In the Succubus design
        # no buttons at all, an icon with its word under it (BroNik 2026-12-15): colors() picks which by the design
        for text, icons, action, kind in ((tr("Опции"), ("ic_ab_other", "msg_more"), self.options, "primary"),
                                          (tr("Расширенный выбор"), ("msg_select", "msg_list"), self.advanced, "tonal"),
                                          (tr("Отмена"), ("msg_close", "ic_close_white"), lambda _: self.selection.clear(), "tonal")):
            item = LinearLayout(context)
            item.setOrientation(1)
            item.setGravity(17)
            pill = jclass("android.widget.ImageView")(context)
            icon = _icon_id(context, icons)
            if icon:
                pill.setImageResource(icon)
            pill.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            item.addView(pill, Linear(-1, 0, 1.0))
            word = jclass("android.widget.TextView")(context)
            word.setTextSize(2, 11.0)
            word.setTypeface(bold)
            word.setGravity(17)
            word.setSingleLine(True)
            word.setEllipsize(TruncateAt.END)
            word.setText(tr("Выбор") if kind == "tonal" and action == self.advanced else text)
            word.setVisibility(8)
            item.addView(word, Linear(-1, -2))
            item.setContentDescription(text)
            at = Linear(0, -1, 1.0)
            at.leftMargin = at.rightMargin = _dp(3)
            buttons.addView(item, at)
            self.click(item, action, item)
            self.pills.append((item, pill, word, kind))

        add_own_view(self.player.layout, self.root)
        self.colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))

    def click(self, view, action, *args):
        def pressed(_):
            try:
                action(*args)
            except Exception as e:
                self.plugin.report("selection", e)
        view.setOnClickListener(OnClickListener(pressed))
        self.listeners.append(view)

    def colors(self, colors):
        if self.root is None or colors is None:
            return
        self.colors_now = colors
        self.colors_dirty = not self.shown
        if self.colors_dirty:
            return  # nobody sees it now: painted when it comes up (a change of colors calls this on every frame)
        from . import m3e
        from .library_ui import shaped
        from .sheets import pressable, with_alpha
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        Filter = jclass("android.graphics.PorterDuffColorFilter")
        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        if m3e.is_m3e(self.plugin):
            pal = m3e.tonal_palette(colors)
            for card in (self.card, self.list_card):
                plate = jclass("android.graphics.drawable.GradientDrawable")()
                plate.setStroke(0, 0)
                plate.setColor(int(pal["surface_high"]))
                plate.setCornerRadius(float(_dp(24)))
                card.setBackground(plate)
                card.setElevation(float(_dp(6)))
            self.title.setTextColor(int(pal["on_surface"]))
            self.time.setTextColor(int(pal["on_surface_var"]))
            sc = int(pal["secondary_container"])
            on_sc = int(pal["on_secondary_container"])
            pc = int(pal["primary_container"])
            on_pc = int(pal["on_primary_container"])
            self.arrow.setColorFilter(Filter(on_sc, mode))
            pressable(self.arrow, sc, _dp(20), with_alpha(on_sc, 45))
            for item, pill, word, kind in self.pills:
                word.setVisibility(8)
                if kind == "primary":
                    pill.setColorFilter(Filter(on_pc, mode))
                    pressable(item, pc, _dp(20), with_alpha(on_pc, 45), shine=False)
                else:
                    pill.setColorFilter(Filter(on_sc, mode))
                    pressable(item, sc, _dp(20), with_alpha(on_sc, 45), shine=False)
        else:
            try:
                surface = colors.surfaceContainer
            except Exception:
                surface = ColorUtils.blendARGB(colors.background, colors.tonal, 0.5)
            for card in (self.card, self.list_card):
                plate = jclass("android.graphics.drawable.GradientDrawable")()
                plate.setColor(ColorUtils.setAlphaComponent(surface, 245))
                plate.setCornerRadius(float(shaped(_dp(18))))
                card.setBackground(plate)
            self.title.setTextColor(colors.text)
            self.time.setTextColor(colors.textSecondary)
            self.arrow.setColorFilter(Filter(colors.icon, mode))
            self.arrow.setBackground(self.player.library.selector(_dp(20)) if getattr(self.player, "library", None) is not None else None)
            accent = int(colors.accent)
            light = float(ColorUtils.calculateLuminance(accent)) > 0.5
            on_accent = -16777216 if light else -1
            plain = self.plain_actions()
            for item, pill, word, kind in self.pills:
                word.setVisibility(0 if plain else 8)
                if plain:
                    # DESIGN: an icon with its word, no plate; "Options" in the accent, the rest as the player's icons
                    tint = accent if kind == "primary" else int(colors.icon)
                    pill.setColorFilter(Filter(tint, mode))
                    word.setTextColor(accent if kind == "primary" else int(colors.textSecondary))
                    pressable(item, 0, _dp(14), with_alpha(accent, 50))
                elif kind == "primary":
                    pill.setColorFilter(Filter(on_accent, mode))
                    pressable(item, accent, _dp(14), with_alpha(on_accent, 60), shine=True)
                else:
                    pill.setColorFilter(Filter(accent, mode))
                    pressable(item, with_alpha(accent, 30), _dp(14), with_alpha(accent, 60))
        self.holders_look = None
        if self.adapter is not None:
            self.adapter.changed()

    def plain_actions(self):
        """Icons with words instead of buttons: the Succubus design (BroNik 2026-12-15)."""
        from .styles import SuccubusStyle
        return isinstance(getattr(self.player, "style", None), SuccubusStyle)

    # -- size and place

    def height(self):
        total = _dp(CARD) + _dp(GAP) + _dp(LIST_MAX)
        if self.player.landscape and self.player.panel_top > 0:
            content_top = self.player.plugin.layout_fields.int(self.player.layout, "contentTop")
            room = max(_dp(CARD), self.player.panel_top - content_top - _dp(GAP) - _dp(8))
            return min(total, room)
        return total

    def measure(self, measure, pane):
        if self.root is not None:
            from . import landscape
            _, width = landscape.float_span(0, pane, SIDE, self.player.landscape, dp=_dp)
            measure(self.root, width, self.height())

    def place(self, put, pane_left, panel_top):
        if self.root is not None:
            from . import landscape
            _, content_width = self.player.content_span()
            left, _ = landscape.float_span(pane_left, content_width, SIDE, self.player.landscape, dp=_dp)
            put(self.root, left, panel_top - _dp(GAP) - self.height())

    # -- shown while songs are chosen, with every tab but the player

    def update(self):
        if self.root is None:
            return
        selection = self.selection
        shown = selection.active() and self.player.active_tab != PANEL_ACTIVE
        count = len(selection.items)
        if count:
            self.title.setText(tr("Выбрано: %s") % songs_label(count))
            self.time.setText(format_time(selection.seconds()))
        if not count and self.unfolded:
            self.fold()
        if self.unfolded:
            self.fill_list()
        self.show(shown)

    def show(self, shown):
        if shown == self.shown:
            return
        self.shown = shown
        root = self.root
        root.animate().cancel()
        mini = self.player.mini
        if shown:
            if self.colors_dirty:
                self.colors(self.colors_now)
            if mini is not None:
                mini.show(False)
            root.setVisibility(0)
            root.bringToFront()
            root.setTranslationY(float(_dp(8)))
            root.animate().alpha(1.0).translationY(0.0).setDuration(FADE_MS).start()
        else:
            from .library_ui import Run
            end = Run(lambda: root.setVisibility(8) if not self.shown else None)
            self.runs = [end]  # held until the fade ends
            root.animate().alpha(0.0).setDuration(FADE_MS).withEndAction(end).start()
            if mini is not None:
                mini.tab_changed(self.player.active_tab)
        if mini is not None:
            try:
                mini.pad_screens()
            except Exception as e:
                self.plugin.report("selection room", e)

    # -- the unfolded list

    def fold(self):
        self.unfolded = not self.unfolded and self.selection.active()
        if self.unfolded:
            self.fill_list()
            self.list_card.setVisibility(0)
            self.list_card.setAlpha(0.0)
            self.list_card.setTranslationY(float(_dp(12)))
            self.list_card.animate().alpha(1.0).translationY(0.0).setDuration(FADE_MS).start()
        else:
            self.list_card.animate().cancel()
            self.list_card.setVisibility(8)
        self.arrow.animate().rotation(self.arrow_base + (180.0 if self.unfolded else 0.0)).setDuration(FADE_MS).start()
        self.arrow.setContentDescription(tr("Скрыть выбранные песни") if self.unfolded else tr("Показать выбранные песни"))

    def fill_list(self):
        self.listed = self.selection.tracks()
        height = min(_dp(LIST_MAX), len(self.listed) * _dp(LIST_ROW) + _dp(12))
        params = self.list_card.getLayoutParams()
        if params.height != height:
            params.height = height
            self.list_card.setLayoutParams(params)
        self.adapter.changed()

    def row_view(self, position, convert):
        context = self.context
        Linear = jclass("android.widget.LinearLayout$LayoutParams")
        if convert is None:
            LinearLayout = jclass("android.widget.LinearLayout")
            convert = LinearLayout(context)
            convert.setOrientation(0)
            convert.setGravity(16)
            convert.setPadding(_dp(12), 0, _dp(4), 0)
            convert.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, _dp(LIST_ROW)))
            holder = {}
            image = jclass("org.telegram.ui.Components.BackupImageView")(context)
            image.setRoundRadius(_dp(8))
            convert.addView(image, Linear(_dp(38), _dp(38)))
            texts = LinearLayout(context)
            texts.setOrientation(1)
            texts.setPadding(_dp(10), 0, _dp(4), 0)
            convert.addView(texts, Linear(0, -2, 1.0))
            TruncateAt = jclass("android.text.TextUtils$TruncateAt")
            for name, size in (("title", 14.0), ("artist", 12.0)):
                view = jclass("android.widget.TextView")(context)
                view.setTextSize(2, size)
                view.setSingleLine(True)
                view.setEllipsize(TruncateAt.END)
                texts.addView(view, Linear(-1, -2))
                holder[name] = view
            holder["title"].setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
            minus = jclass("android.widget.TextView")(context)
            minus.setText("−")
            minus.setTextSize(2, 24.0)
            minus.setGravity(17)
            minus.setContentDescription(tr("Убрать из выбранных"))
            convert.addView(minus, Linear(_dp(44), _dp(44)))
            holder["image"] = image
            holder["minus"] = minus
            self.click(minus, self.unchoose, holder)
            self.holders[convert.hashCode()] = holder
        holder = self.holders[convert.hashCode()]
        track = self.listed[position]
        holder["index"] = position
        holder["title"].setText(track.get("title") or "")
        holder["artist"].setText(track.get("artist") or "")
        colors = self.colors_now
        if colors is not None and holder.get("look") != int(colors.text):
            holder["look"] = int(colors.text)
            holder["title"].setTextColor(colors.text)
            holder["artist"].setTextColor(colors.textSecondary)
            holder["minus"].setTextColor(colors.textSecondary)
            holder["minus"].setBackground(self.player.library.selector(_dp(22)) if getattr(self.player, "library", None) is not None else None)
        owner = self.selection.owner or getattr(self.player, "library", None)
        if owner is not None:
            owner.bind_cover(holder["image"], None if "chat" in track else track["path"], 48)
            if track.get("message") is not None:
                jclass("com.exteragram.messenger.player.PlayerCovers").setCover(
                    holder["image"].getImageReceiver(), track["message"], 48, True)
        return convert

    def unchoose(self, holder):
        index = holder.get("index", -1)
        if 0 <= index < len(self.listed):
            path = self.listed[index]["path"]
            self.selection.items.pop(path, None)
            self.selection.changed()

    # -- the buttons

    def advanced(self, anchor):
        player = self.player
        selection = self.selection
        screen = selection.current_list()
        if screen is None or not screen.tracks:
            selection.say(tr("Открой список песен: расширенный выбор работает в нём."))
            return
        menu = self.plugin.sheet_menu(player.sheet, anchor, False)
        later = player.start_menu()
        context = self.context

        def item(icons, text, action):
            def run():
                try:
                    menu.dismiss()
                except Exception:
                    pass
                action()
            menu.add(_icon_id(context, icons), text, later(run))

        tracks = list(screen.tracks)
        item(("msg_select", "msg_check"), tr("Выбрать весь список"), lambda: selection.choose(tracks, True))
        item(("msg_cancel", "msg_close"), tr("Снять выбор в списке"), lambda: selection.choose(tracks, False))
        item(("msg_list", "menu_select_quote"), tr("Всё между первой и последней"), lambda: self.between(tracks))
        item(("msg_retry", "msg_reset"), tr("Инвертировать выбор"), lambda: self.invert(tracks))
        player.show_menu(menu)

    def between(self, tracks):
        marked = [i for i, t in enumerate(tracks) if self.selection.has(t["path"])]
        if len(marked) < 1:
            self.selection.say(tr("В этом списке ещё ничего не выбрано."))
            return
        self.selection.choose(tracks[marked[0]:marked[-1] + 1], True)

    def invert(self, tracks):
        items = self.selection.items
        for track in tracks:
            path = track.get("path")
            if not path:
                continue
            if path in items:
                del items[path]
            else:
                items[path] = track
        self.selection.changed()

    def options(self, anchor=None):
        Options(self.selection).show()

    def dispose(self):
        for view in self.listeners:
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.listeners = []
        self.holders = {}
        if self.list is not None:
            try:
                self.list.setAdapter(None)
            except Exception:
                pass
        if self.adapter is not None:
            self.adapter.observers = []
        if self.root is not None:
            try:
                self.player.layout.removeView(self.root)
            except Exception:
                pass
        self.root = None
        self.runs = []
        self.pills = []
        self.listed = []


class Options:
    """The sheet of what can be done with all the chosen songs at once."""

    def __init__(self, selection):
        self.selection = selection
        self.player = selection.player
        self.plugin = selection.plugin
        self.data = self.plugin.music
        self.sheet = None
        self.tracks = selection.tracks()
        self.files = [t for t in self.tracks if "chat" not in t]  # the phone's songs
        self.chats = [t for t in self.tracks if "chat" in t]  # songs from chats, downloaded or not

    def setting(self, key, default):
        return bool(self.plugin.get_setting(key, default))

    def show(self):
        from .sheets import Sheet
        tracks = self.tracks
        if not tracks:
            return
        sheet = Sheet(self.player.context, self.player)
        self.sheet = sheet
        sheet.title(tr("Выбрано: %s") % songs_label(len(tracks)))
        sheet.text(format_time(self.selection.seconds()))
        if self.chats and self.files:
            sheet.text(tr("Песни из чатов: %s. Любимые, теги, история, скрытие и удаление — только для песен с телефона.")
                       % len(self.chats))
        LinearLayout = jclass("android.widget.LinearLayout")
        column = LinearLayout(self.player.context)
        column.setOrientation(1)
        self.column = column

        self.row(("msg_played", "player_play"), tr("Играть"), self.play)
        self.row(("player_new_shuffle", "player_shuffle", "msg_shuffle"), tr("Перемешать и играть"), self.shuffle_play)
        self.gap()
        self.check(tr("Перемешать, а потом:"), SHUFFLE_THEN, False)
        self.row(("player_new_next", "msg_forward"), tr("Играть после текущей"), self.play_next)
        self.row(("player_new_queue", "msg_list"), tr("Добавить в текущую очередь"), self.play_last)
        files = self.files
        if files:
            self.row(("msg_list", "msg_add"), tr("Добавить в другую очередь"), self.other_queue, arrow=True)
        self.row(("msg_addfolder",), tr("Добавить в плейлисты"), self.playlists, arrow=True)
        if self.player.queue_visible() and self.player.queue_screen is not None:
            self.row(("msg_remove", "msg_delete"), tr("Убрать из очереди"), self.out_of_queue)
        self.gap()
        if not files:
            pass  # favorites are the phone's songs
        elif all(self.data.is_favorite(t["path"]) for t in files):
            self.row(("media_like_active",), tr("Убрать из любимых"), lambda: self.favorite(False))
        else:
            self.row(("media_like",), tr("В любимые"), lambda: self.favorite(True))
        if files and len(tracks) == 1:
            self.row(("menu_tag_edit", "msg_edit"), tr("Изменить теги"), self.edit_tags)
        self.row(("msg_share",), tr("Поделиться"), self.share)
        # DESIGN: icon and row placement for "Отправить в чат…" in selection options
        self.row(("msg_forward", "msg_share"), tr("Отправить в чат…"), self.send_to_chat, arrow=True)
        if files:
            self.row(("msg_clear_recent", "msg_delete"), tr("Очистить историю воспроизведения"), self.clear_history, arrow=True)
            # DESIGN: icon, placement and wording of the hide action in the selection Options sheet
            if all(self.data.is_hidden(t["path"]) for t in files):
                self.row(("msg_archive", "msg_retry"), tr("Показать в медиатеке"), lambda: self.set_hidden(False))
            else:
                self.row(("msg_archive_hide", "msg_archive", "msg_block"),
                         tr("Скрыть песни") if len(files) > 1 else tr("Скрыть песню"),
                         lambda: self.set_hidden(True))
            self.row(("msg_delete",), tr("Удалить навсегда"), self.delete, danger=True, arrow=True)
        self.gap()
        self.check(tr("Закрыть режим выбора после выбора опции"), CLOSE_AFTER, True)
        sheet.view(column, top=16)
        sheet.button(tr("Закрыть"), None, kind="tonal")
        sheet.show()

    # -- pieces

    def gap(self):
        self.column.addView(jclass("android.view.View")(self.player.context), self.sheet.params(-1, _dp(10)))

    def row(self, icons, text, action, danger=False, arrow=False):
        """A plate with an icon and its words; a tap closes the sheet and does it. arrow: something to choose or
        confirm comes next, so the choice is not ended yet."""
        from .sheets import drawable, pressable, rounded, with_alpha
        sheet = self.sheet
        colors = sheet.colors
        context = self.player.context
        m3e_on = bool(sheet.m3e)
        row = jclass("android.widget.LinearLayout")(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(14), 0, _dp(14), 0)
        image = jclass("android.widget.ImageView")(context)
        icon = drawable(context, icons)
        if m3e_on:
            tint = colors.danger if danger else colors.on_secondary_container
            badge_bg = with_alpha(colors.danger, 36) if danger else colors.secondary_container
            if icon is not None:
                icon.setTint(tint)
                image.setImageDrawable(icon)
            image.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
            image.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
            image.setBackground(rounded(badge_bg, _dp(18)))
            row.addView(image, jclass("android.widget.LinearLayout$LayoutParams")(_dp(36), _dp(36)))
        else:
            tint = colors.danger if danger else colors.accent
            if icon is not None:
                icon.setTint(tint)
                image.setImageDrawable(icon)
            image.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            row.addView(image, jclass("android.widget.LinearLayout$LayoutParams")(_dp(28), _dp(28)))
        label = sheet.label(15, colors.danger if danger else colors.text, bold=m3e_on)
        label.setText(text)
        label.setPadding(_dp(14), 0, 0, 0)
        row.addView(label, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        pressable(row, colors.plate, _dp(20 if m3e_on else 14), with_alpha(colors.text, 40))

        def pressed():
            sheet.close()
            if arrow:
                # the next sheet once this one has gone: its blurred backdrop would catch this one mid-way
                run_on_ui_thread(lambda: self.guarded(action), 260)
            else:
                self.guarded(action)
                self.finish()

        sheet.click(row, pressed)
        top = 6 if self.column.getChildCount() else 0
        self.column.addView(row, sheet.params(-1, _dp(54 if m3e_on else 48), top=top))

    def check(self, text, key, default):
        """A box ticked or not, kept as a setting; a tap turns it."""
        from .sheets import drawable, pressable, rounded, with_alpha
        sheet = self.sheet
        colors = sheet.colors
        context = self.player.context
        m3e_on = bool(sheet.m3e)
        row = jclass("android.widget.LinearLayout")(context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(14), 0, _dp(14), 0)
        box = jclass("android.widget.ImageView")(context)
        box.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
        box.setPadding(_dp(2), _dp(2), _dp(2), _dp(2))
        row.addView(box, jclass("android.widget.LinearLayout$LayoutParams")(_dp(22), _dp(22)))
        label = sheet.label(15, colors.text if m3e_on else colors.soft)
        label.setText(text)
        label.setPadding(_dp(14), 0, 0, 0)
        row.addView(label, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        tick = drawable(context, ("msg_check_s", "msg_check", "checkbig"))

        def paint(on):
            if on:
                box.setBackground(rounded(colors.accent, _dp(7 if m3e_on else 6)))
                if tick is not None:
                    tick.setTint(colors.on_accent)
                    box.setImageDrawable(tick)
            elif m3e_on:
                box.setBackground(rounded(colors.surface_highest, _dp(7)))
                box.setImageDrawable(None)
            else:
                box.setBackground(rounded(0, _dp(6), _dp(2), with_alpha(colors.text, 110)))
                box.setImageDrawable(None)

        state = [self.setting(key, default)]
        paint(state[0])

        def turned():
            state[0] = not state[0]
            self.plugin.set_setting(key, state[0])
            paint(state[0])

        if m3e_on:
            pressable(row, colors.plate, _dp(16), with_alpha(colors.text, 34))
        else:
            row.setBackground(self.player.library.selector(_dp(14)) if getattr(self.player, "library", None) is not None else None)
        sheet.click(row, turned)
        top = 6 if self.column.getChildCount() else 0
        self.column.addView(row, sheet.params(-1, _dp(48 if m3e_on else 44), top=top))

    def finish(self):
        """After an option: the choice ends, unless the box under the options says otherwise."""
        if self.setting(CLOSE_AFTER, True):
            self.selection.clear()

    def say(self, text, animation="info"):
        self.selection.say(text, animation)

    def guarded(self, action):
        try:
            action()
        except Exception as e:
            self.plugin.report("selection", e)

    def owner(self):
        return self.selection.owner or getattr(self.player, "library", None)

    def ordered(self):
        tracks = list(self.tracks)
        if self.setting(SHUFFLE_THEN, False):
            random.shuffle(tracks)
        return tracks

    # -- options

    def with_messages(self, action):
        """The action once every chosen song from a chat has its message: a queue kept since before a restart has
        only their names until Telegram answers. Songs deleted there are left out, and that is said."""
        missing = [t for t in self.chats if t.get("message") is None]
        if not missing:
            action()
            return
        from . import chat_songs

        def loaded(found):
            for track in missing:
                track["message"] = found.get(chat_songs.key_of(track["chat"]))
            gone = sum(t["message"] is None for t in missing)
            self.chats = [t for t in self.chats if t["message"] is not None]
            self.tracks = [t for t in self.tracks if "chat" not in t or t["message"] is not None]
            if not self.tracks:
                self.say(tr("Эти песни больше недоступны в Telegram."))
                return
            self.guarded(action)
            if gone:
                self.say(tr("Недоступно в Telegram: %s.") % songs_label(gone))

        chat_songs.load([t["chat"] for t in missing], loaded)

    def start(self, tracks):
        if any("chat" in t for t in tracks):
            self.plugin.queues.play_tracks(tracks, tr("Выбранные песни"))
        else:
            self.plugin.queues.coming_from({"kind": "selection"})
            self.data.play(tracks, 0, tr("Выбранные песни"))

    def play(self):
        def go():
            self.player.show_tab(PANEL_ACTIVE)
            self.start(list(self.tracks))

        self.with_messages(go)

    def shuffle_play(self):
        def go():
            tracks = list(self.tracks)
            random.shuffle(tracks)
            self.player.show_tab(PANEL_ACTIVE)
            self.start(tracks)

        self.with_messages(go)

    def nothing_plays(self):
        controller = jclass("org.telegram.messenger.MediaController").getInstance()
        return controller.getPlayingMessageObject() is None

    def play_next(self):
        self.with_messages(self.put_next)

    def play_last(self):
        self.with_messages(self.put_last)

    def put_next(self):
        tracks = self.ordered()
        if self.nothing_plays():
            self.start(tracks)
        else:
            smart = getattr(self.plugin, "smart", None)
            if smart is not None:
                # "Shuffle, then": the songs are part of the shuffle, smart shuffle may move them
                smart.loose = bool(self.setting(SHUFFLE_THEN, False))
            try:
                for track in reversed(tracks):  # each goes right after the current one: the last first
                    if "chat" in track:
                        self.data.insert_message(track["message"], True)
                    else:
                        self.data.play_next(track)
            finally:
                if smart is not None:
                    smart.loose = False
        self.refresh_queue()
        self.say(tr("%s заиграют после текущей.") % songs_label(len(tracks)) if len(tracks) > 1
                 else tr("Песня заиграет следующей"), "saved_messages")

    def put_last(self):
        tracks = self.ordered()
        if self.nothing_plays():
            self.start(tracks)
        else:
            for track in tracks:
                if "chat" in track:
                    self.data.insert_message(track["message"], False)
                else:
                    self.data.play_last(track)
        self.refresh_queue()
        self.say(tr("Добавлено в конец очереди: %s.") % songs_label(len(tracks)), "saved_messages")

    def out_of_queue(self):
        screen = self.player.queue_screen
        gone = screen.remove_chosen() if screen is not None else 0
        self.say(tr("Убрано из очереди: %s.") % songs_label(gone) if gone else tr("В этой очереди нет выбранных песен."),
                 "ic_delete" if gone else "info")

    def refresh_queue(self):
        if self.player.queue_visible():
            self.player.queue_screen.refresh_soon()

    def other_queue(self):
        from .sheets import pick
        store = self.plugin.queues
        others = [e for e in store.entries if e.get("kind") == "library" and e["key"] != store.active]
        if not others:
            self.say(tr("Других очередей из Медиатеки пока нет."))
            return
        options = [(tr(e["title"]), songs_label(len(e.get("paths") or []))) for e in others]

        def chosen(index):
            entry = others[index]
            known = set(entry.get("paths") or [])
            paths = [t["path"] for t in self.ordered() if "chat" not in t and t["path"] not in known]
            entry["paths"] = list(entry.get("paths") or []) + paths
            store.save()
            self.say(tr("Добавлено в очередь «%s».") % tr(entry["title"]), "saved_messages")
            self.finish()

        pick(self.player.context, tr("Добавить в другую очередь"), options, -1, chosen, owner=self.player)

    def playlists(self):
        from .sheets import Sheet, drawable, pressable, with_alpha
        from .playlists_ui import ask_name
        store = self.plugin.playlists
        ordered = self.ordered()
        paths = [t["path"] for t in ordered if "chat" not in t]
        refs = [t["chat"] for t in ordered if "chat" in t]
        if not paths:
            # songs from chats go into the library's songs from Telegram (P-129)
            added = store.add_refs(refs)
            self.say(tr("Добавлено в медиатеку: %s.") % songs_label(added) if added
                     else tr("Эти песни уже есть в медиатеке."), "saved_messages" if added else "info")
            self.finish()
            return
        sheet = Sheet(self.player.context, self.player)
        colors = sheet.colors
        context = self.player.context
        sheet.title(tr("Добавить в плейлисты"))
        sheet.text((tr("Отметь плейлисты, куда добавить: %s. Песни из чатов попадут в медиатеку.") if refs
                    else tr("Отметь плейлисты, куда добавить: %s.")) % songs_label(len(paths)))
        LinearLayout = jclass("android.widget.LinearLayout")
        column = LinearLayout(context)
        column.setOrientation(1)
        picked = set()

        def created(name):
            item = store.create(name, paths)
            store.add_refs(refs)
            self.say(tr("Добавлено в «%s».") % item["name"], "saved_messages")
            self.finish()

        def new_list():
            ask_name(self.player, tr("Новый плейлист"), "", created, tr("Создать"))

        m3e_on = bool(sheet.m3e)

        def add_row(text, icon_names, action, top):
            row = LinearLayout(context)
            row.setOrientation(0)
            row.setGravity(16)
            row.setPadding(_dp(16), 0, _dp(14), 0)
            label = sheet.label(16, colors.text)
            label.setText(text)
            row.addView(label, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
            mark = jclass("android.widget.ImageView")(context)
            icon = drawable(context, icon_names) if icon_names else None
            if icon is not None:
                icon.setTint(colors.accent)
                mark.setImageDrawable(icon)
            row.addView(mark, jclass("android.widget.LinearLayout$LayoutParams")(_dp(24), _dp(24)))
            pressable(row, colors.plate, _dp(20 if m3e_on else 16), with_alpha(colors.text, 40))
            sheet.click(row, lambda: action(row, label, mark))
            column.addView(row, sheet.params(-1, _dp(52 if m3e_on else 50), top=top))
            return row, mark

        add_row(tr("Создать плейлист"), ("msg_add",), lambda row, label, mark: (sheet.close(), new_list()), 0)
        tick = ("msg_check_s", "msg_check", "checkbig")
        for item in store.items:
            def toggle(row, label, mark, playlist_id=item["id"]):
                if playlist_id in picked:
                    picked.discard(playlist_id)
                    mark.setImageDrawable(None)
                    label.setTextColor(colors.text)
                    pressable(row, colors.plate, _dp(20 if m3e_on else 16), with_alpha(colors.text, 40))
                else:
                    picked.add(playlist_id)
                    icon = drawable(context, tick)
                    if m3e_on:
                        if icon is not None:
                            icon.setTint(colors.on_primary_container)
                            mark.setImageDrawable(icon)
                        label.setTextColor(colors.on_primary_container)
                        pressable(row, colors.primary_container, _dp(20), with_alpha(colors.on_primary_container, 40))
                    else:
                        if icon is not None:
                            icon.setTint(colors.accent)
                            mark.setImageDrawable(icon)
                        pressable(row, with_alpha(colors.accent, 26), _dp(16), with_alpha(colors.text, 40),
                                  outline=with_alpha(colors.accent, 140))
            row, mark = add_row(item["name"], None, toggle, 8)

        def add():
            if not picked:
                self.say(tr("Не отмечено ни одного плейлиста."))
                return
            names = []
            store.add_refs(refs)
            for playlist_id in picked:
                store.add(playlist_id, paths)
                found = store.find(playlist_id)
                if found is not None:
                    names.append(found["name"])
            self.say(tr("Добавлено в «%s».") % "», «".join(names), "saved_messages")
            self.finish()

        sheet.view(column, top=18)
        sheet.button(tr("Добавить"), add)
        sheet.button(tr("Закрыть"), None, kind="tonal")
        sheet.show()

    def favorite(self, liked):
        for track in self.files:
            if self.data.is_favorite(track["path"]) != liked:
                self.data.toggle_favorite(track["path"])
        owner = self.owner()
        if owner is not None:
            owner.data_changed()
        self.player.update_like()
        count = songs_label(len(self.files))
        self.say(tr("Добавлено в любимые: %s.") % count if liked else tr("Убрано из любимых: %s.") % count,
                 "saved_messages" if liked else "ic_delete")

    def set_hidden(self, hidden):
        if hidden:
            count = self.data.hide(self.files)
            if count:
                self.say(tr("Скрыто: %s. Вернуть можно в Настройках.") % songs_label(count), "info")
            else:
                self.say(tr("Эти песни уже скрыты."), "info")
        else:
            count = self.data.unhide([t["path"] for t in self.files])
            if count:
                self.say(tr("Возвращено в медиатеку: %s.") % songs_label(count), "saved_messages")

    def edit_tags(self):
        owner = self.owner()
        if owner is not None and self.tracks:
            owner.edit_tags(self.tracks[0]["path"])

    def send_to_chat(self):
        self.with_messages(self.pick_chat)

    def pick_chat(self):
        from .send_chat import can_forward, send_files_to_chat
        files = [t["path"] for t in self.files if os.path.isfile(t["path"])]
        messages = [t["message"] for t in self.chats if can_forward(t["message"])]
        if not files and not messages:
            self.say(tr("Чаты этих песен запрещают пересылку.") if self.chats else tr("Этих песен нет на телефоне."))
            return
        send_files_to_chat(self.plugin, files, say=self.say, on_sent=self.finish, messages=messages)

    def share(self):
        self.with_messages(self.share_files)

    def share_files(self):
        from .chat_songs import file_of
        from .send_chat import can_forward
        files = [t["path"] for t in self.files if os.path.isfile(t["path"])]
        allowed = [t["message"] for t in self.chats if can_forward(t["message"])]
        files += [path for path in map(file_of, allowed) if path]
        if not files:
            self.say(tr("Этих песен нет на телефоне.") if not self.chats else
                     tr("Песни ещё не скачаны. Отправь их в чат: для этого скачивать не нужно.") if allowed else
                     tr("Чаты этих песен запрещают пересылку."))
            return
        context = self.player.context
        Intent = jclass("android.content.Intent")
        application = jclass("org.telegram.messenger.ApplicationLoader").getApplicationId()
        Provider = jclass("androidx.core.content.FileProvider")
        uris = jclass("java.util.ArrayList")()
        for path in files:
            uris.add(Provider.getUriForFile(context, application + ".provider", jclass("java.io.File")(path)))
        if uris.size() == 1:
            intent = Intent(Intent.ACTION_SEND)
            intent.putExtra(Intent.EXTRA_STREAM, uris.get(0))
        else:
            intent = Intent(Intent.ACTION_SEND_MULTIPLE)
            intent.putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
        intent.setType("audio/*")
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        chooser = Intent.createChooser(intent, tr("Поделиться песнями") if uris.size() > 1 else tr("Поделиться песней"))
        chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(chooser)

    def clear_history(self):
        from .sheets import confirm
        tracks = list(self.files)

        def clear():
            for track in tracks:
                self.data.clear_history(track["path"])
            self.say(tr("История воспроизведения очищена: %s.") % songs_label(len(tracks)), "ic_delete")
            self.finish()

        confirm(self.player.context, tr("Очистить историю воспроизведения?"),
                tr("%s пропадут из истории, а их прослушивания обнулятся. Вернуть это нельзя.") % songs_label(len(tracks)),
                tr("Очистить"), clear, owner=self.player, icons=("msg_clear_recent", "msg_delete"), danger=True)

    def delete(self):
        """Android asks the person itself before files another app owns are deleted; this only starts the ask."""
        from .sheets import confirm
        tracks = list(self.files)

        def delete():
            MediaStore = jclass("android.provider.MediaStore")
            resolver = self.player.context.getContentResolver()
            external = MediaStore.Audio.Media.getContentUri("external")
            String = jclass("java.lang.String")
            from java import jarray
            uris = jclass("java.util.ArrayList")()
            for track in tracks:
                cursor = resolver.query(external, jarray(String)(["_id"]), "_data=?", jarray(String)([track["path"]]), None)
                if cursor is None:
                    continue
                try:
                    if cursor.moveToFirst():
                        uris.add(jclass("android.content.ContentUris").withAppendedId(external, cursor.getLong(0)))
                finally:
                    cursor.close()
            activity = jclass("org.telegram.ui.LaunchActivity").instance
            if uris.isEmpty() or activity is None or jclass("android.os.Build$VERSION").SDK_INT < 30:
                self.say(tr("Android не дал удалить эти файлы отсюда."))
                return
            pending = MediaStore.createDeleteRequest(resolver, uris)
            activity.startIntentSenderForResult(pending.getIntentSender(), 7302, None, 0, 0, 0)
            self.finish()

        count = songs_label(len(tracks))
        confirm(self.player.context, tr("Удалить навсегда: %s?") % count,
                tr("Файлы удалятся с телефона вместе с тегами и обложками. Android спросит ещё раз, вернуть их будет нельзя."),
                tr("Удалить"), delete, owner=self.player, icons=("msg_delete",), danger=True)
