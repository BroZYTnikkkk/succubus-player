# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Icons the client does not have, drawn from paths once (never per frame). A name here is used like a drawable's
name in the icon lists (common.PANEL_TABS): where it is not known, the next name in the list is taken."""

from java import jclass, jint
from java.lang import Boolean as JBoolean, Float as JFloat

from .common import JINTS, _dp


def _house():
    """Home: an outlined house with a round-topped door (BroNik 2026-12-08), in a 24 dp box like the client's."""
    Path = jclass("android.graphics.Path")
    path = Path()
    path.moveTo(4.5, 10.2)
    path.lineTo(12.0, 4.0)
    path.lineTo(19.5, 10.2)
    path.lineTo(19.5, 18.5)
    path.quadTo(19.5, 20.0, 18.0, 20.0)
    path.lineTo(6.0, 20.0)
    path.quadTo(4.5, 20.0, 4.5, 18.5)
    path.close()
    path.moveTo(9.75, 20.0)
    path.lineTo(9.75, 15.25)
    path.arcTo(jclass("android.graphics.RectF")(9.75, 13.0, 14.25, 17.5), 180.0, 180.0, False)
    path.lineTo(14.25, 20.0)
    return path


def _loupe():
    path = jclass("android.graphics.Path")()
    path.addCircle(10.5, 10.5, 6.5, jclass("android.graphics.Path$Direction").CW)
    path.moveTo(15.4, 15.4)
    path.lineTo(20.0, 20.0)
    return path


def _play():
    """A play mark the clients may lack (AyuGram has no msg_play or player_play): a soft-cornered triangle."""
    path = jclass("android.graphics.Path")()
    path.moveTo(8.0, 5.5)
    path.lineTo(18.5, 12.0)
    path.lineTo(8.0, 18.5)
    path.close()
    return path


def _turn(back):
    """A ten-second skip: a round arrow, counter-clockwise for back; the "10" is drawn inside by its button."""
    path = jclass("android.graphics.Path")()
    flip = (lambda x: x) if back else (lambda x: 24.0 - x)
    path.arcTo(jclass("android.graphics.RectF")(4.5, 4.5, 19.5, 19.5), -80.0 if back else -100.0, 290.0 if back else -290.0, True)
    path.moveTo(flip(15.0), 7.1)
    path.lineTo(flip(13.3), 4.6)
    path.lineTo(flip(15.8), 2.9)
    return path


def _automix():
    """AutoMix (Apple Music's queue capsule): two streams merging upward into an arrow."""
    path = jclass("android.graphics.Path")()
    path.moveTo(7.0, 19.5)
    path.quadTo(7.0, 14.5, 12.0, 11.5)
    path.moveTo(17.0, 19.5)
    path.quadTo(17.0, 14.5, 12.0, 11.5)
    path.moveTo(12.0, 11.5)
    path.lineTo(12.0, 4.5)
    path.moveTo(8.5, 8.0)
    path.lineTo(12.0, 4.5)
    path.lineTo(15.5, 8.0)
    return path


PATHS = {"sculpt_house": (_house, 1.9), "sculpt_loupe": (_loupe, 1.8),
         "sculpt_back10": (lambda: _turn(True), 1.8), "sculpt_ahead10": (lambda: _turn(False), 1.8),
         "sculpt_automix": (_automix, 1.85),
         "sculpt_play": (_play, 2.2)}  # name -> (path in a 24 x 24 box, stroke width in that box)
FILLED = {"sculpt_play"}  # drawn filled, with the stroke rounding the corners

