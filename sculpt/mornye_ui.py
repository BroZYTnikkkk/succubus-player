# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The "About Mornye" screen credits Mornye by zarzet (GNU LGPL v3.0); code taken from Mornye keeps that license.
# It follows Mornye's own About page (lib/screens/settings/about_page.dart) in Mornye's own colors.

import base64
import os

from java import jclass

from .i18n import tr
from .common import _asset_paths, _dp, _log
from .library_ui import LibraryView, Screen

MORNYE_GITHUB = "https://github.com/mornyeapp/Mornye"
MORNYE_COPYRIGHT = "© 2026 Zarz Eleutherius"
MORNYE_MARK = "mornye_mark.png"  # assets/images/logo-transparent.png of Mornye, smaller

# (name, GitHub name, what they did)
MORNYE_CONTRIBUTORS = (
    ("zarzet", "zarzet", tr("Разработчик мобильной версии")),
    ("Amonoman", "Amonoman", tr("Менеджер приложения и модератор")),
    ("Ruubiiiii", "Ruubiiiii", tr("Дал много API и серверных ресурсов. Огромная помощь проекту!")),
)
# (name, Crowdin name, language); Mornye shows a flag, the player has no emoji: the language's code
MORNYE_TRANSLATORS = (
    ("Pedro Marcondes", "justapedro", "PT"), ("Credits 125", "credits125", "ES"),
    ("Владислав", "odinokiy_kot", "RU"), ("Amonoman", "amonoman", "DE"),
    ("Re*Index.(ot_inc)", "ot_inc", "JA"), ("unkn0wn", "rdclvi", "ID"), ("lunching1272", "lunching1272", "ZH"),
    ("Serhii Ilchenko", "Sega_Mostky", "UK"), ("Serhii Ilchenko", "Sega_Mostky", "RU"),
    ("Girl-lass", "Girl-lass", "ZH"), ("Kaan", "glai", "TR"), ("BedirhanGltkn", "bedirhangltkn", "TR"),
    ("Mickael81", "Mickael81", "FR"), ("BrandQc", "BrandQc", "FR"), ("blackgold8282", "blackgold8282", "KO"),
)
# people first (an avatar), then services (an icon): (title, GitHub name or icons, what, URL)
MORNYE_THANKS = (
    ("binimum", "binimum", tr("Создатель QQDL и HiFi API. Этот проект помог реализовать поддержку скачивания музыки "
                              "в lossless-качестве."), None),
    ("sachinsenal0x64", "sachinsenal0x64", tr("Создатель оригинального проекта HiFi. Заложил основу для интеграции "
                                              "lossless-источников."), None),
    ("UniTune", ("msg_forward", "msg_link"), tr("Открытый распознаватель музыкальных ссылок от Flaze, используемый для "
                                                "резервного кроссплатформенного определения."),
     "https://github.com/FlazeIGuess/unitune-api"),
    ("MusicBrainz", ("msg_music", "su_albums"), tr("Открытая музыкальная база данных, поддерживаемая MetaBrainz и "
                                                   "сообществом. Используется для определения перекрестных ссылок."),
     "https://musicbrainz.org"),
    ("Radio Browser", ("su_sound", "msg_music"), tr("Каталог радиостанций с прямым эфиром, который поддерживает "
                                                    "сообщество."), "https://www.radio-browser.info/"),
    ("Squigly", ("msg_link2", "msg_link"), tr("Универсальный сервис музыкальных ссылок от Лиама Макмиллана, "
                                              "используемый в качестве последнего резервного кроссплатформенного "
                                              "распознавателя."), "https://squigly.link"),
    ("Zarz-LRC", ("su_lyrics", "msg_message"), tr("Пословные тексты Apple Music от Zarz-LRC"),
     "https://api.zarz.moe/apple-music/docs"),
    ("Paxsenix", ("su_lyrics", "msg_message"), tr("Прокси на тексты песен Musixmatch, Netease, Apple Music, QQ Music, "
                                                  "Spotify, Deezer, YouTube, Kugou и Genius"),
     "https://lyrics.paxsenix.org"),
)
MORNYE_LINKS = (
    (("msg2_devices", "menu_devices", "msg_link"), tr("Исходный код мобильной версии"), "github.com/mornyeapp/Mornye",
     MORNYE_GITHUB),
    (("su_lyrics", "msg_message"), tr("Сайт текстов"), "lyrics.zarz.moe", "https://lyrics.zarz.moe"),
    (("msg_stats", "msg_info"), tr("Статус сервиса"), "status.zarz.moe", "https://status.zarz.moe"),
    (("msg_report", "msg_warning"), tr("Сообщить о проблеме"), tr("Сообщите о возникших проблемах"),
     MORNYE_GITHUB + "/issues/new"),
    (("msg_help", "msg_info"), tr("Предложить новую функцию"), tr("Предложить новые функции для приложения"),
     MORNYE_GITHUB + "/issues/new"),
)
MORNYE_SOCIAL = (
    (("msg_channel", "msg_link"), tr("Telegram канал"), tr("Объявления и обновления"), "https://t.me/mornyeupdates"),
    (("msg_message", "msg_contacts"), tr("Сообщество в Telegram"), tr("Чат с другими пользователями"),
     "https://t.me/mornyecommunity"),
)


