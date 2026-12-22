# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""A song's menu in the Queue tab, the way Musicolet has it: the title with a heart on top, then what to do."""

import os
import threading
from types import SimpleNamespace

from android_utils import OnClickListener, run_on_ui_thread
from java import jarray, jclass
from java.lang import Integer as JInteger

from .i18n import plural, tr
from .common import profile_order, MEDIA_CONTROLLER, PANEL_LIBRARY, PANEL_QUEUE, _ctx, _dp, _java_class, _log
from .library_ui import Run
from .music import local_path

SHARE_LINK = False  # BroNik 2026-12-15: the service link (search online, then send) is cut for now; True brings it back


TITLE_MAX_DP = 220


def human_size(size):
    for unit in (tr("Б"), tr("КБ"), tr("МБ"), tr("ГБ")):
        if size < 1024 or unit == tr("ГБ"):
            return ("%.1f %s" % (size, unit)) if unit != tr("Б") else ("%d %s" % (size, unit))
        size /= 1024.0
    return ""


class SongMenu:
    def __init__(self, screen, row, anchor):
        self.screen = screen
        self.player = screen.player
        self.plugin = screen.plugin
        self.row = row
        self.anchor = anchor
        self.heart = None
        self.menu = None

    def icon(self, *names):
        for name in names:
            resource = self.screen.resource(name)
            if resource:
                return resource
        return 0

    def show(self):
        menu = self.plugin.sheet_menu(self.player.sheet, self.anchor, True)
        self.menu = menu
        later = self.player.start_menu()
        menu.addView(self.header())
        menu.add(self.icon("msg_info", "menu_info"), tr("Информация о песне"), later(self.info))
        from .preview import can_preview
        if can_preview(self.file()):
            menu.add(self.icon("msg_voice_headphones", "msg_play"), tr("Предпросмотр"), later(self.preview))
        menu.add(self.icon("msg_remove", "msg_delete"), tr("Убрать из этой очереди"), later(self.remove))
        menu.addGap()
        menu.add(self.icon("player_new_next", "msg_forward", "msg_arrowright"), tr("Играть после текущей"), later(self.play_next))
        self.add_to_queue(menu, later)
        self.player.add_playlist_item(menu, self.row.path, self.row.message)
        menu.addGap()
        stopping = self.plugin.stop_after is not None and self.plugin.stop_after == self.identity()
        menu.add(self.icon("msg_round_pause_m", "player_pause", "ic_pause"),
                 tr("Не останавливаться после этой песни") if stopping else tr("Остановиться после этой песни"), later(self.stop_after))
        menu.add(self.icon("menu_tag_edit", "msg_edit"), tr("Изменить теги"), later(self.edit_tags))
        menu.add(self.icon("msg_share"), tr("Поделиться"), later(self.share))
        # DESIGN: icon and menu order for "Отправить в чат…" next to "Поделиться"
        menu.add(self.icon("msg_forward", "msg_share"), tr("Отправить в чат…"), later(self.send_to_chat))
        self.similar_item(menu, later)
        self.save_item(menu, later)
        self.hide_item(menu, later)
        menu.add(self.icon("msg_delete"), tr("Удалить навсегда"), later(self.delete))
        self.player.show_menu(menu)

    # -- the title and the heart ---------------------------------------------------------------

    def header(self):
        context = self.screen.context
        LinearLayout = jclass("android.widget.LinearLayout")
        head = LinearLayout(context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(18), _dp(10), _dp(8), _dp(6))
        title = self.screen.text(18, bold=True)
        title.setText(self.row.title or tr("Без названия"))
        # a long title runs by instead of stretching the menu across the screen
        title.setMaxWidth(_dp(TITLE_MAX_DP))
        title.setEllipsize(jclass("android.text.TextUtils$TruncateAt").MARQUEE)
        title.setMarqueeRepeatLimit(-1)
        title.setSelected(True)
        colors = self.screen.colors
        if colors is not None:
            title.setTextColor(colors.text)
        head.addView(title, LinearLayout.LayoutParams(0, -2, 1.0))
        self.heart = jclass("android.widget.ImageView")(context)
        self.heart.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        self.paint_heart()
        self.heart.setOnClickListener(OnClickListener(lambda v: self.screen.guarded(self.toggle_favorite)))
        head.addView(self.heart, LinearLayout.LayoutParams(_dp(44), _dp(44)))
        # the heart's listener holds this menu: it goes when the menu closes
        heart = self.heart
        drop = Run(None)
        drop.cleanup = lambda: heart.setOnClickListener(None)
        self.player.menu_runs.append(drop)
        return head

    def paint_heart(self):
        favorite = self.row.path is not None and self.plugin.music.is_favorite(self.row.path)
        self.heart.setImageResource(self.icon("media_like_active" if favorite else "media_like"))
        self.heart.setContentDescription(tr("Убрать из любимых") if favorite else tr("В любимые"))
        colors = self.screen.colors
        if colors is not None:
            color = colors.accent if favorite else colors.icon
            if self.row.path is None:
                color = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(colors.icon, 90)
            self.heart.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(color, jclass("android.graphics.PorterDuff$Mode").SRC_IN))

    def toggle_favorite(self):
        if self.row.path is None:
            self.screen.say(tr("В любимые можно добавить только песню с телефона."))
            return
        added = self.plugin.music.toggle_favorite(self.row.path)
        self.paint_heart()
        self.player.update_like()
        self.screen.say(tr("Добавлено в любимые") if added else tr("Убрано из любимых"), "saved_messages" if added else "ic_delete")

    # -- items -----------------------------------------------------------------------------------

    def preview(self):
        from .preview import open_preview
        open_preview(self.player, self.file(), self.row.title, getattr(self.row, "artist", None), self.play_next)

    def identity(self):
        if self.row.path is not None:
            return ("path", self.row.path)
        return self.plugin.song_identity(self.row.message)

    def file(self):
        """The song's file on the phone, also for a chat's song that is already downloaded."""
        if self.row.path is not None:
            return self.row.path
        message = self.row.message
        if message is None:
            return None
        try:
            path = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount).getPathToMessage(message.messageOwner)
            if path is not None and path.exists():
                return str(path.getAbsolutePath())
        except Exception:
            pass
        return None

    def info(self):
        from .song_info import SongInfo
        fallback = {"title": self.row.title, "artist": self.row.artist, "album": self.row.album, "seconds": self.row.seconds}
        SongInfo(self.player, self.file(), self.row.path, fallback).show()

    def edit_tags(self):
        if self.row.path is None:
            self.screen.say(tr("Теги можно записать только в песню с телефона."))
            return
        self.player.edit_tags(self.row.path)

    def remove(self, now=False):
        """now: the screen's rows are needed right after (QueueScreen.remove_chosen)."""
        screen = self.screen
        entry = screen.shown_entry()
        row = self.row
        if entry is None or screen.is_active():
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            playing = controller.getPlayingMessageObject()
            if row.message is None:
                return
            if playing is not None and playing.getId() == row.message.getId() and playing.getDialogId() == row.message.getDialogId():
                self.screen.say(tr("Эта песня играет сейчас. Включите другую, чтобы убрать её."))
                return
            controller.getPlaylist().remove(row.message)
            shuffled = self.plugin.media_fields.get(controller, "shuffledPlaylist")
            if shuffled is not None:
                shuffled.remove(row.message)
            table = self.plugin.media_fields.get(controller, "playlistMap")
            if table is not None:
                table.remove(JInteger(row.message.getId()))
            screen.keep_position()
        elif entry["kind"] == "library":
            entry["paths"] = [p for p in entry["paths"] if p != row.path]
            self.plugin.queues.save()
        else:
            java = entry.get("java")
            if java is not None:
                java.remove(row.message)
        screen.refresh() if now else screen.renew()

    def play_next(self):
        screen = self.screen
        rows = screen.rows
        index = rows.index(self.row)
        current = screen.current_index()
        if current < 0:
            self.screen.say(tr("Сначала включите песню из этой очереди."))
            return
        if index == current:
            return
        target = current + 1 if index > current else current
        if target != index:
            screen.moved(index, target)
            screen.refresh()
        self.screen.say(tr("«%s» заиграет следующей.") % (self.row.title or tr("Песня")), "info")

    def add_to_queue(self, menu, later):
        """Another queue from the library takes the song at its end."""
        if self.row.path is None:
            menu.add(self.icon("msg_list", "msg_add"), tr("Добавить в очередь"), later(
                lambda: self.screen.say(tr("В другую очередь можно добавить только песню с телефона."))))
            return
        store = self.plugin.queues
        others = [e for e in store.entries if e["kind"] == "library" and e["key"] != self.screen.shown_key]
        if not others:
            menu.add(self.icon("msg_list", "msg_add"), tr("Добавить в очередь"), later(
                lambda: self.screen.say(tr("Других очередей из Медиатеки пока нет."))))
            return
        submenu = menu.makeSwipeback()
        submenu.add(self.icon("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
        submenu.addGap()
        for entry in others:
            number = self.screen.number(entry["key"])
            submenu.add(0, "%d. %s" % (number, tr(entry["title"])), later(lambda k=entry["key"]: self.append_to(k)))
        menu.add(self.icon("msg_list", "msg_add"), tr("Добавить в очередь"), later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(self.icon("msg_arrowright"))

    def append_to(self, key):
        store = self.plugin.queues
        entry = store.find(key)
        if entry is None:
            return
        if key == store.active:
            # the queue that plays: the song joins MediaController's own list at the end of the play order
            track = self.plugin.music.by_path.get(self.row.path)
            if track is None:
                return
            message = self.plugin.music.message_for(track)
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            playlist = controller.getPlaylist()
            config = jclass("org.telegram.messenger.SharedConfig")
            if config.playOrderReversed != profile_order(controller):
                playlist.add(message)
            else:
                playlist.add(0, message)
            shuffled = self.plugin.media_fields.get(controller, "shuffledPlaylist")
            if config.shuffleMusic and shuffled is not None and not shuffled.isEmpty():
                shuffled.add(0, message)  # shuffle plays towards index 0 too: the end of what is left
            self.screen.keep_position()
            table = self.plugin.media_fields.get(controller, "playlistMap")
            if table is not None:
                table.put(JInteger(message.getId()), message)
        entry["paths"] = entry["paths"] + [self.row.path]
        store.save()
        self.screen.say(tr("Добавлено в очередь «%s».") % tr(entry["title"]), "info")

    def stop_after(self):
        identity = self.identity()
        if self.plugin.stop_after == identity:
            self.plugin.stop_after = None
            self.screen.say(tr("Музыка продолжит играть после этой песни."))
        else:
            self.plugin.stop_after = identity
            self.screen.say(tr("Музыка остановится после «%s».") % (self.row.title or tr("этой песни")))

    def share(self):
        """The file itself, or (with the module mornye_search) the song's link on a service."""
        extensions = getattr(self.plugin, "extensions", None)
        if not SHARE_LINK or getattr(extensions, "find_song_links", None) is None or not self.row.title:
            self.share_file()
            return
        from .sheets import pick
        options = [(tr("Файл песни"), tr("Сам файл, как он есть на телефоне")),
                   (tr("Ссылка в сервисе"), tr("Найти песню в сервисах и отправить ссылку"))]
        pick(self.screen.context, tr("Поделиться"), options, -1,
             lambda i: self.share_file() if i == 0 else self.share_link(), owner=self.player)

    def similar_item(self, menu, later):
        """Songs like this one from the services (mornye_search's find_related), on a page of their own."""
        extensions = getattr(self.plugin, "extensions", None)
        if getattr(extensions, "find_related", None) is not None and self.row.title:
            menu.add(self.icon("msg_search"), tr("Похожие"), later(self.similar))

    def save_item(self, menu, later):
        """A song heard without saving (mornye_search's listen) can still go to the library."""
        extensions = getattr(self.plugin, "extensions", None)
        if self.row.path and getattr(extensions, "is_listened", None) is not None and extensions.is_listened(self.row.path):
            menu.add(self.icon("msg_download"), tr("Сохранить в медиатеку"), later(self.save_listened))

    def hide_item(self, menu, later):
        """Hide a local library song from library lists without touching the queue, playlists or file (P-19)."""
        path = self.row.path
        if not path:
            return
        extensions = getattr(self.plugin, "extensions", None)
        if getattr(extensions, "is_listened", None) is not None and extensions.is_listened(path):
            return
        hidden = self.plugin.music.is_hidden(path)
        if not hidden and path not in self.plugin.music.by_path:
            return  # a song from a chat, not from the library: nothing to hide it from
        icon = self.icon("msg_archive", "msg_retry") if hidden else self.icon("msg_archive_hide", "msg_archive", "msg_block")
        menu.add(icon, tr("Показать в медиатеке") if hidden else tr("Скрыть песню"), later(self.toggle_hidden))

    def toggle_hidden(self):
        path = self.row.path
        if not path:
            return
        music = self.plugin.music
        if music.is_hidden(path):
            music.unhide([path])
            self.screen.say(tr("Песня возвращена в медиатеку."), "saved_messages")
        else:
            music.hide([{"path": path, "title": self.row.title or "", "artist": self.row.artist or ""}])
            self.screen.say(tr("Песня скрыта. Вернуть можно в Настройках."), "info")

    def save_listened(self):
        extensions = self.plugin.extensions
        path, title = self.row.path, self.row.title or tr("Песня")
        self.screen.say(tr("Сохраняю «%s»…") % title)

        def work():
            try:
                extensions.save_listened(path)
                message = tr("«%s» теперь в медиатеке.") % title
            except Exception as e:
                _log("save listened: %s" % e)
                message = tr("Не получилось сохранить: %s") % e
            run_on_ui_thread(lambda: self.screen.say(message))

        threading.Thread(target=work, name="sculpt-save", daemon=True).start()

    def similar(self):
        track = self.plugin.music.by_path.get(self.row.path) if self.row.path else None
        self.player.show_tab(PANEL_LIBRARY)  # the page opens in the library, as the tag editor does
        self.player.library.similar(self.row.title, self.row.artist or "", getattr(self.row, "album", "") or "",
                                    (track or {}).get("duration") or getattr(self.row, "seconds", 0) or 0)

    def share_link(self):
        extensions = self.plugin.extensions
        title, artist = self.row.title, self.row.artist or ""
        self.screen.say(tr("Ищу песню в сервисах…"))

        def done(found):
            if not found:
                self.screen.say(tr("Ни один сервис не нашёл эту песню."))
                return
            if len(found) == 1:
                self.send_text(found[0][1])
                return
            from .sheets import pick
            pick(self.screen.context, tr("Ссылка в сервисе"), [(name, url) for name, url in found], -1,
                 lambda i: self.send_text(found[i][1]), owner=self.player)

        extensions.work(lambda manager: extensions.find_song_links(title, artist), done, self.screen.say)

    def send_text(self, text):
        context = self.screen.context
        Intent = jclass("android.content.Intent")
        intent = Intent(Intent.ACTION_SEND)
        intent.setType("text/plain")
        intent.putExtra(Intent.EXTRA_TEXT, text)
        chooser = Intent.createChooser(intent, tr("Поделиться песней"))
        chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(chooser)

    def send_to_chat(self):
        from .send_chat import forward_message_to_chat, send_files_to_chat
        if self.row.path is not None:
            send_files_to_chat(self.plugin, [self.row.path], say=self.screen.say)
            return
        if self.row.message is not None:
            forward_message_to_chat(self.plugin, self.row.message, fallback_path=self.file(), say=self.screen.say)
            return
        self.screen.say(tr("Песня ещё не скачана. Включите её, чтобы она загрузилась, и попробуйте снова."))

    def share_file(self):
        path = self.file()
        if path is None:
            self.screen.say(tr("Песня ещё не скачана. Включите её, чтобы она загрузилась, и попробуйте снова."))
            return
        context = self.screen.context
        Intent = jclass("android.content.Intent")
        application = jclass("org.telegram.messenger.ApplicationLoader").getApplicationId()
        uri = jclass("androidx.core.content.FileProvider").getUriForFile(context, application + ".provider", jclass("java.io.File")(path))
        intent = Intent(Intent.ACTION_SEND)
        intent.setType("audio/*")
        intent.putExtra(Intent.EXTRA_STREAM, uri)
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        chooser = Intent.createChooser(intent, tr("Поделиться песней"))
        chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(chooser)

    def delete(self):
        """Android asks the person itself before a file another app owns is deleted; this only starts the ask."""
        if self.row.path is None:
            self.screen.say(tr("Удалить навсегда можно только песню с телефона."))
            return
        activity = jclass("org.telegram.ui.LaunchActivity").instance
        MediaStore = jclass("android.provider.MediaStore")
        resolver = _ctx().getContentResolver()
        external = MediaStore.Audio.Media.getContentUri("external")
        String = jclass("java.lang.String")
        cursor = resolver.query(external, jarray(String)(["_id"]), "_data=?", jarray(String)([self.row.path]), None)
        uri = None
        if cursor is not None:
            try:
                if cursor.moveToFirst():
                    uri = jclass("android.content.ContentUris").withAppendedId(external, cursor.getLong(0))
            finally:
                cursor.close()
        if uri is None or activity is None or jclass("android.os.Build$VERSION").SDK_INT < 30:
            self.screen.say(tr("Android не дал удалить этот файл отсюда."))
            return
        uris = jclass("java.util.ArrayList")()
        uris.add(uri)
        pending = MediaStore.createDeleteRequest(resolver, uris)
        activity.startIntentSenderForResult(pending.getIntentSender(), 7302, None, 0, 0, 0)
        _log("delete asked: %s" % os.path.basename(self.row.path))


class PlayerMenuScreen:
    """What a song's menu needs from the screen it opened on, for the menu opened from the player itself."""

    def __init__(self, player):
        self.player = player
        self.plugin = player.plugin
        self.context = player.context

    @property
    def colors(self):
        return self.plugin.sheet_fields.get(self.player.sheet, "colors")

    def resource(self, name):
        return self.context.getResources().getIdentifier(name, "drawable", self.context.getPackageName())

    def text(self, size, bold=False):
        view = jclass("android.widget.TextView")(self.context)
        view.setTextSize(2, float(size))
        view.setSingleLine(True)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        if bold:
            view.setTypeface(jclass("org.telegram.messenger.AndroidUtilities").bold())
        return view

    def guarded(self, action, *args):
        try:
            action(*args)
        except Exception as e:
            self.plugin.report("song menu", e)

    def say(self, text, animation="info"):
        self.plugin.bulletin(self.player.sheet, animation, text)


class PlayerSongMenu(SongMenu):
    """The ⋯ beside the title: everything here is about this song. The player's own settings are behind the gear."""

    ITEM_OPTIONS = "org.telegram.ui.Components.ItemOptions"
    MESSAGE = "org.telegram.messenger.MessageObject"

    def __init__(self, player, message):
        path = local_path(message)
        track = player.plugin.music.by_path.get(path) if path else None
        title, author = message.getMusicTitle(), message.getMusicAuthor()
        row = SimpleNamespace(title=str(title) if title else "", artist=str(author) if author else "", album=(track or {}).get("album") or "",
                              seconds=int(float(message.getDuration() or 0)), path=path, message=message)
        super().__init__(PlayerMenuScreen(player), row, player.moreButton)

    def popup_item(self, menu, later):
        """The popup player over other apps (P-140), reachable with the mini player off too."""
        popup = self.plugin.popup
        if popup.cover is None:
            menu.add(self.icon("msg_openin", "msg_media"), tr("Попап-плеер"), later(lambda: popup.open(self.player.sheet)))

    def sleep_items(self, menu, later):
        """The sleep timer: one row that opens its card (sleep_ui), titled with what runs now."""
        timer = self.plugin.sleep_timer
        left = timer.minutes_left()
        if left is not None:
            title = tr("Таймер сна: %d мин.") % left
        elif timer.mode == "songs" and timer.songs_left > 1:
            title = tr("Таймер сна: %d %s") % (timer.songs_left, plural(timer.songs_left, tr("песня"), tr("песни"), tr("песен")))
        elif timer.at_song_end() or timer.mode == "songs":
            title = tr("Таймер сна: до конца песни")
        else:
            title = tr("Таймер сна")
        menu.add(self.icon("msg_mute_period", "msg_timer", "msg_clear_recent"), title,
                 later(lambda: (menu.dismiss(), self.sleep_open())))

    def save_lyrics(self):
        from .lyrics_save import open_save
        open_save(self.player, self.row.message, self.row.path)

    def sleep_open(self):
        from .sleep_ui import open_sheet
        open_sheet(self.player, self.screen.say)

    def stock(self, name, menu, message):
        """One of the player's own builders, for what only Telegram knows how to do with a song in a chat."""
        method = self.plugin.sheet_method(name, _java_class(self.ITEM_OPTIONS), _java_class(self.MESSAGE))
        return method.invoke(self.player.sheet, menu, message)

    def chat_items(self, menu, later):
        message = self.row.message
        actions = self.plugin.sheet_actions(self.player.sheet)
        saving = self.stock("buildSaveOptions", menu, message)
        menu.add(self.icon("msg_stories_save", "msg_download"), tr("Сохранить в…"), later(lambda: menu.openSwipeback(saving)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(self.icon("msg_arrowright"))
        self.stock("addForwardAndShare", menu, message)
        menu.add(self.icon("menu_download_round", "msg_download"), tr("Сохранить в музыку"), later(lambda: actions.saveToMusic(message)))
        library = getattr(self.plugin, "tg_library", None)
        if library is not None and not library.has(message):
            menu.add(self.icon("msg_fave", "msg_add"), tr("В медиатеку"), later(lambda: self.screen.say(
                tr("Добавлено в медиатеку.") if self.plugin.playlists.add_telegram(message) else tr("Эта песня уже есть в медиатеке."))))
        sources = getattr(self.plugin, "sources", None)
        ref = {"dialog": int(message.getDialogId()), "id": int(message.getId())}
        if sources is not None and sources.has(ref):
            def skip():
                sources.skip(ref)
                self.screen.say(tr("Эта песня больше не попадёт в подборки. Канал остался источником."))
            menu.add(self.icon("msg_block", "msg_cancel"), tr("Не брать эту песню"), later(skip))
        menu.add(self.icon("msg_message"), tr("Показать в чате"), later(lambda: actions.showInChat(message)))

    def tool_items(self, menu, later):
        """Designs with a short bottom row (Mornye, Apple Music) keep these tools here: style.menu_tools says which."""
        player = self.player
        anchor = self.anchor
        wanted = player.style.menu_tools

        def add():
            # the menu of the add button, from the ⋯ once this menu has gone
            run_on_ui_thread(lambda: player.add_pressed(anchor), 120)

        if "queue" in wanted:
            menu.add(self.icon("player_new_queue", "msg_list"), tr("Очередь"), later(lambda: player.tab_pressed(PANEL_QUEUE)))
        if "add" in wanted:
            menu.add(self.icon("msg_add"), tr("Добавить"), later(add))
        if "speed" in wanted:
            menu.add(self.icon("msg_speed", "msg_settings"), tr("Скорость"), later(player.open_speed_sheet))
        if "equalizer" in wanted:
            menu.add(self.icon("msg_photo_settings", "msg_settings"), tr("Эквалайзер"), later(self.plugin.show_equalizer))

    def show(self):
        menu = self.plugin.sheet_menu(self.player.sheet, self.anchor, True)
        self.menu = menu
        later = self.player.start_menu()
        on_phone = self.row.path is not None
        menu.addView(self.header())
        menu.add(self.icon("msg_info", "menu_info"), tr("Информация о песне"), later(self.info))
        if on_phone:
            menu.add(self.icon("menu_tag_edit", "msg_edit"), tr("Изменить теги"), later(self.edit_tags))
            # saving LyricFy's lyrics into the song: a line under the text itself (BroNik 2026-12-11)
        menu.addGap()
        if on_phone:
            menu.add(self.icon("msg_share"), tr("Поделиться"), later(self.share))
            # DESIGN: icon and menu order for "Отправить в чат…" next to "Поделиться"
            menu.add(self.icon("msg_forward", "msg_share"), tr("Отправить в чат…"), later(self.send_to_chat))
        else:
            self.chat_items(menu, later)
        self.similar_item(menu, later)
        self.save_item(menu, later)
        if getattr(self.player.style, "menu_tools", ()):
            self.tool_items(menu, later)
        # "Stop after this song" lives in the sleep timer here as "Until the song ends" (BroNik 2026-12-15)
        self.sleep_items(menu, later)
        self.popup_item(menu, later)
        if on_phone:
            menu.addGap()
            self.hide_item(menu, later)
            menu.add(self.icon("msg_delete"), tr("Удалить навсегда"), later(self.delete))
        # exteraGram's own menu, with whatever other plugins put there: people will look for its settings
        menu.addGap()
        menu.add(self.icon("msg_settings"), tr("Настройки плеера и плагины"), later(self.player.open_stock_menu))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(self.icon("msg_arrowright"))
        self.player.show_menu(menu)


class MiniSongMenu(PlayerSongMenu):
    """A long press on the mini player: the song's name with the heart, the Queue when the tab bar has none (fold.py),
    to a playlist, the popup player."""

    def __init__(self, player, message):
        super().__init__(player, message)
        self.anchor = player.mini.card

    def show(self):
        menu = self.plugin.sheet_menu(self.player.sheet, self.anchor, True)
        self.menu = menu
        later = self.player.start_menu()
        menu.addView(self.header())
        fold = self.player.fold
        if fold.on and self.player.active_tab != PANEL_QUEUE:
            menu.add(self.icon("player_new_queue", "msg_list"), tr("Очередь"), later(fold.raise_queue))
        self.player.add_playlist_item(menu, self.row.path, self.row.message)
        self.popup_item(menu, later)
        mini = self.player.mini
        closed = Run(None)
        closed.cleanup = lambda: run_on_ui_thread(mini.menu_closed, 60)  # after the menu's own clearing up
        self.player.menu_runs.append(closed)
        self.player.show_menu(menu)