# The Succubus design's own thin icons (icon_paths.py, Tabler), standing in for the client's names everywhere the
# player draws an icon by name. "su_" names are the design's alone: elsewhere they are skipped for the next name.
SUCCUBUS = {
    "msg_arrowright": "chevron-right", "msg_download": "download", "menu_download_round": "download",
    "msg_played": "disc", "msg_list": "list-details", "msg_playlists": "list-details", "msg_delete": "trash",
    "ic_delete": "trash", "msg_retry": "refresh", "msg_bots": "robot", "msg_plugins": "puzzle",
    "msg_media": "picture-in-picture", "msg_info": "info-circle", "menu_info": "info-circle", "msg_settings": "settings",
    "msg_search": "search", "msg_link": "link", "msg_link2": "link", "msg_edit": "pencil", "msg_add": "plus",
    "msg_text_check": "check", "msg_check": "check", "msg_close": "x", "ic_close_white": "x", "msg_reset": "rotate",
    "msg_copy": "copy", "msg_contacts": "users", "menu_tag_edit": "tag", "ic_ab_other": "dots-vertical",
    "msg_sort": "arrows-sort", "msg2_sort": "arrows-sort", "msg_share": "share", "msg_remove": "circle-minus",
    "msg_photos": "photo", "msg_gallery": "library-photo", "msg_photo_settings": "adjustments-horizontal",
    "msg_message": "message", "msg_help": "help-circle", "msg_folders": "records-shelf", "msg2_folder": "folder",
    "msg2_devices": "link-devices", "menu_devices": "link-devices", "player_new_queue": "playlist",
    "player_new_shuffle": "arrows-shuffle", "player_new_next": "arrow-bar-to-up", "msg_shuffle": "arrows-shuffle",
    "msg_video": "movie", "msg_theme": "palette", "msg_palette": "palette", "msg_stats": "chart-bar",
    "msg_report": "flag", "msg_reorder": "menu-order", "msg_more": "dots", "msg_go_up": "chevron-up",
    "msg_go_down": "chevron-down", "ic_arrow_drop_down": "chevron-down", "msg_arrow_more": "chevron-down",
    "msg_customize": "sparkles", "msg_block": "ban", "msg_addfolder": "folder-plus", "menu_type": "typography",
    "msg_warning": "alert-triangle", "msg_voice_headphones": "headphones", "msg_timer": "clock",
    "msg_text_outline": "align-left", "msg_stories_save": "bookmark", "msg_select": "square-check", "msg_play": "player-play",
    "msg_photo_text2": "badge-cc", "msg_music": "music", "msg_leave": "logout", "msg_forward": "arrow-forward-up",
    "msg_filter": "filter", "msg_fave": "star", "msg_clear_recent": "history", "msg_clear": "eraser",
    "msg_channel": "git-branch", "msg_cancel": "circle-x", "msg_call_speaker": "volume", "msg_archive": "archive",
    "menu_select_quote": "quote", "msg_mute_period": "bell-off", "ic_ab_back": "arrow-left",
    # the design's own
    "su_visualizer": "waveform", "su_paste": "clipboard", "su_lyrics": "quote", "su_add": "circle-plus",
    "su_player": "player-play", "su_player_circle": "player-circle", "su_disc": "disc", "su_headphones": "headphones",
    "su_volume": "volume", "su_sound": "adjustments", "su_more": "dots-vertical",
    "su_all_songs": "music", "su_albums": "vinyl", "su_playlists": "playlist-add", "su_genres": "tag",
}
PLAYER_TAB = "player_tab_icon"  # setting: the Player tab's icon in the Succubus design, an index of PLAYER_ICONS
PLAYER_ICONS = ("player-play", "player-circle")


def use_player_icon(index):
    """The Player tab ("su_player") as a plain play mark or one inside a circle; the icons are drawn again after."""
    try:
        index = int(index)
    except (TypeError, ValueError):
        index = 0
    SUCCUBUS["su_player"] = PLAYER_ICONS[index] if 0 <= index < len(PLAYER_ICONS) else PLAYER_ICONS[0]


THIN = 1.75  # the stroke on the 24 unit grid: Tabler draws 2, the design's set is a little finer
# Tabler glyphs shared across every design where a client's fallback drawable is misleading (e.g. AyuGram 13.1.1).
SHARED = {
    "sculpt_lyrics": "quote",
    "sculpt_vis": "waveform",
    "sculpt_video": "movie",
    "sculpt_tabs": "menu-order",
    "sculpt_mini": "picture-in-picture",
    "sculpt_sound": "music",
}
_svg = {}


def _shared_path(name):
    icon = SHARED.get(name)
    if icon is None:
        return None
    from .icon_paths import PATHS as SVG
    data = SVG.get(icon)
    if data is None:
        return None
    path = _svg.get(icon)
    if path is None:
        from .common import sculpt_method
        parse = sculpt_method("sculpt.SvgPath", "parse")
        if parse is None:
            return None
        path = _svg[icon] = parse.invoke(None, data)
    return path


def _own_path(name):
    """The Succubus icon for name as a Path (read once, kept), or None outside that design or when not drawn."""
    from .looks import current
    if getattr(current(), "key", None) != "succubus":
        return None
    icon = SUCCUBUS.get(name)
    if icon is None:
        return None
    from .icon_paths import PATHS as SVG
    data = SVG.get(icon)
    if data is None:
        return None
    path = _svg.get(icon)
    if path is None:
        from .common import sculpt_method
        parse = sculpt_method("sculpt.SvgPath", "parse")
        if parse is None:
            return None
        path = _svg[icon] = parse.invoke(None, data)
    return path


def drawn(name):
    """A new drawable for one of PATHS, or the design's own icon for name, None for any other name."""
    entry = PATHS.get(name)
    if entry is None:
        try:
            path = _shared_path(name) or _own_path(name)
        except Exception:
            path = None
        if path is None:
            return None
        entry = (lambda: path, THIN)
    make, width = entry
    from .common import sculpt_method
    icon = sculpt_method("sculpt.SvgPath", "icon")
    if icon is not None:
        return icon.invoke(None, make(), JFloat(width), JINTS[_dp(24)], JBoolean(name in FILLED))
    shape = jclass("android.graphics.drawable.ShapeDrawable")(jclass("android.graphics.drawable.shapes.PathShape")(make(), 24.0, 24.0))
    Paint = jclass("android.graphics.Paint")
    paint = shape.getPaint()
    paint.setAntiAlias(True)
    paint.setStyle(Paint.Style.FILL_AND_STROKE if name in FILLED else Paint.Style.STROKE)
    paint.setStrokeWidth(width)
    paint.setStrokeCap(Paint.Cap.ROUND)
    paint.setStrokeJoin(Paint.Join.ROUND)
    paint.setColor(jint(-16777216))
    shape.setIntrinsicWidth(_dp(24))
    shape.setIntrinsicHeight(_dp(24))
    return shape
