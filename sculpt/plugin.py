# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import os
import time

from android_utils import run_on_ui_thread
from base_plugin import BasePlugin, MenuItemData, MenuItemType
from java import dynamic_proxy, jarray, jclass
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger, Long as JLong
from ui.bulletin import BulletinHelper
from ui.settings import Divider

from .i18n import tr
from .common import _dp, on_ui, CANVAS_BACKGROUNDS, CANVAS_FIELDS, CHECKS, first_class, ID_OPEN_SETTINGS, COLORS, CONFIG, CONTROLS, COVER, Fields, ID_COVER_RADIUS, ID_FLAT_SEEK, ID_VIS_BOTTOM, ID_VIS_COLORS, ID_VIS_DENSITY, ID_VIS_HEIGHT, ID_VIS_STYLE, ID_VIS_TOP, LAYOUT, MEDIA_CONTROLLER, MESSAGE_OBJECT, PLAYER_COVERS, RADIUS_LABELS, RADIUS_VALUES, SEGMENT_DRAWABLE, SETTINGS_SHEET, SHEET, VERSION, VIS_COLORS, VIS_DENSITIES, VIS_HEIGHTS, VIS_STYLES, _ctx, sculpt_method, _java_class, _log, _show_error, OLD_PLUGIN_ID, PLUGIN_ID
from .music import ListenTimer, MusicData, local_path
from .library_ui import Run
from .player import Player
from .queues import QueueStore
from .playlists import PlaylistStore
from .sleep_timer import SleepTimer
from .speed import SpeedController
from .power import PowerSaver
from .stats import StatsStore
from . import profiler
from . import words as song_words
# at load, not on unload: an update through the client's install sheet replaces the files first (library_ui, kit)
from . import bottom_tab, cover_swipes, gestures, leaving, pill
from .hooks import OwnColorsHook, RhythmVisibleHook, CanvasBackgroundHook, CanvasEnabledHook, CoverDrawHook, NoCanvasHook, CoverSourceHook, AudioInfoHook, TagsHook, FileLoadedHook, CoverColorsHook, NextSongHook, LyricsStateHook, ShowMenuHook, ArtworkHook, BackHook, BindHook, ColorsHook, ConstructorHook, ControlsColorsHook, GlowColorsHook, SeekColorsHook, ToggleSourceHook, RoundPlayHook, ImmersiveHook, CoverRectHook, DetachHook, DismissHook, DrawHook, HeaderHook, NeighborHook, CoverSwapHook, SwipeHook, LyricsHook, LyricsCacheHook, LyricsRequestHook, LyricsPositionHook, LyricsSetHook, LayoutHook, ModeHook, ModeSegmentColorsHook, ModeSegmentsHook, NeedsArtworkHook, NewPlayerHook, OpenModeHook, PauseHook, MarksResumeHook, PlayHook, PlaylistHook, PreloadArtworkHook, SettingLinkHook, PredictiveBackHook, RhythmHook, SettingsClickHook, SettingsFillHook, ShareInHook, SpeedColorsHook, SongFadeHook, OrderButtonsHook, ToggleColorsHook, FocusChangeHook, PauseFadeHook, TransitionsHook, unstick_artwork, SongSilenceHook, VolumeHoldHook, RestoreSpeedHook, SetSpeedHook, SpeedButtonsHook, SpeedClickHook, SwitcherTextHook, LyricsShowHook


SETTLE_MS = 800  # a swiped cover and the new colors have come to rest by then


class SculptPlayerPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self.hooks = []
        self.player = None
        self.closed_player = None  # a player whose sheet is gone, while it lets go of its views
        self.sheet_fields = None
        self.layout_fields = None
        self.reported = set()
        self.callbacks = []
        self.music = None
        self.link_share = None  # the module mornye_link's Share while it is loaded (music.py tells it of changes)
        self.queues = None
        self.media_marks = None  # media_marks.MediaMarks: a pause by hand clears the client's marks to play again
        self.resume = None  # resume.PlayerResume: brings back the last queue paused after a restart
        self.home_first = False  # the sheet being made opens on Home (open_from_menu)
        self.playlists = None
        self.tg_library = None  # tg_library.TelegramLibrary: songs from chats kept in the library (P-129)
        self.sources = None  # tg_sources.Sources: channels and chats as a pool of songs (P-129)
        # "stop after this song": the song's identity, and the one that played last
        self.stop_after = None
        self.last_song = None
        self.canvas_delegate_hooked = False
        self.swipe_hook = None
        self.smart_canvas = None  # where each song's video goes (P-144)
        self.canvas_in_cover = False  # the Canvas video inside the cover, not behind the player (setting canvas_place)
        self.canvas_grain = True  # grain over the sharp Canvas video (setting canvas_grain)
        self.flash_run = None  # sculpt.Flashes: a video was stopped
        self.flash_told = False
        self.canvas_pause = True  # the Canvas video stands still while the song is paused (setting canvas_pause)
        self._canvas_video = None  # (background hash, playing) last given to CanvasFx.play
        self._canvas_play = None  # CanvasFx.play, found when first needed
        self._media = None  # MediaController.getInstance(), read on every frame of the Canvas
        self.canvas_alpha_live = None  # the cover's alpha over a Canvas video while a finger sets it (CoverSwipes)
        self._canvas_cover_alpha = None
        self._cover_radius = None
        self._cover_radius_px = None
        self._cover_radius_jfloat = None
        self._dp14_jfloat = None
        self._dp36 = None
        self._density = None
        self.cover_from_cache = False  # inside PlayerCovers.setCover for a song whose square cover is kept
        self._words_pending = None  # the words before a song change, while bindMessage runs (sculpt/words.py)
        self._suppress_switcher = False  # the client's own change of the title and artist is off meanwhile
        self.song_ended = False  # inside MediaController's move to the next song after one played to its end
        self.listen = None
        self.transitions = None  # transitions.Transitions: crossfades between songs
        self.next_info = None  # preload.NextInfo: the next song's tags and cover read ahead
        self.frame = None  # frame.FrameLink: the player's frame drawn in Java, with no Python on the way
        self.spread = None  # spread.Spread: what of a new song may come a few frames later
        self.lyrics_next = None  # lyrics_next.LyricsNext: the next song's text ahead, and through a crossfade
        self.endless = None  # endless.Endless: similar songs join the end of the queue
        self.smart = None  # smart_shuffle.SmartShuffle: the next few songs of a shuffle line up (off by default)
        self.passports = None  # passport.Passports: each song listened to once, for AutoMix and the endless playlist
        self.new_round = None  # new_round.NewRound: a mixed queue is mixed again when it ends
        self.sleep_timer = SleepTimer(self)
        self.speed = None
        from .popup import Popup
        self.popup = Popup(self)  # the player over other apps (P-140)
        from .morph import Morph
        self.morph = Morph(self)  # a mini player grows into the player (P-154)
        from .fab import ChatFab
        self.fab = ChatFab(self)  # the closed player as a button on the chat list (P-166)
        self.speed_click_hooked = False
        self.speed_long_hooked = False
        self.power = PowerSaver(self)
        self.stats = None
        self.media_fields = None
        self.sheet_methods = {}
        self.split_wanted = []  # modules to ask about once the player is open (ask_split_modules)
        self.extensions = None  # the module mornye_search puts its extensions.Extensions here
        self.checks = None  # checks.py: its downloads that wait for a service's check
        self.plain_colors = None  # the song's colors before the theme's own went over them (OwnColorsHook)
        self.dressed = False
        self.modules = None  # modules/host.py: LyricFy and other parts installed on their own

    def adopt_old_settings(self):
        """Once, before anything reads a setting: the settings kept under the old id (sculpt_player) move to this one.
        The data folder (sculpt_data) does not depend on the id and stays as it is."""
        try:
            import plugin_settings
            mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
            if "adopted_from" in mine:
                return
            old = plugin_settings.get_all_settings(OLD_PLUGIN_ID) or {}
            merged = dict(old)
            merged.update(mine)  # anything already set under the new id wins
            merged["adopted_from"] = OLD_PLUGIN_ID if old else ""
            if not merged.keys() - {"adopted_from"}:
                merged["mini_quiet"] = True  # a new person: the mini player without previous and next (mini_player.skips)
            plugin_settings.set_all_settings(PLUGIN_ID, merged)
            _log("settings: %d taken over from %s" % (len(old), OLD_PLUGIN_ID))
        except Exception as e:
            _log("settings: not taken over (%s: %s)" % (type(e).__name__, e))

    def adopt_common_look(self):
        """Once: the look settings common to every design become the own ones of the design in use (styles.adopt_common)."""
        try:
            import plugin_settings
            from .styles import THEMED_MARK, adopt_common
            mine = plugin_settings.get_all_settings(PLUGIN_ID) or {}
            if mine.get(THEMED_MARK):
                return
            merged = adopt_common(mine)
            merged[THEMED_MARK] = True
            plugin_settings.set_all_settings(PLUGIN_ID, merged)
            _log("settings: the look is kept per design now")
        except Exception as e:
            _log("settings: the look stays common (%s: %s)" % (type(e).__name__, e))

    def warn_old_plugin(self):
        """Two copies of the player hook the same sheet and fight over it: say so while the old one is still on."""
        try:
            controller = jclass("com.exteragram.messenger.plugins.PluginsController").getInstance()
            old = controller.getPlugins().get(OLD_PLUGIN_ID)
            if old is None or not old.isEnabled():
                return
            run_on_ui_thread(lambda: BulletinHelper.show_info(
                tr("Включён старый Sculpt Player: выключите или удалите его в Плагинах, иначе два плеера мешают друг другу.")), 2500)
        except Exception as e:
            _log("old plugin check: %s" % type(e).__name__)

    def on_plugin_load(self):
        self.adopt_old_settings()
        self.adopt_common_look()
        try:
            from .styles import mirror_align
            mirror_align(self)
        except Exception as e:
            _log("lyrics align: %s" % e)
        try:
            from . import themes
            from .devmode import feature
            if feature(self, "themes"):
                themes.start(self)
        except Exception as e:
            _log("themes: %s: %s" % (type(e).__name__, e))
        from . import theme_colors
        theme_colors.bind(self)
        self.power.start()
        from . import profiler
        profiler.configure(self)
        self.warn_old_plugin()
        try:
            self.sheet_fields = Fields(SHEET)
            self.media_fields = Fields(MEDIA_CONTROLLER)
            self.music = MusicData(self)
            self.music.covers.on_extracted = self.cover_extracted
            self.queues = QueueStore(self)
            from .resume import PlayerResume
            self.resume = PlayerResume(self)
            self.playlists = PlaylistStore(self)
            try:
                from .tg_library import TelegramLibrary
                from .tg_sources import Sources, STALE_S
                self.tg_library = TelegramLibrary(self)
                self.sources = Sources(self)
                if self.sources.items:
                    sources = self.sources
                    # after the start: the client is busy with its own requests then
                    run_on_ui_thread(lambda: (sources.listen(), sources.kick(STALE_S)), 30000)
            except Exception as e:
                self.sources = None
                _log("sources: %s" % e)
            self.stats = StatsStore(self)
            try:
                from .passport import Passports
                self.passports = Passports(self)
                self.passports.start()
            except Exception as e:
                self.passports = None
                _log("passports: %s" % e)  # AutoMix then analyzes each song near its end, as before
            self.speed = SpeedController(self)
            self.listen = ListenTimer(self)
            self.layout_fields = Fields(LAYOUT)
            self.cover_fields = Fields(COVER)
            sheet = self.sheet_fields.cls
            layout = self.layout_fields.cls
            view = _java_class("android.widget.ImageView")
            drawable = _java_class(SEGMENT_DRAWABLE)
            colors = _java_class(COLORS)
            controls = _java_class(CONTROLS)
            cover = _java_class(COVER)
            config = _java_class(CONFIG)
            i, f, b = JInteger.TYPE, JFloat.TYPE, JBoolean.TYPE

            self.remember(self.hook_all_constructors(sheet, ConstructorHook(self, "constructor")))
            from .frame import FrameLink
            from .spread import Spread
            self.frame = FrameLink(self)
            self.spread = Spread(self)
            self.frame.begin()  # the hooks of the player's frames go in through it, in Java where it can
            self.install(layout, "computeGeometry", (i,), LayoutHook(self, "computeGeometry", lambda p, a: p.geometry(int(a.args[0]))))
            self.install(layout, "onMeasure", (i, i), LayoutHook(self, "onMeasure", lambda p, a: p.measure()))
            self.install(layout, "onLayout", (b, i, i, i, i), LayoutHook(self, "onLayout", lambda p, a: p.place()))
            self.frame.hook("mode_segments", layout, "layoutModeSegments", (), ModeSegmentsHook(self, "layoutModeSegments"))
            self.frame.hook("mode_segment", sheet, "applyModeSegment", (view, drawable, colors), ModeSegmentColorsHook(self, "applyModeSegment"))
            self.frame.hook("colors", sheet, "applyColors", (colors,), ColorsHook(self, "applyColors"))
            self.frame.hook("speed_colors", sheet, "applySpeedColors", (colors,), SpeedColorsHook(self, "applySpeedColors"))
            self.transitions_hook = TransitionsHook(self, "applyTransitions")
            self.frame.hook("transitions", sheet, "applyTransitions", (), self.transitions_hook)
            self.install(sheet, "showMenu", (), ShowMenuHook(self, "showMenu"))
            self.install(sheet, "bindMessage", (b, b), BindHook(self, "bindMessage"))
            try:
                sw_cls = _java_class("org.telegram.ui.Components.AudioPlayerAlert$ClippingTextViewSwitcher")
                cs = _java_class("java.lang.CharSequence")
                sw_method = None
                cur = sw_cls
                while cur is not None:
                    try:
                        sw_method = cur.getDeclaredMethod("setText", cs, b)
                        break
                    except Exception:
                        cur = cur.getSuperclass()
                if sw_method is not None:
                    sw_method.setAccessible(True)
                    self.remember(self.hook_method(sw_method, SwitcherTextHook(self, "switcherSetText")))
                    if self.frame is not None:
                        self.frame.hook_only("switcher", sw_method)  # new words lay out the switcher alone
            except Exception as e:
                _log("switcher hook: %s" % type(e).__name__)  # title/artist then keep the client's own switcher animation
            try:
                self.install(sheet, "setImmersive", (b, b), ImmersiveHook(self, "setImmersive"))
            except Exception as e:
                _log("immersive hook: %s" % e)  # a tap on the cover over a Canvas may then hide the buttons
            self.install(sheet, "updateRhythm", (), RhythmHook(self, "updateRhythm"))
            self.frame.hook("draw", layout, "onDraw", (_java_class("android.graphics.Canvas"),), DrawHook(self, "onDraw"))
            try:
                self.frame.hook("visible", _java_class("com.exteragram.messenger.player.ui.RhythmBackground"), "isVisible", (),
                                RhythmVisibleHook(self, "rhythmVisible"))
            except Exception as e:
                _log("rhythm hook: %s" % type(e).__name__)  # the glow then goes on under a blurred backdrop
            self.install(controls, "setColors", (i, i, i, i), ControlsColorsHook(self, "setColors"))
            # "Cover colors" by areas: what the client itself paints with the cover's colors (theme_colors.source)
            for cls, name, types, hook in (
                    (_java_class("com.exteragram.messenger.player.ui.WavySeekBar"), "setColors", (i, i, i, i, i),
                     SeekColorsHook(self, "seekColors")),
                    (_java_class("com.exteragram.messenger.player.ui.RhythmBackground"), "setColors", (_java_class("[I"), i, b),
                     GlowColorsHook(self, "glowColors")),
                    (sheet, "applyToggle", (view, drawable, colors, b), ToggleSourceHook(self, "toggleSource", 2)),
                    (sheet, "animateColors", (colors, b), OwnColorsHook(self, "ownColors"))):
                try:
                    self.install(cls, name, types, hook)
                except Exception as e:
                    _log("area colors %s: %s" % (name, type(e).__name__))  # it then keeps the cover's colors
            unseen = sculpt_method("sculpt.Unseen", "install")
            if unseen is not None:
                try:
                    why = str(unseen.invoke(None, _java_class("com.exteragram.messenger.player.ui.PlayerQueueView")))
                except Exception as e:
                    why = type(e).__name__
                if why:
                    _log("the client's queue: %s" % why)  # it then works unseen, as before
            self.install_tint(sheet)
            try:
                self.frame.hook("play", controls, "drawPlay", (_java_class("android.graphics.Canvas"), _java_class("android.graphics.RectF"), f),
                                RoundPlayHook(self, "drawPlay"))
            except Exception as e:
                _log("round play hook: %s" % type(e).__name__)  # Succubus then keeps the client's pill
            try:
                self.frame.hook("skip", controls, "drawSkip", (_java_class("android.graphics.Canvas"), _java_class("android.graphics.RectF"), f,
                                                     _java_class("org.telegram.ui.Components.RLottieDrawable"), b),
                             RoundPlayHook(self, "drawSkip"))
            except Exception as e:
                _log("remote hook: %s" % type(e).__name__)  # Succubus's skips then move with the play
            self.frame.hook("cover_rect", cover, "setCoverRect", (f, f, f, f, f), CoverRectHook(self, "setCoverRect"))
            self.frame.hook("no_canvas", cover, "setCurrentCanvas", (f,), NoCanvasHook(self, "setCurrentCanvas"))
            self.frame.hook("cover_draw", cover, "onDraw", (_java_class("android.graphics.Canvas"),), CoverDrawHook(self, "coverDraw"))
            for which, name, types in (("pause", "setPlaying", (b, b)), ("pause_handover", "handOverPauseScale", (JInteger.TYPE,))):
                try:  # Mornye's deeper pause shrink (MornyeStyle.deep_pause); without it the client's own stays
                    method = cover.getDeclaredMethod(name, *types)
                    method.setAccessible(True)
                    self.frame.hook_only(which, method)
                except Exception as e:
                    _log("pause hook %s: %s" % (name, type(e).__name__))
            try:
                videos = first_class(CANVAS_BACKGROUNDS)
                drawn = [tuple(m.getParameterTypes()) for m in videos.getDeclaredMethods() if str(m.getName()) == "draw"]
                hook = CanvasBackgroundHook(self, "canvasBackground")
                if len(drawn) == 1 and len(drawn[0]) == 9:
                    self.frame.hook("canvas_draw", videos, "draw", drawn[0], hook)
                else:
                    self.remember(self.hook_all_methods(videos, "draw", hook))
            except Exception as e:
                _log("canvas background hook: %s" % e)  # only "Canvas in the cover" needs it
            try:
                self.install(_java_class("com.exteragram.messenger.player.motion.CanvasRepository"), "isEnabled", (),
                             CanvasEnabledHook(self, "canvasEnabled"))
            except Exception as e:
                _log("canvas enabled hook: %s" % type(e).__name__)  # 13.1 has no CanvasRepository; CanvasBackgroundHook still hides it
            self.install(cover, "setCover", (_java_class(MESSAGE_OBJECT), b, i), CoverSwapHook(self, "coverSetCover"))
            cover_swipes.install(cover)
            self.install(config, "getNewPlayerStyle", (), NewPlayerHook(self, "getNewPlayerStyle"))
            self.install(config, "getPlayerMode", (), OpenModeHook(self, "getPlayerMode"))
            self.install(sheet, "updateHeader", (), HeaderHook(self, "updateHeader"))
            self.install(sheet, "setMode", (i, b), ModeHook(self, "setMode"))
            self.install(layout, "onDetachedFromWindow", (), DetachHook(self, "onDetachedFromWindow"))
            self.install(sheet, "onBackPressed", (), BackHook(self, "onBackPressed"))
            self.install_predictive_back()
            try:
                self.install(sheet, "dismiss", (), DismissHook(self, "dismiss"))
            except Exception as e:
                _log("no picture of the closing sheet: %s" % e)
            gestures.install(sheet, f)
            try:
                leaving.install(sheet)
            except Exception as e:
                _log("leave: %s" % e)
            self.install(sheet, "getNeighborMessage", (i,), NeighborHook(self, "getNeighborMessage"))
            message = _java_class(MESSAGE_OBJECT)
            self.install(message, "getArtworkUrl", (b,), ArtworkHook(self, "getArtworkUrl"))
            try:
                self.install(_java_class("org.telegram.messenger.audioinfo.AudioInfo"), "getAudioInfo",
                             (_java_class("java.io.File"),), TagsHook(self, "audioTags"))
            except Exception as e:
                _log("tags hook: %s" % type(e).__name__)  # the songs the client can't read then have no cover in the notification
            self.install(_java_class(PLAYER_COVERS), "needsArtwork", (message,), NeedsArtworkHook(self, "needsArtwork"))
            try:
                from .smart_canvas import SmartCanvas
                smart = SmartCanvas(self)
                smart.install()
                self.smart_canvas = smart
            except Exception as e:
                _log("smart canvas: %s: %s" % (type(e).__name__, e))  # every video then plays behind the player
            covers_cls = _java_class(PLAYER_COVERS)
            self.install(covers_cls, "setCover", (_java_class("org.telegram.messenger.ImageReceiver"), message, i, b),
                         CoverSourceHook(self, "coverSource"))
            self.install(covers_cls, "getPlayingAudioInfo", (message,), AudioInfoHook(self, "audioInfo"))
            try:
                self.install(sheet, "onCoverBitmapLoaded", (message, _java_class("org.telegram.messenger.ImageReceiver")),
                             CoverColorsHook(self, "coverColors"))
            except Exception as e:
                _log("cover colors hook: %s" % type(e).__name__)  # a late cover may then keep the last song's colors
            try:
                self.install(covers_cls, "onFileLoaded", (_java_class("java.lang.String"),), FileLoadedHook(self, "fileLoaded"))
            except Exception as e:
                _log("file loaded hook: %s" % type(e).__name__)  # a neighbor downloaded later shows the small cover once
            self.remember(self.hook_all_methods(self.media_fields.cls, "playMessage", profiler.wrap_hook("playMessage", PlayHook(self, "playMessage"))))
            try:
                from .vibes import migrate
                migrate(self)  # the old common mode becomes the AutoMix and the endless ones (P-124)
                from .transitions import Transitions
                from .endless import Endless
                self.endless = Endless(self)
                from .smart_shuffle import SmartShuffle
                self.smart = SmartShuffle(self)
                from .new_round import NewRound
                self.new_round = NewRound(self)
                self.transitions = Transitions(self)
                self.remember(self.hook_all_methods(self.media_fields.cls, "playMessage", SongFadeHook(self, "songFade")))
                try:
                    # the song that fades in is silent from its first sound: the new player starts at full volume
                    self.install(_java_class("org.telegram.ui.Components.VideoPlayer"), "play", (), SongSilenceHook(self, "songSilence"))
                    self.install(self.media_fields.cls, "setPlayerVolume", (), VolumeHoldHook(self, "volumeHold"))
                except Exception as e:
                    _log("fade-in volume hooks: %s" % type(e).__name__)  # a song may then be heard at full volume for a moment
                try:
                    self.media_fields.field("audioVolumeAnimator")
                    self.remember(self.hook_all_methods(self.media_fields.cls, "pauseMessage",
                                                        PauseFadeHook(self, "pauseFade", True)))
                    self.install(self.media_fields.cls, "resumeAudio", (message,), PauseFadeHook(self, "playFade", False))
                    self.install(self.media_fields.cls, "onAudioFocusChange", (JInteger.TYPE,), FocusChangeHook(self, "focusChange"))
                except Exception as e:
                    _log("pause fade hooks: %s" % type(e).__name__)  # pause and play then fade the client's 0.3 s
                # a song already playing (the plugin was updated mid-song) gets its crossfade too
                run_on_ui_thread(self.transitions.song_started, 1500)
            except Exception as e:
                self.transitions = None
                _log("transitions hook: %s" % type(e).__name__)  # songs then change the client's way, without a crossfade
            try:
                from .preload import NextInfo
                self.next_info = NextInfo(self)
                run_on_ui_thread(self.next_info.song_started, 1500)  # a song already playing (the plugin was updated)
            except Exception as e:
                _log("preload: %s" % type(e).__name__)  # the client then reads the next song's tags when it starts
            try:
                self.install(sheet, "updateOrderButtons", (b,), OrderButtonsHook(self, "orderButtons"))
            except Exception as e:
                _log("order buttons hook: %s" % type(e).__name__)  # the repeat button then never shows the endless playlist
            try:
                handle = self.hook_all_methods(sheet, "updateToggleColors", ToggleColorsHook(self, "toggleColors"))
                if handle:
                    self.remember(handle)
            except Exception as e:
                _log("toggle colors hook: %s" % type(e).__name__)
            try:
                handle = self.hook_all_methods(sheet, "cycleSpeed", profiler.wrap_hook("cycleSpeed", SpeedClickHook(self, "cycleSpeed")))
                if handle:
                    self.remember(handle)
                    self.speed_click_hooked = True
            except Exception as e:
                _log("speed tap hook: %s" % type(e).__name__)
            try:
                handle = self.hook_all_methods(sheet, "showSpeedMenu", profiler.wrap_hook("showSpeedMenu", SpeedClickHook(self, "showSpeedMenu")))
                if handle:
                    self.remember(handle)
                    self.speed_long_hooked = True
            except Exception as e:
                _log("speed menu hook: %s" % type(e).__name__)
            try:
                self.install(sheet, "updateSpeedButtons", (b,), SpeedButtonsHook(self, "updateSpeedButtons"))
                self.speed.buttons_hooked = True
            except Exception as e:
                _log("speed buttons hook: %s" % type(e).__name__)
            try:
                self.install(self.media_fields.cls, "setPlaybackSpeed", (b, f), SetSpeedHook(self, "setPlaybackSpeed"))
            except Exception as e:
                _log("set speed hook: %s" % type(e).__name__)
            try:
                self.install(self.media_fields.cls, "restoreMusicPlaybackSpeed", (), RestoreSpeedHook(self, "restoreMusicPlaybackSpeed"))
            except Exception as e:
                _log("restore speed hook: %s" % type(e).__name__)
            run_on_ui_thread(self.speed.sync_playing, 1500)
            try:
                # the static method only calls the Companion's, short enough for ART to put it into its caller: both
                for owner in ("PluginsController", "PluginsController$Companion"):
                    self.remember(self.hook_all_methods(_java_class("com.exteragram.messenger.plugins." + owner),
                                                        "openPluginSettings", SettingLinkHook(self, "settingLink")))
            except Exception as e:
                _log("setting links: %s" % type(e).__name__)  # links to settings then open the SDK page
            try:
                self.install(_java_class("org.telegram.messenger.ImageLoader"), "preloadArtwork",
                             (_java_class("java.lang.String"),), PreloadArtworkHook(self, "preloadArtwork"))
                unstick_artwork(self.reload_cover)
            except Exception as e:
                _log("artwork preload: %s" % type(e).__name__)  # a phone's song may then show an empty cover
            try:
                from .media_marks import MediaMarks
                self.media_marks = MediaMarks(self)
            except Exception as e:
                _log("media marks: %s" % type(e).__name__)
            try:
                self.remember(self.hook_all_methods(self.media_fields.cls, "pauseMessage", PauseHook(self, "pauseMessage")))
            except Exception as e:
                _log("pause hook: %s" % type(e).__name__)  # the Canvas then stops at its next frame instead
            try:
                self.install(self.media_fields.cls, "resumeAudio", (message,), MarksResumeHook(self, "marksResume"))
            except Exception as e:
                _log("resume marks hook: %s" % type(e).__name__)  # an old mark may then play a paused song
            try:
                self.install(self.media_fields.cls, "playNextMessageWithoutOrder", (b,), NextSongHook(self, "nextSong"))
            except Exception as e:
                _log("next song hook: %s" % type(e).__name__)  # "stop after this song" then never pauses, the rest works
            self.install(self.media_fields.cls, "setPlaylist", (_java_class("java.util.ArrayList"), message, JLong.TYPE, b,
                                                                _java_class(MEDIA_CONTROLLER + "$PlaylistGlobalSearchParams")),
                         PlaylistHook(self, "setPlaylist"))
            settings = _java_class(SETTINGS_SHEET)
            self.install(settings, "fillItems", (_java_class("java.util.ArrayList"), _java_class("org.telegram.ui.Components.UniversalAdapter")),
                         SettingsFillHook(self, "fillItems"))
            self.install(settings, "onItemClick", (_java_class("org.telegram.ui.Components.UItem"), _java_class("android.view.View")),
                         SettingsClickHook(self, "onItemClick"))
            lyrics_view = _java_class("com.exteragram.messenger.player.ui.LyricsView")
            self.install(lyrics_view, "setState", (i, _java_class("java.lang.CharSequence"), _java_class("java.lang.CharSequence"),
                                                   _java_class("java.lang.CharSequence")), LyricsStateHook(self, "setState"))
            self.frame.hook("position", lyrics_view, "setPosition", (JLong.TYPE, b), LyricsPositionHook(self, "lyricsPosition"))
            # (Lyrics, CharSequence) in 13.1, (Lyrics, CharSequence, int subtitle) in 13.2: every overload
            self.remember(self.hook_all_methods(lyrics_view, "setLyrics", profiler.wrap_hook("setLyrics", LyricsSetHook(self, "setLyrics"))))
            self.install(_java_class("com.exteragram.messenger.player.lyrics.LyricsRepository"), "requestLrclib",
                         (_java_class("com.exteragram.messenger.player.TrackQuery"),), LyricsHook(self, "requestLrclib"))
            try:
                from .lyrics_more import Upgrade
                repository = _java_class("com.exteragram.messenger.player.lyrics.LyricsRepository")
                upgrade = Upgrade(self)
                self.lyrics_upgrade = upgrade  # modules ask it to show a better text found later (refresh)
                try:
                    from .lyrics_next import LyricsNext
                    lyrics_next = LyricsNext(self)
                    sheet_cls = _java_class("com.exteragram.messenger.player.MusicPlayerSheet")
                    self.install(sheet_cls, "showLyrics", (_java_class("com.exteragram.messenger.player.lyrics.Lyrics"),),
                                 LyricsShowHook(self, "showLyrics", lyrics_next.before_show))
                    self.install(sheet_cls, "showLyricsState", (i,), LyricsShowHook(self, "showLyricsState", lyrics_next.before_state))
                    self.lyrics_next = lyrics_next
                    run_on_ui_thread(lyrics_next.song_started, 1500)  # a song already playing (the plugin was updated)
                except Exception as e:
                    _log("lyrics next hooks: %s" % e)  # the next song's text is then looked for when it starts, as before
                self.remember(self.hook_all_methods(repository, "request", LyricsRequestHook(self, "lyricsRequest", upgrade)))
                self.install(repository, "readDisk", (_java_class("java.lang.String"),),
                             LyricsCacheHook(self, "readDisk", upgrade.after_read_disk))
                self.install(_java_class("com.exteragram.messenger.player.MusicPlayerSheet"), "loadLyrics", (b,),
                             LyricsCacheHook(self, "loadLyrics", upgrade.before_load))
                try:
                    self.install(repository, "fromTags", (_java_class(MESSAGE_OBJECT),),
                                 LyricsCacheHook(self, "fromTags", upgrade.skip_tags))
                except Exception as e:
                    _log("lyrics tags hook: %s" % e)  # the file's own text then stays over LyricFy's pick
            except Exception as e:
                _log("lyrics request hook: %s" % e)  # older clients: the LyricFy lookup is simply not there
            try:
                self.install(_java_class("org.telegram.ui.LaunchActivity"), "onNewIntent", (_java_class("android.content.Intent"),),
                             ShareInHook(self, "onNewIntent"))
            except Exception as e:
                _log("share hook: %s" % e)  # the chat picker then opens under the player, as before
            self.install_resume_hooks(message, b)
            self.register_entries()
            self.read_canvas_place()
            self.start_modules()
            # the library is read soon after the start (and the last queue restored paused if enabled)
            self.resume.schedule()
            from . import music as music_module
            tags = music_module.mutagen
            _log("loaded %s, mutagen %s" % (VERSION, getattr(tags, "version_string", None) if tags else "missing"))
            self.start_updates()
        except Exception as e:
            _show_error(tr("Суккуб плеер: не удалось загрузиться"), e)

    def install_resume_hooks(self, message, b):
        """Optional hooks for Player Resume: keep audio focus untouched during paused restore, save scrubbed
        positions and app-pause snapshots, and defer restore after a background push wakeup."""
        from .hooks import AppLifecycleHook, AudioFocusHook, CleanupHook, MusicBackHook, SeekHook, ShuffleHook
        try:
            self.remember(self.hook_all_methods(self.media_fields.cls, "cleanupPlayer", CleanupHook(self, "cleanupPlayer")))
        except Exception as e:
            _log("resume cleanup hook: %s" % type(e).__name__)
        try:
            # the client's own music back after a voice message (13.1 and 13.2, checked 2026-12-15)
            self.remember(self.hook_all_methods(self.media_fields.cls, "restoreMusicPlaylistState",
                                                MusicBackHook(self, "restoreMusicPlaylistState")))
        except Exception as e:
            _log("resume music-back hook: %s" % type(e).__name__)
        try:
            # Telegram mixes a chat's queue anew whenever it loads more of it: the order it had is kept
            self.remember(self.hook_all_methods(self.media_fields.cls, "buildShuffledPlayList",
                                                ShuffleHook(self, "buildShuffledPlayList")))
        except Exception as e:
            _log("queue shuffle hook: %s" % type(e).__name__)
        try:
            self.install(self.media_fields.cls, "checkAudioFocus", (message, b), AudioFocusHook(self, "checkAudioFocus"))
        except Exception as e:
            _log("resume audio-focus hook: %s" % type(e).__name__)
        for method_name in ("seekToProgress", "seekToProgressMs"):
            try:
                self.remember(self.hook_all_methods(self.media_fields.cls, method_name, SeekHook(self, method_name)))
            except Exception as e:
                _log("resume %s hook: %s" % (method_name, type(e).__name__))
        try:
            launch = _java_class("org.telegram.ui.LaunchActivity")
            self.install(launch, "onPause", (), AppLifecycleHook(self, "onPause", self.resume.on_app_pause, on_before=True))
            self.install(launch, "onResume", (), AppLifecycleHook(self, "onResume", self.resume.on_app_resume, on_before=False))
            self.install(launch, "onResume", (), AppLifecycleHook(self, "onResume popup", self.popup.resumed, on_before=False))
        except Exception as e:
            _log("resume lifecycle hooks: %s" % type(e).__name__)
        self.popup.install_bar()
        self.fab.install()

    def start_updates(self):
        """After an update through the player its notes; then, twice a day at most, a look for a newer release."""
        try:
            from . import updater
            updater.whats_new(self)
            updater.check_at_start(self)
            from . import notices
            notices.check_modules_at_start(self)
            from . import telemetry
            telemetry.started(self)
        except Exception as e:
            self.report("updates", e)

    # -- modules (modules/host.py)

    def start_modules(self):
        try:
            from .checks import CheckWatch
            from .modules.host import ModuleHost
            self.modules = ModuleHost(self)
            self.checks = CheckWatch(self)
            self.modules.listeners.append(self.checks.attach)
        except Exception as e:
            self.report("modules", e)
            return
        try:
            # a .sbm or .sflx tapped in a chat installs like an .elyx: every way a file opens ends in this overload
            from .hooks import OpenFileHook
            self.remember(self.hook_all_methods(_java_class("org.telegram.messenger.AndroidUtilities"), "openForView",
                                                OpenFileHook(self, "openForView")))
        except Exception as e:
            self.report("file open hook", e)
        self.register_file_icons()
        import threading
        from . import warmup
        warmup.start(self)
        # compiling a big module takes a moment: never on the UI thread, and after the player itself is up
        threading.Thread(target=self.load_modules, name="succubus-modules", daemon=True).start()

    # parts of the player that became modules, and the settings that show someone used them
    # (module, its old settings or a test): whoever used the part is asked about the module (ask_split_modules)
    SPLIT_MODULES = (("mornye_link", ("link_server", "link_share")),
                     ("mornye_search", lambda plugin: plugin.has_mornye_extensions()))

    def has_mornye_extensions(self):
        """Mornye extensions installed while search and downloads were the player's own (up to 0.68)."""
        try:
            pkgs = os.path.join(self.music.dir, "extensions", "pkgs")
            return os.path.isdir(pkgs) and any(os.path.isfile(os.path.join(pkgs, name, "manifest.json"))
                                               for name in os.listdir(pkgs))
        except Exception as e:
            _log("mornye extensions: %s" % e)
            return False

    def used_part(self, keys):
        if callable(keys):
            return bool(keys(self))
        return any(self.get_setting(key, None) not in (None, "", False) for key in keys)

    def load_modules(self):
        self.modules.load_all()
        try:
            self.split_wanted = self.split_modules_wanted()
            if self.split_wanted:
                run_on_ui_thread(self.ask_split_modules)  # the player may be open already
        except Exception as e:
            _log("split modules: %s" % e)

    SPLIT_NAMES = {"mornye_link": "Mornye Link", "mornye_search": "Mornye: поиск и загрузки"}

    def split_modules_wanted(self):
        """Modules made of parts this person used, not installed and not answered about yet (adopted_<id>)."""
        have = {m["id"] for m in self.modules.installed()}
        return [module_id for module_id, keys in self.SPLIT_MODULES
                if module_id not in have and not self.get_setting("adopted_" + module_id, False)
                and self.used_part(keys)]

    def ask_split_modules(self):
        """Over the open player, once a run: may it download the modules of the parts this person used? Nothing is
        downloaded before the yes. "Not now" is kept; a sheet closed without an answer asks again at the next start."""
        wanted = self.split_wanted
        if not wanted or self.player is None:
            return
        self.split_wanted = []
        try:
            import threading
            from .sheets import Sheet
            sheet = Sheet(self.player.context, self.player)
            sheet.icon(("msg_download", "menu_download_round"))
            sheet.title(tr("Скачать модули?"))
            sheet.text(tr("Этим ты пользовался, а теперь оно ставится отдельно:"))
            sheet.plate("\n".join("• " + tr(self.SPLIT_NAMES[module_id]) for module_id in wanted))
            sheet.text(tr("Плеер скачает это со своей страницы на GitHub и проверит подпись автора. Модуль получит те же "
                          "права, что и плеер. Без модулей остальное работает как обычно, поставить их можно и позже: "
                          "Настройки → Модули."), top=12)
            sheet.button(tr("Скачать"), lambda: threading.Thread(
                target=self.adopt_split_modules, args=(wanted,), name="succubus-split-modules", daemon=True).start())
            sheet.button(tr("Не сейчас"), lambda: [self.set_setting("adopted_" + m, True) for m in wanted], kind="tonal")
            sheet.show()
        except Exception as e:
            self.report("split modules", e)

    def adopt_split_modules(self, wanted):
        """On a thread, after the yes. Taken out later, a module stays out (adopted_<id>); a failed one is asked about
        again at the next start."""
        from .updater import say  # over the open player, not behind it
        host = self.modules
        try:
            entries = {entry["id"]: entry for entry in host.read_catalog()}
        except Exception as e:
            from .modules_ui import describe_error
            _log("split modules: %s" % e)
            text = describe_error(e)
            run_on_ui_thread(lambda: say(self, tr("Модуль не установлен: %s") % text))
            return
        for module_id in wanted:
            entry = entries.get(module_id)
            if entry is None:
                continue
            try:
                manifest = host.install_from_catalog(entry)
            except Exception as e:
                from .modules_ui import describe_error
                _log("split module %s: %s" % (module_id, e))
                text = describe_error(e)
                run_on_ui_thread(lambda text=text: say(self, tr("Модуль не установлен: %s") % text))
                continue
            self.set_setting("adopted_" + module_id, True)
            name = manifest.get("name") or module_id
            run_on_ui_thread(lambda name=name: say(
                self, tr("Модуль «%s» установлен. Он в настройках плеера, в «Модулях».") % name))

    FILE_ICONS = ("sbm", "sflx")

    def register_file_icons(self):
        """.sbm and .sflx in chats show a module's cube instead of the plain file sheet. exteraGram 13.2+ keeps such
        icons by extension (PluginsController.registerFileIcon, called from sculpt.ModuleIcon); older clients have no
        such list and keep theirs."""
        try:
            method = sculpt_method("sculpt.ModuleIcon", "register")
            if method is not None:
                self.file_icons = bool(method.invoke(None, jarray(jclass("java.lang.String"))(list(self.FILE_ICONS)),
                                                     JBoolean(True)))
        except Exception as e:
            self.report("file icons", e)

    def unregister_file_icons(self):
        if not getattr(self, "file_icons", False):
            return
        self.file_icons = False
        try:
            method = sculpt_method("sculpt.ModuleIcon", "register")
            if method is not None:
                method.invoke(None, jarray(jclass("java.lang.String"))(list(self.FILE_ICONS)), JBoolean(False))
        except Exception:
            pass

    def ask_install(self, path, name, activity):
        """A file tapped in a chat: .sbm is a player module, .sflx a Mornye extension. Asks, then installs."""
        is_module = name.lower().endswith(".sbm")
        about = name
        if is_module:
            try:
                import json, zipfile
                with zipfile.ZipFile(path) as archive:
                    found = [n for n in archive.namelist() if n.endswith("module.json")]
                    manifest = json.loads(archive.read(sorted(found, key=len)[0]).decode("utf-8"))
                about = "%s %s\n%s\n%s" % (manifest.get("name") or manifest.get("id"), manifest.get("version") or "",
                                            ", ".join(manifest.get("authors") or []), manifest.get("description") or "")
            except Exception as e:
                _log("module preview: %s" % e)
        if not is_module:
            install_extension = self.modules.get("install_extension") if self.modules is not None else None
            if install_extension is not None:
                self._confirm(activity, tr("Установить расширение?"), about, lambda: install_extension(path))
            else:  # extensions are the module mornye_search's: its row in the catalog
                BulletinHelper.show_info(tr("Расширения Mornye ставит модуль «Mornye: поиск и загрузки». Поставь его, потом открой файл снова."))
                self.open_setting_link("module.mornye_search")
            return
        if self.modules is None:
            return

        def install():
            import threading

            def work():
                try:
                    manifest = self.modules.install_file(path)
                except Exception as e:
                    from .modules_ui import describe_error
                    text = describe_error(e)
                    run_on_ui_thread(lambda: BulletinHelper.show_error(tr("Модуль не установлен: %s") % text))
                    return
                run_on_ui_thread(lambda: BulletinHelper.show_success(
                    tr("Модуль «%s» установлен. Он в настройках плеера, в «Модулях».") % (manifest.get("name") or manifest["id"])))

            threading.Thread(target=work, name="succubus-module-install", daemon=True).start()

        self._confirm(activity, tr("Установить модуль?"),
                      about + "\n\n" + tr("Модуль получит те же права, что и плеер: ставь модули только от тех, кому доверяешь."),
                      install)

    def ask_restore_backup(self, path, name, activity):
        """A succubus-backup-*.zip tapped in a chat: inspects it and opens the backup restore sheet."""
        try:
            from .backup_ui import open_chat_backup
            open_chat_backup(self, path, name, activity)
        except Exception as e:
            self.report("backup open", e)

    def ask_theme(self, path, activity):
        """A .css tapped in a chat: a theme of the player opens its sheet. False: it is some other file."""
        from . import themes
        from .devmode import feature
        if not feature(self, "themes"):
            return False
        theme = themes.read_file(path)
        if theme is None:
            return False
        if activity is None:
            from client_utils import get_last_fragment
            activity = get_last_fragment().getParentActivity()
        from .themes_ui import open_theme_sheet
        open_theme_sheet(activity, self, theme, owner=self.player)
        return True

    def _confirm(self, activity, title, text, action):
        try:
            from ui.alert import AlertDialogBuilder
            if activity is None:
                from client_utils import get_last_fragment
                activity = get_last_fragment().getParentActivity()
            builder = AlertDialogBuilder(activity)
            builder.set_title(title)
            builder.set_message(text)
            builder.set_positive_button(tr("Установить"), lambda dialog, which: action())
            builder.set_negative_button(tr("Отмена"), None)
            builder.show()
        except Exception as e:
            self.report("install dialog", e)

    def open_lyrics_module(self):
        """The lyrics button with "LyricFy: свой экран": True when the module's viewer opened instead of the player's."""
        from .lyrics_more import mode, MODE_VIEWER
        if mode(self) != MODE_VIEWER or self.modules is None:
            return False
        viewer = self.modules.get("lyrics_viewer")
        if viewer is None:
            return False
        run_on_ui_thread(viewer)
        return True

    # -- the ways into the player from the rest of Telegram, each with its switch in Settings > Player

    ENTRIES = (("entry_drawer", True), ("entry_main", True), ("entry_message", True))
    MUSIC_CONDITION = "message != null && message.isMusic()"

    def register_entries(self):
        for item_id in ("sculpt_drawer", "sculpt_main", "sculpt_msg_next", "sculpt_msg_last", "sculpt_msg_tg"):
            try:
                self.remove_menu_item(item_id)
            except Exception:
                pass
        get = self.get_setting
        wanted = []
        if get("entry_drawer", True):
            wanted.append(dict(item_id="sculpt_drawer", menu_type="DRAWER_MENU", text=tr("Суккуб плеер"), icon="msg_played",
                               on_click=lambda context: run_on_ui_thread(self.open_from_menu)))
        # the bottom bar of the chats screen: a tab of its own, as KPM has (bottom_tab follows the switch)
        try:
            bottom_tab.install(self)
        except Exception as e:
            _log("bottom tab: %s" % e)
        if get("entry_message", True):
            for item_id, text, icon, action in (
                    ("sculpt_msg_next", tr("Играть следующей"), "msg_played", lambda m: self.queue_message(m, True)),
                    ("sculpt_msg_last", tr("В конец очереди"), "msg_list", lambda m: self.queue_message(m, False)),
                    ("sculpt_msg_tg", tr("В медиатеку"), "msg_fave", self.keep_message)):
                wanted.append(dict(item_id=item_id, menu_type="MESSAGE_CONTEXT_MENU", text=text, icon=icon,
                                   condition=self.MUSIC_CONDITION,
                                   on_click=lambda context, a=action: self.message_action(context, a)))
        if get("entry_pill", False):
            try:
                # the pill shows the song that plays: it opens on the player, not on Home
                self.pill_on = pill.register(self, lambda: run_on_ui_thread(lambda: self.open_from_menu(home=False)))
                self.update_pill()
            except Exception as e:
                _log("pill: %s" % e)
        elif getattr(self, "pill_on", False):
            pill.unregister()
            self.pill_on = False
        for item in wanted:
            try:  # one place this build of exteraGram does not know must not stop the others
                item["menu_type"] = getattr(MenuItemType, item["menu_type"])
                self.add_menu_item(MenuItemData(**item))
            except Exception as e:
                _log("menu item %s: %s" % (item["item_id"], e))

    def update_pill(self):
        """The pill beside the chats' search says what plays."""
        if not getattr(self, "pill_on", False):
            return
        playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        pill.set_text(str(playing.getMusicTitle() or "") if playing is not None else "")

    def message_action(self, context, action):
        message = context.get("message") if context else None
        if message is not None:
            run_on_ui_thread(lambda: self.guard_message(action, message))

    def guard_message(self, action, message):
        try:
            action(message)
        except Exception as e:
            self.report("message menu", e)

    def queue_message(self, message, next_song):
        played = self.music.insert_message(message, next_song)
        BulletinHelper.show_info(tr("Заиграла.") if played else (tr("Заиграет следующей.") if next_song else tr("Добавлено в конец очереди.")))

    def keep_message(self, message):
        if self.playlists.add_telegram(message):
            BulletinHelper.show_info(tr("Добавлено в медиатеку."))
        else:
            BulletinHelper.show_info(tr("Эта песня уже есть в медиатеке."))

    def on_plugin_unload(self):
        from . import telemetry
        telemetry.stopped(self)
        pill_on = getattr(self, "pill_on", False)
        self.pill_on = False
        player = self.player

        def take_out():
            self.popup.hide()
            self.fab.remove()
            self.popup.remove_bar()
            song_words.release()
            from .hooks import clear_full_cover
            clear_full_cover()
            # an update reloads the plugin: the open player closes with the old code, so the new one does not
            # start over views the old one left in its sheet
            if player is not None:
                try:
                    player.sheet.dismiss()
                except Exception as e:
                    _log("close player on unload: %s" % e)
            # the tab and the pill are views in Telegram's own screens: changed only on the UI thread (common.on_ui)
            try:
                bottom_tab.unload()
            except Exception as e:
                _log("bottom tab unload: %s" % e)
            if pill_on:
                pill.unregister()
            for cls_name, method_name in (
                ("sculpt.Backdrop", "release"),
                ("sculpt.CanvasFx", "release"),
                ("sculpt.Flashes", "uninstall"),
                ("sculpt.Behind", "release"),
                ("sculpt.Leave", "uninstall"),
                ("sculpt.Touch", "uninstall"),
                ("sculpt.CoverTouch", "uninstall"),
                ("sculpt.Unseen", "uninstall"),
                ("sculpt.Tint", "uninstall"),
                ("sculpt.TabLight", "release"),
                ("sculpt.LyricsFx", "release"),
                ("sculpt.Slide", "release"),
                ("sculpt.Bars", "reset"),
            ):
                method = sculpt_method(cls_name, method_name)
                if method is not None:
                    try:
                        method.invoke(None)
                    except Exception:
                        pass

        on_ui(take_out)
        self.power.stop()
        on_ui(self.sleep_timer.cancel)  # a pause posted for later must not outlive the plugin; the volume goes back
        if self.speed is not None:
            self.speed.on_unload()
        if self.next_info is not None:
            self.next_info.stop()
        if self.frame is not None:
            self.frame.stop()
            self.spread.drop()
        if self.transitions is not None:
            self.transitions.stop()  # a fading old song is released, the new one gets its normal volume
        if self.video_still():
            try:
                background = self._canvas_background()
                play = sculpt_method("sculpt.CanvasFx", "play")
                if background is not None and play is not None:
                    play.invoke(None, background, JBoolean(True))  # no hook will start it again
            except Exception:
                pass
        if self.modules is not None:
            try:
                self.modules.unload_all()
            except Exception:
                pass
        self.unregister_file_icons()
        if self.resume is not None:
            try:
                self.resume.on_pause()
            except Exception:
                pass
            self.resume.dispose()
        if self.stats is not None:
            self.stats.save()
        if self.passports is not None:
            self.passports.stop()
        if self.sources is not None:
            self.sources.stop()
        for handle in self.hooks:
            try:
                self.unhook_method(handle)
            except Exception:
                pass
        self.hooks = []
        if self.closed_player is not None:
            on_ui(self.finish_closing)
        if self.player is not None:
            player = self.player

            def teardown():
                # views are touched only on the UI thread; the plugin unloads on the dev server's or the loader's
                try:
                    if not player.sheet.isDismissed():
                        player.detach()
                except Exception as e:
                    _log("detach: %s" % e)
                try:
                    player.dispose()
                except Exception as e:
                    _log("dispose: %s" % e)

            on_ui(teardown)
        self.player = None
        if self.listen is not None:
            self.listen.stopped = True
        if self.music is not None:
            self.music.covers.close()  # the covers' own thread ends with the plugin
        from .common import stop_work
        stop_work()  # its last saves still run
        release = sculpt_method("sculpt.CanvasFx", "release")
        if release is not None:
            try:
                release.invoke(None)
            except Exception:
                pass
        if self.checks is not None:
            self.checks.detach()
        if self.extensions is not None:
            self.extensions.close()

    def open_from_menu(self, home=True):
        """From the side menu, the chats' bottom bar or the pill: the player, on Home (P-36), even with nothing playing.
        home=False (the pill, which shows the song): on the player tab, unless no song is there.

        PlayerLauncher builds the sheet with no song; it closes only when a playing song goes away later."""
        try:
            launcher = jclass("com.exteragram.messenger.player.PlayerLauncher")
            if launcher.isShowing():
                return
            activity = jclass("org.telegram.ui.LaunchActivity").instance
            if activity is None:
                return
            if self.resume is not None:
                self.resume.on_open()
            nothing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject() is None
            self.home_first = home or nothing
            try:
                launcher.create(activity, None).show()
            finally:
                self.home_first = False
            if home or nothing:
                run_on_ui_thread(self.open_home, 150)
            else:  # the pill shows the song: its player, whatever tab was open last
                from .common import PANEL_ACTIVE
                run_on_ui_thread(lambda: self.player is not None and self.player.show_tab(PANEL_ACTIVE), 150)
        except Exception as e:
            _show_error(tr("Суккуб плеер: не удалось открыть плеер"), e)

    def reload_cover(self):
        """The open player's cover, loaded again (after unstick_artwork freed a load it was waiting on)."""
        try:
            player = self.player
            if player is not None:
                player.coverView.refreshCover()
        except Exception as e:
            _log("reload cover: %s" % e)

    def open_setting_link(self, alias, tries=8):
        """A link to a setting or a module (ext_ui.setting_link): the player opens on the settings tab, at it."""
        from .common import PANEL_SETTINGS
        screen, _, key = alias.partition(".")
        player = self.player
        if player is None:
            if tries == 8:
                self.open_from_menu()
            if tries > 0:
                run_on_ui_thread(lambda: self.open_setting_link(alias, tries - 1), 250)
            return
        player.show_tab(PANEL_SETTINGS, fresh=True)
        stack = getattr(player, "settings", None)
        if stack is None or not alias:  # no alias: the settings tab itself
            return
        stack.open_link(screen, key)

    def open_library(self):
        from .common import PANEL_LIBRARY
        if self.player is not None:
            self.player.show_tab(PANEL_LIBRARY, fresh=True)

    def reopen_tab(self, player):
        """A tap on the playing song opens the player on the tab that was open when it closed, not always on the
        player tab (BroNik 2026-12-09). The menu and the pill still choose their own tab after this. Without the
        Player button it always opens the player (BroNik 2026-12-22)."""
        from .common import PANEL_ACTIVE, PANEL_QUEUE
        if player.fold.on:
            if self.home_first:  # Telegram's Music tab: Home at once, not the player first (open_from_menu)
                run_on_ui_thread(lambda: self.player is player and self.open_home())
            return
        last = getattr(self, "last_tab", None)
        if last is None or last == PANEL_ACTIVE:
            return
        if last != PANEL_QUEUE and player.dock_pos(last) < 0:
            return
        def put():
            if self.player is player:
                player.show_tab(last, swiped=under, fresh=True)

        # under the morph's picture nothing slides in: the tab is built at once and does not fade in by itself
        under = bool(self.morph.call("active"))
        run_on_ui_thread(put, 0 if under else 120)

    def open_home(self):
        from .common import PANEL_SEARCH
        if self.player is not None:
            self.player.show_tab(PANEL_SEARCH, fresh=True)

    def install_predictive_back(self):
        """BottomSheet's back callback is an anonymous class: the one that implements OnBackAnimationCallback.
        Phones before Android 13 have no such callback, and back goes through onBackPressed there."""
        try:
            wanted = _java_class("android.window.OnBackAnimationCallback")
            event = _java_class("android.window.BackEvent")
        except Exception:
            return
        for number in range(1, 40):
            try:
                cls = _java_class("org.telegram.ui.ActionBar.BottomSheet$%d" % number)
            except Exception:
                continue
            if not wanted.isAssignableFrom(cls):
                continue
            try:
                self.install(cls, "onBackInvoked", (), PredictiveBackHook(self, "onBackInvoked", "invoked"))
                self.install(cls, "onBackStarted", (event,), PredictiveBackHook(self, "onBackStarted", "started"))
                self.install(cls, "onBackProgressed", (event,), PredictiveBackHook(self, "onBackProgressed", "progressed"))
                _log("predictive back: %s" % cls.getName())
            except Exception as e:
                # without these the player still works; back just closes it from any tab
                _log("predictive back: %s" % e)
            return
        _log("predictive back: no callback class found")

    def install_tint(self, sheet):
        """The client's views that sculpt.Tint leads from one song's colors to the next one's."""
        ui = "com.exteragram.messenger.player.ui."
        types, names = [sheet], ["setBackgroundColor"]
        for view, name in (("RhythmBackground", "setColors"), ("WavySeekBar", "setColors"),
                           ("PlayerControlsView", "setColors"), ("LyricsView", "setColors"),
                           ("PlayerCoverView", "setColors"), ("CanvasBackground", "setScrimColor")):
            try:
                types.append(_java_class(ui + view))
                names.append(name)
            except Exception as e:
                _log("tint %s: %s" % (view, type(e).__name__))
        install = sculpt_method("sculpt.Tint", "install")
        if install is None:
            return
        try:
            missing = str(install.invoke(None, jarray(jclass("java.lang.Class"))(types),
                                         jarray(jclass("java.lang.String"))(names)))
            if missing:
                _log("tint: no %s" % missing)  # those take the new song's colors at once
        except Exception as e:
            _log("tint: %s" % type(e).__name__)

    def install(self, cls, name, types, handler):
        handler = profiler.wrap_hook(name, handler)
        method = cls.getDeclaredMethod(name, *types)
        method.setAccessible(True)
        handle = self.hook_method(method, handler)
        if not handle:
            handle = self.hook_all_methods(cls, name, handler)
        if not handle:
            raise RuntimeError("no hook on %s" % name)
        self.remember(handle)

    def remember(self, handle):
        if isinstance(handle, (list, tuple)):
            self.hooks.extend(handle)
        elif handle:
            self.hooks.append(handle)

    def report(self, name, exc):
        from . import telemetry
        telemetry.failed(self, name, exc)
        # Layout hooks fire many times a second: one bulletin per failing hook is enough. The log hears of every
        # one, with where it happened, so a second failure of another kind is not lost behind the first.
        if name in self.reported:
            import traceback
            where = traceback.extract_tb(exc.__traceback__)[-3:] if exc.__traceback__ else []
            _log("%s: %s: %s at %s" % (name, type(exc).__name__, exc,
                                       " < ".join("%s:%d" % (f.filename.rsplit("/", 1)[-1], f.lineno) for f in reversed(where))))
        if name not in self.reported:
            self.reported.add(name)
            _show_error(tr("Суккуб плеер: ошибка в %s") % name, exc)

    def sheet_method(self, name, *types):
        method = self.sheet_methods.get(name)
        if method is None:
            method = self.sheet_fields.cls.getDeclaredMethod(name, *types)
            method.setAccessible(True)
            self.sheet_methods[name] = method
        return method

    def sheet_menu(self, sheet, anchor, swipeback):
        """The player's own menu builder, so these menus look and dim like its other ones."""
        method = self.sheet_method("makeMenu", _java_class("android.view.View"), JBoolean.TYPE, JBoolean.TYPE)
        return method.invoke(sheet, anchor, bool(swipeback), not swipeback)

    def sheet_actions(self, sheet):
        return self.sheet_fields.get(sheet, "actions")

    def toggle_profile(self, sheet):
        self.sheet_method("toggleProfile").invoke(sheet)

    def close_player(self, layout):
        """The sheet's layout left the screen; when the sheet is dismissed, its player is done for good."""
        player = self.player
        if player is None or layout.hashCode() != player.layout_id or not player.sheet.isDismissed():
            return
        self.player = None
        self.closed_player = player
        player.let_go()
        run_on_ui_thread(lambda: self.let_go(player), 300)

    def let_go(self, player):
        """The closed player goes part by part, with frames of the chat in between (Player.let_go)."""
        if self.closed_player is player:
            if player.let_go():
                run_on_ui_thread(lambda: self.let_go(player), 30)
            else:
                self.closed_player = None

    def finish_closing(self):
        """The rest of it at once: its parts let go of what belongs to the whole DEX, not to one player."""
        player, self.closed_player = self.closed_player, None
        if player is not None:
            player.dispose()

    def cover_extracted(self, path):
        """On the covers' thread: a cover read late is the playing song's one, so the open player redraws it.

        The player asks for the artwork once, when the song starts, and again only when a file finishes
        downloading, which never happens for a song that is already on the phone."""
        if self.popup.cover is not None:
            run_on_ui_thread(lambda: self.popup.cover_ready(path))
        if self.fab.cover is not None:
            run_on_ui_thread(lambda: self.fab.cover_ready(path))
        if self.player is not None:
            # not only the playing song: a neighbor's slot, loaded before its cover was read, would keep the empty
            # note after a swipe or the next song made it the current one
            run_on_ui_thread(lambda: self.refresh_cover(path))
        player = self.player
        if player is not None and player.mini is not None and player.mini.cover_missing == path:
            run_on_ui_thread(lambda: player.mini.cover_ready(path) if player.mini is not None else None)
        if player is not None and player.queue_visible():
            screen = player.queue_screen
            run_on_ui_thread(lambda: screen.guarded(screen.cover_ready, path))

    @staticmethod
    def song_identity(message):
        """The same key the song menu uses: the file for a song from the phone, the message for a chat's."""
        if message is None:
            return None
        path = local_path(message)
        if path is not None:
            return ("path", path)
        return ("message", message.getDialogId(), message.getId())

    def _canvas_background(self):
        player = self.player
        sheet = getattr(player, "sheet", None) if player is not None else None
        if sheet is None:
            return None
        f = self.sheet_fields
        return f.get(sheet, f.pick(CANVAS_FIELDS))

    def video_cut(self):
        """No Canvas video now: power saving, or the phone lies down. There exteraGram 13.2 hides the video itself; 13.1
        stretched the tall one behind both panes, and the song's name was lost on its bright parts."""
        return self.power.cut_canvas or (self.player is not None and self.player.landscape)

    def video_still(self):
        """The Canvas video was told to stand still, by Python or by the Java frame (Frame.canvasBefore)."""
        if self._canvas_video is not None and not self._canvas_video[1]:
            return True
        still = sculpt_method("sculpt.CanvasFx", "still")
        return still is not None and bool(still.invoke(None))

    def canvas_pause_check(self, background, force=False):
        """The Canvas video plays only while the song does (setting canvas_pause): CanvasFx.play once per change.
        Runs on every frame of the Canvas, so it asks one Java call when nothing changed."""
        try:
            media = self._media
            if media is None:
                media = self._media = jclass(MEDIA_CONTROLLER).getInstance()
            playing = not self.video_cut() and not (self.canvas_pause and bool(media.isMessagePaused()))
            if not force and self._canvas_video is not None and self._canvas_video[1] == playing:
                if self._canvas_video[0] == background.hashCode():
                    return
            method = self._canvas_play
            if method is None:
                method = self._canvas_play = sculpt_method("sculpt.CanvasFx", "play")
                if method is None:
                    self.canvas_pause = False  # no DEX: the video plays on as exteraGram has it
                    return
            method.invoke(None, background, JBoolean(playing))
            self._canvas_video = (background.hashCode(), playing)
        except Exception as e:
            self.canvas_pause = False
            self.report("canvas_pause", e)

    def canvas_pause_sync(self):
        """After a pause or a play: the Canvas follows at once, on the UI thread, even with no frame drawn."""
        if self.player is None:
            return

        if not self.canvas_pause and not self.video_cut() and not self.video_still():
            return  # the setting is off and nothing was stopped

        def apply():
            background = self._canvas_background()
            if background is not None:
                if self.frame is not None:
                    self.frame.push()  # the setting first: a frame drawn with the old one would stop the video again
                self.canvas_pause_check(background, force=True)

        run_on_ui_thread(apply)

    def song_started(self):
        """After MediaController.playMessage: when the song marked "stop after" is over, the next one waits."""
        self.popup.song_started()
        if self.speed is not None:
            self.speed.on_song_started()  # before transitions: AutoMix reads the new player's PlaybackParameters
        if self.endless is not None:
            self.endless.song_started()
            try:
                self.endless.mix_into_queue()
            except Exception as e:
                self.report("mix into queue", e)
        if self.transitions is not None:
            self.transitions.song_started()
        if self.next_info is not None:
            self.spread.later("next info", self.next_info.song_started)
        if self.lyrics_next is not None:
            self.lyrics_next.song_started()  # at once: the words of the old song may stand on the screen
        if self.stats is not None:
            self.stats.new_run()  # the next seconds of playing are a new run, toward one more play
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        now = self.song_identity(playing)
        if self.stop_after is not None and self.last_song == self.stop_after and now != self.stop_after:
            self.stop_after = None
            if self.song_ended:
                # at once and without the fade: posted for later, or faded out, the next song is heard for a moment
                if not controller.pauseMessage(playing, False):
                    # not open yet (a chat's song still loading): it is paused as soon as it is
                    run_on_ui_thread(lambda: controller.pauseMessage(controller.getPlayingMessageObject(), False), 400)
            # a press of "next" or of another song is the listener's own choice: the mark goes, the music stays
        self.last_song = now
        self.sleep_timer.song_started()  # after the check above: a song count moves its mark on to this song
        # the covers of a swipe are still moving now: what can wait is done once they stand
        if self.player is not None:
            self.player.hold_behind()
        self._settled = token = object()
        run_on_ui_thread(lambda: self.song_settled(token), SETTLE_MS)

    def song_settled(self, token):
        """The rest of song_started, a moment later; of several songs skipped through, only for the last one."""

        def order():
            if self.smart is not None:
                self.smart.arrange()  # before the snapshot: the queue is kept in the order it will play

        def queue():
            if self.queues is not None:
                self.queues.snapshot()  # the queue comes back at this song after a restart
                self.queues.save()

        def player():
            if self.player is not None:
                self.player.flush_bind()
                self.morph.soon(self.player)

        # one after another in the next frames: in one go they stopped the visualizer a second after every swipe
        for name, work in (("order", order), ("queue", queue), ("player", player), ("pill", self.update_pill),
                           ("neighbors", self.warm_neighbors), ("passports", self.want_passports)):
            self.spread.later("settled " + name, lambda work=work: token is self._settled and work())

    def want_passports(self):
        """The playing song and the next one get their passports on the go, if they have none."""
        if self.passports is None:
            return
        from .transitions import _file, next_song
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if playing is None or not playing.isMusic():
            return
        following = next_song(self, controller, playing)
        self.passports.want([_file(playing), _file(following) if following is not None else None])

    def warm_neighbors(self):
        """What a swipe would need, read from the files now: the covers and the tags of the next and the previous song,
        mixed or not."""
        player = self.player
        if player is None:
            return
        try:
            delegate = self.cover_fields.get(player.coverView, "delegate")
            if delegate is None:
                return
            paths = []
            songs = [delegate.getNeighbor(side) for side in (1, -1)]
            for song in songs:
                path = local_path(song)
                if path is not None:
                    paths.append(path)
            if paths:
                self.music.covers.warm(paths)
            if self.next_info is not None:
                self.next_info.read(songs)
        except Exception as e:
            self.report("warm_neighbors", e)

    def song_rewritten(self, path):
        """The tag editor wrote the playing song's file: the player reads its tags again (the lyrics come from the
        tags MediaController read when the song started) and shows the lyrics and the cover anew."""
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            if local_path(controller.getPlayingMessageObject()) != path:
                return
            File = jclass("java.io.File")
            info = jclass("org.telegram.messenger.audioinfo.AudioInfo").getAudioInfo(File(path))
            self.media_fields.set(controller, "audioInfo", info)
            player = self.player
            if player is not None:
                self.sheet_method("loadLyrics", JBoolean.TYPE).invoke(player.sheet, JBoolean(True))
            self.refresh_cover(path)
        except Exception as e:
            _log("song rewritten: %s" % e)

    def refresh_cover(self, path):
        player = self.player
        if player is None:
            return
        try:
            cover = self.sheet_fields.get(player.sheet, "coverView")
            messages = self.cover_fields.get(cover, "messages")
            current = self.cover_fields.int(cover, "current")
            placeholders = receivers = None
            for slot in range(len(messages)):
                if local_path(messages[slot]) != path:
                    continue
                if slot == current:
                    cover.refreshCover()
                    continue
                # a neighbor's slot (PlayerCoverView.load sets it the same way): its image and its empty-note flag
                if placeholders is None:
                    placeholders = self.cover_fields.get(cover, "placeholders")
                    receivers = self.cover_fields.get(cover, "receivers")
                found = jclass(PLAYER_COVERS).setCover(receivers[slot], messages[slot], 360, True)
                placeholders[slot] = not bool(found)
                cover.invalidate()
        except Exception as e:
            self.report("refreshCover", e)

    def library_header(self, sheet):
        """The list the queue came from and "Track N of M" counted in that list, for a song from the library or of a
        queue mixed of songs from the phone and from chats (QueueStore.play_tracks)."""
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        entry = self.queues.find(self.queues.active) if self.queues is not None else None
        mixed = entry is not None and bool(entry.get("mixed"))
        if message is None or (local_path(message) is None and not mixed):
            return
        self.sheet_fields.get(sheet, "headerTitle").setText(tr(entry["title"]) if mixed else self.music.queue_title or tr("Медиатека"))
        subtitle = self.sheet_fields.get(sheet, "headerSubtitle")
        playlist = controller.getPlaylist()
        shuffled = False
        config = jclass("org.telegram.messenger.SharedConfig")
        if config.shuffleMusic:
            alt = self.media_fields.get(controller, "shuffledPlaylist")
            if alt is not None and not alt.isEmpty():
                playlist = alt
                shuffled = True
        index = playlist.indexOf(message)
        size = playlist.size()
        # the rest of a long queue is still being added: count the whole list from the start
        total = size if mixed else max(size, self.music.queue_total)
        if index < 0 or total <= 1:
            subtitle.setVisibility(8)
            return
        # Match QueueScreen.active_list(): backwards means walking towards index 0 (size - index).
        from .common import profile_order
        backwards = shuffled or (config.playOrderReversed == profile_order(controller))
        if backwards:
            position = size - index
        else:
            position = total - size + index + 1
        text = jclass("org.telegram.messenger.LocaleController").formatString(
            jclass("org.telegram.messenger.R$string").PlayerTrackOf, JInteger(position), JInteger(total))
        subtitle.setText(text)
        subtitle.setVisibility(0)

    def bulletin(self, sheet, animation, text):
        """A message at the player's own bottom edge, the way it reports saving a song."""
        context = _ctx()
        resource = context.getResources().getIdentifier(animation, "raw", context.getPackageName())
        self.sheet_method("bulletins").invoke(sheet).createSimpleBulletin(resource, text).show()

    def bulletin_button(self, sheet, animation, text, label, action, duration_ms=None):
        """A message with a button: "Undo" for what is easy to do by mistake, or the way to what the message asks for."""
        context = _ctx()
        resource = context.getResources().getIdentifier(animation, "raw", context.getPackageName())
        run = Run(action)
        factory = self.sheet_method("bulletins").invoke(sheet)
        # long enough to read and reach the button: the default short one is gone in under three seconds
        factory.createSimpleBulletin(resource, text, label, run).setDuration(int(duration_ms or 5000)).show()

    def flashed(self):
        """A video flashed and stands still now (sculpt.Flashes, P-234). Said once in a run: it is no fault of the player."""
        if self.player is None or self.flash_told:
            return
        self.flash_told = True
        try:
            self.bulletin(self.player.sheet, "info", tr("Видео сильно мигало, поэтому остановлено. Это «Защита от вспышек» "
                                                        "в настройках Canvas."))
        except Exception as e:
            self.report("flashes", e)

    def read_canvas_place(self):
        from .styles import theme_get
        guard = sculpt_method("sculpt.Flashes", "set")
        if guard is not None:
            if self.flash_run is None:
                self.flash_run = Run(self.flashed)
            guard.invoke(None, JBoolean(bool(self.get_setting("flash_guard", True))), self.flash_run)
        self.canvas_in_cover = int(theme_get(self, "canvas_place", 0)) == 1
        self.canvas_grain = bool(theme_get(self, "canvas_grain", True))
        # the full-screen video stays blurred behind the cover, not only under the tabs (DrawHook)
        # 0: blurred only under the tabs, 1: only where the cover is (behind the see-through cover), 2: everywhere;
        # the switch of 0.54.0 ("canvas_blur_always") meant 2
        self.canvas_blur_mode = int(theme_get(self, "canvas_blur_mode", 2 if theme_get(self, "canvas_blur_always", False) else 0))
        self._canvas_cover_alpha = None
        self.sync_canvas_fx()
        if self.player is not None:
            self.player.sync_canvas_band()
        if self.smart_canvas is not None:
            self.smart_canvas.options_changed()
        pause = bool(theme_get(self, "canvas_pause", True))
        if pause != self.canvas_pause:
            self.canvas_pause = pause
            self._canvas_video = (0, False)  # may stand still now: the next sync looks
            self.canvas_pause_sync()  # switched off during a pause: the video goes on at once
        from .music import CoverCache
        CoverCache.online = bool(self.get_setting("cover_online", True))
        crop = bool(self.get_setting("crop_bars", True))
        if crop != CoverCache.crop_bars:
            CoverCache.crop_bars = crop
            if self.music is not None:
                # the kept covers have other names now: every list and the player ask for them again
                self.music.covers.known.clear()
                self.music.covers.names.clear()
                player = self.player
                if player is not None:
                    for _, stack in player.stacks():
                        if stack is not None:
                            stack.data_changed()
                    playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
                    path = local_path(playing)
                    if path is not None:
                        self.music.covers.warm([path], first=True)

    def invalidate_visual_cache(self):
        self._cover_radius = None
        self._cover_radius_px = None
        self._cover_radius_jfloat = None
        self._dp14_jfloat = None
        self._dp36 = None
        self._density = None
        self._canvas_cover_alpha = None

    def density(self):
        if self._density is None:
            self._density = float(_dp(1000)) / 1000.0
        return self._density

    def dp14_jfloat(self):
        if self._dp14_jfloat is None:
            self._dp14_jfloat = JFloat(float(_dp(14)))
        return self._dp14_jfloat

    def sync_canvas_fx(self):
        method = sculpt_method("sculpt.CanvasFx", "configure")
        if method is not None:
            if self._dp36 is None:
                self._dp36 = float(_dp(36))
            method.invoke(None, JFloat(self._dp36), JFloat(self.density()),
                          JFloat(float(self.canvas_cover_alpha())), JInteger(int(getattr(self, "canvas_blur_mode", 0))))

    def sync_canvas_alpha(self):
        method = sculpt_method("sculpt.CanvasFx", "setCoverAlpha")
        if method is not None:
            method.invoke(None, JFloat(float(self.canvas_cover_alpha())))

    def canvas_cover_alpha(self):
        """How solid the big cover stays over a Spotify Canvas video, 0..1."""
        if self.canvas_alpha_live is not None:
            return self.canvas_alpha_live
        if self._canvas_cover_alpha is None:
            from .styles import theme_get
            self._canvas_cover_alpha = max(0.0, min(100.0, float(theme_get(self, "canvas_cover_alpha", 75)))) / 100.0
        return self._canvas_cover_alpha

    def cover_radius(self):
        """The big cover's corners in dp: per-design stored radius, or the design's own default."""
        if self._cover_radius is None:
            chosen = self.chosen_cover_radius()
            player = self.player
            if player is not None and getattr(player, "style", None) is not None:
                self._cover_radius = self.design_cover_radius(player.style)
            else:
                return chosen
        return self._cover_radius

    def design_cover_radius(self, style):
        """The corners a design draws the cover with: per-design override when set, else the design's own."""
        from .styles import DESIGN_M3E, theme_has
        if style.key != DESIGN_M3E and theme_has(self, "cover_radius_dp", style.key):
            return float(self.chosen_cover_radius(style.key))
        return float(style.cover_radius(self.chosen_cover_radius(style.key)))

    def cover_radius_px(self):
        if self._cover_radius_px is None:
            self._cover_radius_px = float(_dp(self.cover_radius()))
        return self._cover_radius_px

    def cover_radius_jfloat(self):
        if self._cover_radius_jfloat is None:
            self._cover_radius_jfloat = JFloat(self.cover_radius_px())
        return self._cover_radius_jfloat

    def chosen_cover_radius(self, design=None):
        from .styles import theme_get
        radius = theme_get(self, "cover_radius_dp", None, design=design)
        if radius is not None:
            return float(radius)
        index = theme_get(self, "cover_radius", 1, design=design)  # a choice of four, before the slider
        return RADIUS_VALUES[index if 0 <= index < len(RADIUS_VALUES) else 1]

    def open_player(self, sheet, context):
        hide = sculpt_method("sculpt.Keyboard", "hide")
        if hide is not None:
            hide.invoke(None)
        self.power.refresh(notify=False)
        self.finish_closing()
        if self.player is not None:
            try:
                self.player.dispose()
            except Exception as e:
                _log("dispose previous player: %s" % e)
            self.player = None
        self.invalidate_visual_cache()
        player = Player(self, sheet)
        player.build(context)
        self.player = player
        self.read_canvas_place()
        player.leaving.read()
        player.hold_behind(0)
        grown = self.morph.arrive(player)
        if self.frame is not None:
            self.frame.attach(player)
        self.sync_canvas_fx()
        if not grown:
            self.reopen_tab(player)
        self.morph.kept = {}  # the buttons or the tabs may be others since the last time
        self.morph.soon(player)
        try:
            colors = self.sheet_fields.get(sheet, "colors")
            if colors is not None:
                self.plain_colors = colors.copy()
                self.dress_colors(player)
                # the sheet gave the controls their colors in its constructor, before there was a design to ask
                # (ControlsColorsHook): the design's play button and toggles get theirs now
                self.sheet_method("applyColors", _java_class(COLORS)).invoke(sheet, colors)
        except Exception as e:
            self.report("open_player colors", e)
        if not self.canvas_delegate_hooked:
            # the cover's delegate is an anonymous class of the sheet: its hasCanvas is hooked once it exists
            try:
                delegate = self.cover_fields.get(player.coverView, "delegate")
                self.install(delegate.getClass(), "hasCanvas", (_java_class(MESSAGE_OBJECT),), NoCanvasHook(self, "hasCanvas"))
                self.canvas_delegate_hooked = True
            except Exception as e:
                _log("canvas delegate: %s" % e)
            try:
                swipe = delegate.getClass().getDeclaredMethod("onSwipe", JInteger.TYPE)
                swipe.setAccessible(True)
                hook = SwipeHook(self, "onSwipe", swipe)
                self.install(delegate.getClass(), "onSwipe", (JInteger.TYPE,), hook)
                self.swipe_hook = hook
            except Exception as e:
                _log("swipe delegate: %s" % e)
        player.layout.requestLayout()
        if self.split_wanted:
            run_on_ui_thread(self.ask_split_modules, 900)  # once the sheet stands

    def player_for(self, layout):
        player = self.player
        if player is None or layout.hashCode() != player.layout_id:
            return None
        return player

    def show_volume(self):
        audio = _ctx().getSystemService("audio")
        audio.adjustStreamVolume(3, 0, 1)  # STREAM_MUSIC, ADJUST_SAME, FLAG_SHOW_UI

    def show_equalizer(self):
        ctx = _ctx()
        intent = jclass("android.content.Intent")("android.media.action.DISPLAY_AUDIO_EFFECT_CONTROL_PANEL")
        intent.putExtra("android.media.extra.PACKAGE_NAME", ctx.getPackageName())
        try:
            activity = jclass("org.telegram.ui.LaunchActivity").instance
            activity.startActivityForResult(intent, 0)
        except Exception:
            run_on_ui_thread(lambda: BulletinHelper.show_error(tr("На этом телефоне нет системного эквалайзера")))

    def dress_colors(self, player):
        """The theme's own colors over the song's, now; the song's again when the theme has none."""
        from . import theme_colors
        colors = self.sheet_fields.get(player.sheet, "colors")
        if colors is None or self.plain_colors is None:
            return
        from . import styles
        own = styles.active_theme is not None and bool(styles.active_theme.colors())
        if not own and not self.dressed:
            return  # and none were over them: a change of colors on its way goes on
        self.dressed = own
        made = theme_colors.dress(self.plain_colors, self)
        if not colors.equalsTo(made):
            colors.set(made)
            target = self.sheet_fields.get(player.sheet, "targetColors")
            if target is not None and target != colors:
                target.set(made)

    def settings_changed(self):
        self.invalidate_visual_cache()
        self.read_canvas_place()
        try:
            from . import themes
            themes.sync(self)
        except Exception as e:
            self.report("themes", e)
        try:
            from .styles import mirror_align
            mirror_align(self)  # another design may have its own
        except Exception as e:
            self.report("lyrics align", e)
        if self.modules is not None:
            # a module that draws the lyrics follows the player's lyrics settings (the alignment)
            link = self.modules.get("lyrics_pane")
            changed = getattr(link, "settings_changed", None)
            if changed is not None:
                try:
                    changed()
                except Exception as e:
                    self.report("lyrics_pane settings", e)
        try:
            self.popup.settings_changed()
        except Exception as e:
            self.report("popup settings", e)
        try:
            self.fab.settings_changed()
        except Exception as e:
            self.report("chat fab settings", e)
        player = self.player
        if player is None:
            return
        try:
            self.dress_colors(player)
            player.set_style()
            colors = self.sheet_fields.get(player.sheet, "colors")
            if colors is not None:
                # the controls and the toggles take the new design's containers (ControlsColorsHook and the rest)
                self.sheet_method("applyColors", _java_class(COLORS)).invoke(player.sheet, colors)
        except Exception as e:
            self.report("set_style", e)
        player.visualizer.shader_key = None
        player.visualizer.settings = None
        if self.power.cut_vis:
            player.visualizer.clear()
        if getattr(player, "backdrop", None) is not None:
            player.backdrop.settings_changed()
        if getattr(self, "frame", None) is not None:
            self.frame.soon()
        if player.effects is not None:
            player.effects.align()
            player.effects.last = None
            try:
                player.effects.position(player.lyricsView)
            except Exception:
                pass
        if player.mini is not None:
            player.mini.viz_changed()
        player.apply_wave()
        player._play_beat_cached = None  # the glow's settings are read again
        player.apply_play()
        player.apply_time_left()
        if getattr(player, "quality", None) is not None:
            player.quality.message_id = None
            player.quality.update()
        self.canvas_pause_sync()
        player.layout.requestLayout()
        player.layout.invalidate()
        try:
            self.sheet_method("updateRhythm").invoke(player.sheet)  # the glow under the tabs follows its switch
        except Exception as e:
            self.report("updateRhythm", e)

    def power_changed(self, canvas_changed=False):
        """Battery or LiteMode crossed the power-saving boundary: reapply every effect on the open player."""
        self.settings_changed()
        player = self.player
        if player is None:
            return
        if canvas_changed:
            try:
                from .common import CANVAS_CHANGED
                from .settings_ui import sheet_options
                wanted, delegate = sheet_options(self, player.sheet)
                for name in CANVAS_CHANGED:
                    try:
                        wanted.getMethod(name).invoke(delegate)
                        break
                    except Exception:
                        continue
            except Exception as e:
                _log("power canvas sync: %s" % type(e).__name__)
        settings = getattr(player, "settings", None)
        if settings is not None and settings.stack:
            top = settings.stack[-1]
            if hasattr(top, "power_updated"):
                try:
                    top.power_updated()
                except Exception as e:
                    _log("power screen update: %s" % e)

    def _slider(self, item_id, labels, key, default):
        plugin = self

        class Chosen(dynamic_proxy(jclass("org.telegram.messenger.Utilities$Callback"))):
            def run(self, value):
                try:
                    plugin.set_setting(key, int(value))
                    plugin.settings_changed()
                except Exception as e:
                    plugin.report("slider", e)

        callback = Chosen()
        self.callbacks.append(callback)
        UItem = jclass("org.telegram.ui.Components.UItem")
        return UItem.asSlideView(item_id, jarray(jclass("java.lang.String"))(labels), self.get_setting(key, default), callback)

    def fill_settings(self, items):
        """exteraGram's player settings sheet: this plugin's settings moved to its own tab; a link leads there."""
        UItem = jclass("org.telegram.ui.Components.UItem")
        items.add(UItem.asHeader(tr("Суккуб плеер")))
        items.add(UItem.asButton(ID_OPEN_SETTINGS, tr("Суккуб плеер: настройки")))
        items.add(UItem.asShadow(tr("Вид плеера, скачивание и расширения — во вкладке ⚙ в нижней панели плеера.")))

    def open_settings_tab(self):
        from .common import PANEL_SETTINGS
        if self.player is not None:
            self.player.show_tab(PANEL_SETTINGS, fresh=True)

    def create_settings(self):
        """The player's page in the client's plugin settings: who it is, the way into its own settings (they all live
        in the player), the authors and the links. Custom views need the client's newer SDK: without them, rows."""
        import ui.settings as kinds
        from . import about_ui

        def row(kind, **fields):
            try:
                return kind(**fields)
            except TypeError:  # an older SDK without subtext or link_alias
                fields.pop("subtext", None)
                fields.pop("link_alias", None)
                return kind(**fields)

        Custom = getattr(kinds, "Custom", None)
        Header, Text = kinds.Header, kinds.Text
        context = self.settings_context()
        items = []
        if Custom is not None and context is not None:
            try:
                items.append(Custom(view=about_ui.client_header(context)))
            except Exception as e:
                self.report("settings header", e)
        items += [
            row(Text, text=tr("Открыть настройки плеера"), icon="msg_settings", accent=True, link_alias="open",
                on_click=lambda _: self.open_setting_link("")),
            row(Text, text=tr("О плеере и авторах"), icon="msg_info", link_alias="about",
                on_click=lambda _: self.open_setting_link("about")),
            row(Text, text=tr("Модули"), icon="msg_plugins", link_alias="modules",
                subtext=tr("LyricFy, поиск и загрузки Mornye, Mornye Link"),
                on_click=lambda _: self.open_setting_link("module.")),
            Header(text=tr("Разработчики")),
        ]
        if Custom is not None and context is not None:
            try:
                view, _ = about_ui.authors_view(context, about_ui.client_palette(), self.open_url)
                items.append(Custom(view=view))
            except Exception as e:
                self.report("settings authors", e)
        else:
            for name, username, _github, role in about_ui.AUTHORS:
                items.append(row(Text, text="%s (@%s)" % (name, username), subtext=role, icon="msg_contacts",
                                 on_click=lambda _, u=username: self.open_url("https://t.me/" + u)))
        items += [
            row(Text, text=tr("Исходный код на GitHub"), icon="msg_link", link_alias="source",
                on_click=lambda _: self.open_url(about_ui.REPO_URL)),
            Divider(text=tr("Все настройки — в самом плеере: ⚙ в нижней панели. Пока плагин включён, в клиенте "
                            "работает этот плеер, даже если его переключатель выключен.")),
        ]
        return items

    def settings_context(self):
        try:
            from client_utils import get_last_fragment
            fragment = get_last_fragment()
            return fragment.getParentActivity() if fragment is not None else None
        except Exception:
            return None

    def open_url(self, url):
        def go():
            context = self.settings_context()
            if context is not None:
                jclass("org.telegram.messenger.browser.Browser").openUrl(context, url)

        run_on_ui_thread(go)
