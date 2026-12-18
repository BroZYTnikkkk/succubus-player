# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Settings of the player and of Mornye in one place: the gear in the bottom panel opens them, one list in sections
(0.75.0), each row a screen of its own. Sizes are sliders, like exteraGram's own settings."""

from android_utils import run_on_ui_thread
from java import cast, dynamic_proxy, jboolean, jclass

from .i18n import tr
from .common import CANVAS_CHANGED, CONFIG, PANEL_LIBRARY, PANEL_SETTINGS, PANEL_TABS, SETTINGS_SHEET, SHEET, advanced, fence_scroll_to, fenced_scroll, VIS_COLORS, VIS_STYLES, _dp
from .ext_ui import SECTION_MARK, ExtScreen, tint_switch
from .lyrics_fx import ALIGN_LABELS
from .library_ui import Screen
from .mornye_ui import MornyeView
from . import devmode


SPOTIFY_REPO = "com.exteragram.messenger.player.motion.SpotifyCanvasRepository"
SPOTIFY_AUTH = "com.exteragram.messenger.player.motion.SpotifyAuth"
LYRICS_PROGRESS = (tr("Выключен"), tr("По горизонтали"), tr("По вертикали"))


class SpotifyLogin(dynamic_proxy(jclass(SPOTIFY_AUTH + "$Callback"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onResult(self, ok):
        action, self.action = self.action, None
        if action is not None:
            run_on_ui_thread(lambda: action(bool(ok)))


CANVAS_SOURCES = (
    {"name": "Spotify Canvas", "repository": "SpotifyCanvasRepository", "getter": "getPlayerSpotifyCanvas",
     "setter": "setPlayerSpotifyCanvas", "hint": tr("Короткие видео вместо обложки. Нужен вход в Spotify."),
     "logout": tr("Выйти из Spotify"), "failed": tr("Не получилось войти в Spotify. Попробуй ещё раз.")},
    {"name": tr("Яндекс Музыка Canvas"), "repository": "YandexCanvasRepository", "getter": "getPlayerYandexCanvas",
     "setter": "setPlayerYandexCanvas", "hint": tr("Видео вместо обложки из Яндекс Музыки. Нужен вход в Яндекс."),
     "logout": tr("Выйти из Яндекса"), "failed": tr("Не получилось войти в Яндекс. Попробуй ещё раз.")},
)

_login_proxies = {}


def login_callback(interface, action):
    """An object of interface (onResult(boolean)) that calls action(ok) on the UI thread. The proxy class is made
    on first use: the interface exists only in some clients."""
    proxy = _login_proxies.get(interface)
    if proxy is None:
        class Login(dynamic_proxy(jclass(interface))):
            def __init__(self, act):
                super().__init__()
                self.act = act

            def onResult(self, ok):
                act, self.act = self.act, None
                if act is not None:
                    run_on_ui_thread(lambda: act(bool(ok)))
        proxy = _login_proxies[interface] = Login
    return proxy(action)


def sheet_options(plugin, sheet):
    """(the interface, an object of it): the sheet's own answers to a changed setting (MusicPlayerSheet's anonymous
    PlayerSettingsSheet.Delegate), found by what it implements, since an anonymous class's number can change."""
    Class = jclass("java.lang.Class")
    sheet_class = plugin.sheet_fields.cls
    loader = sheet_class.getClassLoader()
    wanted = Class.forName(SETTINGS_SHEET + "$Delegate", True, loader)
    for number in range(1, 60):
        try:
            found = Class.forName("%s$%d" % (SHEET, number), False, loader)
        except Exception:
            continue
        if wanted.isAssignableFrom(found):
            maker = found.getDeclaredConstructor(sheet_class)
            maker.setAccessible(True)
            return wanted, maker.newInstance(sheet)
    raise RuntimeError("the player's settings delegate is not there")


class SettingsRoot(Screen):
    """The settings tab's first screen: one list in sections, from the look to the player's parts, where it opens,
    modules and services, the preset, and about (updates, authors, developer). The long screens behind each row.
    A long press on a row offers the link to its screen (<screen>.), on a section the link to it (settings.~<name>)."""

    LINK = "settings"
    # the links of the other screens, borrowed: this one is a library Screen
    linked = ExtScreen.linked
    highlight = ExtScreen.highlight
    link_on_hold = ExtScreen.link_on_hold
    link_menu = ExtScreen.link_menu
    copy_link = ExtScreen.copy_link
    share_link = ExtScreen.share_link
    flash = ExtScreen.flash
    say = ExtScreen.say

    def __init__(self, owner):
        super().__init__(owner, tr("Настройки"))
        self.plugin = owner.plugin
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        page.addView(self.header(True))
        self.column = LinearLayout(owner.context)
        self.column.setOrientation(1)
        self.column.setPadding(0, 0, 0, _dp(16))
        self.scroll = fenced_scroll(owner.context, self.column)  # a row rebuilt lays out the page, not the player
        page.addView(self.scroll, Params(-1, 0, 1.0))
        frame = jclass("android.widget.FrameLayout")(owner.context)
        frame.addView(page, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        self.view = frame
        self.updates_row = None
        self.updates_badge = None
        self.jump = None
        self.make_jump(frame)
        self.marks = (len(self.tints), len(self.backs), len(self.lines))
        self.build()
        from . import notices  # a newer player found or looked at: the marks follow
        self.notice_listener = lambda: self.alive_screen() and self.show_counts()
        notices.listeners(self.plugin).append(self.notice_listener)

    def build(self):
        column = self.column
        owner = self.owner
        self.with_search = owner.mornye_search() is not None
        # by what is being looked at: the player itself, its small copies, then how it all plays and runs
        # (BroNik 2026-12-18: the screen mixed the looks, the parts and the battery)
        looks = ((("msg_palette", "msg_theme", "msg_photo_settings"), tr("Дизайн и фон"), owner.open_look, "look."),
                 (("msg_photos", "msg_gallery", "msg_media"), tr("Обложка"), owner.open_cover, "cover."),
                 (("msg_message", "msg_text_outline"), tr("Текст песни"), owner.open_lyrics_settings, "lyrics."),
                 (("su_visualizer", "msg_stats"), tr("Визуализатор"), owner.open_vis, "vis."),
                 (("msg_video", "msg_media"), tr("Видео Canvas"), owner.open_canvas, "canvas."),
                 (("msg_reorder", "msg_list"), tr("Вкладки плеера"), owner.open_dock, "dock."))
        small = ((("msg_media", "msg_photo_settings"), tr("Мини-плеер"), owner.open_mini, "mini."),
                 (("msg_openin", "msg_media"), tr("Попап-плеер"), owner.open_popup, "popup."))
        parts = ((("msg_music", "msg_voice_unmuted", "msg_media"), tr("Звук и переходы"), owner.open_sound, "sound."),
                 (PANEL_TABS[PANEL_LIBRARY][1], tr("Медиатека"), owner.open_library_settings, "library."),
                 (("msg2_battery", "msg_battery", "msg_settings"), tr("Графика и заряд"), owner.open_power, "power."))
        for heading, name, entries, columns in ((tr("Большой плеер"), "looks", looks, 3),
                                                (tr("Маленькие плееры"), "small", small, 2),
                                                (tr("Музыка и система"), "parts", parts, 3)):
            self.section_title(column, heading, name)
            if self.look.settings_tiles:
                self.nav_tiles(column, entries, columns)
            else:
                for icons, title, action, link in entries:
                    self.nav_row(column, icons, title, action, link)
        # the rare things one row deeper (BroNik 2026-12-15: the screen was too long): where the player opens,
        # Mornye's services, the preset and the backup each have a screen of their own
        self.section_title(column, tr("Ещё"), "more")
        self.modules_count = self.nav_row(column, ("msg_plugins", "msg_bots"), tr("Модули"), owner.open_modules,
                                          "module.")
        self.nav_row(column, ("msg_download", "msg2_devices"), tr("Сервисы"), owner.open_services, "services.")
        self.nav_row(column, ("msg_openin", "msg_link", "msg_list"), tr("Где открывать плеер"), owner.open_entries,
                     "entries.")
        self.nav_row(column, ("msg_archive", "msg_copy"), tr("Пресет и резервная копия"), owner.open_preset,
                     "preset.")
        self.section_title(column, tr("О плеере"), "about")
        self.updates_count = self.nav_row(column, ("msg_retry", "msg_download"), tr("Обновления"), owner.open_updates,
                                          "updates.")
        self.updates_row = cast(jclass("android.widget.LinearLayout"), self.updates_count.getParent())
        self.updates_badge = self.make_badge()
        badge_at = jclass("android.widget.LinearLayout$LayoutParams")(-2, _dp(20))
        badge_at.setMarginEnd(_dp(8))
        self.updates_row.addView(self.updates_badge, self.updates_row.indexOfChild(self.updates_count), badge_at)
        self.nav_row(column, ("msg_info", "msg_help"), tr("О плеере и авторах"),
                     lambda *_: self.guarded(owner.open_about_player), "about.")
        self.nav_row(column, ("msg_help", "msg_info"), tr("О Mornye"), owner.open_about, "mornye.")
        self.dev_count = self.nav_row(column, ("msg_bots", "msg_settings"), tr("Для разработчика"), owner.open_dev,
                                      "dev.")
        self.show_counts()

    def refresh(self):
        """Back from a screen: the counts again; the module mornye_search came or went, the list again; the design
        changed on the screen behind, the page as the new design builds it (plates or rows, its header)."""
        from .looks import current as look_now
        owner = self.owner
        if self.look is not look_now() and owner.stack and owner.stack[0] is self:
            fresh = owner.first_screen()
            owner.root.removeView(self.view)
            self.dispose()
            owner.stack[0] = fresh
            owner.place(fresh.view if len(owner.stack) == 1 else owner.stack[-1].view)
            return
        if (self.owner.mornye_search() is not None) != self.with_search:
            self.release_rows()
            self.column.removeAllViews()
            self.build()
        else:
            self.show_counts()

    def release_rows(self):
        for view, listener in getattr(self, "switch_listeners", []):
            view.setOnCheckedChangeListener(None)
            listener.action = None
        self.switch_listeners = []
        tints, backs, lines = self.marks
        del self.tints[tints:]
        del self.backs[backs:]
        del self.lines[lines:]

    def show_counts(self):
        from . import updater
        from .common import VERSION
        host = self.plugin.modules
        count = len(host.installed()) if host is not None else 0
        from . import notices
        fresh = notices.module_count(self.plugin) if self.owner.player.modules_tab() == PANEL_SETTINGS else 0
        self.count(self.modules_count, " · ".join(
            ([str(count)] if count else []) + ([tr("обновлений: %d") % fresh] if fresh else [])))
        self.count(self.updates_count, "%s · %s" % (VERSION, updater.CHANNELS[updater.channel(self.plugin)]))
        self.count(self.dev_count, tr("Вкл.") if devmode.is_on(self.plugin) else "")
        unread = notices.player_count(self.plugin)
        if self.updates_badge is not None:
            self.updates_badge.setVisibility(0 if unread else 8)
        self.place_jump(bool(unread))

    # -- an update not looked at yet: a count on its row and, while the row is off the screen, a way down to it

    def alive_screen(self):
        return self.jump is not None

    def make_badge(self):
        """The count the tab bar shows over a tab (Player.update_badge): a small accent pill with the number."""
        badge = self.label(11, "onAccent", True)
        badge.setText("1")
        badge.setGravity(17)
        badge.setMinWidth(_dp(20))
        badge.setPadding(_dp(6), 0, _dp(6), 0)
        badge.setImportantForAccessibility(2)
        self.back(badge, "accent", _dp(10))
        badge.setVisibility(8)
        return badge

    def make_jump(self, frame):
        """A round button low in the middle with an arrow down and the badge: a tap scrolls to Updates."""
        owner = self.owner
        FrameLayout = jclass("android.widget.FrameLayout")
        FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
        look = self.look
        role = look.nav_plate if look.nav_plate in ("tonal", "card") else "tonal"
        jump = FrameLayout(owner.context)
        circle = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(circle, ("msg_go_down", "msg_arrow_more"))
        circle.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
        circle.setPadding(_dp(12), _dp(12), _dp(12), _dp(12))
        self.back(circle, role, _dp(24))
        self.tint_icon(circle, "onTonal" if role == "tonal" else "icon")
        circle.setElevation(float(_dp(3)))
        at = FrameParams(_dp(48), _dp(48), 81)  # bottom, centered
        jump.addView(circle, at)
        badge = self.make_badge()
        badge.setVisibility(0)
        badge.setElevation(float(_dp(4)))
        jump.addView(badge, FrameParams(-2, _dp(20), 53))  # its top right corner
        jump.setContentDescription(tr("К обновлениям"))
        jump.setAlpha(0.0)
        jump.setScaleX(0.6)
        jump.setScaleY(0.6)
        jump.setVisibility(4)
        self.click(jump, self.jump_down)
        place = FrameParams(_dp(58), _dp(58), 81)
        place.bottomMargin = _dp(16)
        frame.addView(jump, place)
        self.jump = jump

    def place_jump(self, on):
        """sculpt.Fence follows the scroll and shows the button only while the Updates row is off the screen."""
        if self.jump is None or self.updates_row is None:
            return
        from .common import FENCE_TAG, sculpt_method
        method = sculpt_method("sculpt.Fence", "jump") if str(self.scroll.getTag() or "") == FENCE_TAG else None
        if method is not None:
            method.invoke(None, self.scroll, self.updates_row, self.jump, jboolean(bool(on)))

    def jump_down(self):
        fence_scroll_to(self.scroll, self.column.getHeight(), smooth=True)  # Updates is in the last section

    def power_updated(self):
        self.show_counts()

    @staticmethod
    def count(view, text):
        if view is None:
            return
        view.setText(text)
        view.setVisibility(0 if text else 8)

    def section_title(self, container, text, link=None):
        look = self.look
        label = self.heavy_label(look.section_sp, look.section_role, look.section_heavy)
        label.setText(text)
        label.setPadding(_dp(20), _dp(20), _dp(20), _dp(4))
        container.addView(label)
        if link:
            self.linked(label, SECTION_MARK + link)


    def switch_row(self, container, title, hint, value, changed):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), _dp(8), _dp(16), _dp(8))
        texts = jclass("android.widget.LinearLayout")(owner.context)
        texts.setOrientation(1)
        name = self.label(16, "text")
        name.setText(title)
        texts.addView(name)
        if hint:
            note = self.label(13, "textSecondary")
            note.setSingleLine(False)
            note.setText(hint)
            texts.addView(note)
        row.addView(texts, Params(0, -2, 1.0))
        from .ext_ui import make_switch
        switch, listener = make_switch(owner, value, lambda on: self.guarded(changed, bool(on)), title)
        if not hasattr(self, "switch_listeners"):
            self.switch_listeners = []
        self.switch_listeners.append((switch, listener))
        row.addView(switch)
        if self.look.nav_divider:
            self.line_under(row, _dp(20))
        container.addView(row, Params(-1, -2))

    def dispose(self):
        from . import notices
        listener = getattr(self, "notice_listener", None)
        if listener is not None and listener in notices.listeners(self.plugin):
            notices.listeners(self.plugin).remove(listener)
        self.jump = None
        switch = getattr(self, "switch_listener", None)
        if switch is not None:
            switch[0].setOnCheckedChangeListener(None)
            switch[1].action = None
            self.switch_listener = None
        for view, listener in getattr(self, "switch_listeners", []):
            view.setOnCheckedChangeListener(None)
            listener.action = None
        self.switch_listeners = []
        super().dispose()


class UpdatesScreen(ExtScreen):
    """Updates (sculpt/updater.py): check now, the channel, every version, the check on start."""

    LINK = "updates"

    def __init__(self, owner):
        super().__init__(owner, tr("Обновления"))
        self.plugin = owner.plugin
        self.page()
        self.start_body()
        self.show()

    def show(self):
        from . import updater
        from .common import VERSION
        self.clear_body()
        self.note(self.body, tr("Установлена версия %s.") % VERSION, top=4)
        self.item_row(self.body, tr("Проверить обновления"), None, lambda: self.guarded(self.check_updates),
                      icons=("msg_retry", "msg_download"), link="check")
        self.item_row(self.body, tr("Канал обновлений"), updater.CHANNELS[updater.channel(self.plugin)],
                      lambda: self.guarded(self.pick_channel), icons=("msg_channel", "msg_list"), link="update_channel")
        self.item_row(self.body, tr("Все версии"), tr("Список выпусков: поставить любую, в том числе старую."),
                      lambda: self.guarded(self.owner.open_versions), icons=("msg_archive", "msg_list"), link="versions")
        title = tr("Проверять при запуске")
        switch = self.switch(bool(self.plugin.get_setting("update_auto", True)),
                             lambda on: self.plugin.set_setting("update_auto", bool(on)), title)
        self.item_row(self.body, title, tr("Не чаще двух раз в день; о новой версии скажет сообщение внизу экрана."),
                      trailing=switch, link="update_auto")

    def notice(self, text):
        self.say(text, "info")

    def show_channel(self):
        self.show()

    def check_updates(self):
        from . import updater
        updater.check(self.plugin, manual=True)

    def pick_channel(self):
        from . import updater
        offered = updater.channels_offered(self.plugin)
        current = updater.channel(self.plugin)

        def apply(picked):
            self.plugin.set_setting("update_channel", int(picked))
            self.show_channel()
            self.notice(tr("Канал обновлений: %s") % updater.CHANNELS[picked])
            updater.check(self.plugin, manual=True)

        def chosen(which):
            picked = offered[which]
            if picked == updater.DEV and current != updater.DEV:
                self.warn_dev(lambda: self.guarded(apply, picked))
            else:
                apply(picked)

        from .sheets import pick
        pick(self.owner.context, tr("Канал обновлений"),
             [(updater.CHANNELS[c], updater.CHANNEL_HINTS[c]) for c in offered], offered.index(current)
             if current in offered else -1, chosen, owner=self.owner, icons=("msg_download", "msg_retry"),
             text=tr("Откуда плеер берёт новые версии."))

    DEV_WAIT = 10  # seconds the Dev warning stays before its button works: time to read it

    def warn_dev(self, enable):
        """Dev builds are untested: a hard warning, and the way on only after it has been there DEV_WAIT seconds."""
        from .sheets import Sheet
        sheet = Sheet(self.owner.context, self.owner)
        sheet.icon(("msg_warning", "warning", "msg_report"), danger=True)
        sheet.title(tr("Dev-сборки: без гарантий"))
        sheet.text(tr("Прочитай до конца: кнопка заработает через %d секунд.") % self.DEV_WAIT)
        sheet.plate(tr("Dev-сборка — сырой код прямо из репозитория, собранный после каждого изменения. "
                       "Его никто не проверял, даже автор.\n\n"
                       "Автор не гарантирует вообще ничего: плеер может не открыться, падать, ломать вкладки, "
                       "терять настройки, очереди и плейлисты, ронять сам клиент. Сломанная сборка может прийти "
                       "в любой момент, а исправление — неизвестно когда. Жалобы на dev-сборки не принимаются.\n\n"
                       "Назад на стабильную версию плеер сам не откатится: только когда выйдет стабильная новее, "
                       "или переустановкой вручную.\n\n"
                       "Хочешь новое раньше — выбери «Бета». Dev — только для тех, кто тестирует и присылает "
                       "отчёты об ошибках.")
                    + "\n\n" + tr("У dev-сборок нет подписи авторов: их собирает GitHub, а не автор на своём компьютере."))
        sheet.button(tr("Не включать"), None, kind="primary")
        sheet.button(tr("Всё равно включить"), enable, kind="danger", wait=self.DEV_WAIT)
        sheet.show()


class LookScreen(ExtScreen):
    """The player's design and background; the base of the other look screens (cover, visualizer, Canvas) and of the
    lyrics, mini player and tabs screens. Each change shows in the player at once."""

    TITLE = "Дизайн и фон"
    # the settings on this screen, for a link to one of them (SettingsView.open_link: "look.<key>")
    KEYS = ("player_design", "backdrop", "blur_strength", "glow_under_tabs", "seek_style", "oneui_wave", "time_left", "play_style", "play_glow",
            "play_motion", "seek_beat", "play_beat")

    def __init__(self, owner):
        super().__init__(owner, tr(self.TITLE))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    # -- exteraGram's own settings

    def notify(self, event):
        if self.options is None:
            self.options = sheet_options(self.plugin, self.owner.player.sheet)
        wanted, delegate = self.options
        names = (event,) if isinstance(event, str) else event  # a tuple: renamed between client versions, newest first
        for name in names:
            try:
                method = wanted.getMethod(name)
            except Exception:
                continue
            method.invoke(delegate)
            return
        raise RuntimeError("no %s in the player's settings delegate" % "/".join(names))

    def native(self, getter, setter, title, hint, event, rebuild=False):
        """rebuild: other rows depend on it, the screen is built again after the switch's own callback."""
        config = jclass(CONFIG)

        def changed(on):
            getattr(config, setter)(bool(on))
            self.notify(event)
            if rebuild:
                run_on_ui_thread(lambda: self.alive and self.show())

        switch = self.switch(bool(getattr(config, getter)()), changed, title)
        self.item_row(self.body, title, hint, trailing=switch, link=getter[3:])  # getPlayerParticles: PlayerParticles

    def lyrics_progress(self):
        config = jclass(CONFIG)
        value = int(config.getLyricsProgress())
        current = LYRICS_PROGRESS[value] if 0 <= value < len(LYRICS_PROGRESS) else LYRICS_PROGRESS[0]
        row, _, _ = self.item_row(self.body, tr("Прогресс строки"), current, None, link="lyrics_progress")
        row.setBackground(self.owner.selector(0))
        self.click(row, self.progress_menu, row, value)

    def progress_menu(self, row, value):
        owner = self.owner
        menu = owner.make_menu(row, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        for index, label in enumerate(LYRICS_PROGRESS):
            menu.add(check if index == value else 0, label, later(lambda i=index: (menu.dismiss(), self.set_progress(i))))
        owner.player.show_menu(menu)

    def set_progress(self, value):
        jclass(CONFIG).setLyricsProgress(value)
        self.notify("onLyricsProgressChanged")
        self.show()

    def spotify(self):
        """The Canvas video's sources: Spotify, and from exteraGram 13.2 Yandex Music too. 13.2 asks
        CanvasRepository whether Canvas works at all; 13.1 (AyuGram) asked SpotifyCanvasRepository."""
        motion = "com.exteragram.messenger.player.motion."
        try:
            supported = jclass(motion + "CanvasRepository").isSupported()
        except Exception:
            try:
                supported = jclass(SPOTIFY_REPO).isSupported()
            except Exception:
                supported = False
        if not supported:
            return
        self.section(self.body, tr("Источники"))
        for source in CANVAS_SOURCES:
            try:
                repository = jclass(motion + source["repository"])
                getattr(jclass(CONFIG), source["getter"])
            except Exception:
                continue  # this client has no such source
            self.canvas_source(source, repository)

    def canvas_source(self, source, repository):
        config = jclass(CONFIG)
        logged = bool(repository.isLoggedIn())
        name = source["name"]

        def changed(on):
            if on and not repository.isLoggedIn():
                self.canvas_login(source)
                return
            getattr(config, source["setter"])(bool(on))
            self.notify(CANVAS_CHANGED)

        switch = self.switch(bool(getattr(config, source["getter"])()) and logged, changed, name)
        self.item_row(self.body, name, source["hint"], trailing=switch, link=source["getter"][3:])
        if logged:
            self.item_row(self.body, source["logout"], None, lambda: self.canvas_logout(source),
                          link=source["getter"][3:] + "_logout")

    def canvas_login(self, source):
        def answered(ok):
            if not self.alive:
                return
            if ok:
                getattr(jclass(CONFIG), source["setter"])(True)
                self.notify(CANVAS_CHANGED)
            else:
                self.say(source["failed"])
            self.guarded(self.show)

        if source["repository"] == "SpotifyCanvasRepository":
            jclass(SPOTIFY_AUTH).login(self.owner.context, SpotifyLogin(answered))
        else:
            dialog = "com.exteragram.messenger.player.ui.YandexLoginDialog"
            jclass(dialog).show(self.owner.context, None, login_callback(dialog + "$Callback", answered))

    def canvas_logout(self, source):
        from .sheets import confirm
        confirm(self.owner.context, source["logout"] + "?",
                tr("Canvas из этого источника выключится, пока ты не войдёшь снова."), tr("Выйти"),
                lambda: self.guarded(lambda: self.canvas_left(source)), owner=self.owner,
                icons=("msg_leave", "msg_block"), danger=True)

    def canvas_left(self, source):
        jclass("com.exteragram.messenger.player.motion." + source["repository"]).logout()
        getattr(jclass(CONFIG), source["setter"])(False)
        self.notify(CANVAS_CHANGED)
        self.show()

    def show(self):
        from .kit import slider_row, release_sliders
        from .styles import BACKDROP_LABELS, BACKDROP_STYLE, BACKDROPS_FIXED, DESIGN_CHOICES, DESIGN_SCULPT, STYLES, design_of
        release_sliders(self)
        self.clear_body()
        get = self.plugin.get_setting
        self.choice("player_design", tr("Дизайн"), [tr(label) for _, label in DESIGN_CHOICES], DESIGN_SCULPT,
                    values=[value for value, _ in DESIGN_CHOICES], current=design_of(self.plugin))
        self.note(self.body, tr("Дизайн меняет и экраны вкладок: заголовки, строки и обложки, чипы, кнопки, пустые экраны, очередь, "
                                "подписи и отметку на нижней панели. Вкладка перестраивается, когда её открываешь снова."))
        self.section(self.body, tr("Фон"))
        self.choice("backdrop", tr("Фон и размытие"), [tr(label) for label in BACKDROP_LABELS], 0)
        drawn = int(get("backdrop", BACKDROP_STYLE))
        if drawn == BACKDROP_STYLE:
            drawn = STYLES[design_of(self.plugin)].backdrop
        if drawn not in BACKDROPS_FIXED:
            slider_row(self, self.body, tr("Сила размытия"), 0, 100, 10, float(get("blur_strength", 50)),
                       lambda v: "%d%%" % v, lambda v: self.save("blur_strength", int(v)), link="blur_strength")
        self.note(self.body, tr("Стекло (матовое, жидкое и ColorOS) лежит под нижней панелью вкладок, а размытая обложка — "
                     "на фоне всего плеера. Жидкое стекло преломляет фон по краям на Android 13 и новее, "
                     "на старых телефонах оно рисуется как обычное стекло."))
        self.native("getPlayerCoverColors", "setPlayerCoverColors", tr("Цвета обложки в плеере"),
                    tr("Плеер окрашивается в цвета обложки."), "onCoverColorsChanged")
        self.native("getPlayerMiniCoverColors", "setPlayerMiniCoverColors", tr("Цвета обложки над чатами"),
                    tr("Полоска Telegram с песней над чатами окрашивается в цвета обложки."), "onCoverColorsChanged")
        self.native("getPlayerRhythmBackground", "setPlayerRhythmBackground", tr("Фон в такт музыке"),
                    tr("Свечение за обложкой двигается под музыку."), "onRhythmBackgroundChanged", rebuild=True)
        self.native("getPlayerParticles", "setPlayerParticles", tr("Частицы"), tr("Частицы на фоне плеера."),
                    "onRhythmBackgroundChanged", rebuild=True)
        config = jclass(CONFIG)
        if config.getPlayerRhythmBackground() or config.getPlayerParticles():  # else nothing moves under the tabs
            self.toggle("glow_under_tabs", tr("Живое свечение под вкладками"),
                        tr("Фон плеера продолжает двигаться под Медиатекой, Поиском и другими вкладками. "
                        "Выключи, если телефон греется: тогда свечение под вкладками замирает."))
        self.section(self.body, tr("Прогресс"))
        from .common import ONE_UI_LATEST, ONE_UI_WAVES, SEEK_BY_DESIGN, SEEK_OLD_ONE_UI, SEEK_ONE_UI, SEEK_STYLES, SEEK_VALUES
        self.choice("seek_style", tr("Вид полоски"), [tr(label) for label in SEEK_STYLES], SEEK_BY_DESIGN,
                    values=SEEK_VALUES)
        seek = int(get("seek_style", SEEK_BY_DESIGN))
        if seek == SEEK_BY_DESIGN:
            seek = getattr(getattr(self.plugin.player, "style", None), "seek", None)
        if seek == SEEK_ONE_UI or seek in SEEK_OLD_ONE_UI:  # the version only means something for that wave
            self.choice("oneui_wave", tr("Волна One UI какой версии"), list(ONE_UI_WAVES), ONE_UI_LATEST)
        self.note(self.body, tr("По дизайну: в Succubus — комета, в Material 3 Expressive — волна, в остальных — "
                                "ровная линия."))
        self.toggle("time_left", tr("Сколько осталось"),
                    tr("Справа от полоски — время до конца песни вместо её длины. Нажатие на время тоже переключает."),
                    default=bool(getattr(getattr(self.plugin.player, "style", None), "time_left", False)))
        self.section(self.body, tr("Кнопка плея"))
        from .common import PLAY_BY_DESIGN, PLAY_STYLES
        self.choice("play_style", tr("Вид кнопки плея"), [tr(label) for label, _ in PLAY_STYLES], PLAY_BY_DESIGN,
                    values=[value for _, value in PLAY_STYLES])
        self.note(self.body, tr("По дизайну: в Succubus — круг с ореолом, в Material 3 Expressive — капсула exteraGram, "
                                "в Apple Music и Mornye — крупный значок без подложки. «Морф» на паузе квадрат, а играя "
                                "вытягивается в капсулу; «Пульт» собирает перемотку и плей на одной подложке."))
        self.toggle("play_glow", tr("Свечение кнопки"),
                    tr("Кнопка светится своей формой: цветок — цветком, квадрат — квадратом. "
                       "Светится цветом кнопки и ярче на ударах. В Succubus «По дизайну» круглый ореол есть всегда."),
                    default=False)
        self.toggle("play_motion", tr("Анимация кнопки"),
                    tr("Пока играет музыка: «Цветок», «Солнце» и «Клевер» крутятся, по «Орбите» бежит точка, «Стекло» "
                       "переливается, «Неон» мерцает, остальные подпрыгивают на ударах. На паузе всё замирает."))
        self.section(self.body, tr("В такт музыке"))
        self.toggle("seek_beat", tr("Полоска в такт"),
                    tr("«Пульс» подпрыгивает от ударов музыки: тихие чуть дрожат, громкие подбрасывают линию, «Комета» и холмы "
                       "«Волны One UI» вздрагивают. Выключено — спокойная полоска."))
        self.toggle("play_beat", tr("Кнопка плея в такт"),
                    tr("Ореол вокруг кнопки плея дышит под музыку, кнопка подпрыгивает на ударах. Выключено — ровно."))

    def toggle(self, key, title, hint, default=True):
        switch = self.switch(self.plugin.get_setting(key, default), lambda on: self.save(key, on), title)
        row, _, _ = self.item_row(self.body, title, hint, trailing=switch)
        self.linked(row, key)

    def choice(self, key, title, labels, default, values=None, current=None, icons=None, gear=None):
        """A setting picked from a menu. values: what each label saves, when it is not the label's place in the list.
        gear: (description, action) of a gear at the row's end, for a choice that has its own settings (P-112)."""
        values = list(values) if values is not None else list(range(len(labels)))
        value = int(self.plugin.get_setting(key, default)) if current is None else int(current)
        index = values.index(value) if value in values else values.index(default) if default in values else 0
        trailing = None
        if gear is not None:
            trailing = self.icon_button(("msg_settings",), gear[0], gear[1])
            trailing.setLayoutParams(self.owner.params(40, 40))
        row, _, _ = self.item_row(self.body, title, labels[index], None, icons=icons, trailing=trailing)
        row.setBackground(self.owner.selector(0))
        self.click(row, self.menu, row, key, labels, index, values)
        self.linked(row, key)

    LINK = "look"  # the screen's part of a setting's link (SettingsView.open_link)

    def menu(self, row, key, labels, chosen, values=None):
        owner = self.owner
        menu = owner.make_menu(row, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        values = values if values is not None else list(range(len(labels)))
        for index, label in enumerate(labels):
            menu.add(check if index == chosen else 0, label,
                     later(lambda v=values[index]: (menu.dismiss(), self.save(key, v), self.show())))
        owner.player.show_menu(menu)

    def save(self, key, value):
        if key == "automix_mode":
            from .vibes import set_mix_mode
            set_mix_mode(self.plugin, value)
        else:
            self.plugin.set_setting(key, value)
        self.plugin.settings_changed()

    def canvas_alpha(self, value):
        self.plugin.set_setting("canvas_cover_alpha", value)
        self.plugin._canvas_cover_alpha = None
        self.plugin.sync_canvas_alpha()
        player = self.plugin.player
        if player is not None:
            try:
                player.apply_cover_alpha()  # the cover takes it at once
            except Exception as e:
                self.plugin.report("applyTransitions", e)


class CoverScreen(LookScreen):
    """The cover: its corners, what a tap on it does, the quality pill, where pictures come from."""

    TITLE = "Обложка"
    LINK = "cover"
    KEYS = ("cover_tap", "quality_pill", "own_cover_phone", "own_cover_chat", "cover_online", "crop_bars", "cover_radius_all", "cover_radius_dp",
            "PlayerMotionCovers")

    def show(self):
        from .kit import slider_row, release_sliders
        from .common import RADIUS_VALUES
        from .styles import DESIGN_SCULPT, design_of
        from .player_taps import COVER_ACTIONS, COVER_DEFAULT
        release_sliders(self)
        self.clear_body()
        get = self.plugin.get_setting
        radius = get("cover_radius_dp", None)
        if radius is None:
            radius = RADIUS_VALUES[min(3, max(0, int(get("cover_radius", 1))))]
        slider_row(self, self.body, tr("Скругление углов"), 0, 40, 2, float(radius),
                   lambda v: tr("Нет") if v == 0 else "%d dp" % v, lambda v: self.save("cover_radius_dp", int(v)), link="cover_radius_dp")
        if design_of(self.plugin) != DESIGN_SCULPT:
            # the other designs draw their own corners: the slider takes them over only on the person's word
            def every(on):
                self.save("cover_radius_all", bool(on))
                run_on_ui_thread(lambda: self.alive and self.show())
            switch = self.switch(bool(get("cover_radius_all", False)), every, tr("Во всех дизайнах"))
            row, _, _ = self.item_row(self.body, tr("Во всех дизайнах"),
                                      tr("Ползунок меняет углы и в этом дизайне. Выключено: дизайн рисует свои углы."),
                                      trailing=switch)
            self.linked(row, "cover_radius_all")
        self.choice("cover_tap", tr("Нажатие на обложку"), list(COVER_ACTIONS), COVER_DEFAULT)
        self.choice("quality_pill", tr("Качество песни"), [tr("Не показывать"), tr("Под обложкой"), tr("В углу обложки")], 1)
        self.native("getPlayerMotionCovers", "setPlayerMotionCovers", tr("Живые обложки"),
                    tr("Анимированные обложки там, где они есть."), "onMotionCoversChanged")
        self.note(self.body, tr("Предпочитать оригинал: картинка из интернета, непохожая на обложку песни, её не заменит."))
        self.toggle("own_cover_phone", tr("Оригинал у песен с телефона"),
                    tr("Живая обложка показывается, только если это та же картинка."))
        self.toggle("own_cover_chat", tr("Оригинал у песен из Telegram"),
                    tr("То же для медиатеки Telegram и подмешанных песен, и для обычных обложек тоже."))
        self.toggle("cover_online", tr("Искать обложки в интернете"),
                    tr("Песне с телефона без своей картинки обложка находится в iTunes или Deezer. Туда уходят только название и исполнитель."))
        self.toggle("crop_bars", tr("Обрезать полосы по бокам"),
                    tr("Картинка из видео с однотонными полосами по краям показывается без них: только квадрат обложки."))


class VisScreen(LookScreen):
    """The bars around the cover: where they grow, their shape, size and color."""

    TITLE = "Визуализатор"
    LINK = "vis"
    KEYS = ("vis_top", "vis_bottom", "vis_style", "vis_height_dp", "vis_bars", "vis_color_mode")

    def show(self):
        from .kit import slider_row, release_sliders
        from .common import VIS_BARS, VIS_HEIGHT_DP
        release_sliders(self)
        self.clear_body()
        get = self.plugin.get_setting
        self.toggle("vis_top", tr("Над обложкой"), tr("Столбики растут вверх от края обложки."))
        self.toggle("vis_bottom", tr("Под обложкой"), tr("Столбики растут вниз от края обложки."))
        self.choice("vis_style", tr("Форма столбиков"), VIS_STYLES, 0)
        height = get("vis_height_dp", None) or VIS_HEIGHT_DP[min(2, max(0, int(get("vis_height", 1))))]
        slider_row(self, self.body, tr("Высота"), 24, 120, 8, float(height), lambda v: "%d dp" % v,
                   lambda v: self.save("vis_height_dp", int(v)), link="vis_height_dp")
        bars = get("vis_bars", None) or VIS_BARS[min(2, max(0, int(get("vis_density", 1))))]
        slider_row(self, self.body, tr("Количество столбиков"), 16, 96, 8, float(bars), lambda v: "%d" % v,
                   lambda v: self.save("vis_bars", int(v)), link="vis_bars")
        self.choice("vis_color_mode", tr("Цвет"), VIS_COLORS, 0)
        self.note(self.body, tr("Где столбики стоят при открытом тексте — в настройках текста песни, у мини-плеера — "
                                "в настройках мини-плеера."))


class CanvasScreen(LookScreen):
    """Canvas: the short video instead of the cover, where it goes, its blur, and the services it comes from."""

    TITLE = "Видео Canvas"
    LINK = "canvas"
    KEYS = ("canvas_place", "canvas_size", "smart_canvas", "canvas_blur_mode", "canvas_pause", "canvas_grain", "vis_over_canvas",
            "canvas_cover_alpha")

    def show(self):
        from .kit import slider_row, release_sliders
        release_sliders(self)
        self.clear_body()
        get = self.plugin.get_setting
        self.note(self.body, tr("Canvas — короткое видео из Spotify или Яндекс Музыки, которое играет вместо обложки. "
                                "Источники и вход в них — внизу."), top=4)
        self.choice("canvas_place", tr("Где показывать"), [tr("На весь экран"), tr("В обложке")], 0)
        self.choice("canvas_size", tr("Размер видео"), [tr("На весь экран"), tr("Между шапкой и панелью")], 1)
        self.note(self.body, tr("«Между шапкой и панелью»: видео ниже, зато шире виден кадр, а его края плавно уходят в размытие."))
        self.toggle("smart_canvas", tr("Умный Canvas"),
                    tr("Если видео — это та же обложка в движении, оно играет на месте обложки, а фон остаётся обычным. "
                       "Другое видео играет за плеером."))
        old = 2 if get("canvas_blur_always", False) else 0
        if get("canvas_blur_mode", None) is None and old:
            self.plugin.set_setting("canvas_blur_mode", old)
        self.choice("canvas_blur_mode", tr("Размытие видео"),
                    [tr("Только под вкладками"), tr("Только за обложкой"), tr("Везде")], 0)
        self.note(self.body, tr("«Только за обложкой»: видео размыто там, где сквозь него видна обложка, а вокруг остаётся чётким. "
                                "«Везде»: размыт весь экран за плеером."))
        self.toggle("canvas_pause", tr("Пауза видео"),
                    tr("Видео Canvas останавливается вместе с песней и идёт дальше, когда она играет."))
        self.toggle("canvas_grain", tr("Зерно на видео"),
                    tr("Лёгкий шум поверх видео, чтобы растянутое видео не выглядело мылом. Чем ниже его качество, тем зерна больше."),
                    True)
        slider_row(self, self.body, tr("Обложка над видео"), 0, 100, 5, float(get("canvas_cover_alpha", 75)),
                   lambda v: tr("Скрыта") if v == 0 else "%d%%" % v, lambda v: self.canvas_alpha(int(v)), link="canvas_cover_alpha")
        self.toggle("vis_over_canvas", tr("Столбики поверх видео"), tr("Визуализатор виден и когда за обложкой играет видео."))
        self.spotify()


LOOK_SCREENS = (LookScreen, CoverScreen, VisScreen, CanvasScreen)


class LyricsScreen(LookScreen):
    """The lyrics: looking them up, how the line fills, where they stand, where the bars go meanwhile."""

    LINK = "lyrics"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Текст песни"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def show(self):
        self.clear_body()
        self.choice("lyricfy_mode", "LyricFy", (tr("Не использовать"), tr("В плеере"), tr("Свой экран")), 1)
        if self.plugin.modules is None or self.plugin.modules.get("lyrics_source") is None:
            self.note(self.body, tr("Модуль LyricFy не установлен или выключен. Поставить — Настройки → Модули."))
        else:
            self.note(self.body, tr("«В плеере»: когда плеер не нашёл текст по словам, его ищет LyricFy (кэш, .lrc в Избранном, "
                                    "свой поиск), а показывает родной экран. Полноэкранный LyricFy — кнопка в углу экрана текста. "
                                    "«Свой экран»: кнопка текста сразу открывает LyricFy."))
        self.native("getLyricsOnline", "setLyricsOnline", tr("Автоматический поиск текста"),
                    tr("Если в файле нет текста, он ищется сам: сначала в расширениях с текстами, затем на LRCLIB и lrcmux."), "onLyricsOnlineChanged")
        self.lyrics_next_rows()
        self.lyrics_progress()
        self.choice("lyrics_align", tr("Выравнивание текста"), ALIGN_LABELS, 0)
        from .immersive import DELAY, DELAYS, DEFAULT
        self.choice(DELAY, tr("Прятать кнопки над текстом"),
                    [tr("Не прятать")] + [tr("Через %d с") % s for s in DELAYS[1:]], DEFAULT, values=DELAYS)
        self.choice("lyrics_vis", tr("Визуализатор при тексте"), (tr("Над названием"), tr("Сверху")), 0)
        host = self.plugin.modules
        page = host.get("lyrics_settings") if host is not None else None
        module_id = host.provided.get("lyrics_settings", (None, None))[0] if host is not None else None
        if module_id is not None and host.settings_page(module_id) is not None:
            # the module has its own screen now (Settings -> Модули -> it): one row leads there
            name = (host.manifest(module_id) or {}).get("name") or module_id
            self.item_row(self.body, tr("Настройки %s") % name, tr("Эффекты, поиск, жесты и остальное — на экране модуля."),
                          lambda: self.open_module(module_id), icons=("msg_settings",), link="module")
        elif page is not None:
            try:
                page(ModulePage(self))
            except Exception as e:
                self.plugin.report("lyrics_settings", e)


    def lyrics_next_rows(self):
        """The next song's text looked up ahead, and the endless text built on it (lyrics_next.py; the endless text
        only in developer mode for now)."""
        from .lyrics_next import AHEAD_KEY, ENDLESS_KEY, ENDLESS_DEFAULT

        def ahead(on):
            self.plugin.set_setting(AHEAD_KEY, bool(on))
            self.show()  # the endless text's row follows it

        on = bool(self.plugin.get_setting(AHEAD_KEY, True))
        title = tr("Искать текст следующей песни заранее")
        switch = self.switch(on, ahead, title)
        row, _, _ = self.item_row(self.body, title, tr("Пока играет песня, текст следующей ищется в фоне: на смене он есть сразу. "
                                                      "Нужно для бесконечного текста."), trailing=switch)
        self.linked(row, AHEAD_KEY)
        if not devmode.is_on(self.plugin):
            return
        self.choice(ENDLESS_KEY, tr("Бесконечный текст"),
                    (tr("Выключен"), tr("Только с AutoMix"), tr("С AutoMix и кроссфейдом"), tr("Всегда")), ENDLESS_DEFAULT)
        self.note(self.body, tr("Текст следующей песни идёт под текстом этой, после строки с её названием, одной лентой. "
                                "Во время перехода горят строки обеих песен. Работает, когда текст ищется заранее.")
                  if on else tr("Бесконечному тексту нужен поиск текста заранее: включи его выше."))

    def open_module(self, module_id):
        from .modules_ui import ModuleScreen
        self.owner.push(ModuleScreen(self.owner, module_id, None))


class ModulePage:
    """What a module's settings get to build rows with (modules: api.provide("lyrics_settings", fn(page))). Every
    change calls the module's function; page.refresh() builds the whole screen again."""

    def __init__(self, screen):
        self.screen = screen
        from . import devmode
        self.dev = devmode.is_on(screen.plugin)  # developer mode: a module may show more (0.74.5)

    def section(self, title):
        self.screen.section(self.screen.body, title)

    def note(self, text):
        self.screen.note(self.screen.body, text)

    def toggle(self, title, hint, value, changed):
        switch = self.screen.switch(bool(value), changed, title)
        self.screen.item_row(self.screen.body, title, hint, trailing=switch)

    def choice(self, title, labels, index, changed):
        """A row with the current label; a tap opens the list. changed(i), then the screen is built again."""
        index = int(index)
        current = labels[index] if 0 <= index < len(labels) else ""
        row, _, _ = self.screen.item_row(self.screen.body, title, current, None)
        row.setBackground(self.screen.owner.selector(0))
        self.screen.click(row, self._menu, row, labels, index, changed)

    def _menu(self, row, labels, index, changed):
        owner = self.screen.owner
        menu = owner.make_menu(row, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        for i, label in enumerate(labels):
            menu.add(check if i == index else 0, label, later(lambda i=i: (menu.dismiss(), changed(i), self.refresh())))
        owner.player.show_menu(menu)

    def action(self, title, hint, run, icons=None):
        """A row that does something when tapped: run(). icons: drawable names, the first the client has is shown."""
        row, _, _ = self.screen.item_row(self.screen.body, title, hint, None, icons=icons)
        row.setBackground(self.screen.owner.selector(0))
        self.screen.click(row, run)

    def ask_text(self, title, value, done, hint="", text=None, steps=None):
        """A line to type on a card: done(text), then the screen is built again (0.74.5). text: a note under the title;
        steps: (label, change) buttons under the line, see sheets.ask_text (0.76.9)."""
        from .sheets import ask_text
        owner = self.screen.owner
        ask_text(owner.context, title, value, tr("Сохранить"), lambda typed: (done(typed), self.refresh()),
                 owner=owner, hint=hint, text=text, steps=steps)

    def toast(self, text):
        self.screen.plugin.bulletin(self.screen.owner.player.sheet, "info", text)

    def refresh(self):
        self.screen.show()


class SoundScreen(LookScreen):
    """How songs follow each other: the crossfade before a song ends and the short fade when switching songs."""

    LINK = "sound"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Звук и переходы"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def passport_rows(self):
        """Song passports (P-119): the library listened to on the charger, and how far it got."""
        from .passport import SETTING_KEY
        passports = getattr(self.plugin, "passports", None)
        self.section(self.body, tr("Анализ песен"))
        self.toggle(SETTING_KEY, tr("Слушать медиатеку на зарядке"),
                    tr("Плеер один раз слушает каждую песню: темп, громкость, энергия — для AutoMix и бесконечного "
                       "плейлиста. Только на зарядке от 40 % и если телефон не горячий."),
                    default=True)
        if passports is None:
            return
        done, total = passports.counts()
        why = {"charger": tr("ждёт зарядки"), "saver": tr("включена экономия батареи"), "hot": tr("телефон горячий"),
               "low": tr("заряд ниже 40 %"), "falls": tr("заряд падал, пауза")}
        if total and done >= total:
            state = tr("вся медиатека посчитана")
        elif passports.state in ("library", "song"):
            state = tr("считает")
        elif passports.state == "rest":
            state = tr("отдыхает между песнями")
        else:
            state = why.get(passports.guard.why, tr("ждёт"))
        self.note(self.body, tr("Посчитано %d из %d, %s. Если заряд начал падать — пауза на полчаса. Играющая и "
                                "следующая песня считаются и без зарядки.") % (done, total, state))

    def show(self):
        from .common import advanced
        from .transitions import LENGTH_AUTO, LENGTH_OWN, LENGTH_SECONDS, MIX_AUTOMIX, OWN_DEFAULT, MIX_OFF, SECONDS, SECONDS_DEFAULT, SKIP_SECONDS, SKIP_DEFAULT, PAUSE_SECONDS, PAUSE_DEFAULT
        self.clear_body()
        self.section(self.body, tr("Переходы между песнями"))
        from . import vibes
        self.choice("mix_mode", tr("Переход"), [tr("Без перехода"), tr("Кроссфейд"), tr("AutoMix")], MIX_OFF)
        mode = int(self.plugin.get_setting("mix_mode", MIX_OFF))
        vibe = vibes.mix_mode(self.plugin)
        if mode != MIX_OFF and mode != MIX_AUTOMIX:
            self.choice("mix_seconds", tr("Длина перехода"), [tr("%d с") % s for s in SECONDS], SECONDS_DEFAULT)
        if mode == MIX_AUTOMIX:
            labels = vibes.mix_names()
            self.choice(vibes.MIX_KEY, tr("Режим AutoMix"), [labels[m] for m in vibes.MIX_ORDER], vibes.AUTO,
                        values=vibes.MIX_ORDER)
            self.note(self.body, vibes.mix_descriptions()[vibe] + " " + tr(
                "Переключать можно и в плеере: кнопка «Звук»."))
            if vibe == vibes.OWN:
                self.choice("automix_length", tr("Длина перехода"), [tr("Авто"), tr("Своё")], LENGTH_AUTO,
                            values=(LENGTH_AUTO, LENGTH_OWN))
                if int(self.plugin.get_setting("automix_length", 0)) == LENGTH_OWN:
                    self.choice("automix_own", tr("Сколько"), [tr("%d с") % s for s in LENGTH_SECONDS], OWN_DEFAULT,
                                values=LENGTH_SECONDS)
                self.choice("automix_effect", tr("Уходящая песня"),
                            [tr("Авто"), tr("Приглушается"), tr("С эхом")], 0)
                self.choice("automix_strict", tr("Сводить по такту"),
                            [tr("Только уверенно"), tr("Чаще"), tr("Почти всегда")], 0)
            self.choice("automix_skip", tr("Вступление и концовка"),
                        [tr("Целиком"), tr("Где звучит хорошо"), tr("Смело")], 0)
            self.note(self.body, tr("AutoMix слушает конец песни и начало следующей и сводит их по такту, как диджей: "
                                    "следующая начинается с первой доли и сначала чуть подстраивает темп. Если такт не "
                                    "найден или темпы слишком разные, будет плавный кроссфейд. Длинный переход меняет "
                                    "песню на экране в своей середине."))
            self.note(self.body, tr("«Целиком» — песни звучат до конца и с самого начала. «Где звучит хорошо» — тихое "
                                    "вступление или затухание в конце пропускается, если оно не длиннее 16 с. «Смело» — "
                                    "до 30 с. Посчитанные песни (Анализ песен ниже) AutoMix ещё и сводит на границе "
                                    "фразы, выравнивает их громкость и выбирает вид перехода по их энергии."))
        elif mode != MIX_OFF:
            self.note(self.body, tr("Конец песни плавно затихает, а следующая в это время уже звучит. Песня из чата, "
                                    "которая ещё не скачана, начинается как обычно."))
        self.choice("skip_fade", tr("Плавно при переключении"),
                    [tr("Выключен") if s == 0 else (tr("%s с") % ("%g" % s).replace(".", ",")) for s in SKIP_SECONDS],
                    SKIP_DEFAULT)
        self.note(self.body, tr("Когда ты сам переключаешь песню, прошлая затихает за это время, а новая нарастает."))
        self.choice("pause_fade", tr("Плавно при паузе и запуске"),
                    [tr("Выключен") if s == 0 else (tr("%s с") % ("%g" % s).replace(".", ",")) for s in PAUSE_SECONDS],
                    PAUSE_DEFAULT)
        self.note(self.body, tr("Музыка затихает за это время, когда ставишь паузу, и нарастает, когда включаешь снова."))
        if devmode.is_on(self.plugin) and getattr(self.plugin, "transitions", None) is not None:
            self.item_row(self.body, tr("Скопировать отчёт о переходах"), tr("Последние 20 переходов: что было "
                          "задумано и как вышло."), lambda: self.guarded(self.copy_mix_report), link="mix_report")
        self.passport_rows()
        # DESIGN: decide whether music-return and endless-queue settings stay in SoundScreen or move to a dedicated Queue screen
        self.section(self.body, tr("Возврат музыки"))
        from .queues import GUARD_KEY, GUARD_SECONDS_KEY, GUARD_SECONDS_VALUES, GUEST_SECONDS
        from .resume import (BAR_KEY as RESUME_BAR_KEY, CROSS_KEY as RESUME_CROSS_KEY,
                             POSITION_KEY as RESUME_POS_KEY, SETTING_KEY as RESUME_KEY, VOICE_KEY)
        self.toggle(RESUME_KEY, tr("После перезапуска Telegram"),
                    tr("Очередь и песня сохраняются и возвращаются на паузе."),
                    default=True)
        if bool(self.plugin.get_setting(RESUME_KEY, True)):
            # DESIGN: visual indentation or grouping for dependent sub-rows (bar under restart, listen time under guard)
            self.toggle(RESUME_BAR_KEY, tr("Плашка сразу после перезапуска"),
                        tr("Выключено — песня вернётся, когда откроешь плеер."),
                        default=False)
        self.toggle(RESUME_CROSS_KEY, tr("После крестика на плашке"),
                    tr("Открыл плеер после крестика — песня на месте, на паузе."),
                    default=True)
        self.toggle(RESUME_POS_KEY, tr("Помнить место в песне"),
                    tr("Выключено — песня начинается сначала."),
                    default=True)
        self.toggle(GUARD_KEY, tr("Песни из чатов не забивают очереди"),
                    tr("Песни из чата становятся очередью, только если одну из них слушали долго или дослушали до конца. Иначе после них возвращается твоя очередь."),
                    default=True)
        if bool(self.plugin.get_setting(GUARD_KEY, True)):
            self.choice(GUARD_SECONDS_KEY, tr("Сколько слушать одну песню"),
                        [tr("%d с") % s if s < 60 else tr("%d мин") % (s // 60) for s in GUARD_SECONDS_VALUES],
                        int(GUEST_SECONDS), values=GUARD_SECONDS_VALUES)
        self.toggle(VOICE_KEY, tr("Музыка дальше после голосовых"),
                    tr("После голосового или кружка музыка играет дальше, если играла до них."),
                    default=True)
        self.section(self.body, tr("Когда очередь кончилась"))
        from .new_round import SETTING_KEY as RESHUFFLE_KEY
        self.toggle(RESHUFFLE_KEY, tr("Перемешать заново"),
                    tr("Если включено перемешивание, следующий круг очереди идёт в новом порядке. Без повтора музыка "
                       "остановится, а новый порядок начнётся, когда нажмёшь «играть»."), default=True)
        labels = vibes.endless_names()
        self.choice(vibes.ENDLESS_KEY, tr("Бесконечный плейлист"), [labels[m] for m in vibes.ENDLESS_ORDER],
                    vibes.E_AUTO, values=vibes.ENDLESS_ORDER)
        self.note(self.body, vibes.endless_descriptions()[vibes.endless_mode(self.plugin)] + " " + tr(
            "Включается кнопкой повтора в плеере: выключено → ∞ → повтор очереди → повтор песни; долгое нажатие — "
            "режимы. С ∞, когда начинается последняя песня очереди, в конец сами добавляются 5 песен с телефона; "
            "недавно слышанные не берутся, часто игравшие идут реже. В очереди они помечены ∞.")
                  + (vibes.analysed_note(self.plugin) if vibes.endless_mode(self.plugin) in (vibes.E_CALM, vibes.E_ENERGETIC)
                     else ""))

    def copy_mix_report(self):
        text = self.plugin.transitions.report_text()
        jclass("org.telegram.messenger.AndroidUtilities").addToClipboard(text)
        self.say(tr("Отчёт скопирован."))

    def save(self, key, value):
        LookScreen.save(self, key, value)
        from .queues import GUARD_KEY
        from .resume import SETTING_KEY as RESUME_KEY
        if key in (RESUME_KEY, GUARD_KEY):
            run_on_ui_thread(lambda: self.alive and self.show())  # rebuild outside the switch callback so dependent rows appear or hide


class MiniScreen(LookScreen):
    """The mini player over the other tabs: on or off, its buttons, and its visualizer."""

    LINK = "mini"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Мини-плеер"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def show(self):
        from .mini_player import VIZ_LABELS, VIZ_HEIGHT_LABELS, VIZ_BACK, VIZ_COLOR_LABELS, VIZ_COVER, skips
        self.clear_body()
        title = tr("Мини-плеер")
        from .common import no_player_tab
        folds = no_player_tab(self.plugin)
        switch = self.switch(folds or bool(self.plugin.get_setting("mini_player", True)), self.mini_changed, title)
        if folds:
            hint = tr("Включён всегда, пока работает режим без кнопки плеера: через него плеер открывается на весь экран.")
        else:
            hint = tr("Карточка над нижней панелью во вкладках. Нажатие или свайп вверх открывает плеер, "
                      "свайп вбок переключает песню, долгое нажатие — меню песни.")
        self.item_row(self.body, title, hint, trailing=switch, link="mini_player")
        self.toggle("mini_skips", tr("Кнопки «назад» и «вперёд»"),
                    tr("Без них у названия больше места, а песни листаются свайпом вбок."), skips(self.plugin.get_setting))
        self.choice("mini_viz", tr("Визуализатор"), VIZ_LABELS, VIZ_BACK)
        if int(self.plugin.get_setting("mini_viz", VIZ_BACK)) != 0:
            self.choice("mini_viz_height", tr("Высота визуализатора"), VIZ_HEIGHT_LABELS, 1)
            self.choice("mini_viz_color", tr("Цвет визуализатора"), VIZ_COLOR_LABELS, VIZ_COVER)
        self.section(self.body, tr("Полоска Telegram над чатами"))
        self.toggle("bar_open", tr("Свайп вниз открывает плеер"), tr("Свайп вверх по-прежнему закрывает полоску."))
        self.toggle("bar_skip", tr("Свайп вбок переключает песню"), tr("Влево — следующая, вправо — предыдущая."))

    def mini_changed(self, on):
        from .common import no_player_tab
        if no_player_tab(self.plugin):
            if not on:
                self.plugin.bulletin(self.owner.player.sheet, "info", tr(
                    "Мини-плеер нужен режиму без кнопки плеера. Режим выключается в настройке «Вкладки плеера»."))
                run_on_ui_thread(lambda: self.alive and self.show())  # the switch goes back
            return
        self.plugin.set_setting("mini_player", bool(on))
        player = self.owner.player
        if player.mini is not None:
            player.mini.tab_changed(player.active_tab)
        player.layout.requestLayout()

    def save(self, key, value):
        self.plugin.set_setting(key, value)
        mini = self.owner.player.mini
        if mini is not None:
            mini.viz_changed()


class PopupScreen(LookScreen):
    """The popup player over every app (P-140): whose look it has, focus, lyrics, the card's shape. Its own look and
    its small buttons each have a screen of their own (PopupLookScreen, PopupButtonsScreen)."""

    LINK = "popup"
    TITLE = "Попап-плеер"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr(self.TITLE))
        self.plugin = owner.plugin
        self.options = None
        self.sliders = []
        self.page()
        self.start_body()
        self.show()

    def refresh(self):
        self.show()  # back from the own look or the buttons: whose look it is and the counts again

    def slide(self, key, title, low, high, step, born, label=lambda v: "%d%%" % v):
        from .kit import slider_row
        slider_row(self, self.body, title, low, high, step, float(self.plugin.get_setting(key, born)), label,
                   lambda v: self.save(key, int(v)), link=key)

    def show(self):
        from .kit import release_sliders
        from .popup import FOCUS_SECONDS, ROWS, follows, places
        release_sliders(self)
        self.clear_body()
        self.note(self.body, tr("Открывается кнопкой на мини-плеере. Размер меняется за углы, в фокусе и без него отдельно, и "
                                "вид меняется вместе с ним. Нажатие на обложку открывает меню; значки в нём и на "
                                "карточке переставляются: удержите и перетащите. Нажатие на пустое место включает и "
                                "убирает фокус."))
        self.choice("popup_like", tr("Оформление"), [tr("Как в плеере"), tr("Своё оформление")], 1, values=[1, 0],
                    current=int(follows(self.plugin.get_setting)),
                    gear=(tr("Своё оформление"), self.owner.open_popup_look))
        row, grid = places(self.plugin.get_setting)
        self.item_row(self.body, tr("Маленькие кнопки"), tr("На карточке: %d, в меню: %d") % (len(row), len(grid)),
                      action=self.owner.open_popup_buttons, link="buttons")
        self.section(self.body, tr("Фокус"))
        self.choice("popup_focus", tr("Сколько держится фокус"),
                    [tr("Пока не нажмёшь мимо") if s == 0 else tr("%d с") % s for s in FOCUS_SECONDS], 4,
                    values=FOCUS_SECONDS)
        self.rest_seek()
        self.toggle("popup_swipe", tr("Свайп по названию"), tr("Влево — следующая песня, вправо — предыдущая."))
        self.section(self.body, tr("Текст и очередь"))
        self.toggle("popup_rest_pane", tr("Видны и без фокуса"),
                    tr("Когда карточка достаточно высокая, текст или очередь остаются на ней в покое."))
        self.choice("popup_rows", tr("Строк текста"), [tr("По размеру карточки") if n == 0 else str(n) for n in ROWS], 0,
                    values=ROWS)
        self.toggle("popup_lyric_motion", tr("Анимация текста"),
                    tr("Слова загораются вместе с пением, строки подъезжают плавно."))
        self.section(self.body, tr("Карточка"))
        self.slide("popup_alpha", tr("Непрозрачность фона"), 20, 100, 5, 100)
        self.toggle("popup_rim", tr("Светлый край"), tr("Карточка кажется закруглённой к краям."))
        self.toggle("popup_vis", tr("Визуализатор"), tr("Столбики под музыку у нижнего края. Тратит больше заряда."),
                    default=False)
        self.slide("popup_round", tr("Скругление карточки"), 0, 40, 2, 0, lambda v: tr("Авто") if v == 0 else "%d dp" % v)
        self.slide("popup_cover_round", tr("Скругление обложки"), 0, 50, 5, 25)

    def rest_seek(self):
        """The seek bar of the card at rest; its numbers are sculpt.SeekLine's, one less than "popup_seek"."""
        from .common import SEEK_STYLES
        from .popup import REST_AS_FOCUS, REST_HAIRLINE, REST_NONE
        looks = [("Линия по краю", REST_HAIRLINE), ("Как в фокусе", REST_AS_FOCUS)]
        looks += [(label, value) for value, label in enumerate(SEEK_STYLES[2:])] + [("Без полоски", REST_NONE)]
        self.choice("popup_rest_seek", tr("Полоска без фокуса"), [tr(label) for label, _ in looks], REST_HAIRLINE,
                    values=[value for _, value in looks])

    def save(self, key, value):
        self.plugin.set_setting(key, value)
        self.plugin.popup.settings_changed()
        if key == "popup_like" and not value:
            run_on_ui_thread(lambda: self.alive and self.owner.open_popup_look(), 250)  # after the menu closed


class PopupLookScreen(PopupScreen):
    """The popup's own look, behind the gear of "Оформление". While the card follows the player, the first change
    here makes the look its own."""

    LINK = "popup_look"
    TITLE = "Своё оформление"
    KEYS = ("popup_back", "popup_blur", "popup_dim", "popup_seek", "popup_time_left", "popup_play", "popup_glow",
            "popup_motion", "popup_align")

    def show(self):
        from .common import PLAY_STYLES, SEEK_STYLES
        from .kit import release_sliders
        from .lyrics_fx import ALIGN_LABELS
        from .popup import BACK_COLOR, BACK_COVER, BACKS, PLAY_BORN, SEEK_BORN, dim_born, follows
        from .styles import BACKDROPS_FIXED
        release_sliders(self)
        self.clear_body()
        if follows(self.plugin.get_setting):
            self.note(self.body, tr("Сейчас попап выглядит как плеер. Измени здесь что угодно, и включится своё "
                                    "оформление."), top=4)
        self.section(self.body, tr("Фон"))
        self.choice("popup_back", tr("Фон карточки"), [tr(label) for label, _ in BACKS], BACK_COLOR,
                    values=[value for _, value in BACKS])
        back = int(self.plugin.get_setting("popup_back", BACK_COLOR))
        if back not in (BACK_COLOR, BACK_COVER) + BACKDROPS_FIXED:
            self.slide("popup_blur", tr("Сила размытия"), 0, 100, 10, 50)
        if back != BACK_COLOR:
            self.slide("popup_dim", tr("Затемнение"), 0, 90, 10, dim_born(back))
        self.section(self.body, tr("Прогресс"))
        self.choice("popup_seek", tr("Вид полоски"), [tr(label) for label in SEEK_STYLES[2:]], SEEK_BORN,
                    values=range(1, len(SEEK_STYLES) - 1))
        self.toggle("popup_time_left", tr("Сколько осталось"), tr("Справа от полоски — время до конца песни вместо её длины."),
                    default=False)
        self.section(self.body, tr("Кнопка плея"))
        looks = [(label, value) for label, value in PLAY_STYLES if value > 1]
        self.choice("popup_play", tr("Вид кнопки плея"), [tr(label) for label, _ in looks], PLAY_BORN,
                    values=[value for _, value in looks])
        self.toggle("popup_glow", tr("Свечение кнопки"), tr("Мягкий ореол в цвет обложки."), default=False)
        self.toggle("popup_motion", tr("Анимация кнопки"), tr("Только в фокусе: в покое карточка не тратит заряд."))
        self.section(self.body, tr("Текст и очередь"))
        self.choice("popup_align", tr("Выравнивание текста"), list(ALIGN_LABELS), 0)

    def save(self, key, value):
        from .popup import follows
        followed = follows(self.plugin.get_setting)
        self.plugin.set_setting(key, value)
        if followed:
            self.plugin.set_setting("popup_like", False)
        self.plugin.popup.settings_changed()
        if followed:  # the note goes; not inside the switch's own callback
            run_on_ui_thread(lambda: self.alive and self.show())


class PopupButtonsScreen(PopupScreen):
    """Where each small button of the popup is: on the card, in its menu or nowhere."""

    LINK = "popup_buttons"
    TITLE = "Кнопки попапа"

    def show(self):
        from .popup import BUTTONS, places
        self.clear_body()
        self.note(self.body, tr("На карточке они видны, когда ей хватает высоты; иначе они тоже в меню."), top=4)
        row, grid = places(self.plugin.get_setting)
        for key, label in BUTTONS:
            spots = [tr("На карточке"), tr("В меню"), tr("Убрана")]
            spot = 0 if key in row else 1 if key in grid else 2
            if key == "menu":  # the menu cannot be in itself
                del spots[1]
                self.choice("popup_at_menu", tr(label), spots, 0, values=[0, 2], current=spot)
            elif key == "open":  # the only way back to the player
                self.choice("popup_at_open", tr(label), spots[:2], 1, current=spot)
            else:
                self.choice("popup_at_" + key, tr(label), spots, 0, current=spot)

    def save(self, key, value):
        """A small button goes to the end of the card's row (0) or of the menu (1), or away (2)."""
        from .popup import places
        key, spot = key[len("popup_at_"):], int(value)
        lists = places(self.plugin.get_setting)
        for at, keys in enumerate(lists):
            if key in keys and at != spot:
                keys.remove(key)
            elif key not in keys and at == spot:
                last = len(keys) - 1 if keys and keys[-1] == "menu" else len(keys)
                keys.insert(last, key)
        for setting, keys in zip(("popup_row", "popup_grid"), lists):
            self.plugin.set_setting(setting, ",".join(keys))
        self.plugin.popup.settings_changed()


class PowerScreen(LookScreen):
    """Graphics level (P-112) and power saving (P-20): Auto / Low / Medium / High for weak phones, then power saving
    (off, Telegram's LiteMode, own battery threshold) and the level it drops to, or its own five switches."""

    LINK = "power"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Графика и энергосбережение"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def show(self):
        from . import graphics
        from .kit import release_sliders, slider_row
        from .power import MODES, MODE_OFF, MODE_TELEGRAM, MODE_THRESHOLD
        release_sliders(self)
        self.clear_body()
        power = self.plugin.power
        power.refresh(notify=False)

        self.section(self.body, tr("Графика"))
        device = graphics.device_level()
        levels = (graphics.AUTO,) + graphics.LEVELS
        labels = ["%s (%s)" % (tr(graphics.LABELS[graphics.AUTO]), tr(graphics.LABELS[device]).lower())]
        labels += [tr(graphics.LABELS[value]) for value in graphics.LEVELS] + [tr(graphics.LEVEL_CUSTOM)]
        self.choice("gfx_level", tr("Уровень графики"), labels, graphics.AUTO, values=levels + (graphics.CUSTOM,),
                    gear=(tr("Своя графика"), lambda: self.owner.open_own_graphics(False)))
        level = graphics.level(self.plugin)
        self.note(self.body, tr(graphics.HINTS[level]))
        if graphics.chosen(self.plugin) == graphics.AUTO:
            self.note(self.body, tr("Авто: Telegram считает этот телефон «%s»; по нему выбран уровень. "
                                    "Отдельные эффекты по-прежнему включаются в своих настройках.")
                      % tr(graphics.PERFORMANCE_LABELS[device]))

        self.section(self.body, tr("Энергосбережение"))
        # DESIGN: live status line at the top (may become a compact status card or banner)
        self.status_label = self.note(self.body, power.status_line(), top=4)
        self.choice("power_mode", tr("Режим"), [tr(label) for label in MODES], MODE_OFF)
        mode = power.mode()
        if mode == MODE_THRESHOLD:
            # DESIGN: threshold slider labels and range (5..100%, where 100% = Always, like Telegram)
            slider_row(self, self.body, tr("Включать ниже заряда"), 5, 100, 5, float(power.threshold()),
                       lambda v: tr("Всегда") if int(v) >= 100 else "%d%%" % int(v),
                       lambda v: self.save_threshold(int(v)), link="power_threshold")
            self.note(self.body, tr("При пороге до 95% экономия включается, только когда телефон не на зарядке; "
                                    "«Всегда» — независимо от заряда. Когда телефон снова зарядится, эффекты вернутся сами."))
        elif mode == MODE_TELEGRAM:
            self.note(self.body, tr("Следует за режимом энергосбережения Telegram (Настройки → Энергосбережение)."))
        choices = (graphics.LOW, graphics.MEDIUM, graphics.CUSTOM)
        saving = graphics.saving_choice(self.plugin)
        self.choice("power_gfx", tr("Графика при экономии"), [tr(graphics.LABELS[value]) for value in choices],
                    graphics.LOW, values=choices, current=saving,
                    gear=(tr("Что отключать при экономии"), lambda: self.owner.open_own_graphics(True)))
        self.note(self.body, tr("Пока экономия включена, графика не выше этого уровня. Если уровень графики и так ниже, "
                                "остаётся он."))

        self.section(self.body, tr("Нагрузка"))
        self.item_row(self.body, tr("Нагрузка на телефон"),
                      tr("Кадры, процессор и память, плашка поверх плеера и проверка, какой эффект тяжелее"),
                      action=self.owner.open_profiler, icons=("msg_stats", "msg_statistics"), link="profiler")

    def refresh(self):
        self.show()  # back from an own set: the level's name and hint again

    def save(self, key, value):
        from . import graphics
        if key in ("gfx_level", "power_gfx") and value == graphics.CUSTOM:
            saving = key == "power_gfx"
            graphics.save_own(self.plugin, saving)  # the set as it is now, from the level picked till now
            self.applied()
            run_on_ui_thread(lambda: self.alive and self.owner.open_own_graphics(saving), 250)  # after the menu closed
            return
        self.plugin.set_setting(key, value)
        self.applied()

    def applied(self):
        apply_power(self.plugin)
        self.power_updated()

    def save_threshold(self, value):
        self.save("power_threshold", int(value))

    def power_updated(self):
        if self.alive and getattr(self, "status_label", None) is not None:
            self.status_label.setText(self.plugin.power.status_line())


def apply_power(plugin):
    """A graphics or power saving setting changed: the flags again, and the open player follows."""
    before_canvas = plugin.power.cut_canvas
    if plugin.power.refresh(notify=False):
        plugin.power_changed(before_canvas != plugin.power.cut_canvas)
    else:
        plugin.settings_changed()


class CutsScreen(LookScreen):
    """An own graphics set (P-112), every effect a switch, behind the gear of a level choice. For the graphics level
    the switches say what works, with the visualizer's rate and the cover's size; for power saving, what it turns
    off. Until the first change the screen shows the level picked now; that change saves the set and picks it."""

    def __init__(self, owner, saving):
        ExtScreen.__init__(self, owner, tr("Что отключать при экономии") if saving else tr("Своя графика"))
        self.plugin = owner.plugin
        self.options = None
        self.saving = saving
        self.LINK = "saving_own" if saving else "gfx_own"
        self.page()
        self.start_body()
        self.show()

    def picked(self):
        from . import graphics
        return (graphics.saving_choice(self.plugin) if self.saving else graphics.chosen(self.plugin)) == graphics.CUSTOM

    def show(self):
        from . import graphics
        self.clear_body()
        own = graphics.own_set(self.plugin, self.saving)
        if not self.picked():
            self.note(self.body, tr("Сейчас здесь эффекты выбранного уровня. Измени любой — и включится свой набор."),
                      top=4)
        if not self.saving:
            self.section(self.body, tr("Частота и качество"))
            fps = list(graphics.FPS)
            self.choice("fps", tr("Визуализатор"), [tr("%d кадров в секунду") % value for value in fps], fps[-1],
                        values=fps, current=own["fps"])
            self.choice("hd", tr("Обложка"), [tr("В размер экрана"), tr("Высокое качество")], 1, values=[0, 1],
                        current=int(bool(own["hd"])))
            self.note(self.body, tr("30 кадров в секунду и обложка в размер экрана заметно легче для слабого телефона. "
                                    "Новый размер обложки — со следующей песни."))
        self.section(self.body, tr("Что отключать") if self.saving else tr("Эффекты"))
        for flag, title, hint in graphics.EFFECTS:
            on = own[flag] if self.saving else not own[flag]
            switch = self.switch(on, lambda value, f=flag: self.save(f, value if self.saving else not value), tr(title))
            row, _, _ = self.item_row(self.body, tr(title), tr(hint), trailing=switch)
            self.linked(row, flag)

    def save(self, key, value):
        from . import graphics
        if key == "hd":
            value = bool(value)
        was_picked = self.picked()
        graphics.save_own(self.plugin, self.saving, key, value)
        apply_power(self.plugin)
        if not was_picked:  # the note about the level picked till now goes; not inside the switch's own callback
            run_on_ui_thread(lambda: self.alive and self.show())


class DockScreen(LookScreen):
    """The player's bottom panel: which tabs it shows and in what order (setting dock_tabs)."""

    LINK = "dock"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Вкладки плеера"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def show(self):
        from .common import NO_PLAYER_TAB, PANEL_ACTIVE, PANEL_REQUIRED, PANEL_TABS, dock_order, main_tab, no_player_tab
        self.clear_body()
        folds = no_player_tab(self.plugin)
        self.toggle(NO_PLAYER_TAB, tr("Режим без кнопки плеера"),
                    tr("Нажатие на мини-плеер или свайп вверх по нему открывает плеер на весь экран, без панели вкладок. "
                       "Стрелка вниз, свайп вниз и «Назад» сворачивают его обратно. Свайп вверх по плееру поднимает очередь."),
                    default=False)
        main = main_tab(self.plugin)
        order = dock_order(self.plugin)
        movable = [index for index in order if index != main]
        if folds:
            self.note(self.body, tr("Стрелки меняют порядок вкладок, переключатель убирает вкладку из панели. "
                                    "«Настройки» остаются всегда."), top=4)
        else:
            self.note(self.body, tr("Стрелки меняют порядок вкладок, переключатель убирает вкладку из панели. "
                                    "«Плеер» и «Настройки» остаются всегда. Главная кнопка всегда стоит в центре."), top=4)
            title, icons = PANEL_TABS[main]
            self.item_row(self.body, tr("Главная кнопка"), title, action=self.pick_main, icons=icons, link="dock_main")
            from .icons import PLAYER_TAB
            styles = (tr("Плей"), tr("Плей в кружке"))
            style = int(self.plugin.get_setting(PLAYER_TAB, 0) or 0)
            self.item_row(self.body, tr("Значок «Плеера»"), styles[style if 0 <= style < len(styles) else 0],
                          action=self.pick_player_icon, icons=(("su_player_circle",) if style == 1 else ("su_player",)) + ("msg_played",),
                          link=PLAYER_TAB)
        # values: landscape.AS_UPRIGHT, DOCK_RIGHT, DOCK_LEFT, DOCK_BOTTOM
        self.choice("land_dock", tr("Панель в горизонтальном положении"),
                    (tr("Как в вертикальном положении"), tr("Справа"), tr("Слева"), tr("Внизу")), 0,
                    icons=("menu_sidebar_bottom", "msg_photo_rotate"))
        self.section(self.body, tr("В панели"), link="tabs")
        for index in order:
            title, icons = PANEL_TABS[index]
            if index == main:
                self.item_row(self.body, title, tr("Главная кнопка, в центре"), icons=icons, link="tab_%d" % index)
                continue
            pos = movable.index(index)
            row = jclass("android.widget.LinearLayout")(self.owner.context)
            row.setOrientation(0)
            row.setGravity(16)
            for side, arrow, label in ((-1, ("msg_go_up",), tr("Левее")), (1, ("msg_go_down",), tr("Правее"))):
                button = self.icon_button(arrow, "%s: %s" % (title, label), lambda s=side, i=index: self.move(i, s))
                usable = 0 <= pos + side < len(movable)
                button.setEnabled(usable)
                button.setAlpha(1.0 if usable else 0.3)
                row.addView(button, self.owner.params(40, 40))
            if index not in PANEL_REQUIRED:
                row.addView(self.switch(True, lambda on, i=index: self.shown(i, on), title))
            self.item_row(self.body, title, None, icons=icons, trailing=row, link="tab_%d" % index)
        from .common import PANEL_MORNYE, tab_available
        hidden = [index for index in range(len(PANEL_TABS)) if index not in order
                  and (tab_available(self.plugin, index) or index == PANEL_MORNYE) and not (folds and index == PANEL_ACTIVE)]
        if hidden:
            self.section(self.body, tr("Скрыты"), link="hidden_tabs")
            for index in hidden:
                title, icons = PANEL_TABS[index]
                away = folds and index == PANEL_MORNYE
                self.item_row(self.body, title, tr("Сейчас они в «Настройки → Модули».") if away else None, icons=icons,
                              trailing=self.switch(False, lambda on, i=index: self.shown(i, on), title), link="tab_%d" % index)
        self.action_row(tr("Как было"), self.reset)
        self.section(self.body, tr("Списки песен"))
        self.toggle("row_more", tr("Кнопка «Ещё» (⋯) у песен"),
                    tr("Справа в строке песни — её меню. Без кнопки долгое нажатие выбирает песни, и всё нужное есть "
                       "в «Опциях» выбора."))

    def action_row(self, title, action):
        self.item_row(self.body, title, None, action=action, icons=("msg_reset", "msg_retry"), link="dock_reset")

    def save(self, key, value):
        from .common import NO_PLAYER_TAB
        LookScreen.save(self, key, value)
        player = getattr(self.owner, "player", None)
        if player is None:
            return
        if key == NO_PLAYER_TAB:
            player.dock_changed()
            run_on_ui_thread(lambda: self.alive and self.show())  # other rows; not inside the switch's own callback
            return
        player.layout.requestLayout()  # the bar goes to its side at once

    def store(self, order):
        from .common import DOCK_DOWNLOADS
        self.plugin.set_setting("dock_tabs", ",".join(str(index) for index in order))
        self.plugin.set_setting(DOCK_DOWNLOADS, True)  # the order knows Downloads now: hidden stays hidden
        player = getattr(self.owner, "player", None)
        if player is not None:
            player.dock_changed()
        run_on_ui_thread(self.show)  # not inside the switch's own callback: the rows are built again

    def pick_player_icon(self):
        """The Player tab's icon in the Succubus design: the play mark alone or inside a circle."""
        from .icons import PLAYER_TAB, use_player_icon
        current = int(self.plugin.get_setting(PLAYER_TAB, 0) or 0)

        def chosen(index):
            self.plugin.set_setting(PLAYER_TAB, index)
            use_player_icon(index)
            player = getattr(self.owner, "player", None)
            if player is not None:
                player.refresh_icons()
            run_on_ui_thread(self.show)

        from .sheets import pick
        pick(self.owner.context, tr("Значок «Плеера»"), [(tr("Плей"), ""), (tr("Плей в кружке"), "")], current, chosen,
             owner=self.owner, text=tr("Значок вкладки «Плеер» в оформлении Succubus."))

    def pick_main(self):
        """Which tab is the main button: any shown one but Settings; it moves to the middle of the panel."""
        from .common import PANEL_SETTINGS, PANEL_TABS, dock_order, main_tab
        choices = [index for index in dock_order(self.plugin) if index != PANEL_SETTINGS]
        current = main_tab(self.plugin)

        def chosen(position):
            index = choices[position]
            self.plugin.set_setting("dock_main", index)
            self.store(dock_order(self.plugin, saved=True))

        from .sheets import pick
        pick(self.owner.context, tr("Главная кнопка"), [(PANEL_TABS[index][0], "") for index in choices],
             choices.index(current) if current in choices else -1, chosen, owner=self.owner,
             icons=PANEL_TABS[current][1], text=tr("Вкладка на цветной кнопке в центре панели."))

    def move(self, index, side):
        """Swaps with the neighbor shown (the main button keeps the middle); a tab of a module that is not there keeps
        its place in the saved order."""
        from .common import dock_order, main_tab
        main = main_tab(self.plugin)
        shown = [other for other in dock_order(self.plugin) if other != main]
        order = dock_order(self.plugin, saved=True)
        pos = shown.index(index)
        if 0 <= pos + side < len(shown):
            a, b = order.index(index), order.index(shown[pos + side])
            order[a], order[b] = order[b], order[a]
            self.store(order)

    def shown(self, index, on):
        from .common import DEFAULT_ORDER, FOLD_MODULES, PANEL_MORNYE, dock_order, no_player_tab
        order = dock_order(self.plugin, saved=True)
        if index == PANEL_MORNYE and no_player_tab(self.plugin):
            self.plugin.set_setting(FOLD_MODULES, bool(on))  # this mode's own choice; off, the panel with the button keeps it
            from .common import modules_give_way
            if not on and modules_give_way(self.plugin):
                self.store(order)
                return
        if on and index not in order:
            # back at its usual place among the ones shown
            rank = DEFAULT_ORDER.index
            at = len([other for other in order if rank(other) < rank(index)])
            order.insert(at, index)
        elif not on and index in order:
            order.remove(index)
        self.store(order)

    def reset(self):
        from .common import DEFAULT_ORDER, FOLD_MODULES, PANEL_SEARCH
        self.plugin.set_setting("dock_main", PANEL_SEARCH)
        self.plugin.set_setting(FOLD_MODULES, False)
        self.store(list(DEFAULT_ORDER))


class LibrarySettingsScreen(LookScreen):
    """Settings of the media library: hidden songs (P-19)."""

    LINK = "library"

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("Медиатека"))
        self.plugin = owner.plugin
        self.options = None
        self.page()
        self.start_body()
        self.show()

    def refresh(self):
        self.show()

    def show(self):
        self.clear_body()
        count = self.plugin.music.hidden_count()
        # DESIGN: decide what other library settings belong on this screen and how the hidden count is shown
        row, _, _ = self.item_row(self.body, tr("Скрытые песни (%d)") % count,
                                  tr("Песни, скрытые из списков медиатеки. Файлы остаются на телефоне."),
                                  action=self.owner.open_hidden_songs,
                                  icons=("msg_archive_hide", "msg_archive", "msg_block"))
        self.linked(row, "hidden")


class EntriesScreen(LookScreen):
    """Where the player opens: the drawer, the chats' bottom bar, the song's menu in a chat."""

    TITLE = "Где открывать плеер"
    LINK = "entries"
    KEYS = ("entry_drawer", "entry_main", "entry_message")

    def show(self):
        self.clear_body()
        for key, title, hint in (("entry_drawer", tr("Боковое меню"), tr("Пункт «Суккуб плеер» в боковом меню Telegram.")),
                                 ("entry_main", tr("Нижняя панель"),
                                  tr("Вкладка «Музыка» в нижней панели списка чатов, перед профилем.")),
                                 # the chat search pill is an experiment now: its switch is on the developer screen
                                 ("entry_message", tr("Меню песни в чате"),
                                  tr("«Играть следующей», «В конец очереди» и «В медиатеку» по нажатию на музыку в чате."))):
            switch = self.switch(bool(self.plugin.get_setting(key, True)), lambda on, k=key: self.entry_changed(k, on), title)
            row, _, _ = self.item_row(self.body, title, hint, trailing=switch)
            self.linked(row, key)

    def entry_changed(self, key, on):
        self.plugin.set_setting(key, bool(on))
        self.plugin.register_entries()


class ServicesScreen(LookScreen):
    """Mornye's services: downloads and extensions (the module mornye_search), Mornye Link."""

    TITLE = "Сервисы"
    LINK = "services"
    KEYS = ()

    def show(self):
        self.clear_body()
        owner = self.owner
        if owner.mornye_search() is not None:
            self.item_row(self.body, tr("Скачивание"), None, owner.open_download_settings, icons=("msg_download",),
                          link="download")
            self.item_row(self.body, tr("Расширения"), None, owner.open_extensions, icons=("msg_plugins", "msg_bots"),
                          link="extensions")
        else:  # search through the services and downloads are the module mornye_search: its row in the catalog
            self.item_row(self.body, tr("Поиск и загрузки"), None,
                          lambda: self.plugin.open_setting_link("module.mornye_search"), icons=("msg_download",),
                          link="download")
        self.item_row(self.body, tr("Mornye Link (бета)"), None, owner.open_mornye_link,
                      icons=("msg2_devices", "menu_devices", "msg_link"), link="mornye_link")

    def refresh(self):
        self.show()  # back from a module's screen: mornye_search may have come or gone


class PresetScreen(LookScreen):
    """The preset (a code with the look, sculpt/presets.py) and the backup of everything (backup_ui.py)."""

    TITLE = "Пресет и резервная копия"
    LINK = "preset"
    KEYS = ()

    def show(self):
        self.clear_body()
        self.item_row(self.body, tr("Скопировать код пресета"), None, lambda: self.guarded(self.copy_preset),
                      icons=("msg_copy", "msg_link"), link="copy")
        self.item_row(self.body, tr("Вставить пресет из буфера"), None, lambda: self.guarded(self.paste_preset),
                      icons=("su_paste", "msg_customize", "msg_download"), link="paste")
        self.item_row(self.body, tr("Резервная копия"), None, self.owner.open_backup, icons=("msg_archive", "msg_download"),
                      link="backup")

    # -- the preset (sculpt/presets.py)

    def notice(self, text):
        self.say(text, "info")

    def copy_preset(self):
        from . import presets
        from .common import VERSION
        preset = presets.collect(self.plugin)
        jclass("org.telegram.messenger.AndroidUtilities").addToClipboard(presets.encode(preset, VERSION))
        self.notice(tr("Код пресета скопирован: настроек %d. Отправь его или вставь в другом клиенте.") % presets.count(preset))

    def paste_preset(self):
        from . import presets
        clip = None
        try:
            manager = self.owner.context.getSystemService("clipboard")
            data = manager.getPrimaryClip() if manager is not None else None
            if data is not None and data.getItemCount() > 0:
                clip = data.getItemAt(0).coerceToText(self.owner.context)
        except Exception:
            clip = None
        preset = presets.decode(str(clip) if clip is not None else "")
        if preset is None:
            self.notice(tr("В буфере нет кода пресета: скопируй код целиком, он начинается с SUCCUBUS-PRESET."))
            return
        from .sheets import confirm
        confirm(self.owner.context, tr("Применить пресет?"),
                tr("Настроек в пресете: %d. Они заменят вид плеера, столбики, текст и настройки модулей; "
                   "чего в пресете нет, вернётся к исходному. Входы в сервисы, история и установленные "
                   "модули останутся как есть.") % presets.count(preset),
                tr("Применить"), lambda: self.guarded(self.apply_preset, preset), owner=self.owner,
                icons=("msg_customize", "msg_palette", "msg_theme"), long_text=True)

    def apply_preset(self, preset):
        from . import presets
        presets.apply(preset)
        plugin = self.plugin
        plugin.power.refresh(notify=False)
        plugin.settings_changed()
        try:
            plugin.register_entries()
        except Exception as e:
            plugin.report("preset entries", e)
        player = getattr(self.owner, "player", None)
        if player is not None:
            try:
                player.dock_changed()
            except Exception as e:
                plugin.report("preset tabs", e)
        self.notice(tr("Пресет применён. Если что-то не поменялось, закрой и открой плеер."))


class SettingsView(MornyeView):
    """The settings tab: Mornye's own screens (downloads, extensions, about) under one root with the player's."""

    def first_screen(self):
        return SettingsRoot(self)

    def open_look(self):
        self.push(LookScreen(self))

    def open_cover(self):
        self.push(CoverScreen(self))

    def open_vis(self):
        self.push(VisScreen(self))

    def open_canvas(self):
        self.push(CanvasScreen(self))

    def open_updates(self):
        from . import notices
        notices.player_seen(self.plugin)  # the update is looked at: the counts go
        self.push(UpdatesScreen(self))

    def open_entries(self):
        self.push(EntriesScreen(self))

    def open_services(self):
        self.push(ServicesScreen(self))

    def open_preset(self):
        self.push(PresetScreen(self))

    def open_lyrics_settings(self):
        self.push(LyricsScreen(self))

    def open_mini(self):
        self.push(MiniScreen(self))

    def open_popup(self):
        self.push(PopupScreen(self))

    def open_popup_look(self):
        self.push(PopupLookScreen(self))

    def open_popup_buttons(self):
        self.push(PopupButtonsScreen(self))

    def open_sound(self):
        self.push(SoundScreen(self))

    def open_power(self):
        self.push(PowerScreen(self))

    def open_own_graphics(self, saving):
        self.push(CutsScreen(self, saving))

    def open_profiler(self):
        from .load_meter import ProfilerScreen
        self.push(ProfilerScreen(self))

    def open_dock(self):
        self.push(DockScreen(self))

    def open_library_settings(self):
        self.push(LibrarySettingsScreen(self))

    def open_hidden_songs(self):
        from .hidden_ui import HiddenSongsScreen
        self.push(HiddenSongsScreen(self))

    def open_versions(self):
        from .versions_ui import VersionsScreen
        self.push(VersionsScreen(self))

    def open_about_player(self):
        from .about_ui import AboutScreen
        self.push(AboutScreen(self))

    def open_backup(self):
        from .backup_ui import BackupScreen
        self.push(BackupScreen(self))

    def open_link(self, screen, key):
        """A link to a setting (look.canvas_pause), a section (sound.~mix_mode), a screen (cover.) or a module
        (module.lyricfy): its screen, the row lit. settings.<key> is the first screen itself."""
        self.to_root()
        if screen == "module":
            if key and self.plugin.modules is not None:
                self.open_module_list()  # it can point at a module, installed or in the catalog
            else:
                self.open_modules()
            top = self.stack[-1] if self.stack else None
            if key and top is not None and hasattr(top, "point_at"):
                top.point_at(key)
            return
        bare = key[len(SECTION_MARK):] if key.startswith(SECTION_MARK) else key
        if screen == "mini" and bare == "PlayerMiniCoverColors":  # links from before the settings moved (0.93.1)
            screen, key = "look", bare
        elif screen == "popup" and bare in PopupLookScreen.KEYS:
            screen = "popup_look"
        elif screen == "popup" and bare.startswith("popup_at_"):
            screen, key = "popup_buttons", bare
        if screen == "look":  # the old look screen is four now: the one that has the setting
            kind = next((kind for kind in LOOK_SCREENS if bare in kind.KEYS), LookScreen)
            self.to_root()
            self.push(kind(self))
            top = self.stack[-1]
            if key:
                run_on_ui_thread(lambda: top.highlight(key), 380)
            return
        opener = {"settings": lambda: None, "cover": self.open_cover, "vis": self.open_vis, "canvas": self.open_canvas,
                  "dev": self.open_dev, "mornye": self.open_about, "lyrics": self.open_lyrics_settings, "mini": self.open_mini,
                  "popup": self.open_popup, "popup_look": lambda: (self.open_popup(), self.open_popup_look()),
                  "popup_buttons": lambda: (self.open_popup(), self.open_popup_buttons()), "dock": self.open_dock, "sound": self.open_sound,
                  "library": self.open_library_settings, "hidden": self.open_hidden_songs,
                  "power": self.open_power, "graphics": self.open_power,
                  "gfx_own": lambda: (self.open_power(), self.open_own_graphics(False)),
                  "saving_own": lambda: (self.open_power(), self.open_own_graphics(True)),
                  "about": self.open_about_player, "updates": self.open_updates,
                  "backup": self.open_backup, "entries": self.open_entries, "services": self.open_services,
                  "preset": self.open_preset}.get(screen)
        if opener is None:
            self.player.plugin.bulletin(self.player.sheet, "info", tr("Такой настройки нет: ссылка от другой версии плеера?"))
            return
        opener()
        top = self.stack[-1]
        if key and hasattr(top, "highlight"):
            run_on_ui_thread(lambda: top.highlight(key), 380)  # after the screen slid in and laid out its rows

    def open_modules(self):
        if self.plugin.modules is None:
            self.plugin.bulletin(self.player.sheet, "info", tr("Модули не запустились: подробности в журнале плагина."))
            return
        if self.player.modules_tab() == PANEL_SETTINGS:  # no tab of their own: their menus open here
            from . import notices
            from .modules_ui import ModulesTab
            notices.modules_seen(self.plugin)
            self.push(ModulesTab(self, large=False))
        else:
            self.open_module_list()

    def open_module_list(self):
        from .modules_ui import ModulesScreen
        self.push(ModulesScreen(self))

    def open_dev(self):
        from .devmode_ui import DevScreen
        self.push(DevScreen(self))
