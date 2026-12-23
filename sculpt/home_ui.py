# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The Home tab in the middle of the dock: a search over the library (and, with the module mornye_search, through the
services), the songs added and heard lately under it."""

import re

from android_utils import OnClickListener, run_on_ui_thread
from java import jarray, jclass, jint

from . import m3e
from .i18n import tr
from .common import fence_scroll_to, fenced_scroll, text_grow, _dp
from .kit import apply_segmented_group
from .music import format_time, songs_label, sort_text
from .library_ui import RootScreen, Screen, SearchScreen, SongsScreen, TextChanged, _is_m3e_look, chip_colors, chip_plate, field_plate, field_radius, field_roles, later_batch
from .looks import current as look_now
from .spread import run
from .rows import EditorAction

FOUND_ROWS = 6  # songs of the library shown under the field; the rest are one tap away
MIXES_AT_ONCE = 3  # new mix cards made in one frame (about two fit on the screen)
MIX_TILE = 156  # a mix card's side in dp: a little larger than the song tiles, it stands for many songs
HERO_H = 300  # dp of a mix's picture across its screen's top
HERO_FADE = 150  # dp at its bottom that fade out into the screen


def length_label(seconds):
    """How long a list plays: "1 ч 20 мин", "45 мин"."""
    minutes = max(1, (seconds + 30) // 60)
    if minutes < 60:
        return tr("%d мин") % minutes
    return tr("%d ч %d мин") % (minutes // 60, minutes % 60)


def library_matches(tracks, query):
    """Songs whose title, author or album has the query: titles that start with it first, then a word of the title,
    then any title, then the authors and albums."""
    query = query.casefold()
    if not query:
        return []
    found = [t for t in tracks
             if query in t["title"].casefold() or query in t["artist"].casefold() or query in (t.get("album") or "").casefold()]
    word = re.compile(r"(?:^|\W)" + re.escape(query))

    def rank(track):
        title = track["title"].casefold()
        return (not title.startswith(query), not word.search(title), query not in title, sort_text(track["title"]))

    found.sort(key=rank)
    return found


def mix_source(mix):
    """A mix as the source of a queue: its kind (mixes.py: radio, artist, genre, decade...) and what it is of."""
    return {"kind": "mix:" + str(mix.get("kind")), "value": mix.get("key")}


class MixScreen(SongsScreen):
    """A mix's songs. Nothing over the list: the header has play and shuffle, and under the play button a loupe;
    the search field grows out of the loupe to its left, see-through (BroNik 2026-12-09)."""

    name_up = False  # the name is in the top line: the header with it is scrolled away

    def toolbar(self):
        return None

    def styled(self):
        """The design has its own page for these (playlist_looks.py, Mornye: mornye_mix_header)."""
        return bool(self.look.playlists)

    def header(self, large=False, trailing=None):
        if not self.styled():
            return super().header(large, trailing)
        from .playlist_looks import bar
        return bar(self, trailing)

    def list_scrolled(self, first, visible, total):
        super().list_scrolled(first, visible, total)
        away = first > 0
        if away != self.name_up and self.styled():
            self.name_up = away
            self.title_view.animate().alpha(1.0 if away else 0.0).setDuration(160).start()

    def build(self, trailing=None, empty_text=""):
        super().build(trailing, empty_text)
        self.list.setItemsCanFocus(True)  # the field lives in the list's header

    def search_field(self):
        owner = self.owner
        context = owner.context
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        pill = jclass("android.widget.LinearLayout")(context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(6), 0, _dp(46), 0)  # the loupe stays over the field's end
        field = jclass("android.widget.EditText")(context)
        field.setHint(tr("Искать в списке"))
        field.setTextSize(2, 15.0)
        field.setSingleLine(True)
        field.setBackground(None)
        field.setPadding(_dp(10), 0, _dp(4), 0)
        field.setImeOptions(6)  # EditorInfo.IME_ACTION_DONE: the list narrows as one types
        self.filter_field = field
        self.filter_watcher = TextChanged(lambda text: self.guarded(self.filter_changed, text))
        field.addTextChangedListener(self.filter_watcher)
        pill.addView(field, Params(0, -1, 1.0))
        # the cross clears what was typed, and closes the field when there is nothing to clear
        self.filter_clear = self.icon_button(("msg_close", "ic_close_white"), tr("Очистить поиск"), self.clear_filter)
        pill.addView(self.filter_clear, owner.params(36, 36))
        self.filter_pill = pill
        pill.setVisibility(8)
        self.wash = None
        self.paint_search()
        return pill

    def paint_search(self, wash=None):
        """The field is a see-through of the text's color over the header's wash: it reads on a dark and a light
        screen."""
        from .mix_art import _alpha
        owner = self.owner
        if self.filter_pill is None:
            return
        if _is_m3e_look(self.look):
            pal = m3e.tonal_palette(owner.colors)
            gd = jclass("android.graphics.drawable.GradientDrawable")()
            gd.setShape(0)
            gd.setStroke(0, 0)
            gd.setCornerRadius(float(_dp(20)))
            gd.setColor(int(pal["surface_high"]))
            self.filter_pill.setBackground(gd)
            self.filter_field.setTextColor(int(pal["on_surface"]))
            self.filter_field.setHintTextColor(int(pal["on_surface_var"]))
            owner.tint(self.filter_clear, int(pal["on_surface_var"]))
            return
        ink = owner.color("text")
        if self.look.field_line:  # Succubus: one line under the words, as every search of the design
            from .library_ui import field_plate
            self.filter_pill.setBackground(field_plate(owner, self.look, 0))
        else:
            self.filter_pill.setBackground(owner.rounded(_alpha(ink, 34), _dp(10)))
        self.filter_field.setTextColor(ink)
        self.filter_field.setHintTextColor(_alpha(ink, 150))
        owner.tint(self.filter_clear, _alpha(ink, 190))

    def paint_filter(self):
        pass

    def paint_bar(self):
        self.paint_search()

    def filter_changed(self, text):
        """As in the song lists, but the list keeps its place: the field is in its header, and a jump to the
        first row would scroll the field away and take its focus (and the keyboard) with it."""
        query = text.strip()
        if query == self.filter_query:
            return
        self.filter_query = query
        if self.look.playlists == "apple":  # no loupe there: the cross is only for words
            self.filter_clear.setVisibility(0 if query else 8)
        self.refresh()
        field = self.filter_field
        if not field.hasFocus():
            run_on_ui_thread(lambda: field.isAttachedToWindow() and field.requestFocus())

    def clear_filter(self):
        if self.filter_field is not None and str(self.filter_field.getText()):
            super().clear_filter()
            return
        self.close_search()

    def close_search(self):
        self.close_keyboard()
        if self.look.playlists == "apple":  # its field stays under the buttons; only the cross goes
            self.filter_clear.setVisibility(8)
            self.filter_field.clearFocus()
            return
        self.filter_pill.animate().cancel()
        self.filter_pill.setVisibility(8)

    def toggle_search(self):
        if self.filter_pill.getVisibility() == 0:
            if str(self.filter_field.getText()):
                self.filter_field.setText("")
            self.close_search()
        else:
            self.open_search()

    def open_search(self):
        pill = self.filter_pill
        width = pill.getParent().getWidth()
        pill.setPivotX(float(width))  # it grows out of the loupe at its end
        pill.setScaleX(0.0)
        pill.setAlpha(0.0)
        pill.setVisibility(0)
        pill.animate().scaleX(1.0).alpha(1.0).setDuration(260).start()
        self.filter_field.requestFocus()
        jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(self.filter_field)


def mix_header(screen, mix, play_action):
    """Over the mix's songs: its picture made large across the screen's top with more covers in it (MixArt's
    hero), fading out into the screen at its bottom, the name over that edge; under it who is in the mix, how
    long it plays, shuffle and play in the cover's color and the loupe (BroNik 2026-12-09)."""
    if screen.look.mix_style == "banner":
        return mornye_mix_header(screen, mix, play_action)
    if screen.look.playlists:
        from .playlist_looks import header
        return header(screen, mix, play_action)
    from .mix_art import MixArt, _alpha, _blend, BLACK, WHITE
    owner = screen.owner
    context = owner.context
    Linear = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    Frame = jclass("android.widget.FrameLayout")
    FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
    tracks = mix["tracks"]
    outer = Linear(context)
    outer.setOrientation(1)
    outer.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, -2))

    metrics = context.getResources().getDisplayMetrics()
    width, height = int(owner.screen_width() / float(metrics.density)), HERO_H
    stack = Frame(context)
    hero = Frame(context)
    art = MixArt(owner, hero, MIX_TILE, 0, hero=(width, height))
    # the picture's bottom is wiped out into the screen (whatever is behind it: a color, the glass), not
    # covered with a color: a gradient erases the hero's own layer
    Paint = jclass("android.graphics.Paint")
    wipe = jclass("android.graphics.drawable.ShapeDrawable")(jclass("android.graphics.drawable.shapes.RectShape")())
    Shader = jclass("android.graphics.Shader$TileMode")
    wipe.getPaint().setShader(jclass("android.graphics.LinearGradient")(
        0.0, float(_dp(height - HERO_FADE)), 0.0, float(_dp(height)), 0, -16777216, Shader.CLAMP))
    wipe.getPaint().setXfermode(jclass("android.graphics.PorterDuffXfermode")(
        jclass("android.graphics.PorterDuff$Mode").DST_OUT))
    hero.setForeground(wipe)
    hero.setLayerType(2, None)  # View.LAYER_TYPE_HARDWARE: the wipe erases only the hero
    stack.addView(hero, FrameParams(-1, _dp(height)))
    name = screen.heavy_label(30, "text", screen.look.preview_heavy)
    name.setText(mix["title"])
    screen.header_name = name
    name.setMaxLines(2)
    name.setSingleLine(False)
    name.setPadding(_dp(20), 0, _dp(20), 0)
    stack.addView(name, FrameParams(-1, -2, 0x50))  # bottom
    outer.addView(stack, Params(-1, _dp(height)))

    block = Linear(context)
    block.setOrientation(1)
    block.setPadding(_dp(20), _dp(4), _dp(20), _dp(14))
    outer.addView(block, Params(-1, -2))
    who = screen.label(14, "textSecondary")
    who.setText(mix["subtitle"])
    who.setMaxLines(2)
    block.addView(who, Params(-1, -2))

    row = Linear(context)
    row.setOrientation(0)
    row.setGravity(16)
    seconds = sum(int(t.get("duration") or 0) for t in tracks)
    stats = screen.label(13, "textSecondary")
    stats.setText(songs_label(len(tracks)) + ("  ·  " + length_label(seconds) if seconds else ""))
    row.addView(stats, Params(0, -2, 1.0))
    ImageView = jclass("android.widget.ImageView")
    CENTER = jclass("android.widget.ImageView$ScaleType").CENTER
    shuffle = ImageView(context)
    owner.set_icon(shuffle, ("player_new_shuffle", "player_shuffle", "msg_shuffle"))
    shuffle.setScaleType(CENTER)
    shuffle.setContentDescription(tr("Перемешать: включить случайную песню из этого списка"))
    screen.click(shuffle, screen.shuffle)
    place = owner.params(40, 40)
    place.setMarginStart(_dp(6))
    place.setMarginEnd(_dp(10))
    row.addView(shuffle, place)
    play = ImageView(context)
    owner.set_icon(play, ("msg_play", "player_play", "sculpt_play"))
    play.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
    play.setContentDescription(tr("Играть микс"))
    play.setElevation(float(_dp(3)))
    screen.click(play, play_action)
    row.addView(play, owner.params(52, 52))
    place = Params(-1, -2)
    place.topMargin = _dp(14)
    block.addView(row, place)

    # under the play button, a thin loupe; it slides the search field out in its place (BroNik)
    search = Frame(context)
    loupe = ImageView(context)
    owner.set_icon(loupe, ("sculpt_loupe",))
    loupe.setScaleType(CENTER)
    loupe.setContentDescription(tr("Искать в списке"))
    screen.tint_icon(loupe, "textSecondary")
    screen.click(loupe, screen.toggle_search)
    screen.loupe = loupe
    search.addView(screen.search_field(), FrameParams(-1, _dp(40)))
    at = FrameParams(_dp(40), _dp(40), 0x800005)  # end
    at.setMarginEnd(_dp(6))
    search.addView(loupe, at)
    place = Params(-1, -2)
    place.topMargin = _dp(6)
    block.addView(search, place)
    block.setLayoutTransition(jclass("android.animation.LayoutTransition")())

    def paint(color=None):
        if color is None:
            wash, button, ink = owner.color("surfaceContainer"), owner.color("accent"), owner.color("onAccent")
        else:
            wash = _blend(color, BLACK, 0.35)
            button = _blend(color, WHITE, 0.2)
            light = float(jclass("androidx.core.graphics.ColorUtils").calculateLuminance(button)) > 0.45
            ink = _blend(button, BLACK, 0.85) if light else WHITE
        play.setBackground(owner.rounded(button, _dp(26)))
        owner.tint(play, ink)
        shuffle.setBackground(owner.rounded(_alpha(button, 56), _dp(20)))
        owner.tint(shuffle, button)
        screen.paint_search()

    paint()
    art.listener = lambda color: paint(color)
    art.draw(mix)
    return outer