def _argb(value):
    """A 0xAARRGGBB color as Java's signed int."""
    return value - (1 << 32) if value >= (1 << 31) else value


class MornyeColors:
    """Mornye's own theme (mornye_theme.dart, its Settings pages), dark or light as Telegram is."""

    def __init__(self):
        try:
            dark = bool(jclass("org.telegram.ui.ActionBar.Theme").isCurrentThemeDark())
        except Exception:
            dark = True
        self.dark = dark
        if dark:
            self.page, self.group, self.card, self.chip = 0xff000000, 0xff1c1c1e, 0xff141414, 0xff1c1c1e
            self.text, self.secondary, self.divider = 0xffffffff, 0xff98989f, 0x4d38383a
            self.accent, self.on_accent, self.avatar = 0xffff453a, 0xff000000, 0xff3a3a3c
        else:
            self.page, self.group, self.card, self.chip = 0xfff2f2f7, 0xffffffff, 0xffe5e5ea, 0xfff2f2f7
            self.text, self.secondary, self.divider = 0xff000000, 0xff6c6c70, 0x4dc6c6c8
            self.accent, self.on_accent, self.avatar = 0xffcc2e33, 0xffffffff, 0xffe5e5ea

    def __getitem__(self, name):
        return _argb(getattr(self, name))


def _mark_bitmap():
    """Mornye's mark from the plugin's assets (base64 when an asset pipeline keeps text only), or None."""
    for path in _asset_paths(MORNYE_MARK):
        try:
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if data[:4] != b"\x89PNG":
                data = base64.b64decode(data)
            return jclass("android.graphics.BitmapFactory").decodeByteArray(data, 0, len(data))
        except Exception as e:
            _log("mornye mark: %s" % e)
    return None


