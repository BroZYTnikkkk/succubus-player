# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""A swipe on a mini player grows it into the player (sculpt.Morph draws it, BroNik 2026-12-18): up on the player's own
mini player, down on Telegram's bar over the chats. Here is what Java cannot know: where the big cover stands, what
the player is made of (its views are kept as a picture each time it has stood open for a moment), its colors, the
cover's file, and how the player comes under the finished picture."""

import os

from java import jarray, jclass, jfloat, jint
from android_utils import run_on_ui_thread
from java.lang import Float as JFloat, Boolean as JBoolean, Integer as JInteger, Long as JLong

from . import storage
from .common import CONFIG, Fields, MODE_LYRICS, MODE_PLAYER, PANEL_ACTIVE, _log, no_player_tab, sculpt_method
from .styles import design_of

BOTTOM_SHEET = "org.telegram.ui.ActionBar.BottomSheet"
KEEP_MS = 900  # the player has stood this long: its picture is taken
LYRICS_PAGE = 90  # beside the tabs (PANEL_*): on_lyrics
TAB_MS = 30  # plugin.reopen_tab puts the last tab up right after the sheet is made
# what a view is for the morph, as in sculpt.MorphScene
REST, CONTROLS, TITLE, ARTIST, OF_SONG, ACCENT, DOCK = range(7)
KINDS = {"controlsView": CONTROLS, "titleView": TITLE, "artistView": ARTIST, "timeView": OF_SONG, "durationView": OF_SONG,
         "album": OF_SONG, "seekBar": ACCENT}


