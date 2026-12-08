# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The "About Mornye" screen credits Mornye by zarzet (GNU LGPL v3.0); code taken from Mornye keeps that license.

from java import jclass

from .i18n import tr
from .common import _dp
from .library_ui import LibraryView, Screen

MORNYE_LINKS = (
    (tr("Mornye на GitHub"), "https://github.com/mornyeapp/Mornye"),
    (tr("Mornye Desktop на GitHub"), "https://github.com/mornyeapp/Mornye-Desktop"),
    (tr("Новости Mornye в Telegram"), "https://t.me/mornyeupdates"),
    (tr("Сообщество Mornye в Telegram"), "https://t.me/mornyecommunity"),
)
MORNYE_SUPPORT = (
    ("Ko-fi", "https://ko-fi.com/zarzet"),
    ("GitHub Sponsors", "https://github.com/sponsors/zarzet"),
)
MORNYE_CONTRIBUTORS = "Amonoman, Ruubiiiii, binimum, sachinsenal0x64, Pedro Marcondes, Serhii Ilchenko"


class AboutScreen(Screen):
    """Who made Mornye, where to find it, its license."""

    def __init__(self, owner):
        super().__init__(owner, tr("О Mornye"))
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        page.addView(self.header())
        scroll = jclass("android.widget.ScrollView")(owner.context)
        scroll.setVerticalScrollBarEnabled(False)
        scroll.setOverScrollMode(2)
        content = LinearLayout(owner.context)
        content.setOrientation(1)
        content.setPadding(0, _dp(8), 0, _dp(24))
        scroll.addView(content)
        page.addView(scroll, Params(-1, 0, 1.0))
        self.view = page
        self.content = content

        name = self.label(40, "text", True)
        name.setText("Mornye")
        self.text_block(name, 0)
        about = self.label(15, "textSecondary")
        about.setSingleLine(False)
        about.setText(tr("Музыкальный плеер для Android и компьютера. Суккуб плеер берёт из него расширения для скачивания, "
                      "поиск метаданных и Mornye Link."))
        self.text_block(about, 8)

        self.section(tr("Автор"))
        self.pair("zarzet", "© 2026 Zarz Eleutherius")
        self.section(tr("Участники"))
        people = self.label(15, "text")
        people.setSingleLine(False)
        people.setText(MORNYE_CONTRIBUTORS)
        self.text_block(people, 0)
        self.section(tr("Ссылки"))
        for title, url in MORNYE_LINKS:
            self.link(title, url)
        self.section(tr("Поддержать автора"))
        for title, url in MORNYE_SUPPORT:
            self.link(title, url)
        self.section(tr("Лицензия"))
        license_text = self.label(15, "text")
        license_text.setSingleLine(False)
        license_text.setText(tr("GNU LGPL v3.0. Код из Mornye в «Суккуб плеере» распространяется на тех же условиях и с указанием авторства."))
        self.text_block(license_text, 0)

    def text_block(self, view, top):
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(20), _dp(top), _dp(20), 0)
        self.content.addView(view, place)

    def section(self, title):
        label = self.label(14, "accent", True)
        label.setText(title)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(20), _dp(24), _dp(20), _dp(4))
        self.content.addView(label, place)

    def pair(self, first, second):
        top = self.label(16, "text")
        top.setText(first)
        self.text_block(top, 0)
        bottom = self.label(13, "textSecondary")
        bottom.setText(second)
        self.text_block(bottom, 2)

    def link(self, title, url):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), 0, _dp(16), 0)
        row.setBackground(owner.selector(0))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("msg_link", "msg_link2"))
        self.tint_icon(icon, "icon")
        row.addView(icon, owner.params(24, 24))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.label(16, "text")
        name.setText(title)
        column.addView(name)
        address = self.label(13, "textSecondary")
        address.setText(url.replace("https://", ""))
        column.addView(address)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(16))
        row.addView(column, place)
        row.setContentDescription(tr("%s, открыть ссылку") % title)
        self.click(row, owner.open_link, url)
        self.content.addView(row, Params(-1, _dp(60)))


class MornyeView(LibraryView):
    """The Modules tab (once Downloads): the same stack of screens as the library; first the modules' menus
    (modules_ui.ModulesTab), the module mornye_search's screens over them. An opener of a module that is not there
    leads to its row in Settings -> Modules."""

    def first_screen(self):
        from .modules_ui import ModulesTab
        return ModulesTab(self)

    def shown(self):
        self.data_changed()

    def mornye_search(self, name="search_screen"):
        """What the module mornye_search provides under this name, None without the module."""
        modules = getattr(self.plugin, "modules", None)
        return modules.get(name) if modules is not None else None

    def open_module_screen(self, name, *args):
        opener = self.mornye_search(name)
        if opener is None:
            self.plugin.open_setting_link("module.mornye_search")
            return
        self.push(opener(self, *args))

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

    def open_remote(self, kind, ext, item_id, preview=None, loaded=None):
        if not ext or not item_id:
            self.plugin.bulletin(self.player.sheet, "info", tr("Сервис не дал ссылку на это."))
            return
        self.open_module_screen("remote", kind, ext, item_id, preview, loaded)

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
