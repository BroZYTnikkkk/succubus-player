# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Mixes and playlists as each design's own app draws them (P-128, BroNik 2026-12-17). looks.Look.playlists picks:

    m3e      tonal cards with the cover cut to a cookie; a segmented list; a wide play button with two tonal ones
    spotify  the cover with a colored edge and the name on it; dense rows; the cover's color behind the page's top,
             the name at the left, the round play button at the right end
    ytmusic  four covers with the name on them and its authors under; a grid; everything centered, play in the middle
    apple    tall cards, the cover over a panel in its color; a list of big covers with chevrons; two wide buttons
    mornye   a grid with two plain lines (its mixes and headers are in mix_banner.py and home_ui.mornye_mix_header)

Succubus and Sculpt keep the pictures made for them (mix_art.py); their looks leave the choice empty."""

from android_utils import run_on_ui_thread
from java import jarray, jclass, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from .common import _dp, _log, run_on_work, sculpt_method
from .i18n import tr

WHITE = -1
BLACK = -16777216
PLAY = ("msg_play", "player_play", "sculpt_play")
SHUFFLE = ("player_new_shuffle", "player_shuffle", "msg_shuffle")
CENTER_H, CENTER, MIDDLE = 1, 17, 16  # Gravity: center_horizontal, center, center_vertical
BLUR = (6, 16)  # a page's wash: so few pixels, stretched over it, are a blur by themselves


def _params(width, height, weight=0.0, top=0, start=0, end=0, bottom=0):
    """LinearLayout's, all in dp; the sizes -1 and -2 stay as they are."""
    size = lambda value: value if value < 0 else _dp(value)
    place = jclass("android.widget.LinearLayout$LayoutParams")(size(width), size(height), float(weight))
    place.topMargin, place.bottomMargin = _dp(top), _dp(bottom)
    place.setMarginStart(_dp(start))
    place.setMarginEnd(_dp(end))
    return place


def _at(width, height, gravity=0x33, left=0, top=0, right=0, bottom=0):  # 0x33: top | left
    size = lambda value: value if value < 0 else _dp(value)
    place = jclass("android.widget.FrameLayout$LayoutParams")(size(width), size(height))
    place.gravity = gravity
    place.setMargins(_dp(left), _dp(top), _dp(right), _dp(bottom))
    return place


def _linear(context, vertical=True, gravity=None):
    view = jclass("android.widget.LinearLayout")(context)
    view.setOrientation(1 if vertical else 0)
    if gravity is not None:
        view.setGravity(gravity)
    return view


def _frame(context):
    return jclass("android.widget.FrameLayout")(context)


def _plain(context):
    return jclass("android.view.View")(context)


def _icon(owner, names, fit=False):
    view = jclass("android.widget.ImageView")(owner.context)
    owner.set_icon(view, names)
    kind = jclass("android.widget.ImageView$ScaleType")
    view.setScaleType(kind.FIT_CENTER if fit else kind.CENTER)
    return view


def _gradient(colors):
    Orientation = jclass("android.graphics.drawable.GradientDrawable$Orientation")
    return jclass("android.graphics.drawable.GradientDrawable")(Orientation.TOP_BOTTOM, jarray(jint)(list(colors)))


def _clear(color, alpha):
    return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(color, int(alpha))


def _dark(color, amount=0.35):
    """A cover's color as a plate under white words: dark enough for any cover."""
    Utils = jclass("androidx.core.graphics.ColorUtils")
    color = Utils.blendARGB(color, BLACK, float(amount))
    for _ in range(8):
        if float(Utils.calculateLuminance(color)) <= 0.2:
            break
        color = Utils.blendARGB(color, BLACK, 0.2)
    return color


# -- M3E: a plate's corners answer the finger (M3eControls' springs)

def _morph(screen, view, role, top, bottom, press):
    attach = sculpt_method("sculpt.M3eControls", "attachRowMorph")
    if attach is None:
        screen.back(view, role, _dp(top))
        return
    color = JInteger(screen.owner.color(role))
    attach.invoke(None, view, JInteger(top), JInteger(bottom), JInteger(press), JInteger(top), color, color,
                  JBoolean(False))
    screen.morphs = list(screen.morphs) + [(view, role)]


def retint(screen):
    """New colors for the plates _morph made (Screen.retint knows only its own)."""
    paint = sculpt_method("sculpt.Repaint", "morphs")
    if paint is not None and screen.morphs:
        paint.invoke(None, screen.views_of("morphs", screen.morphs, 0),
                     jarray(jint)([int(screen.owner.color(role)) for _, role in screen.morphs]))