class Morph:
    def __init__(self, plugin):
        self.plugin = plugin
        self.opening = ""  # "swipe" or "tap" on Telegram's bar, which grows into the sheet made now
        self.mini_at = None  # the cover of the player's own mini player over a tab, on the screen: left, top, side
        self.colors = (None, 0, 0)  # (song, the player's background and accent with it)
        self.token = 0
        self.left = None  # the page Java has the last picture of (leftOn)
        self.dressed_as = None  # dress_key() of what the player was dressed with last
        self.cut = None  # (the list own_views() gave, what parts() made of it)
        self.kept = {}  # mode -> what its kept picture is of: the same is not taken again
        self.runs = ()
        self.done = None

    def ready(self):
        size = jclass("org.telegram.messenger.AndroidUtilities").displaySize
        return (int(size.x) < int(size.y) and bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled())
                and sculpt_method("sculpt.Morph", "begin") is not None)

    def call(self, name, *args):
        method = sculpt_method("sculpt.Morph", name)
        return method.invoke(None, *args) if method is not None else None

    # -- what it grows into

    def song(self):
        return jclass("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()

    def file(self, mode=MODE_PLAYER):
        """One picture for each design, with and without the lyrics: a look at another one does not take this one's away."""
        return os.path.join(storage.cache_dir(), "morph_scene_%d_%d%s.png" % (
            design_of(self.plugin), no_player_tab(self.plugin),
            "_lyrics" if mode == MODE_LYRICS else ""))

    def look(self):
        """The kept picture is good only for the same design on the same screen."""
        size = jclass("org.telegram.messenger.AndroidUtilities").displaySize
        return "3 %d %d %d %d" % (design_of(self.plugin), no_player_tab(self.plugin),
                                  int(size.x), int(size.y))

    def scene(self, file):
        """What a kept picture says is in it, None when it is not there or of another design or screen."""
        try:
            with open(file + ".txt", encoding="utf-8") as f:
                text = f.read()
            return text if text.startswith(self.look() + "\n") else None
        except FileNotFoundError:
            return None
        except Exception as e:
            _log("morph: kept scene: %s" % e)
            return None

    @staticmethod
    def mode(player=None):
        """The player's mode, or the one it opens in."""
        try:
            return player.mode() if player is not None else int(jclass(CONFIG).getPlayerMode())
        except Exception as e:
            _log("morph: no saved mode: %s" % e)
            return MODE_PLAYER

    def choose(self, player=None):
        """The kept picture of what comes: of the lyrics when the player opens with them, else of the player itself."""
        files = [self.file(), self.file(MODE_LYRICS)]
        if self.mode(player) == MODE_LYRICS:
            files.reverse()
        for file in files + [os.path.join(storage.cache_dir(), "morph_scene.png")]:  # the last: kept before 0.99.1
            text = self.scene(file)
            if text is not None:
                self.call("use", file, text)
                return

    def dress(self, player=None, buttons=None, tab=None):
        self.dressed_as = None
        self.choose(player)
        if player is None and tab is None and self.left == self.page(LYRICS_PAGE) and self.on_lyrics():
            tab = LYRICS_PAGE
        message = self.song()
        song = self.plugin.song_identity(message) if message is not None else None
        back, accent = self.colors[1:] if self.colors[0] == song else (0, 0)
        if player is not None:
            back, accent = self.player_colors(player)
        elif not back and message is not None:
            back, accent = self.seeded(message)
        title = str(message.getMusicTitle() or "") if message is not None else ""
        artist = str(message.getMusicAuthor() or "") if message is not None else ""
        View = jclass("android.view.View")
        bar = player.mini.plate_color if player is not None and player.mini is not None else self.bar_color()
        kind, strength = self.backdrop()
        self.call("dress", self.picture(message), JInteger(back), JInteger(accent), self.look(), self.key(song), title,
                  artist, jarray(View)(buttons) if buttons else None, JInteger(bar),
                  JInteger(kind), JFloat(strength), JInteger(-1 if tab is None else self.page(tab)),
                  jarray(jfloat)(self.mini_at) if tab is not None and self.mini_at else None)
        if player is not None:
            self.dressed_as = self.dress_key(player)

    def dress_key(self, player):
        """What dress() takes from an open player: the same twice needs no dressing."""
        message = self.song()
        return (self.plugin.song_identity(message) if message is not None else None, self.picture(message), self.look(),
                player.mode(), self.player_colors(player), player.mini.plate_color, self.backdrop())

    def ready_shrink(self, player):
        """What the fold takes along, made while the player stands still (Fold.ready_tab)."""
        if player.mini is not None and self.ready() and not self.call("active"):
            if self.dressed_as != self.dress_key(player):
                self.dress(player, player.mini.flying())
            self.parts(player)

    def cool(self):
        """The player is closed."""
        self.dressed_as = self.cut = None
        self.call("cool")

    def on_lyrics(self, player=None):
        """Material 3's lyrics are a screen of their own, over the player: its picture is kept the way a tab's is."""
        from .styles import DESIGN_M3E
        return design_of(self.plugin) == DESIGN_M3E and self.mode(player) == MODE_LYRICS

    def page(self, tab):
        """What the kept picture of a tab is of: the design may change while the player is closed."""
        return design_of(self.plugin) * 100 + tab

    def backdrop(self):
        """What lies behind the player: Backdrop.kind (and Morph.SHADE, when the design darkens it), without a player to ask."""
        from .backdrop import kind_of
        from .styles import BACKDROP_GLOW, STYLES, design_of, theme_get
        kind = kind_of(self.plugin)
        if kind <= BACKDROP_GLOW:
            kind = 0
        elif STYLES[design_of(self.plugin)].shade:
            kind |= 64
        return kind, max(0.0, min(100.0, float(theme_get(self.plugin, "blur_strength", 50)))) / 100.0

    @staticmethod
    def bar_color():
        try:
            theme = jclass("org.telegram.ui.ActionBar.Theme")
            return int(theme.getColor(theme.key_inappPlayerBackground))
        except Exception:
            return 0

    def last_tab(self):
        """The tab a tap on Telegram's bar opens, when it is not the player's own (plugin.reopen_tab)."""
        if no_player_tab(self.plugin):
            return None  # there it opens the player, as the mini player over the tabs does
        last = getattr(self.plugin, "last_tab", None)
        return None if last is None or last == PANEL_ACTIVE else last

    @staticmethod
    def key(song):
        return repr(song).replace("\n", " ")

    def player_colors(self, player):
        return self.area_colors(self.plugin.sheet_fields.get(player.sheet, "colors"))

    def area_colors(self, colors):
        """The background and the accent the player shows with these colors: an area may take the theme's instead."""
        from . import theme_colors
        return (int(theme_colors.source(colors, self.plugin, "backdrop").background),
                int(theme_colors.source(colors, self.plugin, "controls").accent))

    def seeded(self, message):
        """The player's colors for a song it has not been open with, when the client has read the cover already."""
        try:
            package = "com.exteragram.messenger.player."
            seed = jclass(package + "CoverColorExtractor").getCachedSeed(message)
            if seed:
                colors = jclass(package + "PlayerColors").fromSeed(int(seed), True)
                return self.area_colors(colors)
        except Exception as e:
            _log("morph: no color: %s" % e)
        return 0, 0

    def picture(self, message):
        if message is None:
            return None
        from .hooks import audio_file
        path = audio_file(message)
        if path is None:
            return None
        covers = self.plugin.music.covers
        return covers.big(path) or covers.cached(path)[1]

    def place(self, player):
        """The big cover in the sheet, px, or None when it is not laid out as a cover now (the lyrics are open)."""
        if player is None or player.landscape or player.mode() != MODE_PLAYER:
            return None
        view = player.coverView
        rect = view.getCoverRect()
        if rect is None or rect.width() <= 0:
            return None
        fields = self.plugin.cover_fields
        compact = min(1.0, max(0.0, fields.float(view, "compact")))
        pause = fields.float(view, "pauseScale")
        side = rect.width() * (pause + (1.0 - pause) * compact)
        return (view.getLeft() + rect.centerX() - side / 2.0, view.getTop() + rect.centerY() - side / 2.0, side,
                self.plugin.cover_radius_px())

    def place_or_kept(self, player):
        """place(), and with the lyrics open where the cover was last seen; None where that is not known. Material 3's
        lyrics are a screen of their own over the player: there is nothing to take from under them."""
        if player.landscape or player.mode() != MODE_LYRICS:
            return self.place(player)
        if player._is_m3e():
            return None
        text = self.scene(self.file())
        place = tuple(float(v) for v in text.split("\n")[2].split(" ")[1:5]) if text else None
        return place if place and place[2] > 0 else None

    def soon(self, player):
        """The player opened, came back from a tab or has another song: its picture is taken once it stands still."""
        self.token += 1
        token = self.token
        run_on_ui_thread(lambda: token == self.token and self.plugin.player is player and self.remember(player), KEEP_MS)

    def remember(self, player):
        try:
            message = self.song()
            if message is None:
                return
            if player.active_tab != PANEL_ACTIVE:
                self.closing(player)
                return
            if self.call("active"):  # a slow first opening is still on its way
                self.soon(player)
                return
            if self.on_lyrics(player):
                self.closing(player)
            song = self.plugin.song_identity(message)
            self.colors = (song,) + self.player_colors(player)
            mode = player.mode()
            place = self.place_or_kept(player)
            if place is None and mode == MODE_LYRICS and not player.landscape and not player._is_m3e():
                place = (0.0, 0.0, 0.0, 0.0)  # not known: MorphScene.read
            if player.fold.on:
                self.warm()
                player.fold.ready_tab(0)
            what = (self.look(), self.colors, place)
            if place is None or what == self.kept.get(mode):
                return
            views, kinds = self.parts(player)
            self.call("keep", player.layout, views, kinds, self.file(mode), self.look(), self.key(song), JInteger(self.colors[2]),
                      *[JFloat(float(v)) for v in place])
            self.kept[mode] = what
        except Exception as e:
            self.plugin.report("morph", e)

    def parts(self, player):
        """The player's own views and what each is (KINDS), without its cover and what lies behind it."""
        found = player.own_views()
        if self.cut is None or self.cut[0] is not found:
            self.cut = (found, self.find_parts(player))
        return self.cut[1]

    @staticmethod
    def find_parts(player):
        kinds = {}
        for name, kind in KINDS.items():
            view = getattr(player, name, None)
            if view is not None:
                kinds[view.hashCode()] = kind
        if getattr(player.quality, "view", None) is not None:
            kinds[player.quality.view.hashCode()] = OF_SONG
        skip = {player.coverView.hashCode()}
        for root in (getattr(getattr(player, "backdrop", None), "holder", None), getattr(player.mini, "root", None),
                     getattr(player, "light_holder", None), getattr(player, "m3e_dock_glass_holder", None),
                     getattr(getattr(player, "mini", None), "_m3e_glass_holder", None),
                     player.selection.root()):
            if root is not None:
                skip.add(root.hashCode())
        own = [(v, kinds.get(v.hashCode(), REST)) for v in player.own_views() if v.hashCode() not in skip]
        own += [(v, DOCK) for v in player.panel_views() if v is not None and v.hashCode() not in skip]
        own.sort(key=lambda pair: pair[1] != ACCENT)  # cut out of the picture before anything is drawn over it
        return jarray(jclass("android.view.View"))([v for v, _ in own]), jarray(jint)([k for _, k in own])

    def closing(self, player):
        """The tab has stood a moment, or the sheet is about to go away: how it looks is kept for the tap that brings it back."""
        try:
            page = player.active_tab if player.active_tab != PANEL_ACTIVE else LYRICS_PAGE if self.on_lyrics(player) else None
            if page is not None and self.ready():
                at = jarray(jint)([0, 0])
                player.layout.getLocationOnScreen(at)
                if at[1] != 0 or player.layout.getTranslationX() != 0 or player.sheet.isDismissed():
                    return  # a finger pulls it down: the picture taken while it stood is good
                self.note_mini(player)
                for index, stack in player.stacks():
                    if index == player.active_tab and (len(stack.stack) > 1 or not self.call("atTop", stack.root)):
                        return  # it opens on its first page, from the top: the picture taken there stays
                self.left = self.page(page)
                self.call("leftOn", player.sheet.getWindow(), JInteger(self.left))
        except Exception as e:
            _log("morph: no picture of the tab: %s" % e)

    def note_mini(self, player):
        cover = getattr(player.mini, "cover", None)
        root = getattr(player.mini, "root", None)
        self.mini_at = None
        if cover is None or root is None or not root.isShown() or cover.getWidth() <= 0 or player.landscape:
            return
        at = jarray(jint)([0, 0])
        cover.getLocationOnScreen(at)
        self.mini_at = [float(at[0]), float(at[1]), float(cover.getWidth())]

    # -- the player's own mini player

    def grow(self, player, card, cover, buttons):
        """The card starts growing under the finger. False: it does not (animations off in the system, no DEX)."""
        if not self.ready():
            return False
        try:
            self.dress(player, buttons)
            self.call("corner", JFloat(player.mini.corner))
            self.call("begin", player.layout, card, cover, JFloat(player.mini.radius()), JBoolean(True))
            return bool(self.call("active"))
        except Exception as e:
            self.plugin.report("morph", e)
            return False

    def follow(self, dy):
        self.call("follow", JFloat(float(dy)))

    def settle(self, going, done):
        from .library_ui import Run
        self.done = Run(done)  # held until it runs
        self.call("settle", JBoolean(bool(going)), self.done)

    def leave(self):
        self.call("leave")

    def shrink(self, player, root, own, coming):
        """The same the other way (fold.py): the player becomes its mini player. False: it does not."""
        mini = player.mini
        if not self.ready() or mini is None or not mini.shown or not mini.stand():
            return False
        try:
            if self.dressed_as != self.dress_key(player):
                self.dress(player, mini.flying())
            self.call("corner", JFloat(mini.corner))
            View = jclass("android.view.View")
            place = self.place_or_kept(player)  # None: the kept picture takes the place of what is not known
            parts, kinds = self.parts(player) if place is not None else (None, None)
            self.call("shrink", root, mini.card, mini.cover, JFloat(mini.radius()), jarray(View)(own),
                      jarray(View)(coming), parts, kinds, jarray(jfloat)([float(v) for v in place]) if place else None)
            return bool(self.call("active"))
        except Exception as e:
            self.plugin.report("morph", e)
            return False

    def hold(self, share):
        self.call("hold", JFloat(float(share)))

    def land(self):
        self.call("land")

    def warm(self):
        kind, strength = self.backdrop()
        self.call("warm", self.picture(self.song()), JInteger(kind), JFloat(strength))

    # -- Telegram's bar over the chats

    def install(self):
        """Tells the bar's swipes (sculpt.BarSwipes) what to ask; again when the settings change."""
        grow = sculpt_method("sculpt.BarSwipes", "grow")
        if grow is None:
            return
        from .library_ui import Run
        moving = bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled())
        self.runs = (Run(self.dressed) if moving else None, Run(lambda: self.arrived("swipe")),
                     Run(self.dressed_tap) if moving else None, Run(lambda: self.arrived("tap")))
        grow.invoke(None, *self.runs)

    def dressed(self):
        try:
            self.dress()
        except Exception as e:
            self.plugin.report("morph", e)

    def dressed_tap(self):
        try:
            self.dress(tab=self.last_tab())
        except Exception as e:
            self.plugin.report("morph", e)

    def arrived(self, how):
        self.opening = how

    def arrive(self, player):
        """A sheet is being made (plugin.open_player). Grown from Telegram's bar, it comes in by fading under the
        picture instead of sliding from below. True: it opens on the player's own tab, a swipe does that."""
        opening, self.opening = self.opening, ""
        if opening == "swipe":
            self.plugin.last_tab = PANEL_ACTIVE
        if opening and self.call("active"):
            try:
                Fields(BOTTOM_SHEET).field("showWithoutAnimation").setBoolean(player.sheet, True)
                hold = TAB_MS if opening == "tap" and (self.last_tab() is not None or self.on_lyrics()) else 0
                self.call("rise", player.layout, player.sheet.getBackDrawable(), JLong(hold))
            except Exception as e:
                self.call("drop")
                self.plugin.report("morph", e)
        elif not opening:
            self.hurry(player)
        return opening == "swipe"

    def hurry(self, player):
        """A tap: the client waits 150 ms before the sheet starts to slide in. It starts as soon as it is drawn."""
        try:
            field = Fields(BOTTOM_SHEET).field("startAnimationRunnable")
            self.call("hurry", player.sheet, player.layout, field)
        except Exception as e:
            _log("morph: no early start: %s" % e)
