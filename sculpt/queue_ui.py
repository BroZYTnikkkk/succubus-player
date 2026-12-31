# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The Queue tab, as Musicolet has it: which queue on top, its numbers below, the songs, a search at the bottom.

The queue on screen is either the one playing (MediaController's own list, live) or one of the others kept by
QueueStore, shown as they were left: a tap on a song of another queue switches to it.
"""

import os
import random
import threading

from android_utils import OnClickListener, run_on_ui_thread
from java import dynamic_proxy, jarray, jclass
from java.lang import Boolean as JBoolean, Integer as JInteger

from . import chat_songs, m3e, notices
from .i18n import tr
from .common import add_own_view, fenced_pages, profile_order, MARGIN, MEDIA_CONTROLLER, QUEUE_LIST_TAG, _dp, _log, sculpt_class, sculpt_method, swallow_touches, tab_scrim
from .music import local_path
from .library_ui import LibraryView, field_radius, line_plate, shaped
from .looks import ExpressiveLook
from .spread import gently

rounded = LibraryView.rounded

ROW, MENU, MOVED, HELD, DRAG, ORDER = 1, 2, 3, 4, 5, 6  # sculpt.QueueList's events
REVEAL_TOP_DP = 96  # a found song's place under the list's top, as in the library


class Events(dynamic_proxy(jclass("android.os.Handler$Callback"))):
    """QueueList's events, passed on while the screen lives; dropped after, so nothing keeps it alive."""

    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def handleMessage(self, message):
        screen = self.screen
        if screen is not None:
            screen.event(message.what, message.arg1, message.arg2, message.obj)
        return True


class Watcher(dynamic_proxy(jclass("android.text.TextWatcher"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def afterTextChanged(self, text):
        if self.action is not None:
            self.action(str(text))

    def beforeTextChanged(self, text, start, count, after):
        pass

    def onTextChanged(self, text, start, before, count):
        pass


def clock(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)
    return "%d:%02d" % (seconds // 60, seconds % 60)


class Row:
    """One song as the screen shows it, and what is needed to play it."""

    __slots__ = ("title", "artist", "album", "seconds", "path", "message", "ref", "chosen_as")

    def __init__(self, title, artist, album, seconds, path=None, message=None, ref=None):
        self.title, self.artist, self.album, self.seconds, self.path, self.message = title, artist, album, seconds, path, message
        self.ref = ref  # a chat's song whose message has not come yet
        self.chosen_as = path

    def key(self):
        """What the selection knows the song by: its file, else its chat and message."""
        if self.chosen_as is None:
            if self.message is not None:
                self.chosen_as = "tg:%d:%d" % (self.message.getDialogId(), self.message.getId())
            elif self.ref is not None:
                self.chosen_as = "tg:%d:%d" % chat_songs.key_of(self.ref)
        return self.chosen_as


NEAR = (12, 24)  # songs before and after the current one that are shown while a long queue is read
PACKED = 64  # songs put into a Java array in one go: all of a long queue held Python for 15 ms
READ_ASIDE = 60  # songs: a longer queue is read on a thread when its tab opens before it was made ready


def _header_metrics(width, dp=_dp):
    """Keep all five targets full size until even a gapless row cannot fit."""
    side, gap, edge = dp(48), dp(2), dp(8)
    if width <= 0:
        return side, gap, edge
    if width < 5 * side:
        return width // 5, 0, 0
    spare = width - 5 * side
    if spare < 4 * gap:
        return side, spare // 4, 0
    return side, gap, min(edge, (spare - 4 * gap) // 2)


class QueueScreen:
    # whether it covers the player: the Java frame stops drawing the bars under it (frame.py)
    @property
    def visible(self):
        return self._visible

    @visible.setter
    def visible(self, value):
        changed = value != getattr(self, "_visible", None)
        self._visible = value
        link = getattr(getattr(self, "plugin", None), "frame", None)
        if changed and link is not None:
            link.soon()

    def __init__(self, player, context):
        self.player = player
        self.plugin = player.plugin
        self.store = self.plugin.queues
        self.music = self.plugin.music
        self.context = context
        self.visible = False
        self.shown_key = None
        self.rows = []
        self.sent = None  # what the list was last filled with; None when it may have changed since (a song dragged)
        self.filled_key = None  # the queue whose rows the list holds
        self.order = []  # positions in rows of what the list shows (the search narrows it)
        self.query = ""
        self.dragging = False  # a row is in the hand: the list is not filled anew until it lies again
        self.late = False  # something asked for that meanwhile
        self.refresh_posted = False
        self.reading = 0  # the last reading aside (read_aside): an older one that ends later is dropped
        self.reader = None  # (queue, reading) while one runs
        self.near = None  # (queue, its rows shown, where they start in it) until the whole queue is in the list
        self.asked = self.opened = False  # asked for again meanwhile; the tab waits for it
        self.clicks = []
        self.events = Events(self)
        player.selection.watch(self)  # songs chosen together (selection.py): their rows get a frame
        self.watcher = None
        self.list = None
        self.methods = {}
        self.colors = None
        from .looks import current
        self.look = current()  # the design's look (looks.py), read again whenever the tab is shown

        FrameLayout = jclass("android.widget.FrameLayout")
        LinearLayout = jclass("android.widget.LinearLayout")
        self.root = FrameLayout(context)
        swallow_touches(self.root)
        self.root.setBackgroundColor(0)  # the first background of a view lays out all around it
        self.root.setVisibility(8)
        self.pages = fenced_pages(self.root)
        column = LinearLayout(context)
        column.setOrientation(1)
        self.pages.addView(column, FrameLayout.LayoutParams(-1, -1))

        # ⌄ to close the player, as on every tab; which queue: "6. Все песни ▾"; ✕ to let it go
        head = LinearLayout(context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(8), _dp(8), _dp(4), _dp(4))
        head.setTag("succubus_field")
        self.collapse = self.icon(("arrow_more",), tr("Закрыть плеер"), lambda: self.player.collapseButton.performClick())
        head.addView(self.collapse, LinearLayout.LayoutParams(_dp(40), _dp(40)))
        self.picker = LinearLayout(context)
        self.picker.setOrientation(0)
        self.picker.setGravity(16)
        self.picker.setPadding(_dp(16), 0, _dp(12), 0)
        self.picker_text = self.text(20, bold=True)
        self.picker.addView(self.picker_text, LinearLayout.LayoutParams(0, -2, 1.0))
        self.chevron = self.icon(("ic_arrow_drop_down", "arrow_more", "msg_arrowright"), tr("Выбрать очередь"), None)
        self.picker.addView(self.chevron, LinearLayout.LayoutParams(_dp(28), _dp(28)))
        self.on_click(self.picker, self.pick_queue)
        place = LinearLayout.LayoutParams(0, _dp(56), 1.0)
        place.setMarginStart(_dp(4))
        head.addView(self.picker, place)
        self.close = self.icon(("ic_close_white", "msg_close", "ic_ab_close"), tr("Убрать очередь"),
                               lambda: None if self.player.fold.second_tap() else self.remove_queue())
        head.addView(self.close, LinearLayout.LayoutParams(_dp(48), _dp(48)))
        self.head = head
        column.addView(head, LinearLayout.LayoutParams(-1, -2))

        # M3E Headline Large title + live meta row (hidden in non-M3E themes).
        m3e_title_box = LinearLayout(context)
        m3e_title_box.setOrientation(1)
        m3e_title_box.setPadding(_dp(20), _dp(2), _dp(20), _dp(8))
        m3e_title_box.setTag("succubus_field")
        self.m3e_title = self.text(ExpressiveLook.big_sp, bold=True)
        self.m3e_title.setIncludeFontPadding(False)
        self.m3e_title.setText(tr("Очередь"))
        self.m3e_meta = self.text(13, bold=False)
        self.m3e_meta.setIncludeFontPadding(False)
        m3e_title_box.addView(self.m3e_title, LinearLayout.LayoutParams(-1, -2))
        meta_lp = LinearLayout.LayoutParams(-1, -2)
        meta_lp.topMargin = _dp(3)
        m3e_title_box.addView(self.m3e_meta, meta_lp)
        m3e_title_box.setVisibility(8)
        self.m3e_title_box = m3e_title_box
        self.m3e_spacer = jclass("android.view.View")(context)
        self._m3e_header_mode = None
        self._m3e_morph_attached = False
        self._picker_morph = False
        column.addView(m3e_title_box, LinearLayout.LayoutParams(-1, -2))

        # Mornye Queue order pills: Shuffle, Repeat, Endless, AutoMix (hidden in other looks).
        order_row = LinearLayout(context)
        order_row.setOrientation(0)
        order_row.setGravity(16)
        order_row.setPadding(_dp(16), _dp(4), _dp(16), _dp(6))
        order_row.setTag("succubus_field")
        order_row.setVisibility(8)
        self.order_long_listeners = []

        def make_pill(names, desc, tap, held, last=False):
            pill = FrameLayout(context)
            ic = self.icon(names, desc, None)
            pill.addView(ic, FrameLayout.LayoutParams(_dp(22), _dp(22), 17))
            self.on_click(pill, tap)
            if held is not None:
                from .library_ui import LongClick
                lc = LongClick(held)
                pill.setOnLongClickListener(lc)
                self.order_long_listeners.append((pill, lc))
            lp = LinearLayout.LayoutParams(0, _dp(38), 1.0)
            if not last:
                lp.setMarginEnd(_dp(8))
            order_row.addView(pill, lp)
            return pill, ic

        has_endless = getattr(self.plugin, "endless", None) is not None
        self.order_shuffle, self.order_shuffle_icon = make_pill(
            ("player_new_shuffle", "msg_shuffle"), tr("Перемешать"),
            self.toggle_shuffle_order, lambda: self.player.shuffle_menu(self.order_shuffle))
        self.order_repeat, self.order_repeat_icon = make_pill(
            ("player_new_repeatall", "msg_repeat"), tr("Повтор"),
            self.cycle_repeat_order, lambda: self.player.repeat_menu(self.order_repeat))
        if has_endless:
            self.order_endless, self.order_endless_icon = make_pill(
                ("player_new_repeatall", "msg_repeat"), tr("Бесконечный плейлист"),
                self.toggle_endless_order, lambda: self.player.repeat_menu(self.order_endless))
            icon_draw = self.plugin.endless._icon()
            if icon_draw is not None:
                self.order_endless_icon.setImageDrawable(icon_draw)
        else:
            self.order_endless = self.order_endless_icon = None
        self.order_automix, self.order_automix_icon = make_pill(
            ("sculpt_automix", "msg_shuffle"), "AutoMix",
            self.toggle_automix_order, self.open_automix_menu,
            last=True)
        self.order_row = order_row
        self._order_header_mode = None
        column.addView(order_row, LinearLayout.LayoutParams(-1, -2))

        # ≡   position / count, length   ⋯ (to a playlist is in it)
        bar = LinearLayout(context)
        bar.setOrientation(0)
        bar.setGravity(16)
        bar.setPadding(_dp(8), 0, _dp(8), 0)
        self.sort_button = self.icon(("msg_sort", "msg2_sort", "msg_list"), tr("Упорядочить"), self.sort_menu)
        bar.addView(self.sort_button, LinearLayout.LayoutParams(_dp(48), _dp(48)))
        # DESIGN: play/pause icon state and bar balance next to sort
        self.play_button = self.icon(("player_new_play", "player_play", "msg_play", "sculpt_play"), tr("Играть очередь"), self.play_queue)
        self.play_button.setVisibility(8)
        bar.addView(self.play_button, LinearLayout.LayoutParams(_dp(48), _dp(48)))
        counts = LinearLayout(context)
        counts.setOrientation(1)
        counts.setGravity(17)
        self.position_text = self.text(15)
        self.position_text.setIncludeFontPadding(False)
        self.position_text.setGravity(17)
        self.length_text = self.text(14)
        self.length_text.setIncludeFontPadding(False)
        self.length_text.setGravity(17)
        counts.addView(self.position_text, LinearLayout.LayoutParams(-1, -2))
        counts.addView(self.length_text, LinearLayout.LayoutParams(-1, -2))
        self.counts_box = counts
        bar.addView(counts, LinearLayout.LayoutParams(0, -2, 1.0))
        self.more_button = self.icon(("ic_ab_other", "msg_more"), tr("Меню очереди"), self.queue_menu)
        bar.addView(self.more_button, LinearLayout.LayoutParams(_dp(48), _dp(48)))
        bar.setTag("succubus_field")  # mini_player.FIELD_TAG: the mini player is not let go over these buttons
        self.bar = bar
        column.addView(bar, LinearLayout.LayoutParams(-1, _dp(60)))
        self.divider = jclass("android.view.View")(context)
        column.addView(self.divider, LinearLayout.LayoutParams(-1, max(1, _dp(1) // 2)))

        # search at the top under the queue bar, matching Home and Library (clear of the floating mini player)
        search = LinearLayout(context)
        search.setOrientation(0)
        search.setGravity(16)
        search.setPadding(_dp(MARGIN), 0, _dp(MARGIN), 0)
        self.search_icon = self.icon(("outline_search_1_24", "msg_search"), tr("Поиск"), None)
        search.addView(self.search_icon, LinearLayout.LayoutParams(_dp(32), _dp(32)))
        self.search = jclass("android.widget.EditText")(context)
        self.search.setHint(tr("Искать в этой очереди…"))
        self.search.setTextSize(2, 16.0)
        self.search.setSingleLine(True)
        self.search.setBackground(None)
        self.search.setPadding(_dp(12), 0, 0, 0)
        self.watcher = Watcher(self.searched)
        self.search.addTextChangedListener(self.watcher)
        search.addView(self.search, LinearLayout.LayoutParams(0, -1, 1.0))
        self.search_clear = self.icon(("msg_close", "ic_close_white"), tr("Очистить поиск"), self.clear_search)
        self.search_clear.setVisibility(8)
        search.addView(self.search_clear, LinearLayout.LayoutParams(_dp(36), _dp(36)))
        self.search_line = jclass("android.view.View")(context)  # kept for the colors; the plate needs no line
        self.search_line.setVisibility(8)
        self.search_row = search
        column.addView(search, LinearLayout.LayoutParams(-1, _dp(48)))

        # the songs: this plugin's own RecyclerView, or a note when its Java code is not there
        holder = FrameLayout(context)
        self.holder = holder
        self.empty = self.text(15)
        self.empty.setGravity(17)
        self.empty.setSingleLine(False)
        self.empty.setPadding(_dp(32), 0, _dp(32), 0)
        holder.addView(self.empty, FrameLayout.LayoutParams(-1, -1))
        cls = sculpt_class("sculpt.QueueList")
        if cls is not None:
            try:
                for method in cls.getDeclaredMethods():  # with the inherited ones there are hundreds (P-195)
                    self.methods[str(method.getName())] = method
                # made by Java inside the holder; Python keeps only the holder, never a QueueList, which Chaquopy
                # cannot wrap after a reinstall loads the DEX again
                self.methods["attach"].invoke(None, context, self.events, holder, tr("Перетащить"), tr("Меню песни"))
                holder.setTag(QUEUE_LIST_TAG)
                self.list = holder
                handle = self.resource("list_reorder") or self.resource("msg_list")
                self.call("setIcons", JInteger(handle), JInteger(self.resource("ic_ab_other")))
            except Exception as e:
                _log("queue list: %s" % e)
                self.list = None
        column.addView(holder, LinearLayout.LayoutParams(-1, 0, 1.0))

        add_own_view(player.layout, self.root)

    # -- small helpers ------------------------------------------------------------------

    def text(self, size, bold=False):
        view = jclass("android.widget.TextView")(self.context)
        view.setTextSize(2, float(size))
        view.setSingleLine(True)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        if bold:
            view.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        return view

    def resource(self, name):
        return self.context.getResources().getIdentifier(name, "drawable", self.context.getPackageName())

    def icon(self, names, description, action):
        view = jclass("android.widget.ImageView")(self.context)
        view.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        for name in names:
            if name.startswith("sculpt_"):  # one of icons.PATHS, for what the client lacks
                from .icons import drawn
                view.setImageDrawable(drawn(name))
                break
            resource = self.resource(name)
            if resource:
                view.setImageResource(resource)
                break
        view.setContentDescription(description)
        if action is not None:
            self.on_click(view, action)
        return view

    def on_click(self, view, action):
        view.setOnClickListener(OnClickListener(lambda v: self.guarded(action)))
        self.clicks.append(view)

    def guarded(self, action, *args):
        try:
            action(*args)
        except Exception as e:
            self.plugin.report("queue tab", e)

    # QueueList's static entry points: Python holds only the FrameLayout the list lives in (see QueueList.attach)
    STATIC = {"setRows": "rows", "setCurrent": "current", "setCover": "cover", "setDragEnabled": "drag",
              "setColors": "colors", "setIcons": "icons", "scrollTo": "scroll", "setLook": "look",
              "setChosen": "chosen", "setCheck": "check", "setHere": "here", "reveal": "reveal", "grow": "grow"}

    def call(self, name, *args):
        if self.list is not None:
            self.methods[self.STATIC[name]].invoke(None, self.list, *args)

    def _is_m3e(self):
        return m3e.has(self.plugin, "lists")

    def _sync_segmented(self, colors=None):
        """Pushes M3E segmented/flat grouped list state to sculpt.QueueList (or resets when not M3E)."""
        fn = self.methods.get("setSegmented") or sculpt_method("sculpt.QueueList", "setSegmented")
        if fn is None:
            return
        try:
            if self._is_m3e():
                c = m3e.cfg(self.plugin)
                pal = m3e.tonal_palette(colors if colors is not None else self.colors)
                flat = (c["m3e_list_style"] == m3e.LIST_FLAT)
                compact = bool(c["m3e_compact_rows"])
                surface_mid = 0 if flat else int(pal["surface_mid"])
                fn.invoke(
                    None,
                    JBoolean(True),
                    JBoolean(compact),
                    JInteger(surface_mid),
                    JInteger(int(pal["primary_container"])),
                    JInteger(int(pal["on_primary_container"])),
                    JInteger(int(pal["on_surface"])),
                    JInteger(int(pal["on_surface_var"])),
                )
            else:
                fn.invoke(
                    None,
                    JBoolean(False),
                    JBoolean(False),
                    JInteger(0),
                    JInteger(0),
                    JInteger(0),
                    JInteger(0),
                    JInteger(0),
                )
        except Exception as e:
            self.plugin.report("queue segmented", e)

    def say(self, text, animation="info"):
        notices.show_notice(self.plugin, text, animation=animation)

    @staticmethod
    def controller():
        return jclass(MEDIA_CONTROLLER).getInstance()

    @staticmethod
    def config():
        return jclass("org.telegram.messenger.SharedConfig")

    # -- showing -----------------------------------------------------------------------

    def show(self):
        self.visible = True
        self.root.setVisibility(0)
        self.root.setAlpha(0.0)
        if self._is_m3e():
            m3e.fade(self.root, 1.0)
        else:
            self.root.animate().alpha(1.0).setDuration(150).start()
        if self.root.getWidth() == 0:  # later Player.fit_tab keeps them
            self.root.setPadding(0, self.plugin.layout_fields.int(self.player.layout, "contentTop"), 0, 0)
        if self.player.fold.on:
            self.pad(self.player.queue_room(self.player.selection.room()))
        if self.store.find(self.shown_key) is None or self.shown_key != self.store.active:
            self.shown_key = self.store.active
        from .looks import current
        self.look = current()
        self.set_colors(self.plugin.sheet_fields.get(self.player.sheet, "colors"))
        if self.filled():
            # a queue of a thousand songs takes a fifth of a second to read: the list it has is shown at once, under
            # the finger that brings it, and is checked against the queue a moment later
            self.heading()
            current = self.current_index()
            if current >= 0:
                self.mark_here()
                at = self.order.index(current) if current in self.order else -1
                self.call("setCurrent", JInteger(at))
                if at >= 0:
                    self.call("scrollTo", JInteger(at), JInteger(_dp(120)))
                self.counts(current)
                self.refresh_soon()
                return
        if self.list is not None and self.length() > READ_ASIDE:
            # opened before it was made ready: the tab comes at once and the rows a moment later (P-195)
            self.heading()
            self.read_aside(True)
            return
        self.refresh(scroll=True)

    def pad(self, room):
        """The room under the last song, px: the mini player or the panel of chosen songs stands there."""
        if self.list is not None:
            pad = sculpt_method("sculpt.QueueList", "pad")
            if pad is not None:
                pad.invoke(None, self.list, JInteger(int(room)))

    def length(self):
        """How many songs the queue shown has; 0 when that is not known without reading it."""
        entry = self.shown_entry()
        if entry is None or self.is_active():
            return self.active_list()[0].size()
        if entry["kind"] == "library":
            return len(entry["paths"])
        return entry["java"].size() if entry.get("java") is not None else 0

    def filled(self):
        """Whether the list holds this very queue, as far as its length tells."""
        if not self.rows or self.sent is None or self.filled_key != self.shown_key:
            return False
        kept = self.shown_entry() is not None and not self.is_active()
        return kept or self.active_list()[0].size() == len(self.rows)

    def prepare(self):
        """Fills the list while nobody sees it: the rows are read aside, only the list itself on the UI thread."""
        if self.visible or self.filled():
            return
        self.shown_key = self.store.active
        self.read_aside(False)

    def read_aside(self, opened):
        """The rows read and packed for the list on a thread; opened: for the tab on the screen, not ahead of it. Asked
        again meanwhile, the reading that runs does for both, and the list is checked once more after it."""
        key = self.shown_key
        if opened and (self.filled_key != key or self.sent is None) and (self.near is None or self.near[0] != key):
            self.near = None
            self.guarded(self.show_near)
            if self.near is None:
                self.list.setVisibility(4)  # another queue's rows are neither seen nor pressed under this one's name
        if self.reader == (key, self.reading):
            self.asked, self.opened = True, self.opened or opened
            return
        self.reading += 1
        turn = self.reading
        self.reader, self.asked, self.opened = (key, turn), False, opened

        def work():
            try:
                rows = self.build_rows(self.in_turns)
                pack = self.pack(rows, self.in_turns)
            except Exception as e:  # the queue changed meanwhile: read when it is opened
                _log("queue ahead: %s" % e)
                rows = pack = None
            run_on_ui_thread(lambda: self.guarded(self.prepared, key, rows, pack, turn))

        threading.Thread(target=work, name="succubus-queue", daemon=True).start()

    def show_near(self):
        """The songs around the current one, at once: on a busy phone a long queue takes seconds to read, and the tab
        stood empty (BroNik 2026-12-20). The whole queue grows around them (show_rows)."""
        if self.query:
            return
        found = self.near_rows()
        if found is None or not found[0]:
            return
        rows, start, current, count = found
        sent, texts, messages = self.pack(rows)
        self.near = (self.shown_key, rows, start)
        self.sent = None
        self.mark_here()
        at = current - start if current >= 0 else -1
        self.call("setRows", *texts, JInteger(at), messages)
        self.call("setDragEnabled", JBoolean(False))
        self.call("scrollTo", JInteger(max(at, 0)), JInteger(_dp(120) if at >= 0 else 0))
        self.list.setVisibility(0)
        self.empty.setVisibility(8)
        self.play_button.setVisibility(0)
        place = "%d / %d" % (current + 1, count)
        self.position_text.setText(place)
        self.length_text.setText("")
        self.m3e_meta.setText(place)
        missing = [r.path for r, s in zip(rows, sent) if r.path and s[5] is None]
        if missing:
            self.music.covers.warm(list(reversed(missing)), first=True)

    def near_rows(self):
        """(rows, where they start in the queue, the current song's place or -1, how many songs there are): the same
        rows as build_rows(), only NEAR of them. None: the queue has to be read whole."""
        entry = self.shown_entry()

        def part(count, current):
            start = max(0, min(max(current, 0) - NEAR[0], count - sum(NEAR)))
            return start, range(start, min(count, start + sum(NEAR)))

        if entry is None or self.is_active():
            playlist, backwards = self.active_list()
            count, controller = playlist.size(), self.controller()
            playing = controller.getPlayingMessageObject()
            current = -1
            if playing is not None:
                at = self.plugin.media_fields.int(controller, "currentPlaylistNum")
                if not (0 <= at < count and playlist.get(at).getId() == playing.getId()):
                    at = playlist.indexOf(playing)
                if at >= 0:
                    current = count - 1 - at if backwards else at
            start, places = part(count, current)
            return [self.message_row(playlist.get(count - 1 - i if backwards else i)) for i in places], start, current, count
        if entry["kind"] != "library":
            return None
        by_path = self.music.by_path
        paths = [p for p in self.store.play_order(entry) or entry["paths"] if p in by_path]
        current = paths.index(entry.get("current")) if entry.get("current") in paths else -1
        start, places = part(len(paths), current)
        tracks = [by_path[paths[i]] for i in places]
        return [Row(t.get("title") or "", t.get("artist") or "", t.get("album") or "", t.get("duration") or 0, t["path"])
                for t in tracks], start, current, len(paths)

    def near_shift(self, rows):
        """How many of rows (the whole queue's) stand above the first of those shown now; None: it is gone."""
        _, near, start = self.near
        first = near[0].key()
        for i in sorted(range(len(rows)), key=lambda i: abs(i - start)):
            if rows[i].key() == first:
                return i
        return None

    def prepared(self, key, rows, pack, turn):
        if self.player.queue_screen is not self or turn != self.reading:
            return
        opened, again = self.opened, self.opened or self.asked
        self.reader = None
        if self.dragging:
            self.late = True
            return
        if self.visible:
            # opened meanwhile: the rows read ahead do as well, if they are still this queue's
            if not rows or key != self.shown_key or self.query:
                self.refresh(opened, not opened)
                return
        elif not rows or not key == self.shown_key == self.store.active:
            return
        self.rows = rows
        self.apply_filter()
        if not self.visible:
            self.show_rows(pack=pack)
            return
        self.heading()
        current = self.current_index()
        self.counts(current)
        self.show_rows(current, opened, checking=not opened, pack=pack)
        if again:
            self.refresh_soon()  # what changed while it was read

    def renew(self, scroll=False, checking=False):
        """refresh() for what needs no rows at once: a long queue is read beside the UI thread. Both at the same time
        took turns at Python and held the screen for a second and a half (P-195)."""
        if self.visible and not self.dragging and self.list is not None and not self.query and self.length() > READ_ASIDE:
            self.heading()
            self.read_aside(scroll)
        else:
            self.refresh(scroll, checking)

    def hide(self):
        self.visible = False
        self.near = None
        self.root.animate().cancel()
        if self._is_m3e():
            m3e.stop_motion(self.root)
        reset = sculpt_method("sculpt.M3eControls", "resetTreePressMorph")
        if reset is not None:
            try:
                reset.invoke(None, self.root)
            except Exception:
                pass
        self.root.setVisibility(4)  # not 8: see LibraryView.hide()
        self.hide_keyboard()

    def _fit_header(self, width):
        metrics = _header_metrics(width)
        if self._header_size == metrics:
            return
        self._header_size = metrics
        side, gap, edge = metrics
        self.head.setPadding(edge, _dp(2), edge, 0)
        for index, view in enumerate((self.collapse, self.play_button, self.sort_button, self.more_button, self.close)):
            lp = view.getLayoutParams()
            lp.width = side
            if index:
                lp.setMarginStart(gap)
            view.setLayoutParams(lp)

    def make_room(self, cramped, width):
        """Searching with the phone lying down: the keyboard leaves room for the field and a song or two, no more."""
        shown = 8 if cramped else 0
        for view in (self.head, self.bar):
            if view.getVisibility() != shown:
                view.setVisibility(shown)
        if self._is_m3e():
            if not cramped and self._m3e_header_mode == "m3e":
                self._fit_header(width)
            if self.m3e_title_box.getVisibility() != shown:
                self.m3e_title_box.setVisibility(shown)
        want_order = bool(getattr(self.look, "queue_order_pills", False)) and not self._is_m3e() and not cramped
        order_vis = 0 if want_order else 8
        if self.order_row.getVisibility() != order_vis:
            self.order_row.setVisibility(order_vis)

    def _sync_m3e_header(self, is_m3e):
        """Switches Queue top bar cleanly between M3E, Mornye order-pill header, and classic 2-row header."""
        mornye = (not is_m3e) and bool(getattr(self.look, "queue_order_pills", False))
        mode = "m3e" if is_m3e else ("mornye" if mornye else "classic")
        if self._m3e_header_mode == mode:
            return
        self._m3e_header_mode = mode
        # Reset the reused field when leaving M3E, including its icon and type size.
        for view, size in ((self.search_icon, 22 if is_m3e else 32), (self.search_clear, 48 if is_m3e else 36)):
            lp = view.getLayoutParams()
            lp.width = lp.height = _dp(size)
            view.setLayoutParams(lp)
        self.search.setTextSize(2, 15.0 if is_m3e else 16.0)
        self.search.setPaddingRelative(_dp(12), 0, 0, 0)
        self.search_row.setPaddingRelative(_dp(16 if is_m3e else MARGIN), 0, _dp(4 if is_m3e else MARGIN), 0)
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.head.removeAllViews()
        self.bar.removeAllViews()
        if is_m3e:
            self.order_row.setVisibility(8)
            self._header_size = _header_metrics(0)
            side, gap, edge = self._header_size
            self.head.setPadding(edge, _dp(2), edge, 0)
            self.head.addView(self.collapse, Params(side, side))
            self.head.addView(self.m3e_spacer, Params(0, side, 1.0))
            for btn in (self.play_button, self.sort_button, self.more_button, self.close):
                lp = Params(side, side)
                lp.setMarginStart(gap)
                self.head.addView(btn, lp)
            self.m3e_title_box.setVisibility(0)
            # Compact left-aligned secondary_container queue picker pill under the large title.
            self.bar.setPadding(_dp(16), 0, _dp(16), _dp(6))
            bar_lp = self.bar.getLayoutParams()
            if bar_lp is not None:
                bar_lp.height = -2  # WRAP_CONTENT
                self.bar.setLayoutParams(bar_lp)
            self.picker_text.setLayoutParams(Params(-2, -2, 1.0))  # shrink the label before the arrow
            chev_lp = Params(_dp(20), _dp(20))
            chev_lp.setMarginStart(_dp(6))
            self.chevron.setLayoutParams(chev_lp)
            self.bar.addView(self.picker, Params(-2, _dp(48)))
            self.holder.setPadding(0, _dp(2), 0, _dp(10))
        elif mornye:
            self._release_m3e_morphs()
            self.m3e_title_box.setVisibility(8)
            self.order_row.setVisibility(0)
            self.head.setPadding(_dp(8), _dp(8), _dp(4), _dp(4))
            self.head.addView(self.collapse, Params(_dp(40), _dp(40)))
            self.picker_text.setLayoutParams(Params(0, -2, 1.0))
            self.chevron.setLayoutParams(Params(_dp(28), _dp(28)))
            p_lp = Params(0, _dp(48), 1.0)
            p_lp.setMarginStart(_dp(4))
            self.head.addView(self.picker, p_lp)
            self.head.addView(self.close, Params(_dp(48), _dp(48)))
            self.bar.setPadding(_dp(16), _dp(2), _dp(8), _dp(2))
            bar_lp = self.bar.getLayoutParams()
            if bar_lp is not None:
                bar_lp.height = -2  # WRAP_CONTENT
                self.bar.setLayoutParams(bar_lp)
            self.counts_box.setGravity(8388627)  # START | CENTER_VERTICAL
            self.position_text.setGravity(8388611)  # START
            self.length_text.setGravity(8388611)
            self.bar.addView(self.counts_box, Params(0, -2, 1.0))
            self.bar.addView(self.play_button, Params(_dp(40), _dp(40)))
            self.bar.addView(self.sort_button, Params(_dp(40), _dp(40)))
            self.bar.addView(self.more_button, Params(_dp(40), _dp(40)))
            self.holder.setPadding(0, 0, 0, 0)
        else:
            self._release_m3e_morphs()
            self.m3e_title_box.setVisibility(8)
            self.order_row.setVisibility(8)
            self.head.setPadding(_dp(8), _dp(8), _dp(4), _dp(4))
            self.head.addView(self.collapse, Params(_dp(40), _dp(40)))
            self.picker_text.setLayoutParams(Params(0, -2, 1.0))
            self.chevron.setLayoutParams(Params(_dp(28), _dp(28)))
            p_lp = Params(0, _dp(56), 1.0)
            p_lp.setMarginStart(_dp(4))
            self.head.addView(self.picker, p_lp)
            self.head.addView(self.close, Params(_dp(48), _dp(48)))
            self.bar.setPadding(_dp(8), 0, _dp(8), 0)
            bar_lp = self.bar.getLayoutParams()
            if bar_lp is not None:
                bar_lp.height = _dp(60)
                self.bar.setLayoutParams(bar_lp)
            self.counts_box.setGravity(17)  # CENTER
            self.position_text.setGravity(17)
            self.length_text.setGravity(17)
            self.bar.addView(self.sort_button, Params(_dp(48), _dp(48)))
            self.bar.addView(self.play_button, Params(_dp(48), _dp(48)))
            self.bar.addView(self.counts_box, Params(0, -2, 1.0))
            self.bar.addView(self.more_button, Params(_dp(48), _dp(48)))
            self.holder.setPadding(0, 0, 0, 0)

    def _header_actions(self):
        return self.collapse, self.play_button, self.sort_button, self.more_button, self.close, self.search_clear

    def _picker_plate(self, plate):
        """Center a 44dp plate inside the full 48dp touch target."""
        extra = _dp(48) - _dp(44)
        top = extra // 2
        self.picker.setBackground(jclass("android.graphics.drawable.InsetDrawable")(plate, 0, top, 0, extra - top))

    def _release_m3e_morphs(self):
        if not self._m3e_morph_attached:
            return
        self._m3e_morph_attached = False
        self._picker_morph = False
        rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
        for view in (self.picker,) + self._header_actions():
            if view is None:
                continue
            if rel is not None:
                try:
                    rel.invoke(None, view)
                except Exception:
                    pass
            try:
                view.setBackground(None)
            except Exception:
                pass

    def hide_keyboard(self):
        try:
            jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.search)
            self.search.clearFocus()
        except Exception:
            pass

    def set_colors(self, colors):
        if colors is None:
            return
        from . import theme_colors
        colors = self.colors = theme_colors.source(colors, self.plugin, "tabs")
        from .looks import current
        self.look = current()
        PorterDuffColorFilter = jclass("android.graphics.PorterDuffColorFilter")
        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        if self._is_m3e():
            from .looks import face
            self._sync_m3e_header(True)
            pal = m3e.tonal_palette(colors)
            on_surf = int(pal["on_surface"])
            on_surf_var = int(pal["on_surface_var"])
            primary = int(pal["primary"])
            on_primary = int(pal["on_primary"])
            surface = int(pal["surface"])
            self.root.setBackgroundColor(surface)
            self.m3e_title.setTypeface(face(True))
            self.m3e_title.setTextColor(on_surf)
            self.m3e_meta.setTextColor(on_surf_var)
            for view in (self.collapse, self.close, self.sort_button, self.play_button, self.more_button):
                view.setColorFilter(PorterDuffColorFilter(on_surf, mode))
            surf_high = int(pal["surface_high"])
            attach_m = sculpt_method("sculpt.M3eControls", "attachPressMorph")
            set_m = sculpt_method("sculpt.M3eControls", "setPressMorphState")
            if not self._m3e_morph_attached and attach_m is not None:
                for btn in self._header_actions():
                    try:
                        attach_m.invoke(None, btn, JInteger(24), JInteger(12), JInteger(24),
                                        JInteger(0), JInteger(surf_high), JBoolean(False))
                    except Exception:
                        pass
                try:
                    sec_c = int(pal["secondary_container"])
                    attach_m.invoke(None, self.picker, JInteger(22), JInteger(14), JInteger(22),
                                    JInteger(sec_c), JInteger(sec_c), JBoolean(False))
                    plate = self.picker.getBackground()
                    self.picker.setBackground(None)
                    self._picker_plate(plate)
                    self._picker_morph = True
                except Exception as e:
                    _log("queue picker morph: %s" % e)
                self._m3e_morph_attached = True
            elif self._m3e_morph_attached and set_m is not None:
                for btn in self._header_actions():
                    try:
                        set_m.invoke(None, btn, JInteger(0), JInteger(surf_high), JBoolean(False))
                    except Exception:
                        pass
            self.search_icon.setColorFilter(PorterDuffColorFilter(on_surf_var, mode))
            self.search_clear.setColorFilter(PorterDuffColorFilter(on_surf_var, mode))
            self.paint_picker(colors)
            self.position_text.setTextColor(on_surf)
            self.length_text.setTextColor(on_surf_var)
            self.empty.setTextColor(on_surf_var)
            self.divider.setBackgroundColor(0)
            self.divider.setVisibility(8)
            self.search_line.setBackgroundColor(0)
            self.search.setTextColor(on_surf)
            self.search.setHintTextColor(on_surf_var)
            self.call("setColors", JInteger(on_surf), JInteger(on_surf_var), JInteger(primary), JInteger(on_surf_var))
            check = self.resource("msg_check_s") or self.resource("msg_check") or self.resource("checkbig")
            self.call("setCheck", JInteger(check or 0), JInteger(on_primary), JInteger(surface))
            self.paint_look(colors)
            self._sync_segmented(colors)
            return
        self._sync_m3e_header(False)
        self.root.setBackgroundColor(tab_scrim(colors))
        for view in (self.collapse, self.chevron, self.close, self.sort_button, self.play_button, self.more_button, self.search_icon,
                     self.search_clear):
            view.setColorFilter(PorterDuffColorFilter(colors.icon, mode))
        self.paint_picker(colors)
        self.picker_text.setTextColor(colors.text)
        self.position_text.setTextColor(colors.text)
        self.length_text.setTextColor(colors.textSecondary)
        self.empty.setTextColor(colors.textSecondary)
        self.divider.setBackgroundColor(colors.divider)
        self.divider.setVisibility(0)
        self.search_line.setBackgroundColor(colors.divider)
        self.search.setTextColor(colors.text)
        self.search.setHintTextColor(colors.textSecondary)
        self.call("setColors", JInteger(colors.text), JInteger(colors.textSecondary), JInteger(colors.accent), JInteger(colors.icon))
        check = self.resource("msg_check_s") or self.resource("msg_check") or self.resource("checkbig")
        self.call("setCheck", JInteger(check or 0), JInteger(colors.onAccent), JInteger(colors.background))
        self.paint_look(colors)
        self._sync_segmented(colors)
        self.sync_order_pills()

    def toggle_shuffle_order(self):
        config = self.config()
        on = not bool(config.shuffleMusic)
        self.controller().setPlaybackOrderType(2 if on else 0)
        if on and getattr(self.plugin, "smart", None) is not None:
            self.plugin.smart.arrange()
        self.player.update_order()
        self.sync_order_pills()

    def cycle_repeat_order(self):
        config = self.config()
        endless = getattr(self.plugin, "endless", None)
        mode = int(config.repeatMode)
        if endless is not None and endless.on():
            endless.set_on(False)
        config.setRepeatMode((mode + 1) % 3)
        self.player.update_order()
        self.sync_order_pills()

    def toggle_endless_order(self):
        endless = getattr(self.plugin, "endless", None)
        if endless is None:
            return
        config = self.config()
        on = endless.on() and int(config.repeatMode) == 0
        config.setRepeatMode(0)
        endless.set_on(not on)
        if not on:
            endless.extended_for = None
            endless.song_started()
        self.player.update_order()
        self.sync_order_pills()

    def toggle_automix_order(self):
        from .sound_sheet import keep
        from .transitions import MIX_AUTOMIX, MIX_OFF
        current = int(self.plugin.get_setting("mix_mode", MIX_OFF))
        keep(self.plugin, "mix_mode", MIX_OFF if current == MIX_AUTOMIX else MIX_AUTOMIX)
        self.sync_order_pills()

    def open_automix_menu(self):
        from .sound_sheet import open_menu
        open_menu(self.player, self.order_automix)

    def sync_order_pills(self):
        if self._is_m3e() or not getattr(self.look, "queue_order_pills", False):
            return
        colors = self.colors
        if colors is None:
            return
        from .transitions import MIX_AUTOMIX, MIX_OFF
        config = self.config()
        endless = getattr(self.plugin, "endless", None)
        shuffle_on = bool(config.shuffleMusic)
        repeat_mode = int(config.repeatMode)
        endless_on = endless is not None and endless.on() and repeat_mode == 0
        automix_on = int(self.plugin.get_setting("mix_mode", MIX_OFF)) == MIX_AUTOMIX
        rep_name = ("player_new_repeatone", "msg_repeat1") if repeat_mode == 2 else ("player_new_repeatall", "msg_repeat")
        for name in rep_name:
            res = self.resource(name)
            if res:
                self.order_repeat_icon.setImageResource(res)
                break
        if self.order_endless_icon is not None and endless is not None:
            icon_draw = endless._icon()
            if icon_draw is not None:
                self.order_endless_icon.setImageDrawable(icon_draw)
        utils = jclass("androidx.core.graphics.ColorUtils")
        PorterDuffColorFilter = jclass("android.graphics.PorterDuffColorFilter")
        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        off_bg = int(utils.setAlphaComponent(colors.text, 24))
        on_bg = int(colors.accent)
        off_fg = int(colors.icon)
        on_fg = int(colors.onAccent)
        radius = float(_dp(19))
        for pill, icon_view, active in ((self.order_shuffle, self.order_shuffle_icon, shuffle_on),
                                        (self.order_repeat, self.order_repeat_icon, repeat_mode != 0),
                                        (self.order_endless, self.order_endless_icon, endless_on),
                                        (self.order_automix, self.order_automix_icon, automix_on)):
            if pill is None or icon_view is None:
                continue
            bg = GradientDrawable()
            bg.setShape(0)
            bg.setCornerRadius(radius)
            bg.setColor(on_bg if active else off_bg)
            pill.setBackground(bg)
            icon_view.setColorFilter(PorterDuffColorFilter(on_fg if active else off_fg, mode))

    def paint_picker(self, colors):
        """Which queue, as the design draws a title you can open: outlined, plain, on a plate or a chip."""
        from .looks import face
        if self._is_m3e():
            pal = m3e.tonal_palette(colors)
            sec_c = int(pal["secondary_container"])
            set_m = sculpt_method("sculpt.M3eControls", "setPressMorphState")
            if self._picker_morph and set_m is not None:
                try:
                    set_m.invoke(None, self.picker, JInteger(sec_c), JInteger(sec_c), JBoolean(False))
                except Exception as e:
                    _log("queue picker color: %s" % e)
                    self._picker_morph = False
            if not self._picker_morph or set_m is None:
                frame = jclass("android.graphics.drawable.GradientDrawable")()
                frame.setShape(0)
                frame.setCornerRadius(float(_dp(22)))
                frame.setColor(sec_c)
                self._picker_plate(frame)
            self.picker.setPaddingRelative(_dp(16), 0, _dp(12), 0)
            fg = int(pal["on_secondary_container"])
            self.picker_text.setTextColor(fg)
            self.picker_text.setTextSize(2, 14.0)
            self.picker_text.setTypeface(face(False))
            self.chevron.setColorFilter(
                jclass("android.graphics.PorterDuffColorFilter")(fg, jclass("android.graphics.PorterDuff$Mode").SRC_IN)
            )
            params = self.picker.getLayoutParams()
            height = _dp(48)
            if params is not None and (int(params.height) != height or int(params.width) != -2):
                params.width = -2
                params.height = height
                self.picker.setLayoutParams(params)
            return
        look = self.look
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        mode = look.queue_picker
        frame = jclass("android.graphics.drawable.GradientDrawable")()
        if mode == "frame":
            mode = "plain"  # the other tabs' titles stand free: so does this one
            frame = None
        elif mode == "chip":
            frame.setCornerRadius(float(_dp(22)))
            frame.setStroke(max(1, _dp(1)), ColorUtils.setAlphaComponent(colors.textSecondary, 110))
        elif mode == "tonal":
            frame.setCornerRadius(float(shaped(_dp(16))))
            frame.setColor(colors.surfaceContainer)
        elif mode == "card":
            frame.setCornerRadius(float(shaped(_dp(look.card_radius))))
            frame.setColor(ColorUtils.setAlphaComponent(colors.text, 18))
        else:
            frame = None
        if mode not in ("chip", "tonal", "card"):
            frame = None
        self.picker.setBackground(frame)
        self.picker.setPadding(_dp(4 if frame is None else 16), 0, _dp(12), 0)
        size = max(float(look.queue_picker_sp), float(look.big_sp) - 4.0)  # the tabs' big titles, a little smaller
        self.picker_text.setTextSize(2, size)
        self.picker_text.setTypeface(face(size >= 24 or bool(look.big_heavy)))
        params = self.picker.getLayoutParams()
        height = _dp(44 if mode == "chip" else (48 if look.queue_order_pills else 56))
        if params is not None and int(params.height) != height:
            params.height = height
            self.picker.setLayoutParams(params)

    def paint_look(self, colors):
        """The search at the bottom and the rows (QueueList.look) as the design draws them."""
        if self._is_m3e():
            pal = m3e.tonal_palette(colors)
            params = self.search_row.getLayoutParams()
            height = _dp(48)
            if params is not None and (int(params.height) != height or int(params.leftMargin) != _dp(16)
                                       or int(params.topMargin) != _dp(8) or int(params.rightMargin) != _dp(16)
                                       or int(params.bottomMargin) != _dp(10)):
                params.setMargins(_dp(16), _dp(8), _dp(16), _dp(10))
                params.height = height
                self.search_row.setLayoutParams(params)
            bg = jclass("android.graphics.drawable.GradientDrawable")()
            bg.setShape(0)
            bg.setStroke(0, 0)
            bg.setCornerRadius(float(_dp(24)))
            bg.setColor(int(pal["surface_high"]))
            self.search_row.setBackground(bg)
            self.call("setLook", JInteger(_dp(52)), JInteger(_dp(12)), JInteger(_dp(20)), JInteger(0),
                      JInteger(0), JInteger(int(pal["primary_container"])), JInteger(int(pal["primary_container"])),
                      JInteger(int(pal["on_primary_container"])), JInteger(int(pal["on_primary_container_var"])),
                      JBoolean(True))
            return
        look = self.look
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        # the search: a plate like the library's, at the bottom of the tab
        # only a real change: setLayoutParams lays out the whole player, and new colors come a few times a song change
        params = self.search_row.getLayoutParams()
        height = _dp(min(48, look.field_h))
        if params is not None and (int(params.height) != height or int(params.leftMargin) != _dp(16)
                                   or int(params.topMargin) != _dp(6) or int(params.rightMargin) != _dp(16)
                                   or int(params.bottomMargin) != _dp(8)):
            params.setMargins(_dp(16), _dp(6), _dp(16), _dp(8))
            params.height = height
            self.search_row.setLayoutParams(params)
        if look.field_line:  # Succubus: one line, as the library's
            self.search_row.setBackground(line_plate(colors.text))
        else:
            self.search_row.setBackground(rounded(colors.surfaceContainer, field_radius(look, min(48, look.field_h))))
        mode = look.queue_current
        title, second = colors.accent, colors.accent
        plate_color = plate_end = 0
        if mode == "plate":
            plate_color = plate_end = ColorUtils.setAlphaComponent(colors.accent, 0x2e)
        elif mode == "tonal":
            plate_color = plate_end = colors.tonal
            title = second = colors.onTonal
        elif mode == "band":
            plate_color = plate_end = ColorUtils.setAlphaComponent(colors.text, 0x1c)
            title, second = colors.text, colors.textSecondary
        elif mode == "card":
            plate_color = ColorUtils.setAlphaComponent(colors.accent, 0x5c)
            plate_end = ColorUtils.setAlphaComponent(colors.text, 0x10)
            title, second = colors.text, colors.textSecondary
        else:  # "accent": the words only
            second = colors.textSecondary
        divider = 0
        if look.queue_divider:
            divider = colors.divider if (int(colors.divider) >> 24) & 0xff >= 24 else ColorUtils.setAlphaComponent(colors.text, 36)
        self.call("setLook", JInteger(_dp(look.queue_cover)), JInteger(int(shaped(_dp(look.queue_radius)))),
                  JInteger(int(shaped(_dp(look.queue_plate_radius))) if look.queue_plate_radius else 0),
                  JInteger(_dp(look.queue_inset)), JInteger(divider), JInteger(plate_color), JInteger(plate_end),
                  JInteger(title), JInteger(second), JBoolean(bool(look.queue_bold)))

    def shown_entry(self):
        return self.store.find(self.shown_key)

    def is_active(self):
        # after a restart the active queue is known but nothing plays: its songs are then the saved ones
        return self.shown_key is not None and self.shown_key == self.store.active and self.controller().getPlayingMessageObject() is not None and not self.music.queue_settling

    def number(self, key):
        for index, entry in enumerate(self.store.entries):
            if entry["key"] == key:
                return index + 1
        return 0

    # -- rows -----------------------------------------------------------------------------

    def message_row(self, message):
        path = local_path(message)
        if path is not None:
            track = self.music.by_path.get(path)
            if track is not None:
                artist = track.get("artist") or ""
                endless = self.plugin.endless
                if endless is not None and path in endless.added:
                    artist = "∞ " + artist  # added by the endless playlist
                return Row(track.get("title") or os.path.basename(path), artist, track.get("album") or "",
                           track.get("duration") or 0, path, message)
        title = message.getMusicTitle()
        author = str(message.getMusicAuthor() or "")
        endless = self.plugin.endless
        if endless is not None and endless.chat_key(message) in endless.added:
            author = "∞ " + author
        return Row(str(title) if title else "", author, "", int(message.getDuration() or 0), path, message)

    def active_list(self):
        """The list MediaController plays from, and whether it walks it towards index 0.

        With shuffle on it plays shuffledPlaylist, the current song at its end, always towards index 0; otherwise
        playlist, towards index 0 unless the order is reversed (a profile's music the other way, common.profile_order)."""
        controller = self.controller()
        if self.config().shuffleMusic:
            shuffled = self.plugin.media_fields.get(controller, "shuffledPlaylist")
            if shuffled is not None and not shuffled.isEmpty():
                return shuffled, True
        return controller.getPlaylist(), self.config().playOrderReversed == profile_order(controller)

    @staticmethod
    def in_play_order(playlist, backwards, turns=iter):
        items = [playlist.get(i) for i in turns(range(playlist.size()))]
        if backwards:
            items.reverse()
        return items

    def in_kept_order(self, entry):
        songs = list(entry.get("songs") or [])
        if not self.config().playOrderReversed:
            songs.reverse()
        return songs

    def in_turns(self, items):
        """What the thread that reads the queue ahead goes through; once the tab is open, somebody waits for it."""
        for item in gently(items, lambda: self.opened):
            if self.player.plugin.player is not self.player:
                raise RuntimeError("closed")  # nobody needs it; the plugin may be on its way out too
            yield item

    def build_rows(self, turns=iter):
        """turns: goes through the songs (in_turns on a thread of its own)."""
        entry = self.shown_entry()
        if entry is None or self.is_active():
            return [self.message_row(m) for m in turns(self.in_play_order(*self.active_list(), turns))]
        if entry["kind"] == "library":
            by_path = self.music.by_path
            # with shuffle on, in the order the queue played and will play again
            return [Row(t.get("title") or "", t.get("artist") or "", t.get("album") or "", t.get("duration") or 0, t["path"])
                    for t in (by_path.get(p) for p in turns(self.store.play_order(entry) or entry["paths"])) if t is not None]
        java = entry.get("java")
        if java is None:
            # saved before a restart: shown from what was kept, and the messages are on their way
            self.store.ensure_java(entry, lambda: self.guarded(self.renew))
            return [Row(s["title"], s["artist"], "", s["duration"], s.get("path"), ref=s)
                    for s in turns(self.in_kept_order(entry))]
        # a profile's music is walked the other way round (common.profile_order)
        backwards = self.config().playOrderReversed == bool(entry.get("profile"))
        return [self.message_row(m) for m in turns(self.in_play_order(java, backwards, turns))]

    def current_index(self):
        """Where the playing song is among the rows; for another queue, the song it was left at."""
        entry = self.shown_entry()
        if entry is None or self.is_active():
            playing = self.controller().getPlayingMessageObject()
            if playing is None:
                return -1
            for index, row in enumerate(self.rows):
                if row.message is not None and row.message.getId() == playing.getId() and row.message.getDialogId() == playing.getDialogId():
                    return index
            return -1
        current = entry.get("current")
        for index, row in enumerate(self.rows):
            if (entry["kind"] == "library" and row.path == current) or (row.message is not None and row.message.getId() == current):
                return index
        return -1

    def refresh(self, scroll=False, checking=False):
        """checking: the list may well hold these songs already, and is then left alone."""
        if not self.visible:
            return
        if self.dragging:
            self.late = True
            return
        self.reading += 1  # a reading aside begun before this one is older
        self.heading()
        self.rows = self.build_rows()
        self.apply_filter()
        current = self.current_index()
        self.counts(current)
        self.show_rows(current, scroll, checking)

    def heading(self):
        entry = self.shown_entry()
        if entry is not None:
            self.picker_text.setText("%d. %s" % (self.number(entry["key"]), tr(entry["title"])))
        elif self.controller().getPlaylist().isEmpty():
            self.picker_text.setText(tr("Очередей пока нет"))
        else:
            self.picker_text.setText(tr("Очередь"))
        self.close.setAlpha(1.0 if entry is not None else 0.3)

    def counts(self, current):
        self.play_button.setVisibility(0 if self.rows else 8)
        pos_str = "%d / %d" % (current + 1 if current >= 0 else 0, len(self.rows))
        len_str = clock(sum(r.seconds for r in self.rows))
        self.position_text.setText(pos_str)
        self.length_text.setText(len_str)
        self.m3e_meta.setText("%s · %s" % (pos_str, len_str) if self.rows else tr("Нет треков"))

    def refresh_soon(self):
        """The queue grew or was replaced: one refresh shortly after, however many parts arrive meanwhile."""
        if self.refresh_posted or not self.visible:
            return
        self.refresh_posted = True

        def later():
            self.refresh_posted = False
            self.guarded(self.renew, False, True)

        run_on_ui_thread(later, 400)

    def apply_filter(self):
        words = self.query.casefold().replace("ё", "е").split()
        if not words:
            self.order = list(range(len(self.rows)))
            return
        self.order = [i for i, r in enumerate(self.rows)
                      if all(w in ("%s %s %s" % (r.title, r.artist, r.album)).casefold().replace("ё", "е") for w in words)]

    def mark_here(self):
        """The bars by the current song bounce only in the queue that plays; in another one it is where it was left."""
        self.call("setHere", JBoolean(self.shown_key is None or self.shown_key == self.store.active))

    def pack(self, rows, turns=iter):
        """(what the list is filled with, the same as Java arrays) for rows in the order shown. On any thread."""
        String = jclass("java.lang.String")
        covers = self.music.covers
        cover_paths = [covers.cached(r.path)[1] if r.path else None for r in turns(rows)]
        sent = [(r.title, r.artist, r.album, r.seconds, r.path or r.key(), c) for r, c in turns(zip(rows, cover_paths))]

        def array(kind, items):
            made = jarray(kind)(len(items))
            for i in turns(range(0, len(items), PACKED)):
                made[i:i + PACKED] = items[i:i + PACKED]
            return made

        texts = [array(String, [r.title for r in rows]), array(String, [r.artist for r in rows]),
                 array(String, [r.album for r in rows]), array(String, [clock(r.seconds) for r in rows]),
                 array(String, cover_paths)]
        return sent, texts, array(jclass("java.lang.Object"), [r.message if r.path is None else None for r in rows])

    def show_rows(self, current=None, scroll=False, checking=False, pack=None):
        """pack: the rows packed ahead (read_aside), all of them in their own order."""
        if current is None:
            current = self.current_index()
        if self.list is None:
            self.empty.setText(tr("Список очереди не загрузился. Переустановите плагин."))
            self.empty.setVisibility(0)
            return
        rows = [self.rows[i] for i in self.order]
        covers = self.music.covers
        if pack is None or len(pack[0]) != len(rows):
            pack = self.pack(rows)
        self.list.setVisibility(0)
        shown_current = self.order.index(current) if current in self.order else -1
        self.mark_here()
        self.filled_key = self.shown_key
        if checking and pack[0] == self.sent:
            self.call("setCurrent", JInteger(shown_current))
            return
        self.sent, texts, messages = pack
        cover_paths = [s[5] for s in self.sent]
        shift = self.near_shift(rows) if self.near is not None and self.near[0] == self.shown_key and not self.query else None
        self.near = None
        if shift is None:
            self.call("setRows", *texts, JInteger(shown_current), messages)
        else:
            self.call("grow", *texts, JInteger(shown_current), messages, JInteger(shift))
            scroll = False  # the songs on the screen, and the finger on them, stay where they are
        self.call("setDragEnabled", JBoolean(not self.query))
        # the rows around the one on the screen first, ahead of the whole library a scan asks for
        middle = max(shown_current, 0)
        missing = [rows[i].path for i in sorted(range(len(rows)), key=lambda i: abs(i - middle))
                   if rows[i].path and cover_paths[i] is None]
        if missing:
            covers.warm(list(reversed(missing[:40])), first=True)
            covers.warm(missing[40:300])
        self.selection_changed()
        if not rows:
            self.empty.setText(tr("Ничего не нашлось по запросу «%s».") % self.query if self.query else tr("Очередь пуста. Включите песню в Медиатеке или в чате."))
        self.empty.setVisibility(0 if not rows else 8)
        if scroll:  # a queue with no current song opens at its top, not where the last one stood
            self.call("scrollTo", JInteger(max(shown_current, 0)), JInteger(_dp(120) if shown_current >= 0 else 0))

    def cover_ready(self, path):
        """A cover read from its file: the row showing it gets it."""
        if not self.visible:
            return
        if self.dragging:
            self.late = True
            return
        if self.near is not None:
            for position, row in enumerate(self.near[1]):
                if row.path == path:
                    self.call("setCover", JInteger(position), self.music.covers.cached(path)[1])
            return
        for position, index in enumerate(self.order):
            if self.rows[index].path == path:
                self.call("setCover", JInteger(position), self.music.covers.cached(path)[1])

    def playing_changed(self):
        if not self.visible:
            return
        if self.dragging:
            self.late = True
            return
        if not self.is_active() and self.shown_key != self.store.active:
            self.shown_key = self.store.active
            self.renew(scroll=True)
            return
        if self.near is not None:
            return  # the whole queue is on its way, with its current song
        current = self.current_index()
        if current < 0 and self.rows:
            self.renew()  # another list began: MediaController's queue changed under it
            return
        self.mark_here()
        self.call("setCurrent", JInteger(self.order.index(current) if current in self.order else -1))
        self.counts(current)

    def searched(self, text):
        """Each letter narrows the rows already built; an emptied search goes back to the playing song."""
        query = text.strip()
        if query == self.query:
            return
        if self.near is not None:
            self.refresh()  # the search needs the whole queue now
        self.query = query
        self.search_clear.setVisibility(0 if query else 8)
        self.apply_filter()
        self.guarded(self.show_rows, None, not query)
        if query and self.order:
            self.call("scrollTo", JInteger(0), JInteger(0))

    def clear_search(self):
        self.search.setText("")  # the watcher shows the whole queue again
        self.hide_keyboard()

    def leave_search(self, index):
        """A found song: the search ends and the whole queue shows it, glowing for a moment, as in the library; the
        next tap plays it."""
        self.query = ""
        self.search.setText("")  # the watcher finds nothing new to do
        self.search_clear.setVisibility(8)
        self.hide_keyboard()
        self.apply_filter()
        self.show_rows()
        self.call("reveal", JInteger(index), JInteger(_dp(REVEAL_TOP_DP)))

    # -- list events -------------------------------------------------------------------------

    def event(self, what, first, second, view):
        if self.near is not None and what in (ROW, HELD, MENU):
            shift = None
            try:
                rows = self.build_rows()
                shift = self.near_shift(rows)
            except Exception as e:
                self.plugin.report("queue tab", e)
            if shift is None:
                return
            self.rows = rows
            self.apply_filter()
            first += shift
        if what == DRAG:
            self.dragging = bool(first)
            if not self.dragging and self.late:
                self.late = False
                self.guarded(self.renew)
        elif what == ORDER:
            self.guarded(self.arranged, [int(i) for i in str(view).split(",")], True)
        elif what == ROW:
            self.guarded(self.row_pressed, self.order[first])
        elif what == HELD:
            self.guarded(self.choose, self.order[first])
        elif what == MENU:
            self.guarded(self.song_menu, self.order[first], view)
        elif what == MOVED:
            self.guarded(self.moved, first, second)

    # -- choosing several (selection.py; BroNik 2026-12-11: in every list)

    def track_of(self, row):
        """The song as the selection keeps it: the library's, else made from the row; a chat's song, downloaded or
        not, by its message."""
        if not row.path:
            ref = chat_songs.ref_of(row.message) if row.message is not None else row.ref
            return chat_songs.track_of(ref, row.message) if ref is not None else None
        found = self.music.by_path.get(row.path)
        if found is not None:
            return found
        return {"path": row.path, "title": row.title, "artist": row.artist, "album": row.album,
                "duration": row.seconds}

    def choose(self, index):
        track = self.track_of(self.rows[index])
        if track is not None:
            self.player.selection.toggle(track)

    def selection_changed(self):
        if self.list is None or not self.visible or self.dragging:
            return
        if self.near is not None:
            return
        selection = self.player.selection
        some = selection.active()
        marks = [some and selection.has(self.rows[i].key()) for i in self.order]
        from java import jboolean
        self.call("setChosen", jarray(jboolean)(marks))

    def remove_chosen(self):
        """The chosen songs out of the queue shown (the playing one stays): how many went. Each removal builds
        the rows again, so the next song is looked for anew."""
        from .song_menu import SongMenu
        selection = self.player.selection
        keys = [r.key() for r in self.rows if selection.has(r.key())]
        gone = 0
        for key in keys:
            row = next((r for r in self.rows if r.key() == key), None)
            if row is None:
                continue
            before = len(self.rows)
            SongMenu(self, row, None).remove(now=True)
            gone += before > len(self.rows)
        return gone

    def row_pressed(self, index):
        if self.player.selection.active():
            self.choose(index)
            return
        if self.query:
            self.leave_search(index)
            return
        row = self.rows[index]
        entry = self.shown_entry()
        self.hide_keyboard()
        if entry is None or self.is_active():
            if row.message is not None:
                self.jump_to(row.message)
            return
        # a song of another queue: that queue plays, from this song
        if entry["kind"] == "library":
            by_path = self.music.by_path
            shown = [by_path[r.path] for r in self.rows if r.path in by_path]
            mixed = self.store.play_order(entry) is not None
            # mixed: the rows are the order it plays in, and the list keeps its own order under them
            tracks = [by_path[p] for p in entry["paths"] if p in by_path] if mixed else shown
            position = next((i for i, t in enumerate(tracks) if t["path"] == row.path), 0)
            self.music.play_in_place(tracks, position, tr(entry["title"]), order=shown if mixed else None)
        elif row.message is None:
            self.say(tr("Песни этой очереди ещё загружаются."))
        else:
            entry["current"] = row.message.getId()
            entry["progress"] = 0.0
            self.store.switch(entry["key"])

    def moved(self, first, second):
        """A song dragged to another place."""
        order = list(range(len(self.rows)))
        order.insert(second, order.pop(first))
        self.arranged(order, False, first)

    def arranged(self, order, chosen, first=None):
        """The rows put in a new order (their old places, in the new order) by hand: the queue that plays (or is kept)
        takes it. chosen: the selection was dragged together, else the row that was at first."""
        self.sent = None  # the list moved the rows itself
        self.reading += 1
        if sorted(order) != list(range(len(self.rows))):
            self.refresh()
            return
        hand = [r for i, r in enumerate(self.rows) if (self.player.selection.has(r.key()) if chosen else i == first)]
        rows = [self.rows[i] for i in order]
        entry = self.shown_entry()
        if entry is None or self.is_active():
            playlist, backwards = self.active_list()
            if playlist.size() != len(rows):
                self.refresh()  # it changed while the song was in the hand
                return
            last = len(rows) - 1
            for place, (old, row) in enumerate(zip(order, rows)):
                if old != place:
                    playlist.set(last - place if backwards else place, row.message)
            smart = getattr(self.plugin, "smart", None)
            if smart is not None:
                for row in hand:
                    smart.pin(row.message)  # dragged there: smart shuffle leaves it
            self.keep_position()
            self.store.keep_guest()  # a guest queue put in order by hand is wanted
        elif entry["kind"] == "library":
            if self.store.play_order(entry) is None:
                entry["paths"] = [r.path for r in rows]
            elif len(entry["played"]) == len(order):
                entry["played"] = [entry["played"][i] for i in order]  # the order it plays in, not the list
            self.store.save()
        self.rows = rows
        self.order = list(range(len(self.rows)))
        current = self.current_index()
        self.counts(current)

    def jump_to(self, message):
        """A song further on (or back) in the queue that plays. playMessage alone leaves MediaController's place in
        the list where it was, so "next" was the song after the old one: the place moves to the pressed song too."""
        controller = self.controller()
        playlist = self.active_list()[0]
        index = playlist.indexOf(message) if playlist is not None else -1
        if index >= 0:
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)
        controller.playMessage(message)
        self.keep_position()
        self.store.keep_guest()  # a song picked from a chat's guest queue: it is wanted, it stays

    def keep_position(self):
        """After a change to the list that plays, MediaController's position points at the playing song again."""
        controller = self.controller()
        playing = controller.getPlayingMessageObject()
        if playing is None:
            return
        index = self.active_list()[0].indexOf(playing)
        if index >= 0:
            self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)

    # -- the queue picker and the bar ------------------------------------------------------------

    def pick_queue(self):
        if not self.store.entries:
            self.say(tr("Очереди появятся, когда вы включите песню в Медиатеке или в чате."))
            return
        menu = self.plugin.sheet_menu(self.player.sheet, self.picker, False)
        later = self.player.start_menu()
        playing = self.resource("play_mini_video") or self.resource("ic_action_play")
        for index, entry in enumerate(self.store.entries):
            menu.add(0, "%d. %s" % (index + 1, tr(entry["title"])), later(lambda k=entry["key"]: self.show_queue(k)))
            if entry["key"] == self.store.active:
                # after the name, so that every queue's name starts at the same place
                last = menu.getLast()
                if last is not None:
                    last.setRightIcon(playing)
        self.player.show_menu(menu)

    def show_queue(self, key):
        self.shown_key = key
        self.query = ""
        self.search.setText("")
        self.renew(scroll=True)

    def play_queue(self):
        if not self.rows:
            return
        self.hide_keyboard()
        entry = self.shown_entry()
        controller = self.controller()
        playing = controller.getPlayingMessageObject()
        if entry is None or (self.shown_key == self.store.active and playing is not None):
            if playing is None:
                return
            if controller.isMessagePaused():
                controller.playMessage(playing)
            else:
                controller.pauseMessage(playing)
            return
        self.store.switch(entry["key"])

    def remove_queue(self):
        entry = self.shown_entry()
        if entry is None:
            return
        if entry["key"] == self.store.active:
            self.store.snapshot()
        removed = self.store.remove(entry["key"])
        was_active = bool(removed and removed[2])
        if was_active:
            previous = next((e for e in reversed(self.store.entries) if not e.get("guest")), None)
            if previous is not None and self.plugin.resume is not None:
                self.plugin.resume.switch_paused(previous["key"])
        self.shown_key = self.store.active or (self.store.entries[-1]["key"] if self.store.entries else None)
        self.refresh(scroll=True)

        def undo():
            self.store.restore(removed)
            if was_active and self.plugin.resume is not None:
                # restore() made it active again, but the queue put back after the removal still sits in the player
                self.plugin.resume.switch_paused(entry["key"])
            self.shown_key = entry["key"]
            self.refresh(scroll=True)

        notices.show_notice(
            self.plugin,
            tr("Очередь «%s» убрана.") % tr(entry["title"]),
            animation="ic_delete",
            action_label=tr("Отменить"),
            action=lambda: self.guarded(undo),
        )

    def save_queue(self):
        tracks = self.library_tracks()
        if not tracks:
            self.say(tr("Очередь из чата пока нельзя сохранить: для песен Telegram будет отдельный плейлист."))
            return
        from .playlists_ui import ask_name
        entry = self.shown_entry()
        title = tr(entry["title"]) if entry is not None else ""

        def done(name):
            self.plugin.playlists.create(name, [t["path"] for t in tracks])
            self.say(tr("Плейлист «%s» сохранён.") % name)

        ask_name(self.player, tr("Сохранить как плейлист"), title, done)

    def library_tracks(self):
        """The shown queue as library songs, or None when it is a chat's queue."""
        entry = self.shown_entry()
        if entry is not None and entry["kind"] != "library":
            return None
        paths = [r.path for r in self.rows]
        if not paths or any(p is None for p in paths):
            return None
        by_path = self.music.by_path
        return [by_path[p] for p in paths if p in by_path]

    def reorder(self, key=None, shuffle=False, reverse=False):
        tracks = self.library_tracks()
        if tracks is None:
            self.say(tr("Упорядочить можно очередь из Медиатеки."))
            return
        current = self.current_index()
        current_path = self.rows[current].path if current >= 0 else None
        if shuffle:
            random.shuffle(tracks)
        elif reverse:
            tracks.reverse()
        else:
            tracks.sort(key=lambda t: (t.get(key) or "").lower())
        entry = self.shown_entry()
        if entry is not None and not self.is_active():
            entry["paths"] = [t["path"] for t in tracks]
            entry["played"] = list(range(len(tracks)))  # with shuffle on it plays in the new order too
            self.store.save()
            self.refresh(scroll=True)
            return
        title = tr(entry["title"]) if entry is not None else self.music.queue_title
        playing = self.controller().getPlayingMessageObject()
        progress = float(playing.audioProgress) if playing is not None and current_path else 0.0
        index = next((i for i, t in enumerate(tracks) if t["path"] == current_path), 0)
        if self.config().shuffleMusic is True:
            # shuffle would mix the queue again at once: it takes the chosen order and plays on in it
            self.music.play_in_place(tracks, index, title, progress, order=tracks)
        else:
            self.music.play(tracks, index, title, progress)

    def sort_menu(self):
        menu = self.plugin.sheet_menu(self.player.sheet, self.sort_button, False)
        later = self.player.start_menu()
        menu.add(self.resource("player_new_shuffle") or self.resource("msg_shuffle"), tr("Перемешать"), later(lambda: self.reorder(shuffle=True)))
        menu.add(self.resource("msg_sort"), tr("По названию"), later(lambda: self.reorder("title")))
        menu.add(self.resource("msg_contacts"), tr("По автору"), later(lambda: self.reorder("artist")))
        menu.add(self.resource("msg_folders") or self.resource("msg2_folder"), tr("По альбому"), later(lambda: self.reorder("album")))
        menu.add(self.resource("msg_reorder") or self.resource("msg_sort"), tr("В обратном порядке"), later(lambda: self.reorder(reverse=True)))
        self.player.show_menu(menu)

    def queue_menu(self):
        menu = self.plugin.sheet_menu(self.player.sheet, self.more_button, True)  # "To a playlist" opens a second page
        later = self.player.start_menu()
        menu.add(self.resource("msg_go_up") or self.resource("msg_arrowright"), tr("К текущей песне"), later(lambda: self.refresh(scroll=True)))
        self.add_playlist_items(menu, later)
        menu.add(self.resource("msg_delete"), tr("Убрать очередь"), later(self.remove_queue))
        self.player.show_menu(menu)

    def add_playlist_items(self, menu, later):
        """"To a playlist": a new one made of the whole queue, or all its songs added to one that exists."""
        store = self.plugin.playlists
        submenu = menu.makeSwipeback()
        submenu.add(self.resource("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
        submenu.addGap()
        submenu.add(self.resource("msg_add"), tr("Создать плейлист"), later(self.save_queue))
        for item in store.items:
            submenu.add(0, item["name"], later(lambda chosen=item: self.add_queue_to(chosen)))
        menu.add(self.resource("msg_addfolder"), tr("В плейлист"), later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(self.resource("msg_arrowright"))

    def add_queue_to(self, item):
        tracks = self.library_tracks()
        if not tracks:
            self.say(tr("Очередь из чата пока нельзя сохранить: для песен Telegram будет отдельный плейлист."))
            return
        if self.plugin.playlists.add(item["id"], [t["path"] for t in tracks]):
            self.say(tr("Добавлено в «%s».") % item["name"])
        else:
            self.say(tr("Эти песни уже есть в «%s».") % item["name"])

    # -- a song's menu ----------------------------------------------------------------------

    def song_menu(self, index, anchor):
        from .song_menu import SongMenu
        SongMenu(self, self.rows[index], anchor).show()

    # -- end ------------------------------------------------------------------------------------

    def dispose(self):
        self.visible = False
        self._release_m3e_morphs()
        self.player.selection.unwatch(self)
        self.events.screen = None
        if self.watcher is not None:
            self.watcher.action = None
            try:
                self.search.removeTextChangedListener(self.watcher)
            except Exception:
                pass
        for view in self.clicks:
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.clicks = []
        for view, lc in getattr(self, "order_long_listeners", ()):
            lc.action = None
            try:
                view.setOnLongClickListener(None)
            except Exception:
                pass
        self.order_long_listeners = []
        self.rows = []
