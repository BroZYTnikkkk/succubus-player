# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The player's Sound button (P-124): the transition between songs, the AutoMix mode and the skipping of intros and
outros, in a menu made like the client's own (BroNik 2026-12-17: the plain context menu, not a sheet); the phone's
own equalizer is the last row."""

from java import jint

from .i18n import tr


def keep(plugin, key, value):
    """A pick from the menu, kept at once; the next song's transition is planned again with it."""
    from . import vibes
    if key == vibes.MIX_KEY:
        vibes.set_mix_mode(plugin, value)
        return
    plugin.set_setting(key, value)
    transitions = getattr(plugin, "transitions", None)
    if transitions is not None:
        transitions.plan = None
        transitions.plan_asked = None
        transitions.song_started()
    player = getattr(plugin, "player", None)
    if player is not None and getattr(player, "queue_screen", None) is not None:
        player.queue_screen.sync_order_pills()


def open_menu(player, anchor):
    from . import vibes
    from .transitions import MIX_AUTOMIX, MIX_OFF
    plugin = player.plugin
    menu = player.order_menu(anchor, True)
    later = player.start_menu()

    def pick(key, value):
        menu.dismiss()
        keep(plugin, key, value)

    mode = int(plugin.get_setting("mix_mode", MIX_OFF))
    for value, label in enumerate((tr("Без перехода"), tr("Кроссфейд"), tr("AutoMix"))):
        player.checked(menu, mode == value, 0, label, later(lambda v=value: pick("mix_mode", v)))
    if mode == MIX_AUTOMIX:
        menu.addGap()
        submenu = menu.makeSwipeback()
        submenu.add(player.icon_id("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
        submenu.addGap()
        names, vibe = vibes.mix_names(), vibes.mix_mode(plugin)
        for m in vibes.MIX_ORDER:
            player.checked(submenu, m == vibe, 0, names[m], later(lambda v=m: pick(vibes.MIX_KEY, v)))
        submenu.addGap()
        skip = max(0, min(2, int(plugin.get_setting("automix_skip", 0))))
        try:
            submenu.addText(tr("Вступление и концовка"), jint(13))
        except Exception:
            pass  # a client without text rows: the three choices still say what they do
        for value, label in enumerate((tr("Целиком"), tr("Где звучит хорошо"), tr("Смело"))):
            player.checked(submenu, skip == value, 0, label, later(lambda v=value: pick("automix_skip", v)))
        menu.add(player.icon_id("msg_settings") or player.icon_id("msg_settings_old"), tr("Режим: %s") % names[vibe],
                 later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(player.icon_id("msg_arrowright"))
    menu.addGap()

    def equalizer():
        menu.dismiss()
        plugin.show_equalizer()

    menu.add(player.icon_id("msg_photo_settings") or player.icon_id("msg_settings"), tr("Эквалайзер телефона"),
             later(equalizer))
    player.show_menu(menu)
