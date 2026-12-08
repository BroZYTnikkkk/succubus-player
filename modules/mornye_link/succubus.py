# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Mornye Link comes from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""Mornye Link as a module of the player: the computer's library on the phone, the phone's songs on the computer,
and the remote for the computer's player. Part of the player up to 0.67.

What it gives the player:
link_screen(owner): Settings -> Mornye -> Mornye Link (link_ui.LinkScreen);
link_remote_screen(owner, saved): the computer's remote (link_remote_ui.LinkRemoteScreen), the player's button
    beside the header shows only while this is provided;
plugin.link_share: the phone's library shared with the computer (link_share.Share); the player's library tells it
    when its songs change (music.py).
The settings stay the player's own (link_server, link_device, link_share): they outlive the module's reinstall.
"""

from . import player

_state = {}


def app_class(name):
    from java import jclass
    loader = jclass("org.telegram.messenger.ApplicationLoader").applicationContext.getClassLoader()
    return jclass("java.lang.Class").forName(name, True, loader)


def setup(api):
    player.bind(api.plugin)
    from . import link_share, link_stream
    from base_plugin import MethodHook

    class SourceHook(MethodHook):
        """VideoPlayer.preparePlayer: a song from the computer starts from its empty marker file, and plays from
        the network (link_stream.stream_url)."""

        def before_hooked_method(self, param):
            try:
                uri = param.args[0]
                if uri is None or str(uri.getScheme()) != "file":
                    return
                url = link_stream.stream_url(api.plugin, str(uri.getPath()))
                if url is not None:
                    from java import jclass
                    param.args[0] = jclass("android.net.Uri").parse(url)
            except Exception as e:
                api.plugin.report("link source", e)

    method = app_class("org.telegram.ui.Components.VideoPlayer").getDeclaredMethod(
        "preparePlayer", app_class("android.net.Uri"), app_class("java.lang.String"))
    method.setAccessible(True)
    if not api.hook_method(method, SourceHook()):
        api.log("no hook on preparePlayer: songs from the computer will not play")

    share = link_share.Share(api.plugin)
    api.plugin.link_share = share
    _state["share"] = share
    if share.enabled():
        share.start()

    def open_link(owner):
        from .link_ui import LinkScreen
        return LinkScreen(owner)

    def open_remote(owner, saved):
        from .link_remote_ui import LinkRemoteScreen
        return LinkRemoteScreen(owner, saved)

    api.provide("link_screen", open_link)
    api.provide("link_remote_screen", open_remote)

    def page(page):
        """Settings -> Modules -> Mornye Link: the way to the Link screen itself."""
        page.action(player.tr("Открыть Mornye Link"), player.tr("Подключение к компьютеру, пульт, песни телефона на компьютере"),
                    lambda: page.screen.owner.push(open_link(page.screen.owner)))

    api.settings(page)
    api.provide("tab_menu:" + api.id, page)  # the same way in, in the player's Modules tab


def teardown():
    share = _state.pop("share", None)
    if share is not None:
        try:
            share.stop()
        except Exception:
            pass
        plugin = getattr(share, "plugin", None)
        if plugin is not None and getattr(plugin, "link_share", None) is share:
            plugin.link_share = None
    try:
        from . import link_stream
        link_stream.stop()
    except Exception:
        pass

