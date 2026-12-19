# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Player Resume (ROADMAP P-15, P-102): brings back the last active queue, song and position paused after a full
Telegram restart (queue_resume, queue_resume_bar), and when the player is opened after Telegram's own bar was closed
with its cross (queue_resume_cross), without ever starting audio on its own. Remembering the position inside the song
is gated by queue_resume_position across every restore path.

State is already stored in queues.json by QueueStore; this module keeps progress fresh (on pause, seek, app pause,
and periodically while playing) and restores the active queue once at startup when nothing else is playing.

A chat's song heard only for a moment (queues.py, queue_guard) gives the music back: once Telegram stops it, the queue
it broke into comes back paused where it was (bring_back). A voice message or a round video stops the music too;
the client brings the song back paused after it (MediaController.restoreMusicPlaylistState), and if it was playing
before, here it plays on under voice_play_on (after_music_back; BroNik 2026-12-15).

Only the cross hides Telegram's bar (BroNik 2026-12-12): opening the player brings the song back, and it stays there,
with the bar, after the player closes, until the cross is pressed again. The cross leaves MediaController's queue as it
was, so the song is back at once (_resume_held); the queue is built anew only after a restart."""

import os
import time

from android_utils import run_on_ui_thread
from java import jclass

from .common import MEDIA_CONTROLLER, _log, run_on_work
from .i18n import tr
from .music import local_path

SETTING_KEY = "queue_resume"
POSITION_KEY = "queue_resume_position"
BAR_KEY = "queue_resume_bar"
CROSS_KEY = "queue_resume_cross"
VOICE_KEY = "voice_play_on"
START_DELAY_MS = 1500
SAVE_EVERY = 10.0  # seconds between periodic progress saves while playing
SEEK_DEBOUNCE_MS = 450
PROGRESS_MIN_DELTA = 0.002
PROGRESS_MAX = 0.99  # >= 99% would trigger end-of-track as soon as ExoPlayer prepares


def clean_progress(value):
    try:
        progress = float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if progress != progress or progress <= 0.0 or progress >= PROGRESS_MAX:
        return 0.0  # NaN, negative, or right at the end: start from the beginning of the song
    return progress


def apply_progress(message, progress):
    """Sets both the pending seek and the displayed clock on a MessageObject before setPlaylist."""
    progress = max(0.0, float(progress or 0.0))
    message.forceSeekTo = progress
    message.audioProgress = progress
    if progress <= 0.0:
        try:
            message.audioProgressSec = 0
        except Exception:
            pass
        try:
            message.audioProgressMs = 0
        except Exception:
            pass
        return
    try:
        duration = float(message.getDuration() or 0.0)
    except Exception:
        duration = 0.0
    if duration > 0.0:
        try:
            message.audioProgressSec = int(duration * progress)
        except Exception:
            pass
        try:
            # present in exteraGram 13.2 (MediaController:7668, MusicPlayerSheet:1757); guarded for 13.1
            message.audioProgressMs = int(duration * progress * 1000.0)
        except Exception:
            pass


def _is_downloading(plugin, controller):
    try:
        return bool(controller.isDownloadingCurrentMessage())
    except Exception:
        pass
    try:
        return bool(plugin.media_fields.get(controller, "downloadingCurrentMessage"))
    except Exception:
        return False


def _app_in_foreground():
    """True when LaunchActivity is alive and the UI is not paused (avoids restoring on background push wakeups)."""
    try:
        if jclass("org.telegram.ui.LaunchActivity").instance is None:
            return False
    except Exception:
        return False
    try:
        if bool(jclass("org.telegram.messenger.ApplicationLoader").mainInterfacePaused):
            return False
    except Exception:
        pass
    return True


def _pick_surviving_index(old_items, old_current, kept_keys):
    """Index in kept_keys for old_current; if it vanished, the first surviving item after it, or 0."""
    if old_current in kept_keys:
        return kept_keys.index(old_current), True
    if old_current in old_items:
        pos = old_items.index(old_current)
        kept_set = set(kept_keys)
        for item in old_items[pos + 1:]:
            if item in kept_set:
                return kept_keys.index(item), False
    return 0, False


class PlayerResume:
    def __init__(self, plugin):
        self.plugin = plugin
        # True only synchronously while this module restores a queue paused: suppresses VideoPlayer.play(),
        # audio-focus theft, crossfade, and listen-timer/song_started side effects
        self.restoring = False
        self._pause_when_loaded = None  # (dialog_id, msg_id) for an uncached chat song when streamMedia is off
        self._pause_after_play = None
        self._held = None  # (queue key, message, progress) of the song the cross stopped
        self._crossed = False  # True after the cross stopped music in this run, until music plays again
        self._attempted = False
        self._disposed = False
        self._last_save = 0.0
        self._last_saved = None  # (identity, rounded_progress)
        self._seek_token = 0
        self._voice = None  # (identity of the music a voice message broke into, whether it was playing)

    def enabled(self):
        return bool(self.plugin.get_setting(SETTING_KEY, True))

    def remember_position(self):
        return bool(self.plugin.get_setting(POSITION_KEY, True))

    def show_bar_on_start(self):
        return bool(self.plugin.get_setting(BAR_KEY, False))

    def resume_after_cross(self):
        return bool(self.plugin.get_setting(CROSS_KEY, True))

    def play_after_voice(self):
        return bool(self.plugin.get_setting(VOICE_KEY, True))

    def _progress(self, value):
        return clean_progress(value) if self.remember_position() else 0.0

    def dispose(self):
        self._disposed = True
        self._seek_token += 1
        self._pause_when_loaded = None
        self._pause_after_play = None

    # -- saving ---------------------------------------------------------------------

    def _save_now(self, force=False):
        if self._disposed or self.restoring:
            return
        queues = getattr(self.plugin, "queues", None)
        if queues is None or queues.active is None:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        message = controller.getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        identity = self.plugin.song_identity(message)
        try:
            progress = max(0.0, min(1.0, float(message.audioProgress or 0.0)))
        except Exception:
            progress = 0.0
        if not force and self._last_saved is not None:
            old_id, old_progress = self._last_saved
            if old_id == identity and abs(progress - old_progress) < PROGRESS_MIN_DELTA:
                return
        queues.snapshot()
        queues.save()
        self._last_save = time.monotonic()
        self._last_saved = (identity, progress)

    def on_pause(self):
        self._save_now(force=True)

    def on_app_pause(self):
        self._save_now(force=True)

    def on_cleanup(self):
        """Before MediaController.cleanupPlayer stops for good (the cross on Telegram's bar or in its notification)."""
        self._save_now()
        queues = self.plugin.queues
        message = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if message is not None:
            held = message.isMusic() and queues is not None and queues.active is not None
            self._held = (queues.active, message, clean_progress(message.audioProgress)) if held else None
            if message.isMusic():
                self._crossed = True

    def on_tick(self):
        if time.monotonic() - self._last_save >= SAVE_EVERY:
            self._save_now(force=False)

    def on_seek(self):
        if self._disposed or self.restoring:
            return
        self._seek_token += 1
        token = self._seek_token
        run_on_ui_thread(lambda: token == self._seek_token and self._save_now(force=True), SEEK_DEBOUNCE_MS)

    # -- playMessage / download completion coordination -----------------------------

    def before_play(self, message):
        """Before MediaController.playMessage: if an uncached restored chat song just finished downloading,
        keep it paused instead of letting MediaController start audio on its own."""
        self._watch_voice(message)
        if self.restoring:
            return
        if self._pause_when_loaded is None:
            return
        try:
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            if (message is not None
                    and (int(message.getDialogId()), int(message.getId())) == self._pause_when_loaded
                    and _is_downloading(self.plugin, controller)):
                self._pause_when_loaded = None
                self._pause_after_play = message
                self.restoring = True
                return
        except Exception as e:
            _log("resume before_play: %s" % type(e).__name__)
        # the user started playback manually: stop holding pause
        self._pause_when_loaded = None

    def _watch_voice(self, message):
        """A voice message or a round video over music: the client saves the song to bring back after it."""
        if message is None:
            return
        try:
            if message.isVoice() or message.isRoundVideo():
                controller = jclass(MEDIA_CONTROLLER).getInstance()
                playing = controller.getPlayingMessageObject()
                if playing is not None and playing.isMusic():
                    self._voice = (self.plugin.song_identity(playing), not controller.isMessagePaused())
            elif self._voice is not None and message.isMusic() and self.plugin.song_identity(message) != self._voice[0]:
                self._voice = None  # other music started: the voice's break is over
        except Exception as e:
            _log("resume voice: %s" % type(e).__name__)

    def after_music_back(self, restored):
        """After MediaController.restoreMusicPlaylistState: the song is back, paused; it plays on if it played."""
        voice, self._voice = self._voice, None
        if not restored or voice is None or not voice[1] or not self.play_after_voice() or self._disposed:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if playing is None or self.plugin.song_identity(playing) != voice[0]:
            return

        def play_on():
            if controller.getPlayingMessageObject() == playing and controller.isMessagePaused():
                controller.resumeAudio(playing)
                _log("resume: the music plays on after the voice message")

        run_on_ui_thread(play_on, 150)

    def bring_back(self):
        """The guest went (queues.guest_stopped): the queue it broke into, paused where it was, at once (BroNik
        2026-12-15: it came back with a delay). A library queue skips the check of its files that a restart needs:
        its songs played a minute ago."""
        if not self._can_bring_back():
            return
        self._held = None
        self._crossed = False
        queues = self.plugin.queues
        music = self.plugin.music
        entry = queues.find(queues.active)
        if entry is not None and entry["kind"] == "library" and music is not None and music.loaded:
            by_path = music.by_path
            tracks = [by_path[p] for p in entry.get("paths") or () if p in by_path]
            if tracks:
                index = next((i for i, t in enumerate(tracks) if t["path"] == entry.get("current")), None)
                progress = self._progress(entry.get("progress")) if index is not None else 0.0
                order = None
                if queues.shuffle_on():
                    order = [by_path[p] for p in queues.play_order(entry) or () if p in by_path]
                    if len(order) != len(tracks):
                        order = None
                music.play_in_place(tracks, index or 0, tr(entry["title"]), progress, order=order, paused=True)
                _log("resume: back to %s at once" % entry["key"])
                return
        self._restore_active(self._can_bring_back)

    def after_play(self):
        """After MediaController.playMessage: returns True when this play was our paused restore."""
        if self._pause_after_play is not None:
            message, self._pause_after_play = self._pause_after_play, None
            try:
                jclass(MEDIA_CONTROLLER).getInstance().pauseMessage(message, False)
            except Exception as e:
                _log("resume pause after load: %s" % type(e).__name__)
            finally:
                self.restoring = False
            return True
        if not self.restoring:
            self._held = None
            if self._crossed:
                try:
                    playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
                    if playing is not None and playing.isMusic():
                        self._crossed = False
                except Exception:
                    self._crossed = False
        return self.restoring

    def on_app_resume(self):
        """If Telegram originally started in the background (push wakeup), restore once the user opens it."""
        if self._attempted or self._disposed or not self.enabled() or not self.show_bar_on_start():
            return
        run_on_ui_thread(self.try_restore, 350)

    # -- the player opened with nothing playing --------------------------------------

    def on_open(self):
        """The player opens from the menu with no song: the last one comes back, paused where it was."""
        if not self._ready_to_restore():
            return
        if self._crossed:
            if not self.resume_after_cross():
                return
            self._attempted = True
            self._crossed = False
            if self._resume_held():
                return
            if self.enabled():
                self._restore_active(self._can_restore_now)
            return
        if not self.enabled():
            return
        self._attempted = True
        self._restore_active(self._can_restore_now)

    def closed_song(self):
        """What the button on the chat list stands for (fab.py): (queue, message or None, progress) of the song to
        bring back, None when there is none. The message is there while it was closed in this run."""
        queues = getattr(self.plugin, "queues", None)
        entry = queues.find(queues.active) if queues is not None and not self._disposed else None
        if entry is None:
            return None
        if self._held is not None and self._held[0] == entry["key"]:
            return entry, self._held[1], self._held[2]
        return entry, None, clean_progress(entry.get("progress"))

    def bring_closed(self):
        """The button was tapped: asked for by hand, so the settings of the other ways back do not matter."""
        if not self._ready_to_restore():
            return
        self._attempted = True
        self._crossed = False
        if not self._resume_held():
            self._restore_active(self._ready_to_restore)

    def _resume_held(self):
        """The song the cross stopped, in the queue MediaController still has: before the player's first frame."""
        held, self._held = self._held, None
        if held is None:
            return False
        key, message, progress = held
        progress = self._progress(progress)
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        path = local_path(message)
        if key != self.plugin.queues.active or controller.getPlaylist().indexOf(message) < 0 \
                or (path is not None and not os.path.isfile(path)):
            return False
        self.restoring = True
        paused = False
        try:
            apply_progress(message, progress)
            controller.playMessage(message)
            paused = bool(controller.pauseMessage(message, False))
        except Exception as e:
            self.plugin.report("resume", e)
        finally:
            self.restoring = False
        if controller.getPlayingMessageObject() is None:
            return False
        if not paused and _is_downloading(self.plugin, controller):
            self._pause_when_loaded = (int(message.getDialogId()), int(message.getId()))
        self.plugin.last_song = self.plugin.song_identity(message)
        self.plugin.update_pill()
        _log("resume: the same song again, paused (%.0f%%)" % (progress * 100.0))
        return True

    # -- startup restore ------------------------------------------------------------

    def schedule(self):
        """Runs after on_plugin_load: scans the library as usual and restores the last queue once if enabled."""
        run_on_ui_thread(self._boot, START_DELAY_MS)

    def _boot(self):
        if self._disposed:
            return
        music = getattr(self.plugin, "music", None)
        queues = getattr(self.plugin, "queues", None)
        if not self.show_bar_on_start() or not self._can_restore_now():
            if music is not None:
                music.scan()
            return
        entry = queues.find(queues.active) if queues is not None else None
        if entry is None:
            if music is not None:
                music.scan()
            return
        if not _app_in_foreground():
            # Telegram woke up in the background: still warm the library, wait for on_app_resume to restore
            if music is not None:
                music.scan()
            return
        self._attempted = True
        key = entry["key"]
        if entry["kind"] == "library":
            if music is not None:
                # wait for the fresh MediaStore scan so deleted files are already pruned from by_path
                music.scan(then=lambda: self._restore_library(key))
        else:
            if music is not None:
                music.scan()
            self._restore_telegram(key)

    def try_restore(self):
        """Deferred entry point from LaunchActivity.onResume when Telegram started headless in the background."""
        if self._attempted or self._disposed or not self.show_bar_on_start() or not _app_in_foreground():
            return
        if not self._can_restore_now():
            self._attempted = True
            return
        self._attempted = True
        self._restore_active()

    def switch_paused(self, key):
        """Switches to another queue paused at its saved song and place (e.g. after removing the active queue)."""
        if self._disposed:
            return
        queues = getattr(self.plugin, "queues", None)
        if queues is None:
            return
        entry = queues.find(key)
        if entry is None:
            return
        controller = jclass(MEDIA_CONTROLLER).getInstance()
        playing = controller.getPlayingMessageObject()
        if playing is not None and not controller.isMessagePaused():
            self.restoring = True
            try:
                controller.pauseMessage(playing, False)
            except Exception as e:
                _log("resume switch pause: %s" % type(e).__name__)
            finally:
                self.restoring = False
        self._held = None
        self._crossed = False
        self._pause_when_loaded = None
        music = getattr(self.plugin, "music", None)
        if music is not None:
            music.queue_settling = False
            music.queue_generation += 1
        if not entry.get("guest"):
            queues.guest_back = None
            queues.guest_token += 1
        queues.active = key
        queues.changed()
        self._restore_active(check=self._can_switch, replace=True)

    def _restore_active(self, check=None, replace=False):
        queues = self.plugin.queues
        entry = queues.find(queues.active)
        if entry is None:
            return
        key = entry["key"]
        if entry["kind"] == "library":
            music = self.plugin.music
            if music is None:
                return
            if music.loaded:
                self._restore_library(key, check=check, replace=replace)
            else:
                music.scan(then=lambda: self._restore_library(key, check=check, replace=replace))
        else:
            self._restore_telegram(key, check=check)

    def _nothing_playing(self):
        try:
            return jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject() is None
        except Exception:
            return False

    def _ready_to_restore(self, expected_key=None):
        if self._disposed:
            return False
        queues = getattr(self.plugin, "queues", None)
        if queues is None or queues.active is None:
            return False
        if expected_key is not None and queues.active != expected_key:
            return False
        return self._nothing_playing()

    def _can_restore_now(self, expected_key=None):
        return self.enabled() and self._ready_to_restore(expected_key)

    def _can_bring_back(self, expected_key=None):
        queues = getattr(self.plugin, "queues", None)
        if queues is None or not queues.guard_enabled():
            return False
        return self._ready_to_restore(expected_key)

    def _can_switch(self, expected_key=None):
        if self._disposed:
            return False
        queues = getattr(self.plugin, "queues", None)
        if queues is None or queues.active is None:
            return False
        return expected_key is None or queues.active == expected_key

    def _restore_library(self, key, check=None, replace=False):
        gate = self._can_restore_now if check is None else check
        if not gate(key):
            return
        queues = self.plugin.queues
        music = self.plugin.music
        entry = queues.find(key)
        if music is None or entry is None or entry.get("kind") != "library":
            return
        paths = list(entry.get("paths") or [])
        if not paths:
            return
        current_path = entry.get("current")
        progress = self._progress(entry.get("progress"))
        title = tr(entry["title"])
        by_path = dict(music.by_path)
        played_paths = queues.play_order(entry) if queues.shuffle_on() else None

        def filter_files():
            try:
                # check real files off the UI thread: MediaStore can briefly lag after a file is deleted
                kept = [by_path[p] for p in paths if p in by_path and os.path.isfile(p)]
                if not kept:
                    _log("resume: skipped library queue (no files left on disk)")
                    return
                kept_paths = [t["path"] for t in kept]
                index, matched = _pick_surviving_index(paths, current_path, kept_paths)
                restored_progress = progress if matched else 0.0
                order = None
                if played_paths is not None:
                    kept_set = set(kept_paths)
                    ordered = [by_path[p] for p in played_paths if p in kept_set]
                    if len(ordered) == len(kept):
                        order = ordered
                pruned = len(kept_paths) != len(paths)
                run_on_ui_thread(lambda: self._start_library(key, kept, index, title, restored_progress, order, pruned, check=gate, replace=replace))
            except Exception as e:
                failure = e
                run_on_ui_thread(lambda: self.plugin.report("resume", failure))

        run_on_work(filter_files)

    def _start_library(self, key, tracks, index, title, progress, order, pruned, check=None, replace=False):
        gate = self._can_restore_now if check is None else check
        if not gate(key):
            return
        entry = self.plugin.queues.find(key)
        if entry is None:
            return
        if pruned:
            entry["paths"] = [t["path"] for t in tracks]
            entry["current"] = tracks[index]["path"]
            entry["progress"] = progress
            entry.pop("played", None)
            self.plugin.queues.save()
        self.plugin.music.play_in_place(tracks, index, title, progress, order=order, paused=True, replace=replace)

    def _restore_telegram(self, key, check=None):
        gate = self._can_restore_now if check is None else check
        if not gate(key):
            return
        queues = self.plugin.queues
        entry = queues.find(key)
        if entry is None or entry.get("kind") != "telegram":
            return
        java = entry.get("java")
        if java is None:
            if not entry.get("songs") or entry.get("tried"):
                return
            queues.ensure_java(entry, lambda: self._finish_telegram(key, check=gate))
            return
        self._finish_telegram(key, check=gate)

    def _finish_telegram(self, key, check=None):
        gate = self._can_restore_now if check is None else check
        if not gate(key):
            return
        queues = self.plugin.queues
        entry = queues.find(key)
        if entry is None or entry.get("kind") != "telegram":
            return
        java = entry.get("java")
        if java is None or java.isEmpty():
            _log("resume: skipped chat queue (no messages returned)")
            return
        try:
            songs = jclass("java.util.ArrayList")()
            kept_ids = []
            for i in range(java.size()):
                msg = java.get(i)
                if msg is not None and msg.isMusic():
                    songs.add(msg)
                    kept_ids.append(int(msg.getId()))
            if songs.isEmpty():
                _log("resume: skipped chat queue (no music messages left)")
                return
            old_ids = [int(r.get("id") or 0) for r in (entry.get("songs") or [])]
            index, matched = _pick_surviving_index(old_ids, entry.get("current"), kept_ids)
            message = songs.get(index)
            progress = self._progress(entry.get("progress")) if matched else 0.0
            apply_progress(message, progress)
            controller = jclass(MEDIA_CONTROLLER).getInstance()
            self.restoring = True
            queues.starting = True
            paused = False
            try:
                if entry.get("mixed"):
                    controller.setPlaylist(songs, message, 0, False, None)
                    self.plugin.media_fields.field("forceLoopCurrentPlaylist").setBoolean(controller, False)
                    queues.arrange(controller, songs, message)
                else:
                    controller.setPlaylist(songs, message, entry["dialog"])
                paused = bool(controller.pauseMessage(message, False))
            finally:
                queues.starting = False
                self.restoring = False
            if not paused and _is_downloading(self.plugin, controller):
                self._pause_when_loaded = (int(message.getDialogId()), int(message.getId()))
            self.plugin.last_song = self.plugin.song_identity(message)
            self.plugin.update_pill()
            _log("resume: chat queue restored paused (%d songs, %.0f%%)" % (songs.size(), progress * 100.0))
        except Exception as e:
            self.plugin.report("resume", e)
