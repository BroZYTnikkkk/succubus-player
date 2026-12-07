# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The extensions runtime comes from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""Mornye's search and downloads as a module of the player. Part of the player up to 0.68.

What it gives the player:
plugin.extensions: the extensions and the download queue (extensions.Extensions); the player's lyrics hook, the tag
    editor and the Downloads badge use it while it is there;
search_screen(owner, root): the Search tab's search through the services (dl_ui.DownloadSearchScreen); without the
    module the tab searches the library;
downloads_root(owner), downloads(owner), download_settings(owner): the Downloads tab and its screens; the tab shows
    only while the module is there;
extensions_screen(owner), catalog(owner), repos(owner), extension_screen(owner, ext): the extension screens;
remote(owner, kind, ext, item_id, preview, loaded): an album, artist or playlist of a service (remote_ui);
download_sheet(screen, item): the "Download from" sheet (rows.RemoteRows.pick_service);
install_extension(path): an .sflx tapped in a chat.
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

    def search_screen(owner, root=False):
        from .dl_ui import DownloadSearchScreen
        return DownloadSearchScreen(owner, root=root)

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

    def download_sheet(screen, item):
        from .dl_ui import DownloadSheet
        return DownloadSheet(screen, item)

    for name, value in (("search_screen", search_screen), ("downloads_root", downloads_root),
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
