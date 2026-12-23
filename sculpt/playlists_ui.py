# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The Playlists tab: the list of playlists, one playlist's songs, the dialog that names one."""

import random

from java import jclass

from .i18n import tr
from . import chat_songs
from .common import MEDIA_CONTROLLER, PANEL_ACTIVE, _dp
from .ext_ui import ExtScreen
from .home_ui import MixScreen
from .library_ui import Filter, LibraryView, SongsScreen, format_time, songs_label
from .spread import run

NAME_MAX = 100
CARD_EDGE = 16  # dp from the screen's sides to the playlist cards
CARD_GAP = 10  # dp between two cards
TELEGRAM_TITLE = tr("Песни из Telegram")


def ask_name(player, title, initial, done, button=tr("Сохранить")):
    """A sheet with one field; done(name) with what was typed, when it is not empty."""
    from .sheets import ask_text
    ask_text(player.context, title, initial, button, done, owner=player, hint=tr("Название"),
             icons=("msg_playlists", "msg_list", "msg_media"), empty=tr("Плейлисту нужно название."),
             max_length=NAME_MAX)


class PlaylistsRoot(Filter, ExtScreen):
    FILTER_FROM = 8
    FILTER_WAIT_MS = 250

    def __init__(self, owner, slowly=False):
        super().__init__(owner, tr("Плейлисты"))
        self.raise_up(slowly)

    def building(self):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        page.addView(self.header(True, self.icon_button(("msg_add",), tr("Создать плейлист"), self.create)))
        page.addView(self.filter_bar())
        scroll = jclass("android.widget.ScrollView")(owner.context)
        scroll.setVerticalScrollBarEnabled(False)
        scroll.setOverScrollMode(2)
        scroll.setFillViewport(True)
        self.content = LinearLayout(owner.context)
        self.content.setOrientation(1)
        self.content.setPadding(0, 0, 0, _dp(16))
        self.arts = []
        scroll.addView(self.content)
        page.addView(scroll, Params(-1, 0, 1.0))
        self.start_body()
        yield
        yield from self.refreshing()
        self.view = page

    arts = []
    fills = 0  # refresh() calls so far

    def create(self):
        store = self.owner.plugin.playlists
        ask_name(self.owner.player, tr("Новый плейлист"), "", lambda name: self.owner.open_playlist(store.create(name)["id"]), tr("Создать"))

    def refresh(self):
        """Cards two in a row (BroNik 2026-12-09, option B4): the playlist's covers in a tilted grid on the right
        half of a card in the cover's color, the name over it on the left (mix_art.py draws the picture)."""
        self.fills += 1
        run(self.refreshing())

    def refreshing(self):
        """refresh() in parts; the cards made at once meanwhile are the newer ones."""
        fills = self.fills
        self.clear_body()
        self.arts = []
        store = self.owner.plugin.playlists
        self.filter_shown(len(store.items))
        if not store.items:
            self.empty_state()
            return
        items = [item for item in store.items if self.matches_filter(item["name"])]
        if not items:
            self.note(self.body, tr("Ничего не нашлось по «%s» в этом списке.") % self.filter_query, top=8)
            return
        if self.look.playlists:
            from .playlist_looks import playlist_list
            playlist_list(self, [(item, store.tracks(item["id"])) for item in items], self.owner.open_playlist)
            return
        cards = []  # the songs from chats are in the library now (P-129), under its switch
        for item in items:
            cards.append(lambda w, h, item=item: self.card(item, store.tracks(item["id"]), w, h))
        metrics = self.owner.context.getResources().getDisplayMetrics()
        avail = self.owner.screen_width() / float(metrics.density)
        from .landscape import lying
        cols = 2 if not lying(metrics) else 4 if avail >= 680 else 3
        width = int((avail - 2 * CARD_EDGE - (cols - 1) * CARD_GAP) / cols)
        height = int(width * 0.68)  # well lower than square (BroNik)
        Linear = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        for first in range(0, len(cards), cols):
            row = Linear(self.owner.context)
            row.setOrientation(0)
            for index, make in enumerate(cards[first:first + cols]):
                yield
                if fills != self.fills:
                    return
                place = Params(_dp(width), _dp(height))
                if index:
                    place.setMarginStart(_dp(CARD_GAP))
                row.addView(make(width, height), place)
            place = Params(-1, -2)
            place.setMargins(_dp(CARD_EDGE), _dp(4 if first else 8), _dp(CARD_EDGE), _dp(CARD_GAP - 4))
            self.body.addView(row, place)

    def on_width_changed(self):
        self.refresh()

    def card(self, item, tracks, width, height):
        from .home_ui import length_label
        from .mix_art import MixArt
        owner = self.owner
        square = jclass("android.widget.FrameLayout")(owner.context)
        square.setClipToOutline(True)
        seconds = sum(int(t.get("duration") or 0) for t in tracks)
        about = (songs_label(len(tracks)) + ("\n" + length_label(seconds) if seconds else "")) if tracks else tr("Пока без песен")
        art = MixArt(owner, square, width, self.look.tile_radius, shape=(width, height))
        art.draw({"kind": "playlist", "key": item["id"], "title": item["name"], "tracks": tracks, "subtitle": about})
        self.arts.append(art)
        square.setContentDescription("%s. %s" % (item["name"], about.replace("\n", ", ")))
        self.click(square, lambda i=item["id"]: owner.open_playlist(i))
        return square

    def telegram_card(self, count, width, height):
        """Songs kept from chats have no files to take covers from: the card has the note instead."""
        owner = self.owner
        context = owner.context
        Frame = jclass("android.widget.FrameLayout")
        Params = jclass("android.widget.FrameLayout$LayoutParams")
        card = Frame(context)
        from .library_ui import card_plate
        card.setBackground(card_plate(owner, _dp(self.look.tile_radius), self.look))
        note = jclass("android.widget.ImageView")(context)
        owner.set_icon(note, ("msg_played",))
        note.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
        owner.tint(note, jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 150))
        note.setRotation(-14.0)
        place = Params(_dp(int(width * 0.55)), _dp(int(width * 0.55)), 0x15)  # center_vertical | right
        place.rightMargin = _dp(-8)
        card.addView(note, place)
        name = self.label(16, "text", True)
        name.setText(TELEGRAM_TITLE)
        name.setSingleLine(False)
        name.setMaxLines(3)
        place = Params(_dp(int(width * 0.58) - 12), -2)
        place.leftMargin, place.topMargin = _dp(12), _dp(12)
        card.addView(name, place)
        about = self.label(11, "textSecondary")
        about.setText(songs_label(count))
        place = Params(-2, -2, 0x53)  # bottom | left
        place.leftMargin, place.bottomMargin = _dp(12), _dp(10)
        card.addView(about, place)
        card.setContentDescription("%s. %s" % (TELEGRAM_TITLE, songs_label(count)))
        self.click(card, self.owner.open_telegram)
        return card

    def empty_state(self):
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        title = self.label(20, "text", True)
        title.setText(tr("Плейлистов пока нет"))
        title.setGravity(17)
        place = Params(-1, -2)
        place.setMargins(_dp(32), _dp(120), _dp(32), 0)
        self.body.addView(title, place)
        note = self.label(15, "textSecondary")
        note.setSingleLine(False)
        note.setGravity(17)
        note.setText(tr("Собери свои песни в списки. Создай первый плейлист, а песни добавляй через «В плейлист» в меню песни."))
        place = Params(-1, -2)
        place.setMargins(_dp(32), _dp(8), _dp(32), _dp(20))
        self.body.addView(note, place)
        button = self.pill(tr("Создать плейлист"), True, self.create)
        place = Params(-2, -2)
        place.gravity = 1
        self.body.addView(button, place)