class AboutScreen(Screen):
    """Mornye's About page: the mark, what Mornye is, who made and translated it, whom it thanks, its links and
    license. Drawn in Mornye's own colors, not the player's: they are set once, and retint leaves them."""

    def __init__(self, owner):
        super().__init__(owner, tr("О Mornye"))
        self.c = MornyeColors()
        c = self.c
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        page.setBackgroundColor(c["page"])
        page.addView(self.top_bar())
        scroll = jclass("android.widget.ScrollView")(owner.context)
        scroll.setVerticalScrollBarEnabled(False)
        scroll.setOverScrollMode(2)
        content = LinearLayout(owner.context)
        content.setOrientation(1)
        content.setPadding(0, 0, 0, _dp(24))
        scroll.addView(content)
        page.addView(scroll, Params(-1, 0, 1.0))
        self.view = page
        self.content = content

        title = self.text(34, "text", True)
        title.setText(self.title_text)
        self.add(title, 16, 4, 16, 0)
        self.add(self.app_card(), 16, 16, 16, 8)

        self.section(tr("Участники"))
        rows = [self.person_row(name, github, what) for name, github, what in MORNYE_CONTRIBUTORS]
        self.group(rows)

        self.section(tr("Переводчики"))
        self.add(self.translators(), 16, 0, 16, 0)

        self.section(tr("Особая благодарность"))
        rows = []
        for title_text, who, what, url in MORNYE_THANKS:
            if isinstance(who, str):
                rows.append(self.person_row(title_text, who, what))
            else:
                rows.append(self.item_row(who, title_text, what, url))
        self.group(rows)

        self.section(tr("Ссылки"))
        self.group([self.item_row(icons, name, what, url) for icons, name, what, url in MORNYE_LINKS])
        self.section(tr("Соцсети"))
        self.group([self.item_row(icons, name, what, url) for icons, name, what, url in MORNYE_SOCIAL])

        self.section(tr("Приложение"))
        self.group([
            self.item_row(("msg_permissions", "msg_secret", "msg_info"), tr("Лицензия"), "LGPL-3.0-only",
                          MORNYE_GITHUB + "/blob/main/LICENSE"),
            self.item_row(("msg_info",), tr("Код Mornye в «Суккуб плеере»"),
                          tr("Распространяется по той же лицензии и с указанием авторства."), None),
        ])

        footer = self.text(12, "secondary")
        footer.setSingleLine(False)
        footer.setGravity(17)
        footer.setText(MORNYE_COPYRIGHT)
        self.add(footer, 24, 24, 24, 0)

    # -- parts

    def text(self, size, color, bold=False):
        view = self.owner.text_view(size, bold)
        view.setTextColor(self.c[color])
        return view

    def add(self, view, start, top, end, bottom):
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(start), _dp(top), _dp(end), _dp(bottom))
        self.content.addView(view, place)

    def plate(self, color, radius):
        drawable = jclass("android.graphics.drawable.GradientDrawable")()
        drawable.setColor(self.c[color])
        drawable.setCornerRadius(float(_dp(radius)))
        return drawable

    def press(self, radius=0):
        color = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(self.c["accent"], 31)
        return jclass("org.telegram.ui.ActionBar.Theme").createRadSelectorDrawable(color, _dp(radius), _dp(radius))

    def icon(self, icons, color, size):
        view = jclass("android.widget.ImageView")(self.owner.context)
        self.owner.set_icon(view, icons)
        view.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
        self.owner.tint(view, self.c[color])
        return view

    def top_bar(self):
        """Mornye's page header before it collapses: the way back alone over the large title."""
        owner = self.owner
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setPadding(_dp(8), _dp(8), _dp(8), 0)
        back = self.icon(("ic_ab_back",), "accent", 24)
        back.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        back.setContentDescription(tr("Назад"))
        back.setBackground(self.press(20))
        self.click(back, owner.back)
        row.addView(back, owner.params(40, 40))
        return row

    def app_card(self):
        """The mark on an accent disc, the name, a chip, what Mornye is (Mornye's _AppHeaderCard)."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        card = jclass("android.widget.LinearLayout")(owner.context)
        card.setOrientation(1)
        card.setGravity(1)
        card.setPadding(_dp(20), _dp(20), _dp(20), _dp(20))
        card.setBackground(self.plate("card", 20))
        disc = jclass("android.widget.FrameLayout")(owner.context)
        disc.setBackground(self.oval("accent"))
        size = 80
        mark = _mark_bitmap()
        if mark is not None:
            image = jclass("android.widget.ImageView")(owner.context)
            image.setImageBitmap(mark)
            image.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
            owner.tint(image, self.c["on_accent"])
            inset = int(size * 0.24)
            place = jclass("android.widget.FrameLayout$LayoutParams")(-1, -1)
            place.setMargins(_dp(inset), _dp(inset), _dp(inset), _dp(inset))
            disc.addView(image, place)
        else:
            letter = self.text(36, "on_accent", True)
            letter.setText("M")
            letter.setGravity(17)
            disc.addView(letter, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        card.addView(disc, owner.params(size, size))
        name = self.text(24, "text", True)
        name.setText("Mornye")
        place = Params(-2, -2)
        place.topMargin = _dp(16)
        card.addView(name, place)
        chip = self.text(12, "text", True)
        chip.setText("LGPL-3.0")
        chip.setPadding(_dp(12), _dp(4), _dp(12), _dp(4))
        chip.setBackground(self.plate("chip", 12))
        place = Params(-2, -2)
        place.topMargin = _dp(4)
        card.addView(chip, place)
        about = self.text(14, "secondary")
        about.setSingleLine(False)
        about.setGravity(1)
        about.setText(tr("Поиск метаданных, управление расширениями и организация медиатеки.") + "\n\n"
                      + tr("Суккуб плеер берёт из Mornye расширения для скачивания, поиск метаданных и Mornye Link."))
        place = Params(-1, -2)
        place.topMargin = _dp(16)
        card.addView(about, place)
        return card

    def oval(self, color):
        drawable = jclass("android.graphics.drawable.GradientDrawable")()
        drawable.setShape(1)  # OVAL
        drawable.setColor(self.c[color])
        return drawable

    def section(self, title):
        """Mornye's section heading: body size, semibold, in the secondary ink, in line with the rows' text."""
        label = self.text(16, "secondary", True)
        label.setText(title)
        self.add(label, 32, 24, 32, 8)

    def group(self, rows):
        """Rows in one rounded plate (radius 28), a hairline between them from the text's start."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        plate = jclass("android.widget.LinearLayout")(owner.context)
        plate.setOrientation(1)
        plate.setBackground(self.plate("group", 28))
        plate.setClipToOutline(True)
        for index, row in enumerate(rows):
            if index:
                line = jclass("android.view.View")(owner.context)
                line.setBackgroundColor(self.c["divider"])
                place = Params(-1, max(1, _dp(1) // 2))
                place.setMarginStart(_dp(76))
                place.setMarginEnd(_dp(20))
                plate.addView(line, place)
            plate.addView(row, Params(-1, -2))
        self.add(plate, 16, 4, 16, 4)

    def row(self, leading, title, subtitle, url):
        """leading, then the title over the subtitle, then a chevron when it opens something."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), _dp(12), _dp(20), _dp(12))
        row.addView(leading, owner.params(40, 40))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.text(16, "text")
        name.setText(title)
        column.addView(name)
        if subtitle:
            second = self.text(14, "secondary")
            second.setSingleLine(False)
            second.setText(subtitle)
            place = Params(-1, -2)
            place.topMargin = _dp(2)
            column.addView(second, place)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(16))
        row.addView(column, place)
        if url:
            arrow = self.icon(("msg_arrowright",), "secondary", 24)
            place = owner.params(20, 20)
            place.setMarginStart(_dp(8))
            row.addView(arrow, place)
            row.setBackground(self.press())
            row.setContentDescription(tr("%s, открыть ссылку") % title)
            self.click(row, self.open, url)
        return row

    def item_row(self, icons, title, subtitle, url):
        box = jclass("android.widget.FrameLayout")(self.owner.context)
        glyph = self.icon(icons, "accent", 24)
        box.addView(glyph, jclass("android.widget.FrameLayout$LayoutParams")(_dp(24), _dp(24), 17))
        return self.row(box, title, subtitle, url)

    def person_row(self, name, github, what):
        """A contributor: their GitHub avatar in a rounded square (a person until it comes), name, what they did."""
        owner = self.owner
        avatar = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
        avatar.setRoundRadius(_dp(12))
        avatar.setBackground(self.plate("avatar", 12))
        placeholder = owner.context.getResources().getDrawable(owner.resource("msg_contacts"), None).mutate() \
            if owner.resource("msg_contacts") else None
        if placeholder is not None:
            placeholder.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(
                self.c["secondary"], jclass("android.graphics.PorterDuff$Mode").SRC_IN))
        try:
            avatar.setImage("https://github.com/%s.png?size=120" % github, "40_40", placeholder)
        except Exception as e:
            _log("mornye avatar: %s" % e)
            if placeholder is not None:
                avatar.setImageDrawable(placeholder)
        return self.row(avatar, name, what, "https://github.com/" + github)

    def translators(self):
        """Mornye's translators as chips in one card, wrapped by hand: a letter, the name, the language."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        card = jclass("android.widget.LinearLayout")(owner.context)
        card.setOrientation(1)
        card.setPadding(_dp(16), _dp(16), _dp(16), _dp(8))
        card.setBackground(self.plate("card", 20))
        room = owner.screen_width() - _dp(16 + 16) * 2
        line, used = None, 0
        for name, crowdin, language in MORNYE_TRANSLATORS:
            chip, width = self.translator_chip(name, language, "https://crowdin.com/profile/" + crowdin)
            if line is None or used + width > room:
                line = jclass("android.widget.LinearLayout")(owner.context)
                line.setOrientation(0)
                place = Params(-1, -2)
                place.bottomMargin = _dp(8)
                card.addView(line, place)
                used = 0
            place = Params(-2, -2)
            if used:
                place.setMarginStart(_dp(8))
                used += _dp(8)
            line.addView(chip, place)
            used += width
        return card

    def translator_chip(self, name, language, url):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        chip = jclass("android.widget.LinearLayout")(owner.context)
        chip.setOrientation(0)
        chip.setGravity(16)
        chip.setPadding(_dp(12), _dp(8), _dp(12), _dp(8))
        chip.setBackground(self.plate("chip", 20))
        chip.setForeground(self.press(20))
        circle = self.text(11, "accent", True)
        circle.setText(name[:1].upper() or "?")
        circle.setGravity(17)
        tint = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(self.c["accent"], 51)
        disc = jclass("android.graphics.drawable.GradientDrawable")()
        disc.setShape(1)
        disc.setColor(tint)
        circle.setBackground(disc)
        chip.addView(circle, owner.params(20, 20))
        label = self.text(14, "text")
        label.setText(name)
        place = Params(-2, -2)
        place.setMarginStart(_dp(8))
        chip.addView(label, place)
        code = self.text(12, "secondary", True)
        code.setText(language)
        place = Params(-2, -2)
        place.setMarginStart(_dp(6))
        chip.addView(code, place)
        chip.setContentDescription(tr("%s, открыть ссылку") % name)
        self.click(chip, self.open, url)
        width = (_dp(12 + 20 + 8 + 6 + 12) + int(label.getPaint().measureText(name))
                 + int(code.getPaint().measureText(language)) + 2)
        return chip, width

    def open(self, url):
        self.owner.open_url(url)


class MornyeView(LibraryView):
    """The Modules tab (once Downloads): the same stack of screens as the library; first the modules' menus
    (modules_ui.ModulesTab), the module mornye_search's screens over them. An opener of a module that is not there
    leads to its row in Settings -> Modules."""

    def first_screen(self):
        from .modules_ui import ModulesTab
        return ModulesTab(self)

    def shown(self):
        self.data_changed()

    def open_extensions(self):
        self.open_module_screen("extensions_screen")

    def open_catalog(self):
        self.open_module_screen("catalog")

    def open_repos(self):
        self.open_module_screen("repos")

    def open_extension(self, ext):
        self.open_module_screen("extension_screen", ext)

    def open_download_search(self):
        self.open_module_screen("search_screen")

    def downloads_in_dock(self):
        """Whether the Downloads tab is in the panel (0.74.9): the modules' menus leave out their way there."""
        from .common import PANEL_DOWNLOADS
        return self.player.dock_pos(PANEL_DOWNLOADS) >= 0

    def open_downloads(self):
        """The Downloads tab when it is in the panel, its screen over this stack otherwise."""
        from .common import PANEL_DOWNLOADS
        if self.downloads_in_dock():
            self.player.show_tab(PANEL_DOWNLOADS)
            return
        self.open_module_screen("downloads")

    def open_download_settings(self):
        self.open_module_screen("download_settings")

    def edit_tags(self, path):
        from .tag_ui import TagScreen
        self.push(TagScreen(self, path))

    def open_batch_tags(self):
        from .batch_tags import BatchTagScreen
        self.push(BatchTagScreen(self))

    def open_about(self):
        self.push(AboutScreen(self))

    def open_link_remote(self, opener, saved):
        self.to_root()
        self.push(opener(self, saved))

    def open_mornye_link(self):
        """Mornye Link lives in the module mornye_link: without it, its row in Settings -> Modules."""
        modules = getattr(self.plugin, "modules", None)
        opener = modules.get("link_screen") if modules is not None else None
        if opener is not None:
            self.push(opener(self))
        else:
            self.plugin.open_setting_link("module.mornye_link")

    def open_link(self, url):
        self.open_url(url)

    def open_url(self, url):
        """A Telegram link opens its chat, which lies under the player: the player steps aside first. (The settings
        stack has an open_link of its own, for links to settings: URLs go through this name there.)"""
        if url.startswith("https://t.me/"):
            self.close_player()
        jclass("org.telegram.messenger.browser.Browser").openUrl(self.context, url)


class DownloadsView(MornyeView):
    """The Downloads tab beside Settings, with the module mornye_search: its downloads screen first (a large header,
    the services' search and the extensions on top). Without the module the tab is not in the panel; an old stack
    falls back to the modules' menus."""

    def first_screen(self):
        opener = self.mornye_search("downloads_root")
        if opener is None:
            from .modules_ui import ModulesTab
            return ModulesTab(self)
        return opener(self)

    def shown(self):
        self.data.scan()
        self.data_changed()

    def open_downloads(self):
        self.to_root()


class SearchView(MornyeView):
    """The Home tab in the middle of the dock (home_ui.HomeScreen): the library's search and its recent rows; with
    the module mornye_search the same words go to the services, whose search screens open on top."""

    def first_screen(self):
        from .home_ui import HomeScreen
        return HomeScreen(self)

    def shown(self):
        self.data.scan()
        self.data_changed()

    def open_download_search(self):
        self.to_root()
