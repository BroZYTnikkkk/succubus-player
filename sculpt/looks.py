# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""How the tabs' screens look in each design: headers, rows, chips, buttons, empty states, the queue.

A style (styles.py) names its Look; Player hands it to the screens' builders (library_ui.set_look) whenever the design
is made or changes. Numbers are dp and sp. Corners go through library_ui.shaped() like every other corner, so they
are the design's base radii, scaled by its shape_scale. Colors are never here: every screen takes the player's
colors (the cover's), so the backdrop, the cover colors and the glass work over any look.

Sources are listed in REDESIGN.md.
"""

from java import jclass


class Look:
    """Sculpt: the plugin's own look, as it was before the designs reached the tabs."""

    key = "sculpt"
    # headers: the first screen of a tab (big) and the screens under it
    big_sp = 28.0
    big_heavy = False  # True: the display weight (800) instead of bold
    big_below = False  # True: a "large title" on its own line under the row of buttons
    title_sp = 20.0
    title_heavy = False
    title_below = False
    # names of the parts of a screen ("Недавно добавленные", "Где открывать плеер")
    section_sp = 14.0
    section_role = "accent"
    section_heavy = False
    preview_sp = 17.0  # the heads of the library's rows of covers and of the search's cards
    preview_heavy = False
    card_head_sp = 20.0
    more = "words"  # what opens the whole part: "words" + arrow in the accent, "muted" words, "pill" outlined, "arrow" after the name, "icon" a round button at the end
    # rows of songs, albums and authors
    row_h = 64
    row_cover = 48
    row_radius = 8
    row_pad = 16
    row_gap = 12
    row_title_sp = 16.0
    row_sub_sp = 13.0
    row_title_bold = False
    divider = False  # a hairline between rows, from the text on
    # places to go (Все песни, Вид плеера ...)
    nav_plate = "tonal"  # the color under a "plate", "square" or "tile" icon: "tonal" or "surfaceContainer"
    nav_icon = "plate"  # "plate" round tonal, "square" rounded tonal, "tile" a big square, "bare" the icon alone, "accent" the icon in the accent
    nav_h = 56
    nav_sp = 16.0
    nav_arrow = True
    nav_divider = False
    settings_tiles = False  # the settings' first screen: its looks and parts as plates in a grid, not rows
    # the library's first screen
    groups = "tiles"  # authors, albums, genres: "tiles", "chips" (a row of filters), "rows" (places to go)
    tile_size = 120
    tile_radius = 12
    tile_gap = 12  # between the covers of a row that scrolls sideways
    tile_title_sp = 14.0  # the two lines under a cover
    tile_title_bold = True
    tile_sub_sp = 0.0  # 0: 13 sp, 12 under small covers
    section_gap = 8  # over the head of each row of covers
    previews = "carousel"  # recent songs: "carousel" or "grid" (two columns)
    mix_style = "art"  # Home's mixes: "art" squares of covers (mix_art.py), "banner" Mornye's tall cards (mix_banner.py)
    playlists = ""  # mixes and playlists as the design's own app has them (playlist_looks.py); "": our own pictures
    grid_max = 4
    # fields and buttons
    field_h = 48
    field_radius = 24
    home_field_h = 52  # the search field on Home (44 with field_line)
    field_fill = "container"  # "container", or "inverse": the text's color under the background's
    shuffle = "tint"  # "tint" a pale accent pill, "filled" the accent, "inverse", "circle" an icon on a round accent, "wide" a whole row
    shuffle_radius = 22
    chip_h = 40
    chip_radius = 20
    chip_on = "tint"  # a chosen chip: "tint" (stronger accent), "accent", "inverse"
    card_radius = 20  # plates that hold rows (search results, recent searches)
    button_radius = 18  # small buttons at the end of rows
    segments = "capsule"  # the switch on top of Settings: "capsule", "chips", "ios", "connected"
    # empty states
    empty_icon = False
    empty_sp = 15.0
    empty_bold = False
    # the queue
    queue_cover = 56
    queue_radius = 8
    queue_current = "plate"  # "plate" pale accent, "tonal", "accent" (only the words), "band" (a band edge to edge), "card" (accent fading out)
    queue_plate_radius = 14
    queue_inset = 0  # how far the plate stays off the edges
    queue_divider = False
    queue_bold = False  # the playing song's title in bold
    queue_picker = "frame"  # "frame" outlined, "plain" a big title, "tonal", "chip", "card"
    queue_picker_sp = 20.0
    queue_field = "line"  # the search under the queue: "line" over it, or "plate"
    queue_order_pills = False  # Shuffle / Repeat / Endless pills at the top of Queue (MornyeLook)
    queue_mini = False  # without the Player button: the mini player stays at the bottom of the Queue, open whole (fold.py)
    # the mini player over the tabs (mini_player.py); Material 3 Expressive has its own capsule there
    mini_h = 56
    mini_side = 20  # from the screen's sides; 0: a bar edge to edge right on the tab bar (upright only)
    mini_gap = 8  # over the tab bar
    mini_radius = 14
    mini_cover = 40
    mini_cover_radius = 8
    mini_fill = "surfaceContainer"  # or "tonal", more of the cover's color
    mini_line = "accent"  # the progress: "accent" or "text"
    mini_line_side = 0  # how far it stays off the card's sides
    # Succubus (BroNik 2026-12-09): cards as dark glass with a hairline, search fields as one line with the loupe,
    # buttons as spaced capitals with a short mark under the main one, as under the chosen tab of the dock
    glass = False
    field_line = False
    button_mark = False
    # Material 3 Expressive (P-148): off/None in all other looks
    outline = True  # False: zero borders/outlines; hierarchy strictly via tonal surfaces
    segmented_lists = False  # True: segmented cards (outer/inner radii + gap) and separate playing capsule
    list_outer_radius = None
    list_inner_radius = None
    list_gap = None
    compact_row_h = None
    sheet_radius = None
    split_shuffle = False  # True: SplitButton for Shuffle + dropdown
    m3e_loader = False  # True: M3E shape-morphing loading indicator


class ClassicLook(Look):
    key = "classic"


class ExpressiveLook(Look):
    """Material 3 Expressive (m3.material.io, May 2025): zero borders/outlines, tonal surface hierarchy,
    segmented grouped lists (20 dp outer / 4 dp inner / 2 dp gap), SplitButton shuffle, connected segments,
    and M3E morphing loader."""

    key = "m3e"
    playlists = "m3e"
    preview_sp = 22.0
    card_head_sp = 22.0
    big_sp = 32.0
    big_heavy = True
    big_below = True
    title_sp = 22.0
    section_sp = 14.0
    section_heavy = True
    more = "icon"
    outline = False
    divider = False
    nav_divider = False
    queue_divider = False
    segmented_lists = True
    list_outer_radius = 20
    list_inner_radius = 4
    list_gap = 2
    compact_row_h = 60
    row_h = 72
    row_cover = 52
    row_radius = 12
    row_gap = 12
    row_sub_sp = 14.0
    nav_icon = "square"
    nav_arrow = True
    nav_h = 64
    tile_size = 124
    tile_radius = 24
    field_h = 52
    field_radius = 26
    sheet_radius = 32
    shuffle = "filled"
    shuffle_radius = 24
    split_shuffle = True
    m3e_loader = True
    chip_h = 36
    chip_radius = 8
    chip_on = "accent"
    card_radius = 24
    button_radius = 20
    segments = "connected"
    empty_icon = True
    empty_sp = 16.0
    queue_cover = 52
    queue_radius = 12
    queue_current = "tonal"
    queue_plate_radius = 20
    queue_inset = 0
    queue_bold = True
    queue_picker = "tonal"
    queue_picker_sp = 22.0
    queue_field = "plate"


class MornyeWebLook(Look):
    """Mornye as its web prototype drew it (Mornye-player/.../assets/app.html), kept for Succubus, which grew from it: .top h1 30px/800, .sec h3 19px/750 with the accent link,
    .item 50px art at 10px, .chip 34px pills (on = text color), .btn 44px at 12px, .row .ri 34px icons at 10px,
    .empty with a 56px icon, .qcard (the playing song) fading from the accent."""

    key = "mornye"
    preview_sp = 19.0
    preview_heavy = True
    card_head_sp = 19.0
    nav_plate = "surfaceContainer"
    big_sp = 30.0
    big_heavy = True
    title_sp = 20.0
    section_sp = 19.0
    section_role = "text"
    section_heavy = True
    row_h = 66
    row_cover = 50
    row_radius = 10
    row_pad = 20
    row_gap = 13
    row_title_sp = 15.0
    row_title_bold = True
    nav_icon = "square"
    nav_divider = True
    groups = "chips"
    tile_size = 128
    tile_radius = 14
    field_h = 44
    field_radius = 22
    shuffle = "filled"
    shuffle_radius = 12
    chip_h = 34
    chip_radius = 17
    chip_on = "inverse"
    card_radius = 18
    button_radius = 12
    empty_icon = True
    queue_cover = 50
    queue_radius = 10
    queue_current = "card"
    queue_plate_radius = 18
    queue_inset = 8
    queue_bold = True
    queue_picker = "card"
    queue_field = "plate"


class MornyeLook(MornyeWebLook):
    """Mornye as the Flutter app draws it (lib/theme/mornye_theme.dart, ID-16): iOS-like large titles, shelves headed
    by the name with a small chevron, 156 dp covers at 10 dp with two plain 13 sp lines, the library's places as
    bare-icon rows with hairlines, flat song rows at 6 dp, the playing song marked by the accent only."""

    big_sp = 34.0  # headerExpandedTitleSize
    big_below = True
    preview_sp = 17.0  # titleMedium, w600
    preview_heavy = False
    card_head_sp = 17.0
    more = "arrow"
    section_gap = 20
    section_sp = 17.0
    section_heavy = False
    tile_size = 156
    tile_radius = 10  # radiusCover
    tile_gap = 16
    tile_title_sp = 13.0
    tile_title_bold = False
    tile_sub_sp = 13.0
    mix_style = "banner"
    playlists = "mornye"
    row_cover = 52
    row_radius = 6  # radiusThumb
    row_pad = 16  # rowPaddingH
    row_gap = 12  # rowIconGap
    row_title_sp = 16.0
    row_title_bold = False
    divider = True
    groups = "rows"
    nav_icon = "bare"
    nav_h = 52
    nav_sp = 17.0
    nav_divider = True
    home_field_h = 44
    card_radius = 12  # radiusCard
    button_radius = 12  # radiusControl
    queue_cover = 52
    queue_radius = 6
    queue_current = "accent"
    queue_divider = True
    queue_bold = False
    queue_order_pills = True
    mini_side = 16
    mini_radius = 11
    mini_cover_radius = 6


class SuccubusLook(MornyeWebLook):
    """Succubus: Mornye's screens, but authors, albums and genres as Sculpt's three tiles under the places to go
    (P-34, BroNik), not a row of chips over them."""

    key = "succubus"
    groups = "tiles"
    settings_tiles = True  # BroNik 2026-12-08: plates for the main places, rows for the rest
    glass = True
    field_line = True
    button_mark = True
    field_h = 40
    card_radius = 12
    tile_radius = 12
    button_radius = 12
    shuffle = "mark"
    mini_radius = 12
    mini_cover_radius = 6
    mini_line_side = 14


class SpotifyLook(Look):
    """In the spirit of Spotify: dense rows, square covers, big heavy titles, filter chips over the library, the
    round play-shaped button. The player's own accent instead of the brand green."""

    key = "spotify"
    queue_mini = True
    playlists = "spotify"
    preview_sp = 22.0
    preview_heavy = True
    card_head_sp = 22.0
    big_sp = 26.0
    big_heavy = True
    title_sp = 28.0
    title_heavy = True
    title_below = True
    section_sp = 22.0
    section_role = "text"
    section_heavy = True
    more = "muted"
    row_h = 58
    row_cover = 48
    row_radius = 4
    row_gap = 12
    row_sub_sp = 14.0
    nav_icon = "tile"
    nav_h = 68
    nav_arrow = False
    groups = "chips"
    tile_size = 136
    tile_radius = 6
    field_h = 48
    field_radius = 6
    field_fill = "inverse"
    shuffle = "circle"
    chip_h = 32
    chip_radius = 16
    chip_on = "accent"
    card_radius = 8
    button_radius = 16
    segments = "chips"
    empty_sp = 18.0
    empty_bold = True
    queue_cover = 48
    queue_radius = 4
    queue_current = "accent"
    queue_picker = "plain"
    queue_picker_sp = 24.0
    mini_side = 8
    mini_radius = 18
    mini_cover_radius = 11
    mini_fill = "tonal"
    mini_line = "text"
    mini_line_side = 8


class YouTubeMusicLook(Look):
    """In the spirit of YouTube Music: filter chips on top, big carousels, outlined "more" pills, the shuffle
    button filled with the text's color, chosen chips inverted."""

    key = "ytmusic"
    playlists = "ytmusic"
    preview_sp = 22.0
    preview_heavy = True
    card_head_sp = 22.0
    big_sp = 24.0
    title_sp = 20.0
    section_sp = 22.0
    section_role = "text"
    section_heavy = True
    more = "pill"
    row_h = 64
    row_cover = 48
    row_radius = 6
    row_sub_sp = 14.0
    nav_icon = "bare"
    nav_arrow = False
    groups = "chips"
    tile_size = 156
    tile_radius = 6
    field_h = 44
    field_radius = 22
    shuffle = "inverse"
    chip_h = 32
    chip_radius = 8
    chip_on = "inverse"
    card_radius = 12
    segments = "chips"
    empty_icon = True
    queue_cover = 48
    queue_radius = 6
    queue_current = "band"
    queue_plate_radius = 0
    queue_bold = True
    queue_picker = "chip"
    queue_picker_sp = 16.0
    queue_field = "plate"
    mini_h = 64
    mini_side = 0
    mini_cover = 44
    mini_line = "text"


class AppleMusicLook(Look):
    """In the spirit of Apple Music: large titles on every screen, hairlines between rows, places to go as a plain
    list with chevrons, recent albums in a grid, the segmented control, a wide shuffle button."""

    key = "apple"
    queue_mini = True
    playlists = "apple"
    preview_sp = 22.0
    preview_heavy = True
    card_head_sp = 22.0
    big_sp = 34.0
    big_heavy = True
    big_below = True
    title_sp = 30.0
    title_heavy = True
    title_below = True
    section_sp = 22.0
    section_role = "text"
    section_heavy = True
    more = "arrow"
    row_h = 60
    row_cover = 48
    row_radius = 8
    row_sub_sp = 14.0
    divider = True
    nav_icon = "accent"
    nav_h = 50
    nav_sp = 18.0
    nav_divider = True
    groups = "rows"
    previews = "grid"
    tile_radius = 10
    field_h = 38
    field_radius = 10
    shuffle = "wide"
    shuffle_radius = 10
    chip_h = 32
    chip_radius = 10
    chip_on = "accent"
    card_radius = 12
    button_radius = 10
    segments = "ios"
    empty_icon = True
    empty_sp = 17.0
    queue_cover = 48
    queue_radius = 8
    queue_current = "accent"
    queue_divider = True
    queue_bold = True
    queue_picker = "plain"
    queue_picker_sp = 28.0
    queue_field = "plate"
    mini_side = 12
    mini_radius = 19
    mini_cover_radius = 10
    mini_line = "text"
    mini_line_side = 14


_faces = {}


def face(heavy):
    """exteraGram's bold face, or its display weight (800) for heavy titles (Android 9+)."""
    found = _faces.get(heavy)
    if found is None:
        found = jclass("org.telegram.messenger.AndroidUtilities").bold()
        if heavy:
            try:
                found = jclass("android.graphics.Typeface").create(found, 800, False)
            except Exception:
                pass
        _faces[heavy] = found
    return found


_current = {"look": Look}


def use(look):
    """The design's look for every screen built from now on (Player, when the design is made or changes)."""
    _current["look"] = look if look is not None else Look


def current():
    return _current["look"]