class PlaylistScreen(MixScreen):
    """One playlist's songs under the same header as a mix (BroNik 2026-12-09): its covers across the top, the name,
    shuffle, play and the loupe."""

    def __init__(self, owner, playlist_id):
        self.playlist_id = playlist_id
        self.store = owner.plugin.playlists
        self.header_name = None
        super().__init__(owner, self.store.find(playlist_id)["name"], lambda: self.store.tracks(playlist_id),
                         empty_text=tr("В этом плейлисте пока нет песен. Добавь их через «В плейлист» в меню песни."),
                         list_header=self.playlist_header)
        self.queue_source = {"kind": "playlist", "value": playlist_id}

    def playlist_header(self, screen):
        from .home_ui import mix_header
        from .mixes import _authors_line
        item = self.store.find(self.playlist_id)
        tracks = self.store.tracks(self.playlist_id)
        mix = {"kind": "playlist", "key": self.playlist_id, "title": item["name"], "tracks": tracks,
               "subtitle": _authors_line(tracks) if tracks else tr("Пока без песен")}
        return mix_header(screen, mix, self.play_all)

    def play_all(self):
        if self.tracks:
            self.owner.play(list(self.tracks), 0, self.title_text, source=self.queue_source)

    def build(self, trailing=None, empty_text=""):
        super().build(self.icon_button(("ic_ab_other",), tr("Действия с плейлистом"), self.actions), empty_text)

    def actions(self):
        owner = self.owner
        menu = owner.make_menu(self.title_view, False)
        later = owner.player.start_menu()
        menu.add(owner.resource("msg_edit"), tr("Переименовать"), later(lambda: owner.menu_action(menu, self.rename)))
        menu.add(owner.resource("msg_delete"), tr("Удалить плейлист"), later(lambda: owner.menu_action(menu, self.confirm_delete)))
        owner.player.show_menu(menu)

    def rename(self):
        item = self.store.find(self.playlist_id)

        def renamed(name):
            self.store.rename(self.playlist_id, name)
            self.title_text = name
            self.title_view.setText(name)
            if self.header_name is not None:
                self.header_name.setText(name)

        ask_name(self.owner.player, tr("Переименовать плейлист"), item["name"], renamed)

    def confirm_delete(self):
        from .sheets import confirm
        item = self.store.find(self.playlist_id)
        confirm(self.owner.context, tr("Удалить «%s»?") % item["name"],
                tr("Удалится только этот список. Сами песни останутся на телефоне."), tr("Удалить"), self.delete,
                owner=self.owner, icons=("msg_delete",), danger=True)

    def delete(self):
        self.owner.back()
        self.store.delete(self.playlist_id)

    def row_more(self, index, view):
        path = self.tracks[index]["path"]

        def extra(menu, later):
            menu.add(self.owner.resource("msg_remove") or self.owner.resource("msg_delete"), tr("Убрать из плейлиста"),
                     later(lambda: self.owner.menu_action(menu, self.store.remove_song, self.playlist_id, path)))

        self.owner.song_menu(view, self.tracks[index], extra)