def mornye_mix_header(screen, mix, play_action):
    """Mornye's header of a mix or a playlist (library_mix_screen.dart, AlbumDetailHeader; ID-16): everything
    centered: a square of four covers at 10 dp, the name, the authors in the accent, the songs and minutes, then a
    round shuffle, the play capsule with its word and a round loupe; the search field slides out under them."""
    from .mix_art import pick_covers
    owner = screen.owner
    context = owner.context
    Linear = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    Frame = jclass("android.widget.FrameLayout")
    FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
    ImageView = jclass("android.widget.ImageView")
    CENTER = jclass("android.widget.ImageView$ScaleType").CENTER
    tracks = mix["tracks"]
    outer = Linear(context)
    outer.setOrientation(1)
    outer.setGravity(1)  # center_horizontal
    outer.setPadding(_dp(20), _dp(16), _dp(20), _dp(12))
    outer.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, -2))

    metrics = context.getResources().getDisplayMetrics()
    side = int(min(owner.screen_width() / float(metrics.density) * 0.62, 260))
    art = Frame(context)
    art.setClipToOutline(True)
    screen.back(art, "surfaceContainer", _dp(10))
    paths = pick_covers(tracks, 4)
    cells = ((0, 0), (1, 0), (0, 1), (1, 1)) if len(paths) >= 4 else ((0, 0),)
    cell = side // 2 if len(cells) == 4 else side
    for (column, row), path in zip(cells, paths):
        image = owner.cover_view(0, cell)
        owner.bind_cover(image, path, cell)
        place = FrameParams(_dp(cell), _dp(cell))
        place.leftMargin, place.topMargin = _dp(column * cell), _dp(row * cell)
        art.addView(image, place)
    art.setElevation(float(_dp(6)))
    place = Params(_dp(side), _dp(side))
    place.bottomMargin = _dp(16)
    outer.addView(art, place)

    name = screen.heavy_label(22, "text", False)
    name.setText(mix["title"])
    name.setGravity(1)
    name.setSingleLine(False)
    name.setMaxLines(2)
    screen.header_name = name
    outer.addView(name, Params(-1, -2))
    if mix.get("subtitle"):
        who = screen.label(18, "accent")
        who.setText(mix["subtitle"])
        who.setGravity(1)
        who.setMaxLines(2)
        place = Params(-1, -2)
        place.topMargin = _dp(2)
        outer.addView(who, place)
    seconds = sum(int(t.get("duration") or 0) for t in tracks)
    parts = [songs_label(len(tracks))] + ([length_label(seconds)] if seconds else [])
    if mix.get("kind") != "playlist":
        parts.append(tr("обновляется каждый день"))
    stats = screen.label(13, "textSecondary")
    stats.setText("  ·  ".join(parts))
    stats.setGravity(1)
    place = Params(-1, -2)
    place.topMargin = _dp(6)
    outer.addView(stats, place)

    row = Linear(context)
    row.setOrientation(0)
    row.setGravity(17)

    def circle(icons, description, action):
        view = ImageView(context)
        owner.set_icon(view, icons)
        view.setScaleType(CENTER)
        view.setContentDescription(description)
        screen.click(view, action)
        row.addView(view, owner.params(48, 48))
        return view

    shuffle = circle(("player_new_shuffle", "player_shuffle", "msg_shuffle"),
                     tr("Перемешать: включить случайную песню из этого списка"), screen.shuffle)
    play = Linear(context)
    play.setOrientation(0)
    play.setGravity(17)
    play_icon = ImageView(context)
    owner.set_icon(play_icon, ("msg_play", "player_play", "sculpt_play"))
    play_icon.setScaleType(CENTER)
    play.addView(play_icon, owner.params(24, 24))
    play_word = screen.label(16, "onAccent", True)
    play_word.setText(tr("Слушать"))
    place = Params(-2, -2)
    place.setMarginStart(_dp(6))
    play.addView(play_word, place)
    play.setContentDescription(tr("Играть микс"))
    screen.click(play, play_action)
    place = Params(_dp(160), _dp(48))
    place.setMarginStart(_dp(16))
    place.setMarginEnd(_dp(16))
    row.addView(play, place)
    loupe = circle(("sculpt_loupe",), tr("Искать в списке"), screen.toggle_search)
    screen.loupe = loupe
    place = Params(-2, -2)
    place.topMargin = _dp(18)
    outer.addView(row, place)

    field = screen.search_field()
    place = Params(-1, _dp(40))
    place.topMargin = _dp(12)
    outer.addView(field, place)
    outer.setLayoutTransition(jclass("android.animation.LayoutTransition")())

    # registered plates and tints: they follow the cover's colors like the rest of the screen
    screen.back(play, "accent", _dp(24))
    screen.tint_icon(play_icon, "onAccent")
    for view in (shuffle, loupe):
        screen.back(view, "surfaceContainer", _dp(24))
        screen.tint_icon(view, "accent")
    screen.paint_search()
    return outer


