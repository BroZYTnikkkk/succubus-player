# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Library -> "Channels and chats" (P-129, step 1): the chats and channels the player takes songs from, each either
part of the library or mixed into the endless playlist and mixes (tg_sources: LIBRARY, MIX), with the switch
"Mix in" over the list and a switch on every source, to turn it off without removing it. A source is added with the client's own chat picker, its role asked first; its songs are
read by tg_sources.Sources, nothing is downloaded. A source opens as a list of its songs, newest first."""

from java import jclass

from . import chat_songs
from .common import _dp
from .i18n import tr
from .library_ui import Filter, ListScreen, SongsScreen, songs_label

ADD_ICONS = ("msg_add", "msg_addbot", "ic_ab_add")


class SourcesScreen(Filter, ListScreen):
    EMPTY_ICONS = ("msg_channel", "msg_groups")
    FILTER_FROM = 8

    def __init__(self, owner):
        super().__init__(owner, tr("Каналы и чаты"))
        self.sources = owner.plugin.sources
        self.items = []
        self.switches = []
        self._m3e_toolbar = None
        self.add_button = self.icon_button(ADD_ICONS, tr("Добавить канал или чат"), self.add_menu)
        self.empty_text = tr("Добавь канал или чат с музыкой: его песни можно сделать частью медиатеки "
                             "или подмешивать в бесконечный плейлист и миксы. Плеер ничего не скачивает, "
                             "песни играют прямо из Telegram.")
        self.build(self.add_button, self.empty_text)
        if self.sources is not None:
            self.sources.listeners.append(self.changed)
            from .tg_sources import OPEN_STALE_S
            self.sources.kick(OPEN_STALE_S)

    def toolbar(self):
        mixing = self.mixing_rows()
        if mixing is None:
            return None
        box = jclass("android.widget.LinearLayout")(self.owner.context)
        box.setOrientation(1)
        box.addView(mixing)
        box.addView(self.filter_bar())
        return box

    def mixing_rows(self):
        """The switch "Mix in": off at first, the songs of the sources for mixing wait until it is on."""
        if self.sources is None:
            return None
        from .ext_ui import make_switch
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), _dp(4), _dp(16), _dp(10))
        texts = jclass("android.widget.LinearLayout")(owner.context)
        texts.setOrientation(1)
        name = self.label(16, "text")
        name.setText(tr("Подмешивание"))
        texts.addView(name)
        note = self.label(13, "textSecondary")
        note.setSingleLine(False)
        note.setText(tr("Песни каналов для подмешивания попадут в бесконечный плейлист, миксы и обычные очереди."))
        texts.addView(note)
        row.addView(texts, Params(0, -2, 1.0))
        view, listener = make_switch(owner, self.sources.mixing(),
                                     lambda on: self.guarded(self.sources.set_mixing, bool(on)), tr("Подмешивание"))
        self.switches.append((view, listener))
        row.addView(view)
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        is_m3e = getattr(self.look, "key", None) == "m3e"
        if is_m3e:
            row.setPadding(_dp(16), _dp(12), _dp(16), _dp(12))
        column.addView(row)
        qrow = self.queues_row()
        if is_m3e:
            qrow.setPadding(_dp(16), _dp(12), _dp(16), _dp(12))
        column.addView(qrow)
        if is_m3e:
            from . import m3e
            from .kit import apply_segmented_group
            self._m3e_toolbar = column
            flat = m3e.get(owner.plugin, "m3e_list_style") == m3e.LIST_FLAT
            apply_segmented_group(column, self.look, owner.colors, compact=True, flat=flat)
            wrap = jclass("android.widget.LinearLayout")(owner.context)
            wrap.setOrientation(1)
            lp = Params(-1, -2)
            lp.setMargins(_dp(16), _dp(6), _dp(16), _dp(10))
            wrap.addView(column, lp)
            return wrap
        return column

    # how often a song of these chats comes in an ordinary queue (endless.mix_into_queue)
    QUEUE_CHOICES = (("Нет", "Только бесконечный плейлист и миксы"), ("Редко", "Одна песня на 15 своих"),
                     ("Иногда", "Одна песня на 10 своих"), ("Часто", "Одна песня на 5 своих"))

    def queues_row(self):
        from .endless import MIX_DEFAULT, MIX_QUEUES_KEY
        owner = self.owner
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), _dp(6), _dp(20), _dp(12))
        name = self.label(15, "text")
        name.setText(tr("В обычных очередях"))
        row.addView(name, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
        value = self.label(15, "accent")
        row.addView(value)

        def current():
            try:
                index = int(self.owner.plugin.get_setting(MIX_QUEUES_KEY, MIX_DEFAULT))
            except (TypeError, ValueError):
                index = MIX_DEFAULT
            return index if 0 <= index < len(self.QUEUE_CHOICES) else MIX_DEFAULT

        def show():
            value.setText(tr(self.QUEUE_CHOICES[current()][0]))

        def chosen(index):
            self.owner.plugin.set_setting(MIX_QUEUES_KEY, int(index))
            show()

        def ask():
            from .sheets import pick
            pick(owner.context, tr("В обычных очередях"),
                 [(tr(a), tr(b)) for a, b in self.QUEUE_CHOICES], current(), chosen, owner=owner,
                 icons=("msg_retry", "msg_channel"),
                 text=tr("«Все песни», плейлисты, альбомы, любимые: песня из каналов встаёт следующей. "
                         "Очереди чатов и профилей не трогаются."))

        show()
        self.click(row, ask)
        return row

    def retint(self):
        super().retint()
        if getattr(self.look, "key", None) == "m3e" and self._m3e_toolbar is not None:
            from . import m3e
            from .kit import apply_segmented_group
            flat = m3e.get(self.owner.plugin, "m3e_list_style") == m3e.LIST_FLAT
            apply_segmented_group(self._m3e_toolbar, self.look, self.owner.colors, compact=True, flat=flat)
        for view, listener in list(self.switches):
            paint = getattr(listener, "paint", None)
            if paint is not None:
                try:
                    paint()
                except Exception:
                    pass

    def dispose(self):
        from .ext_ui import release_m3e_switch
        if self._m3e_toolbar is not None:
            from .common import sculpt_method
            rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
            if rel is not None:
                for i in range(int(self._m3e_toolbar.getChildCount())):
                    try:
                        rel.invoke(None, self._m3e_toolbar.getChildAt(i))
                    except Exception:
                        pass
            self._m3e_toolbar = None
        for view, listener in self.switches:
            if hasattr(listener, "action"):
                listener.action = None
            if hasattr(listener, "view"):
                listener.view = None
            release_m3e_switch(view)
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.switches = []
        if self.sources is not None and self.changed in self.sources.listeners:
            self.sources.listeners.remove(self.changed)
        super().dispose()

    def changed(self):
        if self.list is not None:
            self.guarded(self.refresh)

    def refresh(self):
        everything = list(self.sources.items) if self.sources is not None else []
        self.items = [item for item in everything if self.matches_filter(item.get("title"))]
        self.filter_shown(len(everything))
        if self.empty is not None:
            self.empty.setText(tr("Ничего не нашлось по «%s» в этом списке.") % self.filter_query
                               if self.filter_query and everything else self.empty_text)
        total = self.sources.total() if self.sources is not None else 0
        self.set_subtitle(songs_label(total) if total else "")
        self.data_refreshed()

    def count(self):
        return len(self.items)

    def letter(self, index):
        return (self.items[index].get("title") or "#")[:1].upper()

    def status(self, item):
        from .tg_sources import LIBRARY
        count = len(self.sources.kept(item))
        words = songs_label(count) if count or item.get("full") else ""
        if not self.sources.active(item):
            return (words + " · " if words else "") + tr("выключен")
        role = tr("в медиатеке") if self.sources.role(item) == LIBRARY else tr("для подмешивания")
        words = (words + " · " if words else "") + role
        doubles = self.sources.doubles(item)
        if doubles:
            words += ", " + tr("%d уже есть") % doubles
        if self.sources.busy(item):
            words = (words + ", " if words else "") + tr("ищу песни…")
        elif item.get("error"):
            words = (words + ", " if words else "") + tr("Telegram не отдал песни")
        return words

    def row_view(self, position, convert):
        owner = self.owner
        if convert is None:
            convert = owner.song_row(self.holders, self)
        holder = self.holders[convert.hashCode()]
        item = self.items[position]
        owner.bind_more(holder, position)
        owner.bind_cover(holder["image"], None, 48)
        owner.show_badge(holder, False)
        self.bind_avatar(holder["image"], item)
        holder["title"].setText(item.get("title") or tr("Чат"))
        holder["subtitle"].setText(self.status(item))
        holder["time"].setText("")
        on = self.sources.active(item)
        holder["title"].setTextColor(owner.color("text" if on else "textSecondary"))
        holder["subtitle"].setTextColor(owner.color("textSecondary"))
        holder["image"].setAlpha(1.0 if on else 0.45)
        self.bind_switch(holder, on)
        return convert

    def bind_switch(self, holder, on):
        """The source's own switch, as on a module (BroNik 2026-12-17): off keeps it in the list with its role."""
        switch = holder.get("switch")
        if switch is None:
            from .ext_ui import make_switch
            row = holder["more"].getParent()
            switch, listener = make_switch(self.owner, on, lambda value, h=holder: self.flip(h, value),
                                           tr("Источник включён"))
            self.switches.append((switch, listener))
            sw_w = _dp(52) if hasattr(listener, "set_checked") else _dp(46)
            place = jclass("android.widget.LinearLayout$LayoutParams")(sw_w, _dp(32))
            place.setMarginStart(_dp(4))
            row.addView(switch, row.indexOfChild(holder["more"]), place)
            holder["switch"] = switch
            holder["switch_listener"] = listener
        if holder.get("switch_on") != on:
            holder["binding"] = True
            listener = holder.get("switch_listener")
            if listener is not None and hasattr(listener, "set_checked"):
                listener.set_checked(bool(on), False)
            else:
                try:
                    switch.setChecked(bool(on), False)
                except Exception:
                    switch.setChecked(bool(on))
            holder["binding"] = False
        holder["switch_on"] = on

    def flip(self, holder, on):
        if holder.get("binding"):
            return
        index = holder.get("index", -1)
        if not 0 <= index < len(self.items):
            return
        holder["switch_on"] = bool(on)
        self.guarded(self.sources.set_active, self.items[index]["dialog"], bool(on))

    @staticmethod
    def bind_avatar(image, item):
        controller = jclass("org.telegram.messenger.MessagesController").getInstance(item["account"])
        JLong = jclass("java.lang.Long")
        dialog = item["dialog"]
        peer = controller.getChat(JLong(-dialog)) if dialog < 0 else controller.getUser(JLong(dialog))
        if peer is not None:
            image.setForUserOrChat(peer, jclass("org.telegram.ui.Components.AvatarDrawable")(peer))

    def row_clicked(self, index, view):
        self.close_keyboard()
        self.owner.push(SourceSongsScreen(self.owner, self.items[index]["dialog"]))

    def row_long_clicked(self, index, view):
        self.row_more(index, view)

    def more_clicked(self, holder):
        index = holder.get("index", -1)
        if 0 <= index < len(self.items):
            self.row_more(index, holder["more"])

    def row_more(self, index, view):
        owner = self.owner
        item = self.items[index]
        menu = owner.make_menu(view)
        later = owner.player.start_menu()
        menu.add(owner.resource("player_new_shuffle") or owner.resource("player_shuffle") or owner.resource("msg_played"),
                 tr("Перемешать"), later(lambda: owner.menu_action(menu, self.shuffle, item)))
        from .tg_sources import LIBRARY, MIX
        if self.sources.role(item) == LIBRARY:
            menu.add(owner.resource("msg_retry") or owner.resource("msg_played"), tr("Только подмешивать"),
                     later(lambda: owner.menu_action(menu, self.set_role, item, MIX)))
        else:
            menu.add(owner.resource("msg_fave") or owner.resource("msg_add"), tr("Сделать частью медиатеки"),
                     later(lambda: owner.menu_action(menu, self.set_role, item, LIBRARY)))
        menu.add(owner.resource("msg_delete"), tr("Убрать из источников"),
                 later(lambda: owner.menu_action(menu, self.remove, item)))
        owner.player.show_menu(menu)

    def shuffle(self, item):
        tracks = source_tracks(self.owner.plugin, item)
        if not tracks:
            self.say(tr("В этом источнике пока нет песен."))
            return
        from .common import PANEL_ACTIVE
        from .tg_library import shuffle_mixed
        self.owner.player.show_tab(PANEL_ACTIVE)
        shuffle_mixed(self.owner.plugin, tracks, item.get("title") or tr("Чат"), most=100)

    def set_role(self, item, role):
        from .tg_sources import LIBRARY
        self.sources.set_role(item["dialog"], role)
        title = item.get("title") or tr("Чат")
        if role == LIBRARY:
            self.say(tr("Песни «%s» теперь в медиатеке.") % title)
        elif self.sources.mixing():
            self.say(tr("Песни «%s» больше не в медиатеке, они подмешиваются.") % title)
        else:
            self.say(tr("Песни «%s» больше не в медиатеке. Подмешивание выключено, его включает переключатель сверху.") % title)

    def remove(self, item):
        self.sources.remove(item["dialog"])
        self.say(tr("«%s» больше не источник. Песни остались в Telegram.") % (item.get("title") or tr("Чат")))

    def say(self, text):
        self.owner.plugin.bulletin(self.owner.player.sheet, "info", text)

    def add_menu(self):
        """What the new source is for, then the chat picker."""
        from .tg_sources import LIBRARY, MIX
        owner = self.owner
        menu = owner.make_menu(self.add_button)
        later = owner.player.start_menu()
        menu.add(owner.resource("msg_fave") or owner.resource("msg_add"), tr("Канал в медиатеку"),
                 later(lambda: owner.menu_action(menu, self.add, LIBRARY)))
        menu.add(owner.resource("msg_retry") or owner.resource("msg_played"), tr("Канал для подмешивания"),
                 later(lambda: owner.menu_action(menu, self.add, MIX)))
        owner.player.show_menu(menu)

    def add(self, role):
        """The client's chat picker (the player closes for it); the chosen chat becomes a source of that role."""
        from .send_chat import open_picker
        from .tg_sources import MIX
        plugin = self.owner.plugin
        sources = self.sources

        def chosen(account, dialogs):
            from android_utils import run_on_ui_thread
            from ui.bulletin import BulletinHelper
            added = 0
            for dialog in dialogs:
                if sources.add(account, dialog, role):
                    added += 1
            if not added:
                text = tr("Этот чат уже среди источников.")
            elif role == MIX and not sources.mixing():
                text = tr("Ищу песни в выбранном чате. Чтобы они подмешивались, включи «Подмешивание» в «Каналы и чаты».")
            else:
                text = tr("Ищу песни в выбранном чате. Это займёт немного времени.")
            run_on_ui_thread(lambda: BulletinHelper.show_info(text), 400)

        open_picker(plugin, chosen, self.say)


def source_tracks(plugin, item):
    sources = plugin.sources
    return [dict(chat_songs.track_of(ref, sources.message(ref)), key=chat_songs.key_of(ref)) for ref in sources.refs(item)]


class SourceSongsScreen(SongsScreen):
    """The songs of one source, newest first; they play from Telegram."""

    def __init__(self, owner, dialog):
        self.dialog = dialog
        sources = owner.plugin.sources
        item = sources.find(dialog)
        title = (item or {}).get("title") or tr("Чат")
        super().__init__(owner, title, self.rows, None, None,
                         tr("Здесь появятся песни этого чата, когда плеер их найдёт."))
        sources.listeners.append(self.changed)

    def rows(self):
        item = self.owner.plugin.sources.find(self.dialog)
        return source_tracks(self.owner.plugin, item) if item is not None else []

    def changed(self):
        if self.list is not None:
            self.guarded(self.refresh)

    def dispose(self):
        listeners = self.owner.plugin.sources.listeners
        if self.changed in listeners:
            listeners.remove(self.changed)
        super().dispose()
