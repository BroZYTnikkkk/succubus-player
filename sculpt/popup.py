# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The popup player (P-140): a small card over every app, opened by the button on the mini player, like a picture in
picture. While it is on, the mini player and Telegram's bar over the chats are away (minis); an open player stays under
it. A tap on its cover opens the card's menu, "Плеер" in it brings the player back.

The window, its drawing and its touches are sculpt.Popup (own DEX), its menu sculpt.PopupMenu, the lyrics and the queue
in it sculpt.PopupPane. Here: the permission to show over other apps, the settings (LOOKS: "popup_..." keys), the
cover, the song's lyrics and queue when the card asks for them, the buttons' actions and states, the ways in and out."""

import re
import threading
import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import CONFIG, MEDIA_CONTROLLER, PANEL_ACTIVE, _java_class, _log, profile_order, sculpt_method
from .i18n import tr
from .mini_player import SongCover
from .music import local_path

LAUNCH = "org.telegram.ui.LaunchActivity"
SHARED = "org.telegram.messenger.SharedConfig"

# sculpt.Popup's events
(OPEN, ENDED, WANT_LYRICS, WANT_QUEUE, JUMP, FAVORITE, SHUFFLE, REPEAT, SLEEP, SPEED, SETTINGS, STATES,
 ORDER) = range(1, 14)

# the small buttons, in the order of sculpt.Popup.EXTRAS: "popup_buttons" has a bit for each. Labels are tr() keys.
BUTTONS = (("fav", "В любимые"), ("shuffle", "Перемешать"), ("queue", "Очередь"), ("menu", "Меню"), ("repeat", "Повтор"),
           ("lyrics", "Текст"), ("sleep", "Таймер сна"), ("speed", "Скорость"), ("settings", "Настройки"),
           ("close", "Закрыть"), ("back10", "Назад 10 с"), ("next10", "Вперёд 10 с"), ("open", "Плеер"))
# their places, moved by holding them in the popup itself: "popup_row" on the card, "popup_grid" in its menu; the rest
# are put away
ROW_BORN = "fav,shuffle,queue,menu"
GRID_BORN = "open,repeat,lyrics,sleep,speed,settings,close"

# "popup_back": the card's background. Labels are tr() keys; the numbers are sculpt.Backdrop's kinds.
BACK_COLOR, BACK_COVER = 0, 99
BACKS = (("Цвет обложки", BACK_COLOR), ("Сама обложка", BACK_COVER), ("Размытие по Гауссу", 2), ("Яркое размытие (Mornye)", 3), ("Градиент из обложки (Spotify)", 7),
         ("Приглушённый градиент (Mornye)", 8), ("Живой фон (Apple Music)", 9))
# the player's backdrops the card has no picture under itself for, by what is nearest to them
BACK_NEAREST = {1: 2, 4: 2, 5: 2, 6: 3}

# the popup's own look when it does not follow the player ("popup_like")
SEEK_BORN = 1  # a straight line
PLAY_BORN = 2  # a circle
# "popup_rest_seek", the line without focus: one of these or a look of sculpt.SeekLine (0 the straight line)
REST_HAIRLINE, REST_NONE, REST_AS_FOCUS = -1, -2, -3

OWN_LOOK = ("popup_back", "popup_seek", "popup_time_left", "popup_play", "popup_glow", "popup_motion", "popup_align")

# "popup_vis": when the visualizer is seen; "popup_vis_...": its look (sculpt.PopupViz)
VIS_OFF, VIS_ALWAYS, VIS_FOCUS, VIS_REST = range(4)
VIS_SHAPES = ("Столбики", "Волна", "Линия")
VIS_BORN = {"vis_shape": 0, "vis_high": 48, "vis_light": 25, "vis_step": 7, "vis_even": False}
# "popup_skips": the previous and the next button
SKIPS_ALWAYS, SKIPS_NOT_AT_REST, SKIPS_ROOM = range(3)
# "popup_magnet": how the screen's edges draw a thrown card (P-258)
MAGNET_NONE, MAGNET_LIGHT, MAGNET_STRONG = range(3)
# "popup_edge": what is left to see of a card pushed behind the edge (P-259)
EDGE_CARD, EDGE_HANDLE = range(2)

FOCUS_SECONDS = (2, 4, 7, 12, 0)  # 0: until a touch outside
ROWS = (0, 3, 4, 5, 6, 7, 8, 10)  # lines of the lyrics in sight, 0 by the size

ICONS = {"note": ("player_cover_placeholder", "files_music", "msg_played"), "lyrics": ("msg_message", "msg_text_outline"), "queue": ("player_new_queue", "msg_list"),
         "fav": ("media_like", "msg_fave"), "shuffle": ("player_new_shuffle", "msg_shuffle"),
         "sleep": ("msg_mute_period", "msg_timer", "msg_autodelete"), "speed": ("msg_speed", "msg_settings"),
         "menu": ("ic_ab_other", "msg_settings"), "back10": ("msg_go_up", "msg_arrow_back"),
         "next10": ("msg_go_down", "msg_arrowright"), "open": ("msg_openin", "msg_media"),
         "settings": ("msg_settings", "msg_settings_old"), "close": ("msg_cancel", "msg_close")}
LIKED = ("media_like_active", "msg_fave")
REPEATS = (("player_new_repeatall", "msg_repeat"), ("player_new_repeatall", "msg_repeat"),
           ("player_new_repeatone", "msg_repeat1"))


def places(get):
    """The small buttons as they stand: those on the card and those in its menu."""
    known, found = {key for key, _ in BUTTONS}, []
    for setting, born in (("popup_row", ROW_BORN), ("popup_grid", GRID_BORN)):
        keys = [key for key in str(get(setting, born)).split(",") if key in known]
        known.difference_update(keys)
        found.append(keys)
    if "open" in known:
        found[1].insert(0, "open")  # the only way back to the player: never away
    return found


def vis_high(get):
    """The visualizer's height, dp. Before 2026-12-19 it was "popup_vis_tall", a percent of the card."""
    high = get("popup_vis_high", None)
    if high is None:
        old = get("popup_vis_tall", None)
        high = VIS_BORN["vis_high"] if old is None else max(8, int(old) // 4 * 4)
    return int(high)


def follows(get):
    """Whether the card looks like the player: so it is for a new person, and whoever had set up a look of the card's
    own before that became the default keeps it."""
    like = get("popup_like", None)
    if like is not None:
        return bool(like)
    return all(get(key, None) is None for key in OWN_LOOK)


def dim_born(back):
    """A sharp cover under the words needs more shade than a blurred one."""
    return 60 if back == BACK_COVER else 40


class Events(dynamic_proxy(jclass("android.os.Handler$Callback"))):
    """The card's events, passed on while it is there."""

    def __init__(self, popup):
        super().__init__()
        self.popup = popup

    def handleMessage(self, message):
        popup = self.popup
        if popup is not None:
            try:
                popup.event(int(message.what), int(message.arg1))
            except Exception as e:
                popup.plugin.report("popup event", e)
        return True


def _invoke(name, *args):
    method = sculpt_method("sculpt.Popup", name)
    return method.invoke(None, *args) if method is not None else None


def _say(key, words):
    _invoke("say", key, str(words or ""))


def _option(key, value):
    _invoke("option", key, JInteger(int(value)))


def _controller():
    return jclass(MEDIA_CONTROLLER).getInstance()


class Popup(SongCover):
    cover_dp = 240  # the cover in a large card

    def __init__(self, plugin):
        self.plugin = plugin
        self.cover = None  # the BackupImageView in the card, None while there is no card
        self.lyrics_asked = 0  # a newer search for the text retires the older one's answer
        self.cover_wanted = None
        self.events = None  # Java calls it: held while the card is there
        self.icon_ids = {}
        self.asked = False  # the system's page of the permission is open: the card comes when it is given
        self.returning = False  # Telegram is on its way to the front to show the player
        self.to_settings = False  # and the popup's settings in it

    @staticmethod
    def context():
        return jclass("org.telegram.messenger.ApplicationLoader").applicationContext

    def allowed(self):
        return bool(jclass("android.provider.Settings").canDrawOverlays(self.context()))

    # -- in

    def open(self, sheet):
        """The button on the mini player: the card comes out in its place, over the open player."""
        if not self.allowed():
            self.ask(sheet)
            return
        if not self.show():
            self.plugin.bulletin(sheet, "error", tr("Не удалось показать попап-плеер"))

    def ask(self, sheet):
        from .sheets import confirm
        context = sheet.getContext()
        # since Android 11 the system shows the list of all apps, whatever the intent names
        name = str(context.getApplicationInfo().loadLabel(context.getPackageManager()))

        def go():
            uri = jclass("android.net.Uri").parse("package:" + str(context.getPackageName()))
            intent = jclass("android.content.Intent")("android.settings.action.MANAGE_OVERLAY_PERMISSION", uri)
            self.asked = True
            try:
                jclass(LAUNCH).instance.startActivity(intent)
            except Exception as e:
                self.asked = False
                self.plugin.report("popup permission", e)

        confirm(context, tr("Плеер поверх других приложений"),
                tr("Чтобы попап-плеер был виден за пределами Telegram, найдите %s в списке, который "
                   "откроется, и включите. Это нужно один раз.") % name,
                tr("Открыть настройки"), go, owner=self.plugin.player)

    def show(self):
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        show = sculpt_method("sculpt.Popup", "show")
        if message is None or show is None:
            return False
        context = self.context()
        self.cover = jclass("org.telegram.ui.Components.BackupImageView")(context)
        self.events = Events(self)
        self.push_settings()
        self.push_words()
        self.push_states()
        born = self.push_birth()
        if not show.invoke(None, context, self.cover, self.events):
            self.ended()
            return False
        self.song_started()
        if born:  # the card's first frame takes a moment, and the mini player is what it comes out of
            run_on_ui_thread(lambda: self.minis(False) if self.cover is not None else None, 70)
        else:
            self.minis(False)
        return True

    def push_birth(self):
        """Where the mini player stands on the screen: the card comes out of it. 0 wide: there is none in sight."""
        _option("from_w", 0)
        player = self.plugin.player
        mini = player.mini if player is not None else None
        root = mini.root if mini is not None and mini.shown else None
        if root is None or not root.isShown() or root.getWidth() < 1 or self.plugin.power.cut_motion:
            return False
        place = jarray(jint)(2)
        root.getLocationOnScreen(place)
        for key, value in zip("xyhw", (place[0], place[1], root.getHeight(), root.getWidth())):
            _option("from_" + key, value)
        return True

    def install_bar(self):
        """Once, at the plugin's load: the hook that lets Telegram's bar be put away."""
        install = sculpt_method("sculpt.ChatBar", "install")
        if install is None:
            return
        try:
            why = str(install.invoke(None, _java_class("org.telegram.ui.Components.FragmentContextView")))
        except Exception as e:
            why = str(e)
        if why:
            _log("popup: the bar over the chats stays (%s)" % why)
        install = sculpt_method("sculpt.BarSwipes", "install")
        if install is None:
            return
        self.bar_swipes()
        try:
            why = str(install.invoke(None, _java_class("org.telegram.ui.Components.FragmentContextView")))
        except Exception as e:
            why = str(e)
        if why:
            _log("swipes on the bar over the chats: %s" % why)

    def bar_swipes(self):
        """Which swipes Telegram's bar over the chats takes: down opens the player, sideways changes the song."""
        configure = sculpt_method("sculpt.BarSwipes", "configure")
        if configure is not None:
            get = self.plugin.get_setting
            configure.invoke(None, JBoolean(bool(get("bar_open", True))), JBoolean(bool(get("bar_skip", True))))
        self.plugin.morph.install()

    @staticmethod
    def remove_bar():
        remove = sculpt_method("sculpt.BarSwipes", "uninstall")
        if remove is not None:
            remove.invoke(None)
        remove = sculpt_method("sculpt.ChatBar", "uninstall")
        if remove is not None:
            remove.invoke(None)

    def minis(self, shown):
        """The popup stands in for the mini player and for Telegram's bar over the chats (BroNik 2026-12-18)."""
        bar = sculpt_method("sculpt.ChatBar", "show")
        if bar is not None:
            activity = jclass(LAUNCH).instance
            bar.invoke(None, JBoolean(shown), activity.getWindow().getDecorView() if activity is not None else None)
        player = self.plugin.player
        if player is not None and player.mini is not None:
            player.mini.tab_changed(player.active_tab)

    # -- what the card looks like

    def push_settings(self):
        """The settings as the card takes them: its own, or the player's when it follows the player ("popup_like")."""
        from .common import (ONE_UI_LATEST, PLAY_BEATS, PLAY_BY_DESIGN, PLAY_GLOW, PLAY_MOTION, SEEK_BY_DESIGN,
                             SEEK_OLD_ONE_UI, SEEK_ONE_UI)
        from .styles import DESIGN_M3E
        get, power = self.plugin.get_setting, self.plugin.power
        like = follows(get)
        from .styles import BACKDROP_STYLE, design_of, style_of, theme_get
        design = design_of(self.plugin)
        style = style_of(self.plugin, design)
        pget = lambda k, d=None: theme_get(self.plugin, k, d, design=design)

        def own(key, born, players):
            return players if like else get(key, born)

        back = int(get("popup_back", BACK_COLOR))
        if like:
            back = int(pget("backdrop", BACKDROP_STYLE)) or int(style.backdrop or 1)
            back = BACK_NEAREST.get(back, back)
        _option("back", back)
        _option("back_blur", own("popup_blur", 50, pget("blur_strength", 50)))
        _option("back_dim", own("popup_dim", dim_born(back), dim_born(back)))
        _option("back_alpha", get("popup_alpha", 100))
        _option("round", get("popup_round", 0))
        _option("cover_round", get("popup_cover_round", 25))

        seek = int(get("popup_seek", SEEK_BORN))
        if like:
            seek = int(pget("seek_style", SEEK_BY_DESIGN))
            if seek == SEEK_BY_DESIGN:
                seek = style.seek if style.seek is not None else 0
        if seek == 0 or seek in SEEK_OLD_ONE_UI:
            seek = SEEK_ONE_UI  # exteraGram draws its wave in a view of its own: One UI's is the nearest
        _option("seek", max(0, seek - 1))
        rest = int(get("popup_rest_seek", REST_HAIRLINE))
        _option("rest_seek", max(0, seek - 1) if rest == REST_AS_FOCUS else rest)
        _option("rest_moves", not power.cut_motion)
        one_ui = sculpt_method("sculpt.SeekLine", "oneUi")
        if one_ui is not None:
            one_ui.invoke(None, JInteger(int(pget("oneui_wave", ONE_UI_LATEST))))
        beats = sculpt_method("sculpt.SeekLine", "beats")
        if beats is not None:
            beats.invoke(None, JBoolean(bool(pget("seek_beat", True)) and not power.cut_vis and not power.cut_beats))
        _option("time_left", bool(own("popup_time_left", False, pget("time_left", bool(style.time_left)))))

        play = int(get("popup_play", PLAY_BORN))
        if like:
            play = int(pget("play_style", PLAY_BY_DESIGN))
        if play in (0, 1):
            play = 2 if style.round_play else 5 if play == 1 or design == DESIGN_M3E else 10
        _option("play", play)
        moves = bool(own("popup_motion", True, pget("play_motion", True))) and not power.cut_play
        options = (PLAY_MOTION if moves else 0) | (PLAY_BEATS if moves and pget("play_beat", True) and not power.cut_vis
                                                   and not power.cut_beats else 0)
        if own("popup_glow", False, pget("play_glow", False)) and not power.cut_glow:
            options |= PLAY_GLOW
        _option("play_options", options)

        row, grid = places(get)
        _say("row", ",".join(row))
        _say("grid", ",".join(grid))
        _option("rest_pane", bool(get("popup_rest_pane", True)))
        _option("focus_ms", int(get("popup_focus", 4)) * 1000)
        _option("rim", bool(get("popup_rim", True)))
        _option("title_swipe", bool(get("popup_swipe", True)))
        _option("magnet", get("popup_magnet", MAGNET_LIGHT))
        _option("tuck", get("popup_edge", EDGE_CARD))
        _option("vis", 0 if power.cut_vis else int(get("popup_vis", VIS_OFF)))  # a bool in 0.99.0's first builds
        for key, born in VIS_BORN.items():
            _option(key, get("popup_" + key, born))
        _option("vis_high", vis_high(get))
        _option("skips", get("popup_skips", SKIPS_ALWAYS))
        _option("lyric_motion", bool(get("popup_lyric_motion", True)) and not power.cut_motion)
        _option("lyric_rows", get("popup_rows", 0))
        align = pget("lyrics_align", 0)
        if design == DESIGN_M3E:  # its lyrics screen has a choice of its own (lyrics_fx.py)
            from . import m3e
            align = int(int(m3e.get(self.plugin, "m3e_lyrics_align")) == m3e.ALIGN_CENTER)
        _option("lyric_align", own("popup_align", 0, align))

    def settings_changed(self):
        self.bar_swipes()
        if self.cover is None:
            return
        self.push_settings()
        _invoke("restyle")

    def push_words(self):
        for key, words in (("no_lyrics", tr("Текста нет")), ("looking", tr("Ищу текст…")),
                           ("no_queue", tr("Очередь пуста")), ("m_lyrics", tr("Текст")), ("m_queue", tr("Очередь")),
                           ("m_fav", tr("В любимые")), ("m_shuffle", tr("Перемешать")), ("m_sleep", tr("Таймер сна")),
                           ("m_speed", tr("Скорость")), ("m_back10", tr("Назад 10 с")), ("m_next10", tr("Вперёд 10 с")),
                           ("m_open", tr("Плеер")), ("m_settings", tr("Настройки")), ("m_close", tr("Закрыть")),
                           ("m_hint", tr("Удержите значок, чтобы перетащить")), ("m_back", tr("Назад")), ("m_off", tr("Выключить")), ("m_min", tr("мин")),
                           ("m_song_end", tr("Конец песни"))):
            _say(key, words)

    def icon(self, names):
        if names not in self.icon_ids:
            context = self.context()
            found = 0
            for name in names:
                found = context.getResources().getIdentifier(name, "drawable", context.getPackageName())
                if found:
                    break
            self.icon_ids[names] = found
        return self.icon_ids[names]

    def push_states(self):
        """Which buttons are on, and the icons that go with it."""
        config = jclass(SHARED)
        message = _controller().getPlayingMessageObject()
        for key, names in ICONS.items():
            _option("icon_" + key, self.icon(names))
        path = local_path(message)
        music = self.plugin.music
        liked = path is not None and music is not None and bool(music.is_favorite(path))
        _option("on_fav", liked)
        if liked:
            _option("icon_fav", self.icon(LIKED))
        _option("on_shuffle", bool(config.shuffleMusic))
        mode = int(config.repeatMode)
        endless = self.plugin.endless
        on = mode == 0 and endless is not None and bool(endless.on())
        _option("on_repeat", on or mode != 0)
        _option("icon_repeat", self.icon(REPEATS[mode if 0 <= mode < 3 else 0]))
        _say("m_repeat", tr("Без конца") if on else tr("Повтор") if mode == 0 else tr("Повтор всех") if mode == 1
             else tr("Повтор песни"))
        timer = self.plugin.sleep_timer
        _option("on_sleep", bool(timer.running()))
        left = timer.minutes_left() if timer.running() else None
        _say("m_sleep", tr("Таймер сна") if left is None else "%d %s" % (left, tr("мин")))
        speed = round(float(_controller().getPlaybackSpeed(True)) * 100)
        _option("speed", speed)
        _option("on_speed", speed != 100)
        _say("m_speed", tr("Скорость") if speed == 100 else "%gx" % (speed / 100.0))

    def refresh(self):
        self.push_states()
        _invoke("refresh")

    # -- what the card asks for

    def event(self, what, value):
        plugin = self.plugin
        if what == OPEN:
            self.back()
        elif what == ENDED:
            self.ended()
        elif what == WANT_LYRICS:
            self.find_lyrics()
        elif what == WANT_QUEUE:
            self.send_queue()
        elif what == JUMP:
            self.jump(value)
        elif what == SETTINGS:
            self.to_settings = True
            _invoke("hide")
            self.back()
        elif what == FAVORITE:
            path = local_path(_controller().getPlayingMessageObject())
            if path is None:
                self.toast(tr("В любимые можно добавить только песню с телефона."))
            else:
                plugin.music.toggle_favorite(path)
            self.refresh()
        elif what == SHUFFLE:
            on = not bool(jclass(SHARED).shuffleMusic)
            _controller().setPlaybackOrderType(2 if on else 0)
            if on and plugin.smart is not None:
                plugin.smart.arrange()
            self.refresh()
            self.send_queue()
        elif what == REPEAT:
            self.turn_repeat()
            self.refresh()
        elif what == SLEEP:
            if value > 0:
                plugin.sleep_timer.start(value)
            elif value < 0:
                plugin.sleep_timer.until_song_end()
            else:
                plugin.sleep_timer.cancel()
            self.refresh()
        elif what == SPEED:
            self.set_speed(value / 100.0)
            self.refresh()
        elif what == STATES:
            self.refresh()
        elif what == ORDER:
            row, _, grid = str(_invoke("order") or "").partition("|")
            if row or grid:
                plugin.set_setting("popup_row", row)
                plugin.set_setting("popup_grid", grid)

    def toast(self, words):
        """Over any app: Telegram's own bulletins are seen in Telegram only."""
        jclass("android.widget.Toast").makeText(self.context(), str(words), 0).show()

    def turn_repeat(self):
        """off -> endless -> all -> one -> off, as the player's button (Endless.repeat_pressed)."""
        config = jclass(SHARED)
        mode, endless = int(config.repeatMode), self.plugin.endless
        if endless is None:
            config.setRepeatMode((mode + 1) % 3)
            return
        if mode == 0 and not endless.on():
            endless.set_on(True)
            endless.extended_for = None
            endless.song_started()  # the last song may be playing already
            return
        endless.set_on(False)
        config.setRepeatMode((mode + 1) % 3)

    def set_speed(self, speed):
        keeper = self.plugin.speed
        if keeper is None:
            _controller().setPlaybackSpeed(True, float(speed))
            return
        _, link, pitch, own = keeper.effective(_controller().getPlayingMessageObject())
        keeper.set_current(speed, link, pitch, own)

    def queue(self):
        """The list MediaController plays from, and whether it goes towards index 0 (QueueScreen.active_list)."""
        controller, config = _controller(), jclass(SHARED)
        if config.shuffleMusic:
            shuffled = self.plugin.media_fields.get(controller, "shuffledPlaylist")
            if shuffled is not None and not shuffled.isEmpty():
                return shuffled, True
        return controller.getPlaylist(), bool(config.playOrderReversed == profile_order(controller))

    def send_queue(self):
        songs, backwards = self.queue()
        _invoke("queue", songs, JBoolean(backwards))

    def jump(self, index):
        songs = self.queue()[0]
        if songs is None or not 0 <= index < songs.size():
            return
        controller = _controller()
        self.plugin.media_fields.set_int(controller, "currentPlaylistNum", index)  # "next" counts from here
        controller.playMessage(songs.get(index))

    def find_lyrics(self):
        """The playing song's text, taken where the player's lyrics screen takes it and in the same order: the file's
        tags, the client's memory, its search with LyricFy first (lyrics_more.py), which leaves what it finds in that
        memory. So the card and the player always show the same words (BroNik 2026-12-20)."""
        from .lyrics_more import REPOSITORY, TRACK_QUERY, rank
        from .lyrics_next import PLAIN_MARK, _callback, text_of
        message = _controller().getPlayingMessageObject()
        if message is None:
            return
        self.lyrics_asked += 1
        asked = self.lyrics_asked
        song = self.plugin.song_identity(message)

        def current():
            return asked == self.lyrics_asked and self.cover is not None \
                and self.plugin.song_identity(_controller().getPlayingMessageObject()) == song

        def show(lyrics):
            if not current():
                return
            if self.show_live(lyrics):
                _invoke("wordless", JBoolean(False))
            else:
                text = text_of(self.plugin, message, lyrics)
                _invoke("lyrics", text, PLAIN_MARK)
                _invoke("wordless", JBoolean(text is None))  # the card without room for them (P-185)
                if text is not None and rank(lyrics) == 2:
                    self.add_word_times(query, text, current)

        repository = jclass(REPOSITORY)
        query = jclass(TRACK_QUERY).forMessage(message)
        lyrics = repository.fromTags(message)
        if lyrics is None and query is not None:
            upgrade = getattr(self.plugin, "lyrics_upgrade", None)
            if upgrade is not None and upgrade.ready() is not None:
                upgrade.step_aside(query)  # as before the player's loadLyrics: LyricFy looks for each song once
            lyrics = repository.getCached(query)
        if lyrics is not None:
            show(lyrics)
            return
        self.show_live(None)
        if query is None or not bool(jclass(CONFIG).getLyricsOnline()) or repository.isKnownMissing(query):
            show(None)
            return
        began = time.monotonic()

        def done(found, status):
            _log("popup lyrics: %s in %.1f s" % ("found" if found is not None else "none (%d)" % status,
                                                 time.monotonic() - began))
            run_on_ui_thread(lambda: show(found))

        repository.fetch(query, _callback(done))

    def small(self):
        """LyricFy's lines for the card ("lyrics_small", LyricFy 1.9.2 on): drawn by the same code and settings as in
        the player (BroNik 2026-12-19). None: the card draws its own simple ones."""
        if self.plugin.modules is None or self.plugin.power.cut_motion \
                or not self.plugin.get_setting("popup_lyric_motion", True):
            return None
        return self.plugin.modules.get("lyrics_small")

    def show_live(self, lyrics):
        """The client's Lyrics in LyricFy's lines; None puts them away. True: they stand in the card."""
        from .lyrics_more import rank
        host = _invoke("lyricHost")
        small = self.small()
        shown = False
        if host is not None and small is not None:
            try:
                if rank(lyrics):
                    _invoke("live", JBoolean(True))  # first, so that the lines come in softly
                    shown = bool(small.show(host, lyrics))
                else:
                    small.hide(host)
            except Exception as e:
                _log("popup lyrics in LyricFy's lines: %s" % e)
                shown = False
        _invoke("live", JBoolean(shown))
        return shown

    def add_word_times(self, query, shown, current):
        """The card's own simple lines (no LyricFy pane) with the words' times LyricFy has, when its text is the one
        shown: exteraGram 13.1 keeps only the lines' times."""
        from .lyrics_save import exporter
        upgrade = getattr(self.plugin, "lyrics_upgrade", None)
        export = exporter(self.plugin)
        if query is None or export is None or upgrade is None or upgrade.ready() is None:
            return
        title, artist, seconds = str(query.title() or ""), str(query.artist() or ""), int(query.duration())

        def lines(texts):
            plain = (re.sub(r"<[^>]*>|\[[^\]]*\]", "", text) for text in texts)
            return {" ".join(line.casefold().split()) for line in plain if line.strip()}

        have = lines(str(shown.lines.get(i).text or "") for i in range(int(shown.lines.size())))

        def work():
            try:
                text = (export(title, artist, seconds) or {}).get("words")
            except Exception as e:
                _log("popup lyricfy: %s" % e)
                return
            if text and have and len(have & lines(str(text).splitlines())) * 2 >= len(have):
                run_on_ui_thread(lambda: _invoke("marked", text) if current() else None)

        threading.Thread(target=work, name="popup-lyricfy", daemon=True).start()

    def lyrics_changed(self, query):
        """LyricFy has a better text for the playing song than it gave before, or the listener has picked another, and
        the client has forgotten the old one. UI thread."""
        if self.cover is not None:
            self.find_lyrics()

    # -- the song

    def song_started(self):
        if self.cover is None:
            return
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        path = local_path(message)
        music = self.plugin.music
        track = (music.by_path.get(path) if path is not None and music is not None else None) or {}
        _say("title", track.get("title") or message.getMusicTitle())
        _say("artist", track.get("artist") or message.getMusicAuthor())
        self.refresh()
        self.cover.getImageReceiver().clearImage()
        self.cover_wanted = None
        self.bind_song_cover(message)

    def cover_ready(self, path):
        """A cover was read from its file: the card's, if it waits for this one."""
        if self.cover_awaited(path):
            self.bind_song_cover(jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject())

    def no_cover(self):
        _invoke("noCover")

    # -- out

    def ended(self):
        """The card is gone: thrown on the cross, no song any more, or the player is open."""
        self.cover = None
        self.cover_wanted = None
        self.events = None
        small = self.plugin.modules.get("lyrics_small") if self.plugin.modules is not None else None
        if small is not None:
            small.detach(300)  # the card takes them along as it goes
        self.minis(True)

    def hide(self):
        method = sculpt_method("sculpt.Popup", "hide")  # asked even with no cover here: a card must never outlive the plugin
        if method is not None:
            method.invoke(None)
        if self.cover is not None:
            self.ended()

    def back(self):
        """"Плеер" in the menu: Telegram comes to the front and its player opens on the song."""
        self.ended()
        self.returning = True
        if not jclass("org.telegram.messenger.ApplicationLoader").mainInterfacePaused:
            self.return_now()  # Telegram is in front already
            return
        try:
            context = self.context()
            # its window comes up as it was: a new intent would close an open player (seen 2026-12-18)
            tasks = context.getSystemService("activity").getAppTasks() if jclass(LAUNCH).instance is not None else None
            if tasks is not None and tasks.size() > 0:
                tasks.get(0).moveToFront()
                run_on_ui_thread(self.return_now, 900)  # if no onResume comes
                return
            intent = jclass("android.content.Intent")(context, jclass(LAUNCH))
            intent.addFlags(0x10000000)  # FLAG_ACTIVITY_NEW_TASK
            context.startActivity(intent)
        except Exception as e:
            self.plugin.report("popup back", e)
        run_on_ui_thread(self.return_now, 900)

    def return_now(self):
        if self.returning and jclass(LAUNCH).instance is not None:
            self.returning = False
            player = self.plugin.player
            if player is not None:  # it is open under the card: its own tab comes
                player.show_tab(PANEL_ACTIVE)
            else:
                self.plugin.open_from_menu(home=False)
            if self.to_settings:
                self.to_settings = False
                run_on_ui_thread(lambda: self.plugin.open_setting_link("popup.", 8), 500)

    def resumed(self):
        """LaunchActivity.onResume."""
        if self.returning:
            run_on_ui_thread(self.return_now, 60)
        elif self.asked:
            self.asked = False
            if not self.allowed():
                return
            player = self.plugin.player
            if player is not None:
                self.open(player.sheet)
            else:
                self.show()
            _log("popup: allowed over other apps")
