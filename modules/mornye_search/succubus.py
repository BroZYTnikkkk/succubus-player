# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The extensions runtime comes from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""Mornye's search and downloads as a module of the player. Part of the player up to 0.68.

What it gives the player:
plugin.extensions: the extensions and the download queue (extensions.Extensions); the player's lyrics hook, the tag
    editor and the Downloads badge use it while it is there;
search_screen(owner, root, query, provider): the search through the services (dl_ui.DownloadSearchScreen); Home
    opens it with the words typed there and the service picked on its chip, and it searches at once;
search_providers(done): done((providers, provider)) on the UI thread: the services that search, the one in use
    (Home's chip «Mornye · Deezer»);
downloads_root(owner), downloads(owner), download_settings(owner): the Downloads tab and its screens; the tab shows
    only while the module is there;
extensions_screen(owner), catalog(owner), repos(owner), extension_screen(owner, ext): the extension screens;
remote(owner, kind, ext, item_id, preview, loaded): an album, artist or playlist of a service (remote_ui);
download_sheet(screen, item): the "Download from" sheet (rows.RemoteRows.pick_service);
install_extension(path): an .sflx tapped in a chat;
tab_menu:mornye_search(page): its menu in the player's Modules tab (downloads, search, extensions, settings).
The settings stay the player's own (download_folder, ext_*): they outlive the module's reinstall.
"""

from . import player

_state = {}


def setup(api):
    player.bind(api.plugin)
    from .extensions import Extensions

    plugin = api.plugin
    extensions = Extensions(plugin)
    plugin.extensions = extensions
    _state["extensions"] = extensions
    _state["plugin"] = plugin

    def search_screen(owner, root=False, query=None, provider=None):
        from .dl_ui import DownloadSearchScreen
        return DownloadSearchScreen(owner, root=root, query=query, provider=provider)

    def search_providers(done):
        from .dl_ui import DownloadSearchScreen
        extensions.work(DownloadSearchScreen.load_providers, lambda data: done((data[0], data[1])),
                        lambda text: player.names("common", "_log")[0]("search providers: %s" % text))

    def downloads_root(owner):
        from .dl_ui import DownloadsRoot
        return DownloadsRoot(owner)

    def downloads(owner):
        from .dl_ui import DownloadsScreen
        return DownloadsScreen(owner)

    def download_settings(owner):
        from .dl_ui import DownloadSettingsScreen
        return DownloadSettingsScreen(owner)

    def extensions_screen(owner):
        from .ext_screens import ExtensionsScreen
        return ExtensionsScreen(owner)

    def catalog(owner):
        from .ext_screens import CatalogScreen
        return CatalogScreen(owner)

    def repos(owner):
        from .ext_screens import ReposScreen
        return ReposScreen(owner)

    def extension_screen(owner, ext):
        from .ext_screens import ExtensionScreen
        return ExtensionScreen(owner, ext)

    def remote(owner, kind, ext, item_id, preview=None, loaded=None):
        from .remote_ui import RemoteScreen
        return RemoteScreen(owner, kind, ext, item_id, preview, loaded)

    def download_sheet(screen, item, target="phone"):
        from .dl_ui import DownloadSheet
        return DownloadSheet(screen, item, target)

    for name, value in (("search_screen", search_screen), ("search_providers", search_providers),
                        ("downloads_root", downloads_root),
                        ("downloads", downloads), ("download_settings", download_settings),
                        ("extensions_screen", extensions_screen), ("catalog", catalog), ("repos", repos),
                        ("extension_screen", extension_screen), ("remote", remote),
                        ("download_sheet", download_sheet), ("install_extension", extensions.install_path)):
        api.provide(name, value)

    def page(page):
        """Settings -> Modules -> this module: the way to its screens."""
        owner = page.screen.owner
        page.action(player.tr("Расширения"), player.tr("Сервисы для поиска, скачивания, текстов и тегов"),
                    lambda: owner.push(extensions_screen(owner)))
        page.action(player.tr("Скачивание"), player.tr("Качество, папка, сервисы по умолчанию"),
                    lambda: owner.push(download_settings(owner)))

    api.settings(page)

    def tab_menu(page):
        """The player's Modules tab: the module's menu there (the Downloads tab it had before 0.74)."""
        owner = page.screen.owner
        in_dock = getattr(owner, "downloads_in_dock", None)
        if in_dock is None or not in_dock():  # with the Downloads tab in the panel (0.74.9) the row is not needed
            count = extensions.active_count()
            page.action(player.tr("Загрузки"), player.tr("Качается: %d") % count if count else player.tr("Что качается и что уже скачано"),
                        owner.open_downloads, icons=("menu_download_round", "msg_download"))
        page.action(player.tr("Поиск в сервисах"), player.tr("Песни, альбомы и исполнители для скачивания"),
                    lambda: owner.push(search_screen(owner)), icons=("outline_search_1_24", "msg_search"))
        page.action(player.tr("Расширения"), player.tr("Сервисы для поиска, скачивания, текстов и тегов"),
                    lambda: owner.push(extensions_screen(owner)), icons=("msg_plugins", "msg_bots"))
        page.action(player.tr("Скачивание"), player.tr("Качество, папка, сервисы по умолчанию"),
                    lambda: owner.push(download_settings(owner)), icons=("msg_settings",))

    api.provide("tab_menu:" + api.id, tab_menu)


def teardown():
    extensions = _state.pop("extensions", None)
    plugin = _state.pop("plugin", None)
    if extensions is not None:
        try:
            extensions.close()
        except Exception:
            pass
    if plugin is not None and getattr(plugin, "extensions", None) is extensions:
        plugin.extensions = None