def release(screen):
    drop = sculpt_method("sculpt.M3eControls", "releasePressMorph")
    for view, _ in screen.morphs if drop is not None else ():
        drop.invoke(None, view)
    screen.morphs = ()


# -- a cover's color and its wash

def tone(owner, path, done, wash=False):
    """done(color or None, picture or None) on the UI thread: the cover's color, and for a page's top the cover in a
    few pixels, fading downward."""
    if path is None:
        done(None, None)
        return
    covers = owner.plugin.music.covers

    def work():
        from .mix_art import cover_color
        color = picture = None
        try:
            known, jpg = covers.cached(path)
            if not known:
                covers.ensure(path)
                known, jpg = covers.cached(path)
            if jpg is not None:
                color = cover_color(jpg)
                picture = _wash(jpg) if wash else None
        except Exception as e:
            _log("playlist color: %s" % e)
        run_on_ui_thread(lambda: done(color, picture))

    run_on_work(work)


def _wash(jpg):
    """The cover in BLUR's pixels: nothing at the very top (the status bar over it is not this page's), strongest
    behind the picture, nothing again under the header."""
    Bitmap = jclass("android.graphics.Bitmap")
    options = jclass("android.graphics.BitmapFactory$Options")()
    options.inSampleSize = 16
    whole = jclass("android.graphics.BitmapFactory").decodeFile(jpg, options)
    if whole is None:
        return None
    width, height = BLUR
    small = Bitmap.createScaledBitmap(whole, width, height, True)
    pixels = jarray(jint)(width * height)
    small.getPixels(pixels, 0, width, 0, 0, width, height)
    out = []
    for index, color in enumerate(pixels):
        row = index // width
        part = row / 2.0 if row < 2 else max(0.0, 1.0 - (row - 2) / float(height - 5))
        value = (int(150 * part) << 24) | (int(color) & 0xFFFFFF)
        out.append(value - 0x100000000 if value > 0x7FFFFFFF else value)
    return Bitmap.createBitmap(jarray(jint)(out), width, height, jclass("android.graphics.Bitmap$Config").ARGB_8888)


# -- covers