class TelegramSongsScreen(SongsScreen):
    """The songs from chats, in a list of their own: they are shown at once and their messages arrive after."""

    def __init__(self, owner):
        self.store = owner.plugin.playlists
        self.found = {}
        super().__init__(owner, TELEGRAM_TITLE, self.rows, empty_text=tr("Здесь будут песни из чатов. Добавь их через «В плейлист» в меню «+» в плеере."))
        chat_songs.load(self.store.telegram, self.loaded)

    def rows(self):
        return [dict(chat_songs.track_of(s, self.found.get(chat_songs.key_of(s))), key=chat_songs.key_of(s))
                for s in self.store.telegram]

    def loaded(self, found):
        if self.list is not None:
            self.found = found
            self.guarded(self.refresh)

    def row_view(self, position, convert):
        owner = self.owner
        if convert is None:
            convert = owner.song_row(self.holders, self)
        holder = self.holders[convert.hashCode()]
        track = self.tracks[position]
        owner.bind_more(holder, position)
        message = self.found.get(track["key"])
        receiver = holder["image"].getImageReceiver()
        if message is not None:
            jclass("com.exteragram.messenger.player.PlayerCovers").setCover(receiver, message, 48, True)
        else:
            receiver.clearImage()
        holder["title"].setText(track["title"])
        holder["subtitle"].setText(track["artist"])
        holder["time"].setText(format_time(track["duration"]))
        for name, role in (("title", "text"), ("subtitle", "textSecondary"), ("time", "textSecondary")):
            holder[name].setTextColor(owner.color(role))
        self.paint_flash(convert, holder, track["path"])
        return convert

    def start(self, index):
        messages = [self.found[t["key"]] for t in self.tracks if t["key"] in self.found]
        first = self.found.get(self.tracks[index]["key"])
        if first is None:
            self.owner.plugin.bulletin(self.owner.player.sheet, "info", tr("Эта песня ещё загружается или удалена из чата."))
            return
        self.close_keyboard()
        queue = jclass("java.util.ArrayList")()
        for message in reversed(messages):
            queue.add(message)  # the player walks its list towards the start
        jclass(MEDIA_CONTROLLER).getInstance().setPlaylist(queue, first, 0, False, None)
        entry = self.owner.plugin.queues.find(self.owner.plugin.queues.chat_key(first))
        if entry is not None:
            entry["title"] = TELEGRAM_TITLE
            self.owner.plugin.queues.changed()
        self.owner.player.show_tab(PANEL_ACTIVE)

    def shuffle(self):
        if self.tracks:
            self.start(random.randrange(len(self.tracks)))

    def row_clicked(self, index, view):
        if not self.choosing(index):
            self.start(index)

    def row_more(self, index, view):
        owner = self.owner
        track = self.tracks[index]
        menu = owner.make_menu(view)
        later = owner.player.start_menu()
        menu.add(owner.resource("msg_remove") or owner.resource("msg_delete"), tr("Убрать из плейлиста"),
                 later(lambda: owner.menu_action(menu, self.store.remove_telegram, track["key"])))
        owner.player.show_menu(menu)


class PlaylistsView(LibraryView):

    def first_screen(self, slowly=False):
        return PlaylistsRoot(self, slowly)

    def open_telegram(self):
        self.push(TelegramSongsScreen(self))

    def open_playlist(self, playlist_id):
        if self.plugin.playlists.find(playlist_id) is not None:
            self.push(PlaylistScreen(self, playlist_id))
