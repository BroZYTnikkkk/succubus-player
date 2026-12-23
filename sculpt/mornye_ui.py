# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The "About Mornye" screen credits Mornye by zarzet (GNU LGPL v3.0); code taken from Mornye keeps that license.
# It follows the order and words of Mornye's own About page (lib/screens/settings/about_page.dart), drawn in the player's look.

import base64
import os

from java import jclass

from .i18n import tr
from .common import _asset_paths, _dp, _log
from .ext_ui import ExtScreen
from .library_ui import LibraryView, Screen, card_plate, chip_plate
from .sheets import glowing, with_alpha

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


def _mornye_red(owner):
    """Mornye's accent, its dark-theme or light-theme shade by how light the player's background is."""
    try:
        light = jclass("androidx.core.graphics.ColorUtils").calculateLuminance(owner.color("background")) > 0.5
    except Exception:
        light = False
    value = 0xffcc2e33 if light else 0xffff453a
    return value - (1 << 32)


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


class AboutScreen(ExtScreen):
    """Mornye's About page told in the player's own settings look: the same header, sections, rows and plates as
    "About the player", in the player's colors. Mornye shows through its mark, its red (the disc, the badge, the
    icons, the translators' letters), the order of its page and its own words."""

    def __init__(self, owner):
        ExtScreen.__init__(self, owner, tr("О Mornye"))
        self.red = _mornye_red(owner)
        self.page()
        self.hero()
        self.section(self.content, tr("Участники"))
        for name, github, what in MORNYE_CONTRIBUTORS:
            self.person_row(name, github, what)
        self.section(self.content, tr("Переводчики"))
        self.translators()
        self.section(self.content, tr("Особая благодарность"))
        for title, who, what, url in MORNYE_THANKS:
            if isinstance(who, str):
                self.person_row(title, who, what)
            else:
                self.red_row(who, title, what, url)
        self.section(self.content, tr("Ссылки"))
        for icons, name, what, url in MORNYE_LINKS:
            self.red_row(icons, name, what, url)
        self.section(self.content, tr("Соцсети"))
        for icons, name, what, url in MORNYE_SOCIAL:
            self.red_row(icons, name, what, url)
        self.section(self.content, tr("Приложение"))
        self.red_row(("msg_permissions", "msg_secret", "msg_info"), tr("Лицензия"), "LGPL-3.0-only",
                     MORNYE_GITHUB + "/blob/main/LICENSE")
        self.red_row(("msg_info",), tr("Код Mornye в «Суккуб плеере»"),
                     tr("Распространяется по той же лицензии и с указанием авторства."), None)
        footer = self.note(self.content, MORNYE_COPYRIGHT, size=12, top=20)
        footer.setGravity(17)
        self.m3e_segment_body()

    # -- the head: Mornye's mark on its red, the name, the license badge, what it is

    def hero(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        column.setGravity(1)
        column.setPadding(_dp(20), 0, _dp(20), _dp(4))
        disc = jclass("android.widget.FrameLayout")(owner.context)
        oval = jclass("android.graphics.drawable.GradientDrawable")()
        oval.setShape(1)
        oval.setColor(self.red)
        disc.setBackground(oval)
        mark = _mark_bitmap()
        if mark is not None:
            image = jclass("android.widget.ImageView")(owner.context)
            image.setImageBitmap(mark)
            image.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
            owner.tint(image, -1)
            place = jclass("android.widget.FrameLayout$LayoutParams")(-1, -1)
            place.setMargins(_dp(20), _dp(20), _dp(20), _dp(20))
            disc.addView(image, place)
        else:
            letter = owner.text_view(36, True)
            letter.setTextColor(-1)
            letter.setText("M")
            letter.setGravity(17)
            disc.addView(letter, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        column.addView(glowing(owner.context, disc, 84, 140, self.red), Params(_dp(140), _dp(140)))
        name = self.label(24, "text", True)
        name.setText("Mornye")
        name.setGravity(17)
        at = Params(-1, -2)
        at.topMargin = -_dp(12)
        column.addView(name, at)
        badge = owner.text_view(12, True)
        badge.setTextColor(self.red)
        badge.setText("LGPL-3.0")
        badge.setPadding(_dp(10), _dp(3), _dp(10), _dp(3))
        badge.setBackground(owner.rounded(with_alpha(self.red, 40), _dp(10)))
        at = Params(-2, -2)
        at.topMargin = _dp(6)
        column.addView(badge, at)
        text = self.label(15, "textSecondary")
        text.setSingleLine(False)
        text.setGravity(17)
        text.setLineSpacing(float(_dp(2)), 1.0)
        text.setText(tr("Поиск метаданных, управление расширениями и организация медиатеки.") + "\n"
                     + tr("Суккуб плеер берёт из Mornye расширения для скачивания, поиск метаданных и Mornye Link."))
        at = Params(-1, -2)
        at.topMargin = _dp(12)
        column.addView(text, at)
        column.setTag("m3e_keep")
        self.content.addView(column, Params(-1, -2))

    # -- rows

    def red_row(self, icons, title, subtitle, url):
        """A row of the player's list whose icon is Mornye's red, in Mornye's 40 dp box."""
        owner = self.owner
        box = jclass("android.widget.FrameLayout")(owner.context)
        if getattr(self.look, "key", None) == "m3e":
            box.setBackground(owner.rounded(with_alpha(self.red, 36), _dp(20)))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, icons)
        icon.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
        owner.tint(icon, self.red)
        box.addView(icon, jclass("android.widget.FrameLayout$LayoutParams")(_dp(22 if getattr(self.look, "key", None) == "m3e" else 24), _dp(22 if getattr(self.look, "key", None) == "m3e" else 24), 17))
        return self.link_row(box, title, subtitle, url)

    def person_row(self, name, github, what):
        """A contributor: their GitHub avatar (a person until it comes), name, what they did."""
        owner = self.owner
        side = max(40, self.look.row_cover - 8)
        avatar = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
        avatar.setRoundRadius(_dp(side) * 3 // 10)
        avatar.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(side) * 3 // 10))
        placeholder = None
        try:
            ident = owner.resource("msg_contacts")
            if ident:
                placeholder = owner.context.getResources().getDrawable(ident, None).mutate()
                placeholder.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(
                    owner.color("textSecondary"), jclass("android.graphics.PorterDuff$Mode").SRC_IN))
        except Exception as e:
            _log("mornye avatar placeholder: %s" % e)
        try:
            avatar.setImage("https://github.com/%s.png?size=120" % github, "%d_%d" % (side, side), placeholder)
        except Exception as e:
            _log("mornye avatar: %s" % e)
            if placeholder is not None:
                avatar.setImageDrawable(placeholder)
        return self.link_row(avatar, name, what, "https://github.com/" + github)

    def link_row(self, image, title, subtitle, url):
        action = (lambda *_: self.guarded(self.owner.open_url, url)) if url else None
        row, _, _ = self.item_row(self.content, title, subtitle, action=action, image=image)
        if url:
            row.setContentDescription(tr("%s, открыть ссылку") % title)
        return row

    # -- translators: chips on a card, wrapped by hand

    def translators(self):
        owner = self.owner
        is_m3e = getattr(self.look, "key", None) == "m3e"
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        card = jclass("android.widget.LinearLayout")(owner.context)
        card.setOrientation(1)
        card.setPadding(_dp(12), _dp(12), _dp(12), _dp(4))
        card.setTag("m3e_keep")
        if is_m3e:
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            card_bg = jclass("android.graphics.drawable.GradientDrawable")()
            card_bg.setShape(0)
            card_bg.setStroke(0, 0)
            card_bg.setCornerRadius(float(_dp(20)))
            card_bg.setColor(int(pal["surface_mid"]))
            card.setBackground(card_bg)
            self._m3e_translators_bg = card_bg
            self._m3e_translators_card = card
            self._m3e_chip_bgs = []
        else:
            card.setBackground(card_plate(owner, _dp(self.look.card_radius), self.look))
        room = owner.screen_width() - _dp(16 + 12) * 2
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
        place = Params(-1, -2)
        place.setMargins(_dp(16), _dp(4), _dp(16), _dp(4))
        self.content.addView(card, place)

    def retint(self):
        ExtScreen.retint(self)
        if getattr(self.look, "key", None) == "m3e" and getattr(self, "_m3e_translators_bg", None) is not None:
            from . import m3e
            pal = m3e.tonal_palette(self.owner.colors)
            self._m3e_translators_bg.setColor(int(pal["surface_mid"]))
            self._m3e_translators_card.invalidate()
            hi = int(pal["surface_highest"])
            for cbg, cview in getattr(self, "_m3e_chip_bgs", ()):
                cbg.setColor(hi)
                cview.invalidate()

    def translator_chip(self, name, language, url):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        chip = jclass("android.widget.LinearLayout")(owner.context)
        chip.setOrientation(0)
        chip.setGravity(16)
        chip.setPadding(_dp(8), _dp(6), _dp(12), _dp(6))
        if getattr(self.look, "key", None) == "m3e":
            from . import m3e
            pal = m3e.tonal_palette(owner.colors)
            cbg = jclass("android.graphics.drawable.GradientDrawable")()
            cbg.setShape(0)
            cbg.setStroke(0, 0)
            cbg.setCornerRadius(float(_dp(18)))
            cbg.setColor(int(pal["surface_highest"]))
            chip.setBackground(cbg)
            self._m3e_chip_bgs.append((cbg, chip))
        else:
            chip.setBackground(chip_plate(owner, self.look, False, _dp(18))[0])
        letter = owner.text_view(11, True)
        letter.setTextColor(self.red)
        letter.setText(name[:1].upper() or "?")
        letter.setGravity(17)
        disc = jclass("android.graphics.drawable.GradientDrawable")()
        disc.setShape(1)
        disc.setColor(with_alpha(self.red, 51))
        letter.setBackground(disc)
        chip.addView(letter, owner.params(22, 22))
        label = self.label(14, "text")
        label.setText(name)
        place = Params(-2, -2)
        place.setMarginStart(_dp(8))
        chip.addView(label, place)
        code = self.label(11, "textSecondary", True)
        code.setText(language)
        place = Params(-2, -2)
        place.setMarginStart(_dp(6))
        chip.addView(code, place)
        chip.setContentDescription(tr("%s, открыть ссылку") % name)
        self.click(chip, owner.open_url, url)
        width = (_dp(8 + 22 + 8 + 6 + 12) + int(label.getPaint().measureText(name))
                 + int(code.getPaint().measureText(language)) + 2)
        return chip, width


class MornyeView(LibraryView):
    """The Modules tab (once Downloads): the same stack of screens as the library; first the modules' menus
    (modules_ui.ModulesTab), the module mornye_search's screens over them. An opener of a module that is not there
    leads to its row in Settings -> Modules."""

    def first_screen(self, slowly=False):
        from .modules_ui import ModulesTab
        return ModulesTab(self, slowly=slowly)

    def shown(self):
        if self.fresh_till is None:
            self.fresh = False  # the modules' own rows tell of no change: only just filled are they as they should be
        self.catch_up()
        opened = getattr(self.stack[0], "opened", None) if self.stack else None
        if opened is not None:
            opened()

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
        self.player.edit_tags(path)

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

    def first_screen(self, slowly=False):
        opener = self.mornye_search("downloads_root")
        if opener is None:
            from .modules_ui import ModulesTab
            return ModulesTab(self, slowly=slowly)
        return opener(self)

    def shown(self):
        self.data.look()
        self.catch_up()

    def open_downloads(self):
        self.to_root()


class SearchView(MornyeView):
    """The Home tab in the middle of the dock (home_ui.HomeScreen): the library's search and its recent rows; with
    the module mornye_search the same words go to the services, whose search screens open on top."""

    def first_screen(self, slowly=False):
        from .home_ui import HomeScreen
        return HomeScreen(self, slowly)

    def shown(self):
        self.data.look()
        self.catch_up()

    def open_download_search(self):
        self.to_root()