def collage(owner, side, radius, parts=4):
    """(view, fill(tracks)): four covers, or one when there are fewer albums; a list's own picture in these apps."""
    from .mix_art import pick_covers
    art = _frame(owner.context)
    art.setClipToOutline(True)
    art.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(radius)))
    state = {"paths": None}

    def fill(tracks):
        paths = pick_covers(tracks, parts)
        if len(paths) < 4:
            paths = paths[:1] or [None]
        if paths == state["paths"]:
            return
        state["paths"] = paths
        art.removeAllViews()
        four = len(paths) == 4
        cell = side // 2 if four else side
        for index, path in enumerate(paths):
            image = owner.cover_view(0, cell)
            owner.bind_cover(image, path, cell)
            art.addView(image, _at(cell if four else -1, cell if four else -1, left=(index % 2) * cell,
                                   top=(index // 2) * cell))

    return art, fill


def cookie(owner, side):
    """(view, fill(tracks)): one cover cut to M3E's cookie."""
    holder = _frame(owner.context)
    image = owner.cover_view(0, side)
    cut = sculpt_method("sculpt.Shaped", "cookie")
    if cut is not None:
        cut.invoke(None, holder, image)
    else:
        holder.setClipToOutline(True)
        holder.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(side // 4)))
        holder.addView(image, _at(-1, -1))
    return holder, lambda tracks: owner.bind_cover(image, _first(tracks), side)


def _first(tracks):
    from .mix_art import pick_covers
    return (pick_covers(tracks, 1) or [None])[0]


# -- Home's mixes

def mix_card(screen, open_mix, play_mix):
    """{"view", "mix", "bind"(mix)}; the views stay, bind gives them another day's mix."""
    make = {"m3e": _m3e_card, "spotify": _spotify_card, "ytmusic": _ytmusic_card, "apple": _apple_card}
    held = {"mix": None}
    make[screen.look.playlists](screen, held, lambda: open_mix(held["mix"]), lambda: play_mix(held["mix"]))
    return held


def _white(screen, size, lines=1, gravity=None, bold=True):
    """Words over a picture or a cover's color."""
    view = screen.owner.text_view(size, bold)
    view.setTextColor(WHITE)
    view.setSingleLine(lines == 1)
    view.setMaxLines(lines)
    view.setIncludeFontPadding(False)
    if gravity is not None:
        view.setGravity(gravity)
    return view


def _caption(screen, column, size, lines=2, top=8):
    view = screen.label(size, "textSecondary")
    view.setSingleLine(lines == 1)
    view.setMaxLines(lines)
    column.addView(view, _params(-1, -2, top=top))
    return view


def _tinted(screen, held, mix, paint):
    """paint(color) with the accent now and with the cover's color once it is read."""
    paint(screen.owner.color("accent"))

    def came(color, _):
        if held["mix"] is mix and color is not None:
            paint(color)

    tone(screen.owner, _first(mix["tracks"]), came)


def _square(screen, radius):
    owner = screen.owner
    square = _frame(owner.context)
    square.setClipToOutline(True)
    square.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(radius)))
    return square


def _spotify_card(screen, held, open_mix, play_mix):
    owner = screen.owner
    side = 148
    column = _linear(owner.context)
    square = _square(screen, screen.look.tile_radius)
    art, fill = collage(owner, side, 0, 1)
    square.addView(art, _at(-1, -1))
    shade = _plain(owner.context)
    shade.setBackground(_gradient((0, _clear(BLACK, 200))))
    square.addView(shade, _at(-1, 88, 0x53))  # bottom | left
    line = _plain(owner.context)  # the colored edge along the bottom
    square.addView(line, _at(-1, 6, 0x53))
    row = _linear(owner.context, False, MIDDLE)
    mark = _plain(owner.context)  # and the short one before the name
    row.addView(mark, _params(5, 22))
    name = _white(screen, 16, 2)
    row.addView(name, _params(0, -2, 1.0, start=8, end=8))
    square.addView(row, _at(-1, -2, 0x53, bottom=16))
    column.addView(square, _params(side, side))
    who = _caption(screen, column, 13)
    screen.click(column, open_mix)
    screen.mixes_row.addView(column, _params(side, -2, end=14))

    def bind(mix):
        fill(mix["tracks"])
        name.setText(mix["title"])
        who.setText(mix["subtitle"])

        def paint(color):
            color = jclass("androidx.core.graphics.ColorUtils").blendARGB(color, WHITE, 0.25)
            line.setBackgroundColor(color)
            mark.setBackgroundColor(color)

        _tinted(screen, held, mix, paint)

    held.update(view=column, bind=bind)


def _ytmusic_card(screen, held, open_mix, play_mix):
    owner = screen.owner
    side = screen.look.tile_size
    column = _linear(owner.context)
    square = _square(screen, screen.look.tile_radius)
    art, fill = collage(owner, side, 0)
    square.addView(art, _at(-1, -1))
    shade = _plain(owner.context)
    square.addView(shade, _at(-1, -1))
    big = _white(screen, 22, 3)
    square.addView(big, _at(-1, -2, left=12, top=12, right=12))
    play = _icon(owner, PLAY)
    play.setBackground(owner.rounded(_clear(BLACK, 150), _dp(20)))
    owner.tint(play, WHITE)
    play.setContentDescription(tr("Играть микс"))
    screen.click(play, play_mix)
    square.addView(play, _at(40, 40, 0x55, right=8, bottom=8))  # bottom | right
    column.addView(square, _params(side, side))
    who = _caption(screen, column, 13)
    screen.click(column, open_mix)
    screen.mixes_row.addView(column, _params(side, -2, end=14))

    def bind(mix):
        fill(mix["tracks"])
        big.setText(mix["title"])
        who.setText(mix["subtitle"])
        _tinted(screen, held, mix, lambda color: shade.setBackground(
            _gradient((_clear(_dark(color), 235), _clear(_dark(color), 70)))))

    held.update(view=column, bind=bind)


def _apple_card(screen, held, open_mix, play_mix):
    owner = screen.owner
    width, panel = 208, 82
    card = _square(screen, 12)
    art, fill = collage(owner, width, 0, 1)
    card.addView(art, _at(width, width))
    foot = _linear(owner.context, True, CENTER)
    foot.setPadding(_dp(14), 0, _dp(14), 0)
    name = _white(screen, 16, 1, CENTER)
    foot.addView(name, _params(-1, -2))
    who = _white(screen, 13, 2, CENTER, bold=False)
    who.setAlpha(0.8)
    foot.addView(who, _params(-1, -2, top=5))
    card.addView(foot, _at(-1, panel, 0x53))
    screen.click(card, open_mix)
    screen.mixes_row.addView(card, _params(width, width + panel, end=14))

    def bind(mix):
        fill(mix["tracks"])
        name.setText(mix["title"])
        who.setText(mix["subtitle"])
        _tinted(screen, held, mix, lambda color: foot.setBackgroundColor(_dark(color)))

    held.update(view=card, bind=bind)


def _m3e_card(screen, held, open_mix, play_mix):
    owner = screen.owner
    width, side = 176, 132
    card = _linear(owner.context)
    card.setPadding(_dp(14), _dp(10), _dp(12), _dp(12))
    screen.back(card, "surfaceContainer", _dp(28))
    art, fill = cookie(owner, side)
    place = _params(side, side)
    place.gravity = CENTER_H
    card.addView(art, place)
    row = _linear(owner.context, False, MIDDLE)
    column = _linear(owner.context)
    name = screen.label(16, "text", True)
    name.setSingleLine(False)
    name.setMaxLines(2)
    column.addView(name)
    who = _caption(screen, column, 13, 1, top=2)
    row.addView(column, _params(0, -2, 1.0))
    play = _icon(owner, PLAY)
    play.setContentDescription(tr("Играть микс"))
    screen.back(play, "tonal", _dp(20))
    screen.tint_icon(play, "onTonal")
    screen.click(play, play_mix)
    row.addView(play, _params(40, 40, start=8))
    card.addView(row, _params(-1, 0, 1.0, top=6))
    screen.click(card, open_mix)
    screen.mixes_row.addView(card, _params(width, 222, end=8))

    def bind(mix):
        fill(mix["tracks"])
        name.setText(mix["title"])
        who.setText(mix["subtitle"])

    held.update(view=card, bind=bind)


# -- the Playlists tab

def playlist_list(screen, items, open_playlist):
    """items: [(item, tracks)] into screen.body."""
    from .home_ui import length_label
    from .library_ui import songs_label
    style = screen.look.playlists
    release(screen)
    shown = []
    for item, tracks in items:
        seconds = sum(int(t.get("duration") or 0) for t in tracks)
        parts = [songs_label(len(tracks)) if tracks else tr("Пока без песен")]
        if style == "spotify":
            parts.insert(0, tr("Плейлист"))
        elif seconds:
            parts.append(length_label(seconds))
        shown.append((item, tracks, " · ".join(parts)))
    if style in ("ytmusic", "mornye"):
        _grid(screen, shown, open_playlist)
        return
    for index, (item, tracks, about) in enumerate(shown):
        _row(screen, item, tracks, about, index, len(shown), open_playlist)


def _row(screen, item, tracks, about, index, count, open_playlist):
    owner = screen.owner
    style = screen.look.playlists
    side, height, radius, size = {"spotify": (60, 76, 4, 17), "apple": (92, 108, 8, 18), "m3e": (68, 88, 0, 17)}[style]
    row = _linear(owner.context, False, MIDDLE)
    row.setPadding(_dp(16), 0, _dp(16), 0)
    art, fill = cookie(owner, side) if style == "m3e" else collage(owner, side, radius)
    fill(tracks)
    row.addView(art, _params(side, side))
    column = _linear(owner.context)
    name = screen.label(size, "text", style != "apple")
    name.setSingleLine(False)
    name.setMaxLines(2)
    name.setText(item["name"])
    column.addView(name)
    second = screen.label(14, "textSecondary")
    second.setText(about)
    column.addView(second, _params(-1, -2, top=2))
    row.addView(column, _params(0, -2, 1.0, start=14, end=8))
    if style != "spotify":
        arrow = _icon(owner, ("msg_arrowright",), True)
        screen.tint_icon(arrow, "textSecondary")
        arrow.setAlpha(0.6)
        row.addView(arrow, _params(20, 20))
    row.setContentDescription("%s. %s" % (item["name"], about))
    screen.click(row, open_playlist, item["id"])
    if style == "m3e":
        _morph(screen, row, "surfaceContainer", 4 if index else 20, 4 if index < count - 1 else 20, 24)
        screen.body.addView(row, _params(-1, height, start=16, end=16, top=2 if index else 8))
        return
    row.setBackground(owner.selector(0))
    if style == "apple" and index:
        line = _plain(owner.context)
        line.setBackgroundColor(owner.hairline())
        place = _params(-1, 0, start=16 + side + 14)
        place.height = max(1, _dp(1) // 2)
        screen.body.addView(line, place)
    screen.body.addView(row, _params(-1, height))


def _grid(screen, shown, open_playlist):
    owner = screen.owner
    look = screen.look
    metrics = owner.context.getResources().getDisplayMetrics()
    avail = owner.screen_width() / float(metrics.density)
    from .landscape import lying
    cols = 2 if not lying(metrics) else 4 if avail >= 680 else 3
    edge, gap = 16, look.tile_gap
    side = int((avail - 2 * edge - (cols - 1) * gap) / cols)
    bold = look.playlists == "ytmusic"
    for first in range(0, len(shown), cols):
        row = _linear(owner.context, False)
        for index, (item, tracks, about) in enumerate(shown[first:first + cols]):
            column = _linear(owner.context)
            art, fill = collage(owner, side, look.tile_radius)
            fill(tracks)
            column.addView(art, _params(side, side))
            name = screen.label(15 if bold else 13, "text", bold)
            name.setText(item["name"])
            column.addView(name, _params(-1, -2, top=8))
            second = screen.label(13, "textSecondary")
            second.setText(about)
            column.addView(second, _params(-1, -2, top=1))
            column.setContentDescription("%s. %s" % (item["name"], about))
            screen.click(column, open_playlist, item["id"])
            row.addView(column, _params(side, -2, start=gap if index else 0))
        screen.body.addView(row, _params(-1, -2, start=edge, end=edge, top=4 if first else 8, bottom=14))


# -- a mix's or a playlist's own page

def bar(screen, trailing):
    """The page's top line: back, the name (seen once the header is scrolled away) and what the page adds."""
    owner = screen.owner
    row = _linear(owner.context, False, MIDDLE)
    row.setPadding(_dp(8), _dp(8), _dp(8), _dp(4))
    row.addView(screen.icon_button(("ic_ab_back",), tr("Назад"), owner.back), owner.params(40, 40))
    title = screen.title_view = screen.label(17, "text", True)
    title.setText(screen.title_text)
    title.setAlpha(0.0)
    if screen.look.playlists != "spotify":
        title.setGravity(CENTER)
    row.addView(title, _params(0, -2, 1.0, start=8, end=8 if trailing is not None else 48))
    if trailing is not None:
        row.addView(trailing, owner.params(40, 40))
    screen.subtitle_view = screen.label(13, "textSecondary")  # not shown: the header says it; set_subtitle needs it
    return row


def header(screen, mix, play_action):
    from .home_ui import length_label
    from .library_ui import songs_label
    owner = screen.owner
    style = screen.look.playlists
    centered = style != "spotify"
    tracks = mix["tracks"]
    playlist = mix.get("kind") == "playlist"
    outer = _linear(owner.context, True, CENTER_H if centered else None)
    edge = 4 if style == "m3e" else 20  # M3E's list has its own margins
    outer.setPadding(_dp(edge), _dp(8), _dp(edge), _dp(12))
    outer.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, -2))

    density = float(owner.context.getResources().getDisplayMetrics().density)
    side = int(min(owner.screen_width() / density * {"apple": 0.68, "m3e": 0.66}.get(style, 0.6), 280))
    if style == "m3e":
        art, fill = cookie(owner, side)
    else:
        art, fill = collage(owner, side, {"spotify": 4, "ytmusic": 8, "apple": 12}[style])
        art.setElevation(float(_dp(8)))
    fill(tracks)
    place = _params(side, side, bottom=18)
    place.gravity = CENTER_H
    outer.addView(art, place)

    name = screen.heavy_label({"spotify": 26, "ytmusic": 24, "apple": 22, "m3e": 30}[style], "text",
                              style in ("spotify", "m3e"))
    name.setText(mix["title"])
    name.setSingleLine(False)
    name.setMaxLines(2)
    screen.header_name = name
    outer.addView(name, _params(-1, -2))
    lines = [name]
    if mix.get("subtitle"):
        who = screen.label(18 if style == "apple" else 14, "accent" if style == "apple" else "textSecondary")
        who.setText(mix["subtitle"])
        who.setSingleLine(False)
        who.setMaxLines(2)
        outer.addView(who, _params(-1, -2, top=4))
        lines.append(who)
    seconds = sum(int(t.get("duration") or 0) for t in tracks)
    parts = [tr("Плейлист") if playlist else tr("Микс"), songs_label(len(tracks))]
    if seconds:
        parts.append(length_label(seconds))
    stats = screen.label(13, "textSecondary")
    stats.setText(" · ".join(parts))
    outer.addView(stats, _params(-1, -2, top=6))
    lines.append(stats)
    if centered:
        for line in lines:
            line.setGravity(CENTER_H)

    row = _linear(owner.context, False, MIDDLE if style == "spotify" else CENTER)
    play_words = tr("Слушать") if playlist else tr("Играть микс")
    shuffle_words = tr("Перемешать: включить случайную песню из этого списка")

    def button(icons, words, action, size, role=None, ink="text", **margins):
        view = _icon(owner, icons)
        view.setContentDescription(words)
        if role is not None and style == "m3e":
            _morph(screen, view, role, size // 2, size // 2, 14)
        elif role is not None:
            screen.back(view, role, _dp(size // 2))
        else:
            view.setBackground(owner.selector(_dp(size // 2)))
        screen.tint_icon(view, ink)
        screen.click(view, action)
        row.addView(view, _params(size, size, **margins))
        return view

    def wide(icons, words, action, height, role, ink, radius, **margins):
        view = _linear(owner.context, False, CENTER)
        mark = _icon(owner, icons, True)
        screen.tint_icon(mark, ink)
        view.addView(mark, _params(22, 22))
        word = screen.label(16, ink, True)
        word.setText(words)
        view.addView(word, _params(-2, -2, start=8))
        if style == "m3e":
            _morph(screen, view, role, radius, radius, 16)
        else:
            screen.back(view, role, _dp(radius))
        screen.click(view, action)
        row.addView(view, _params(0, height, 1.0, **margins))

    def loupe(size, *colors, **margins):
        screen.loupe = button(("sculpt_loupe",), tr("Искать в списке"), screen.toggle_search, size, *colors, **margins)

    if style == "spotify":
        loupe(40, None, "textSecondary")
        row.addView(_plain(owner.context), _params(0, 1, 1.0))
        button(SHUFFLE, shuffle_words, screen.shuffle, 44, None, "accent", end=8)
        button(PLAY, play_words, play_action, 56, "accent", "onAccent")
    elif style == "ytmusic":
        button(SHUFFLE, shuffle_words, screen.shuffle, 48, "surfaceContainer", end=20)
        button(PLAY, play_words, play_action, 68, "text", "background")
        loupe(48, "surfaceContainer", start=20)
    elif style == "apple":
        wide(PLAY, tr("Слушать"), play_action, 50, "surfaceContainer", "accent", 12)
        wide(SHUFFLE, tr("Перемешать"), screen.shuffle, 50, "surfaceContainer", "accent", 12, start=12)
    else:
        wide(PLAY, tr("Слушать"), play_action, 56, "accent", "onAccent", 28)
        button(SHUFFLE, shuffle_words, screen.shuffle, 56, "tonal", "onTonal", start=8)
        loupe(56, "tonal", "onTonal", start=8)
    outer.addView(row, _params(-1, -2, top=14 if style == "spotify" else 20))

    field = screen.search_field()
    if style == "apple":  # its field is always there, under the buttons (MixScreen.close_search keeps it)
        field.setVisibility(0)
        screen.filter_clear.setVisibility(8)
    outer.addView(field, _params(-1, 40, top=14))
    outer.setLayoutTransition(jclass("android.animation.LayoutTransition")())
    screen.paint_search()
    if style in ("spotify", "ytmusic"):
        wash(screen, _first(tracks), style == "ytmusic")
    return outer


def wash(screen, path, blurred):
    """The cover behind the page's top: its one color (Spotify) or all of it, blurred (YouTube Music)."""
    owner = screen.owner

    def came(color, picture):
        page = screen.view
        if page is None or color is None or (blurred and picture is None):
            return
        if blurred:
            drawable = jclass("android.graphics.drawable.BitmapDrawable")(owner.context.getResources(), picture)
            drawable.setFilterBitmap(True)
        else:
            strong = jclass("androidx.core.graphics.ColorUtils").blendARGB(color, owner.color("background"), 0.25)
            drawable = _gradient([_clear(strong, a) for a in (0, 150, 190, 170, 130, 85, 40, 0, 0, 0, 0, 0)])
        page.setBackground(drawable)
        jclass("android.animation.ObjectAnimator").ofInt(drawable, "alpha", jarray(jint)([0, 255])).setDuration(260).start()

    tone(owner, path, came, blurred)