class AllMatches(SearchScreen):
    """"All matches" from Home: the library's search with the query already typed; the keyboard waits for a tap."""

    def __init__(self, owner, query):
        super().__init__(owner)
        self.field.setText(query)
        self.field.setSelection(len(query))

    def open_keyboard(self):
        pass


class HomeScreen(Screen):
    """The first screen of the Home tab. Typing in the field turns the page into its answers: the library's songs,
    then (with the module) the way to the same words in a service; an empty field shows the recent rows again."""

    preview = RootScreen.preview
    fill = RootScreen.fill
    filling = RootScreen.filling
    fill_rest = RootScreen.fill_rest
    grid_size = RootScreen.grid_size

    def __init__(self, owner, slowly=False):
        super().__init__(owner, tr("Главная"))
        self.query = ""
        self.found = []
        self.found_rows = []  # (row, holder) kept and given new songs as the query changes
        self.holders = {}
        owner.player.selection.watch(self)
        self.providers = []
        self.provider = ""
        self.providers_asked = False
        self.extra = []  # listeners of views remade with each answer: let go before the next
        self.alive = True
        self.field = self.watcher = self.action = None
        self.raise_up(slowly)

    def building(self):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        context = owner.context
        page = LinearLayout(context)
        page.setOrientation(1)
        page.addView(self.header(True))
        yield
        page.addView(self.search_field(), self.field_place())
        yield
        holder = LinearLayout(context)
        holder.setOrientation(1)
        holder.setPadding(0, 0, 0, _dp(16))
        self.scroll = fenced_scroll(context, holder)  # covers added frame by frame lay out the page alone
        page.addView(self.scroll, Params(-1, 0, 1.0))
        self.view = page

        # the start: the rows of covers that used to open the library
        self.content = LinearLayout(context)
        self.content.setOrientation(1)
        holder.addView(self.content, Params(-1, -2))
        self.message = self.label(15, "textSecondary")
        self.message.setSingleLine(False)
        self.message.setPadding(_dp(20), _dp(8), _dp(20), _dp(8))
        self.content.addView(self.message, Params(-1, -2))
        self.mixes_title = self.section(self.content, tr("Миксы для тебя"))
        self.mixes_scroller, self.mixes_row = self.sideways()
        self.content.addView(self.mixes_scroller, Params(-1, -2))
        self.mixes_shown = None
        self.mixes_partial = None  # a shelf whose cards are still being made, frame by frame
        self.mixes_done = 0
        self.mixes_later = False
        self.mix_cards = []
        yield
        self.added_row = self.preview(tr("Недавно добавленные"), owner.open_added)
        yield
        self.played_row = self.preview(tr("Недавно сыгранные"), owner.open_played)
        yield
        self.m3e_albums_head = None
        self.m3e_albums_scroller = None
        self.m3e_albums_row = None
        self.m3e_album_tiles = []
        self._m3e_albums_shown = None
        if _is_m3e_look(self.look):
            self._build_m3e_albums()
            yield

        # the answers: the library's songs, then the services
        self.answers = LinearLayout(context)
        self.answers.setOrientation(1)
        self.answers.setVisibility(8)
        holder.addView(self.answers, Params(-1, -2))
        self.library_title = self.section(self.answers, tr("В медиатеке"))
        self.rows_box = LinearLayout(context)
        self.rows_box.setOrientation(1)
        rows_lp = Params(-1, -2)
        if _is_m3e_look(self.look):
            rows_lp.setMargins(_dp(16), _dp(2), _dp(16), _dp(4))
        self.answers.addView(self.rows_box, rows_lp)
        self.none_note = self.label(15, "textSecondary")
        self.none_note.setSingleLine(False)
        self.none_note.setPadding(_dp(20), _dp(4), _dp(20), _dp(8))
        self.answers.addView(self.none_note, Params(-1, -2))
        self.all_row = self.label(15, "accent", True)
        self.all_row.setGravity(16)
        self.all_row.setPadding(_dp(20), 0, _dp(20), 0)
        self.all_row.setBackground(owner.selector(0))
        self.click(self.all_row, self.open_all_matches)
        self.answers.addView(self.all_row, Params(-1, _dp(48)))
        self.online = LinearLayout(context)
        self.online.setOrientation(1)
        self.answers.addView(self.online, Params(-1, -2))
        self.online_head = self.online_header()
        self.online_body = LinearLayout(context)
        self.online_body.setOrientation(1)
        self.online.addView(self.online_body, Params(-1, -2))
        yield

        self.colors_changed()
        yield
        yield from self.refreshing()

    # -- the field

    @staticmethod
    def field_place():
        look = look_now()
        height = 52 if _is_m3e_look(look) else (44 if look.field_line else look.home_field_h)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, _dp(height))
        place.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
        return place

    def search_field(self):
        """A pill with the search icon, the field and a clear cross; the keyboard waits for a tap: Home is opened to
        look around too."""
        owner = self.owner
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(2 if self.look.field_line else 16), 0, _dp(4), 0)
        pill.setTag("succubus_field")  # mini_player.FIELD_TAG: the mini player is not let go over it
        self.pill_view = pill
        words = field_roles(self.look)[1]
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, words)
        pill.addView(icon, owner.params(22, 22))
        self.field = jclass("android.widget.EditText")(owner.context)
        self.field.setTextSize(2, 17.0)
        self.field.setSingleLine(True)
        self.field.setBackground(None)
        self.field.setPadding(_dp(12), 0, _dp(8), 0)
        self.field.setImeOptions(3)  # EditorInfo.IME_ACTION_SEARCH
        self.action = EditorAction(lambda: self.guarded(self.search))
        self.field.setOnEditorActionListener(self.action)
        self.watcher = TextChanged(lambda text: self.guarded(self.typed, text))
        self.field.addTextChangedListener(self.watcher)
        pill.addView(self.field, jclass("android.widget.LinearLayout$LayoutParams")(0, -1, 1.0))
        self.clear_button = self.icon_button(("msg_close", "ic_close_white"), tr("Очистить"), self.clear)
        self.clear_button.setVisibility(8)
        pill.addView(self.clear_button, owner.params(40, 40))
        self.set_hint()
        return pill

    def set_hint(self):
        self.field.setHint(tr("Искать песни и в интернете") if self.online_on() else tr("Песня, автор или альбом"))

    def paint_field(self):
        owner = self.owner
        if _is_m3e_look(self.look):
            pal = m3e.tonal_palette(owner.colors)
            self.pill_view.setBackground(field_plate(owner, self.look, _dp(26)))
            self.field.setTextColor(int(pal["on_surface"]))
            self.field.setHintTextColor(int(pal["on_surface_var"]))
            return
        self.pill_view.setBackground(field_plate(owner, self.look, field_radius(self.look, 52)))
        if self.look.field_fill == "inverse":
            words = owner.color("background")
            self.field.setTextColor(words)
            self.field.setHintTextColor(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(words, 160))
        else:
            self.field.setTextColor(owner.color("text"))
            self.field.setHintTextColor(owner.color("textSecondary"))

    def typed(self, text):
        self.clear_button.setVisibility(0 if text else 8)
        query = text.strip()
        if query == self.query:
            return
        self.query = query
        self.show_answers()

    def clear(self):
        self.field.setText("")
        self.open_keyboard()

    def search(self):
        """The keyboard's search key (and the player's "search online"): with the module, the services; the
        library's answers are already on the page."""
        query = str(self.field.getText()).strip()
        if query and self.online_on():
            self.open_online(query)
        else:
            self.close_keyboard()

    def tab_again(self):
        """A second press on the tab: ready for a new query."""
        self.field.selectAll()
        self.open_keyboard()

    def open_keyboard(self):
        if self.field is not None and self.owner.visible:
            self.field.requestFocus()
            jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(self.field)

    def close_keyboard(self):
        if self.field is not None:
            try:
                jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.field)
                self.field.clearFocus()
            except Exception:
                pass

    # -- the start

    def refresh(self):
        run(self.refreshing())

    def refreshing(self):
        data = self.owner.data
        self.set_hint()
        if not data.tracks:
            if not data.has_permission():
                text = tr("Разреши доступ к музыке на телефоне, чтобы песни появились в медиатеке.")
            elif data.scanning or not data.loaded:
                text = tr("Ищу музыку на телефоне.")
            elif data.all_tracks:
                text = tr("Все песни скрыты. Вернуть их можно в Настройках.")
            else:
                text = tr("На телефоне пока нет песен. Добавь музыку, и она появится здесь.")
            self.message.setText(text)
            self.message.setVisibility(0)
        else:
            self.message.setVisibility(8)
        yield
        yield from self.filling_mixes()
        yield
        yield from self.filling(self.added_row, data.recently_added(), "")
        yield
        yield from self.filling(self.played_row, data.history_tracks(), tr("Здесь появятся песни, которые ты слушаешь. Песня попадёт сюда после 30 секунд."))
        if _is_m3e_look(self.look):
            yield
            yield from self._syncing_m3e_carousels()
        if self.query:
            self.show_answers(False)

    def _build_m3e_albums(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ImageView = jclass("android.widget.ImageView")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), 0, _dp(12), 0)
        head.setBackground(owner.selector(0))
        name = self.heavy_label(self.look.preview_sp, "text", self.look.preview_heavy)
        name.setText(tr("Недавние альбомы"))
        head.addView(name, Params(0, -2, 1.0))
        arrow = ImageView(owner.context)
        owner.set_icon(arrow, ("msg_arrowright",))
        arrow.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        self.back(arrow, "tonal", _dp(18))
        self.tint_icon(arrow, "onTonal")
        head.addView(arrow, owner.params(36, 36))
        self.click(head, owner.open_groups, "albums", tr("Альбомы"))
        top = Params(-1, _dp(52))
        top.topMargin = _dp(self.look.section_gap)
        self.content.addView(head, top)
        scroller, row = self.sideways()
        scroller.setPadding(_dp(16), _dp(4), _dp(8), _dp(8))
        self.content.addView(scroller, Params(-1, -2))
        self.m3e_albums_head = head
        self.m3e_albums_scroller = scroller
        self.m3e_albums_row = row

    def _sync_m3e_carousels(self):
        run(self._syncing_m3e_carousels())

    def _syncing_m3e_carousels(self):
        if not _is_m3e_look(self.look):
            return
        owner = self.owner
        show = bool(m3e.get(owner.plugin, "m3e_show_carousel"))
        for block in (self.added_row, self.played_row):
            if block is not None and block.get("scroller") is not None:
                has_tracks = bool(block.get("tracks"))
                block["scroller"].setVisibility(0 if (show and has_tracks) else 8)
        if self.m3e_albums_head is None:
            return
        ordered = owner.data.recent_albums() if show else []
        shown = [(a["name"], len(a["tracks"])) for a in ordered]
        if shown != self._m3e_albums_shown:
            self._m3e_albums_shown = shown
            Params = jclass("android.widget.LinearLayout$LayoutParams")
            tiles = self.m3e_album_tiles
            for idx, album in enumerate(ordered):
                yield
                if idx == len(tiles):
                    held = {"album": album}
                    t = self.tile(None, "", "", lambda h=held: owner.open_group("albums", h["album"]), size=124)
                    t["held"] = held
                    lp = Params(-2, -2)
                    lp.setMarginEnd(_dp(12))
                    self.m3e_albums_row.addView(t["view"], lp)
                    tiles.append(t)
                tile = tiles[idx]
                tile["held"]["album"] = album
                owner.bind_cover(tile["image"], owner.group_cover(album["tracks"]), 124)
                tile["name"].setText(album["name"])
                tile["second"].setText(album.get("artist") or songs_label(len(album["tracks"])))
                tile["view"].setVisibility(0)
            for tile in tiles[len(ordered):]:
                tile["view"].setVisibility(8)
        vis = 0 if ordered else 8
        self.m3e_albums_head.setVisibility(vis)
        self.m3e_albums_scroller.setVisibility(vis)

    def refresh_m3e(self):
        if not _is_m3e_look(self.look):
            return
        self._sync_m3e_carousels()
        if self.query and self.answers.getVisibility() == 0:
            self.bind_rows(self.found[:FOUND_ROWS])
        self.colors_changed()

    # -- the mixes (mixes.py): cards that scroll sideways, each a page of its songs

    def fill_mixes(self):
        run(self.filling_mixes())

    def filling_mixes(self):
        data = self.owner.data
        keeper = getattr(data, "mixes", None)
        if keeper is None:
            from .mixes import Mixes
            keeper = data.mixes = Mixes(data)
        try:
            shelf = keeper.get() if data.tracks else []
        except Exception as e:
            self.owner.plugin.report("mixes", e)
            shelf = []
        if shelf is self.mixes_shown:
            return
        # a shelf half drawn (see below) goes on from where it stopped, without drawing the first cards again
        done = self.mixes_done if shelf is self.mixes_partial else 0
        self.mixes_shown = shelf
        self.mixes_partial = None
        made = 0
        budget = 0 if self.mixes_later else 1 if done else MIXES_AT_ONCE  # one batch a frame, later ones smaller
        banner = self.look.mix_style == "banner"
        own = not banner and bool(self.look.playlists)
        if banner:
            from . import mix_banner
            palettes = mix_banner.seeds([mix_banner.key_of(m) for m in shelf])
        for index, mix in enumerate(shelf):
            if index < done:
                continue
            if index == len(self.mix_cards):
                if made == budget:
                    # a card and its picture cost ~5 ms: the ones on screen now, the rest on the next frames
                    self.mixes_shown = None
                    self.mixes_partial, self.mixes_done = shelf, index
                    if not self.mixes_later:
                        self.mixes_later = True
                        later_batch(self.owner, self.fill_mixes_rest)
                    break
                made += 1
                yield
                if own:
                    from .playlist_looks import mix_card
                    self.mix_cards.append(mix_card(self, self.open_mix, self.play_mix))
                else:
                    self.mix_cards.append(self.banner_card() if banner else self.mix_card(index))
            if banner:
                self.bind_banner(self.mix_cards[index], mix, palettes[index])
            else:
                self.bind_mix(self.mix_cards[index], mix)
        for card in self.mix_cards[len(shelf):]:
            card["view"].setVisibility(8)
        self.mixes_title.setVisibility(0 if shelf else 8)
        self.mixes_scroller.setVisibility(0 if shelf else 8)
        if shelf and not done:
            self.mixes_scroller.scrollTo(0, 0)

    def fill_mixes_rest(self):
        self.mixes_later = False
        self.fill_mixes()

    def mix_card(self, index):
        """A square with the mix's own picture (mix_art.py: its name is in it) and a round play button on it. The
        views stay; a new day draws new mixes into them."""
        from .mix_art import MixArt
        owner = self.owner
        context = owner.context
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        Frame = jclass("android.widget.FrameLayout")
        FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
        size = MIX_TILE
        radius = self.look.tile_radius
        card = Frame(context)
        square = Frame(context)
        square.setClipToOutline(True)
        card.addView(square, FrameParams(_dp(size), _dp(size)))
        play = jclass("android.widget.ImageView")(context)
        owner.set_icon(play, ("msg_play", "player_play", "sculpt_play"))
        play.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        play.setBackground(owner.rounded(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(-16777216, 120), _dp(18)))
        owner.tint(play, -1)
        play.setContentDescription(tr("Играть микс"))
        place = FrameParams(_dp(36), _dp(36))
        place.gravity = 85  # bottom | end
        place.setMargins(0, 0, _dp(8), _dp(8))
        card.addView(play, place)
        held = {"view": card, "art": MixArt(owner, square, size, radius), "mix": None}
        self.click(card, lambda: self.open_mix(held["mix"]))
        self.click(play, lambda: self.play_mix(held["mix"]))
        place = Params(_dp(size), _dp(size))
        place.setMarginEnd(_dp(12))
        self.mixes_row.addView(card, place)
        return held

    def banner_card(self):
        """Mornye's tall card (mix_banner.py): a tap opens the mix, as there; no play button on it."""
        from .mix_banner import GAP, Banner, card_width
        banner = Banner(self.owner, card_width(self.owner))
        held = {"view": banner.view, "banner": banner, "mix": None}
        self.click(banner.view, lambda: self.open_mix(held["mix"]))
        place = jclass("android.widget.LinearLayout$LayoutParams")(_dp(banner.width), _dp(banner.height))
        place.setMarginEnd(_dp(GAP))
        self.mixes_row.addView(banner.view, place)
        return held

    def bind_banner(self, card, mix, palette):
        card["mix"] = mix
        try:
            card["banner"].bind(mix, palette)
        except Exception as e:
            self.owner.plugin.report("mix banner", e)
        card["view"].setContentDescription("%s. %s" % (mix["title"], mix["subtitle"]))
        card["view"].setVisibility(0)

    def bind_mix(self, card, mix):
        card["mix"] = mix
        try:
            if "bind" in card:
                card["bind"](mix)
            else:
                card["art"].draw(mix)
        except Exception as e:
            self.owner.plugin.report("mix card", e)
        card["view"].setContentDescription("%s. %s" % (mix["title"], mix["subtitle"]))
        card["view"].setVisibility(0)

    def open_mix(self, mix):
        if mix is None:
            return
        tracks = list(mix["tracks"])
        screen = MixScreen(self.owner, mix["title"],
                           lambda: [t for t in tracks if not self.owner.data.is_hidden(t["path"])], None, None,
                           list_header=lambda screen: self.mix_header(screen, mix))
        screen.queue_source = mix_source(mix)
        self.owner.push(screen)

    def mix_header(self, screen, mix):
        return mix_header(screen, mix, lambda: self.play_mix(mix))


    def play_mix(self, mix):
        if mix is not None and mix["tracks"]:
            if any("chat" in t for t in mix["tracks"]):
                # songs from Telegram among them (P-129): a queue of both kinds
                from .tg_library import play_mixed
                from .common import PANEL_ACTIVE
                self.owner.player.show_tab(PANEL_ACTIVE)
                play_mixed(self.owner.plugin, list(mix["tracks"]), 0, mix["title"], mix_source(mix))
                return
            self.owner.play(list(mix["tracks"]), 0, mix["title"], source=mix_source(mix))

    # -- the answers

    def section(self, container, title):
        name = self.heavy_label(self.look.preview_sp, "text", self.look.preview_heavy)
        name.setText(title)
        name.setPadding(_dp(20), _dp(12), _dp(20), _dp(6))
        container.addView(name, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))
        return name

    def show_answers(self, scroll=True):
        typing = bool(self.query)
        self.content.setVisibility(8 if typing else 0)
        self.answers.setVisibility(0 if typing else 8)
        if not typing:
            return
        self.found = library_matches(self.owner.data.tracks, self.query)
        self.bind_rows(self.found[:FOUND_ROWS])
        more = len(self.found)
        self.library_title.setText(tr("В медиатеке") + ("  ·  %d" % more if more else ""))
        self.all_row.setVisibility(0 if more > FOUND_ROWS else 8)
        self.all_row.setText(tr("Все совпадения: %d") % more)
        online = self.online_on()
        if more:
            self.none_note.setVisibility(8)
        else:
            self.none_note.setVisibility(0)
            self.none_note.setText(tr("В медиатеке не нашлось «%s». Поискать в Mornye?") % self.query if online
                                   else tr("В медиатеке не нашлось «%s».") % self.query)
        self.online.setVisibility(0 if online else 8)
        if online:
            self.draw_online(not more)
        if scroll:
            fence_scroll_to(self.scroll, 0)

    def bind_rows(self, tracks):
        owner = self.owner
        look = look_now()
        is_m3e = _is_m3e_look(self.look)
        m3e_cfg = m3e.cfg(owner.plugin) if is_m3e else None
        row_h_dp = (60 if m3e_cfg["m3e_compact_rows"] else 72) if is_m3e else look.row_h
        row_h_px = int(_dp(row_h_dp) * text_grow())
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        while len(self.found_rows) < len(tracks):
            index = len(self.found_rows)
            row = owner.song_row(self.holders, self)
            holder = self.holders[row.hashCode()]
            holder["base"] = None if is_m3e else owner.selector(0)
            if not is_m3e:
                row.setBackground(holder["base"])
            self.click(row, self.open_found, index)
            self.long_click(row, lambda view, i=index: self.found_chosen(i))
            self.rows_box.addView(row, Params(-1, row_h_px))
            self.found_rows.append((row, holder))
        playing = owner.playing_path()
        playing_index = -1
        for index, (row, holder) in enumerate(self.found_rows):
            if index >= len(tracks):
                row.setVisibility(8)
                continue
            lp = row.getLayoutParams()
            if lp is not None and int(lp.height) != row_h_px:
                lp.height = row_h_px
                row.setLayoutParams(lp)
            track = tracks[index]
            owner.bind_more(holder, index)
            if not is_m3e:
                owner.mark_row(row, holder, owner.player.selection.has(track["path"]), base=holder["base"])
            owner.bind_cover(holder["image"], track["path"], 48)
            holder["title"].setText(track["title"])
            holder["subtitle"].setText(track["artist"])
            holder["time"].setText(format_time(track.get("duration", 0)))
            now = track["path"] == playing
            if now:
                playing_index = index
            holder["title"].setTextColor(owner.color("accent" if now else "text"))
            holder["title"].setTypeface(owner.bold if now or self.look.row_title_bold else owner.regular)
            holder["subtitle"].setTextColor(owner.color("textSecondary"))
            holder["time"].setTextColor(owner.color("textSecondary"))
            row.setVisibility(0)
        if is_m3e and tracks:
            apply_segmented_group(
                self.rows_box,
                self.look,
                owner.colors,
                compact=bool(m3e_cfg["m3e_compact_rows"]),
                flat=(m3e_cfg["m3e_list_style"] == m3e.LIST_FLAT),
                playing_index=playing_index,
            )
            for index, (row, holder) in enumerate(self.found_rows[:len(tracks)]):
                if owner.player.selection.has(tracks[index]["path"]):
                    owner.mark_row(row, holder, True)
                else:
                    check = holder.get("check")
                    if check is not None:
                        check.setVisibility(8)

    def open_found(self, index):
        """A found song leads into "All songs" at that song, as the library's search does; nothing starts."""
        if index >= len(self.found):
            return
        if self.owner.player.selection.active():
            self.found_chosen(index)
            return
        self.close_keyboard()
        path = self.found[index]["path"]
        screen = self.owner.all_screen()
        self.owner.push(screen)
        screen.reveal(path)

    def found_menu(self, view, index):
        if index < len(self.found):
            self.owner.song_menu(view, self.found[index])

    def more_clicked(self, holder):
        self.found_menu(holder["more"], holder.get("index", -1))

    def found_chosen(self, index):
        if index < len(self.found):
            self.close_keyboard()
            self.owner.player.selection.toggle(self.found[index], self.owner)

    def selection_changed(self):
        selection = self.owner.player.selection
        for index, (row, holder) in enumerate(self.found_rows):
            if index < len(self.found) and row.getVisibility() == 0:
                self.owner.mark_row(row, holder, selection.has(self.found[index]["path"]), base=holder["base"])

    def open_all_matches(self):
        self.close_keyboard()
        self.owner.push(AllMatches(self.owner, self.query))

    # -- the services (module mornye_search)

    def online_on(self):
        return self.owner.mornye_search("search_screen") is not None

    def online_header(self):
        """"On the internet" with the chip that picks the service: «Mornye · Deezer ▾»."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(0, _dp(8), _dp(16), 0)
        name = self.heavy_label(self.look.preview_sp, "text", self.look.preview_heavy)
        name.setText(tr("В интернете"))
        name.setPadding(_dp(20), _dp(4), _dp(8), _dp(4))
        row.addView(name, Params(0, -2, 1.0))
        chip = jclass("android.widget.LinearLayout")(owner.context)
        chip.setOrientation(0)
        chip.setGravity(16)
        chip.setPadding(_dp(12), 0, _dp(8), 0)
        chip.setForeground(owner.selector(_dp(self.look.chip_radius)))
        self.chip_name = owner.text_view(14, True)
        chip.addView(self.chip_name)
        self.chip_arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(self.chip_arrow, ("arrow_more", "msg_arrow_more"))
        at = owner.params(16, 16)
        at.setMarginStart(_dp(4))
        chip.addView(self.chip_arrow, at)
        chip.setContentDescription(tr("Сервис поиска"))
        self.click(chip, self.provider_menu, chip)
        row.addView(chip, Params(-2, _dp(self.look.chip_h)))
        self.chip = chip
        self.online.addView(row, Params(-1, -2))
        self.paint_chip()
        return row

    def paint_chip(self):
        plate, words = chip_plate(self.owner, self.look, False, _dp(self.look.chip_radius))
        self.chip.setBackground(plate)
        self.chip_name.setTextColor(words)
        self.owner.tint(self.chip_arrow, words)

    def provider_name(self):
        current = next((p for p in self.providers if p["id"] == self.provider), None)
        return current["name"] if current is not None else ""

    def draw_online(self, offer):
        """The way to the services: a row under songs that were found, a button when the library has none."""
        if not self.providers_asked:
            self.load_providers()
        name = self.provider_name()
        self.chip_name.setText("Mornye · %s" % name if name else "Mornye")
        self.release_extra()
        self.online_body.removeAllViews()
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        if offer:
            button = self.owner.text_view(15, True)
            button.setText(tr("Поискать в %s") % name if name else tr("Поискать в Mornye"))
            button.setGravity(17)
            button.setPadding(_dp(20), 0, _dp(20), 0)
            if _is_m3e_look(self.look):
                pal = m3e.tonal_palette(owner.colors)
                button.setTextColor(int(pal["on_primary_container"]))
                gd = jclass("android.graphics.drawable.GradientDrawable")()
                gd.setShape(0)
                gd.setStroke(0, 0)
                gd.setCornerRadius(float(_dp(22)))
                gd.setColor(int(pal["primary_container"]))
                button.setBackground(gd)
            else:
                button.setTextColor(owner.color("onAccent"))
                button.setBackground(owner.rounded(owner.color("accent"), _dp(22)))
            button.setForeground(owner.selector(_dp(22)))
            self.extra_click(button, lambda: self.open_online(self.query))
            place = Params(-2, _dp(44))
            place.setMargins(_dp(20), _dp(8), _dp(20), _dp(8))
            self.online_body.addView(button, place)
            return
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(20), 0, _dp(16), 0)
        if _is_m3e_look(self.look):
            pal = m3e.tonal_palette(owner.colors)
            flat = m3e.get(owner.plugin, "m3e_list_style") == m3e.LIST_FLAT
            gd = jclass("android.graphics.drawable.GradientDrawable")()
            gd.setShape(0)
            gd.setStroke(0, 0)
            gd.setCornerRadius(float(_dp(12 if flat else 20)))
            gd.setColor(0 if flat else int(pal["surface_mid"]))
            row.setBackground(gd)
        else:
            row.setBackground(owner.selector(0))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        owner.tint(icon, owner.color("accent"))
        row.addView(icon, owner.params(24, 24))
        words = owner.text_view(16)
        words.setTextColor(owner.color("text"))
        words.setText(tr("Искать «%s» в %s") % (self.query, name) if name else tr("Искать «%s» в интернете") % self.query)
        words_at = Params(0, -2, 1.0)
        words_at.setMarginStart(_dp(16))
        row.addView(words, words_at)
        arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(arrow, ("msg_arrowright",))
        owner.tint(arrow, owner.color("textSecondary"))
        row.addView(arrow, owner.params(24, 24))
        self.extra_click(row, lambda: self.open_online(self.query))
        row_lp = Params(-1, _dp(52))
        if _is_m3e_look(self.look):
            row_lp.setMargins(_dp(16), _dp(4), _dp(16), _dp(4))
        self.online_body.addView(row, row_lp)

    def extra_click(self, view, action):
        listener = OnClickListener(lambda _: self.guarded(action))
        view.setOnClickListener(listener)
        self.extra.append(view)

    def release_extra(self):
        for view in self.extra:
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.extra = []

    def load_providers(self):
        loader = self.owner.mornye_search("search_providers")
        if loader is None:
            return
        self.providers_asked = True

        def done(data):
            if not self.alive:
                return
            self.providers, self.provider = data[0], data[1]
            if self.query:
                self.guarded(self.show_answers, False)

        loader(done)

    def provider_menu(self, anchor):
        if not self.providers:
            self.open_online(self.query)
            return
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        for provider in self.providers:
            menu.add(check if provider["id"] == self.provider else 0, provider["name"],
                     later(lambda p=provider["id"]: (menu.dismiss(), self.pick_provider(p))))
        owner.player.show_menu(menu)

    def pick_provider(self, provider):
        self.provider = provider
        if self.query:
            self.show_answers()

    def open_online(self, query):
        self.close_keyboard()
        self.owner.open_module_screen("search_screen", False, query or None, self.provider or None)

    # -- colors and the end

    def colors_changed(self):
        owner = self.owner
        self.paint_field()
        self.paint_chip()
        if not _is_m3e_look(self.look):
            for block in (getattr(self, "added_row", None), getattr(self, "played_row", None)):
                if block is not None and block.get("pill") is not None:
                    frame = jclass("android.graphics.drawable.GradientDrawable")()
                    frame.setCornerRadius(float(_dp(16)))
                    frame.setStroke(max(1, _dp(1)), jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("textSecondary"), 110))
                    block["pill"].setBackground(frame)
        if self.query and self.answers.getVisibility() == 0:
            self.show_answers(False)

    def dispose(self):
        self.alive = False
        self.owner.player.selection.unwatch(self)
        self.close_keyboard()
        self.release_extra()
        if self.watcher is not None:
            self.watcher.action = None
            try:
                self.field.removeTextChangedListener(self.watcher)
            except Exception:
                pass
        if self.action is not None:
            self.action.action = None
            try:
                self.field.setOnEditorActionListener(None)
            except Exception:
                pass
        self.watcher = None
        self.action = None
        self.field = None
        super().dispose()
