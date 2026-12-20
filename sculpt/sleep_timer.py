# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The sleep timer: the music stops after some minutes, or after some songs (this one counted as the first).

Two choices go with it (BroNik 2026-12-15, after Musicolet's timer): "finish the song" lets the song playing when the
minutes run out play to its end, and "fade" lowers the player's volume to silence over the last FADE_SECONDS (of the
minutes, or of the last song). The volume is put back once the music is paused, so the next play is as loud as before.

A song count is a "stop after this song" mark (plugin.stop_after) moved on to each new song until the last: the plugin
pauses the next song as it starts. Checked once in a while, and every FADE_STEP_MS while fading: a long wait posted at
once would outlive a plugin reload."""

import time

from android_utils import run_on_ui_thread
from java import jclass

from .common import MEDIA_CONTROLLER, _log

PRESETS = (5, 15, 30, 45, 60, 90, 120, 180)  # minutes; the slider's own scale, its ends are the first and the last
SONG_PRESETS = (2, 3, 5, 10, 20)
CUSTOM_MAX = 720  # minutes: twelve hours
SONGS_MAX = 99
STEP_MS = 60000
SONG_STEP_MS = 5000
FADE_SECONDS = 60.0
FADE_STEP_MS = 200

TIME, SONGS = "time", "songs"


def _controller():
    return jclass(MEDIA_CONTROLLER).getInstance()


def song_seconds_left(message):
    """Seconds left of the song, or None when the client does not know its length yet."""
    if message is None:
        return None
    try:
        duration = float(message.getDuration() or 0)
        if duration <= 0:
            return None
        return max(0.0, duration * (1.0 - float(message.audioProgress)))
    except Exception:
        return None


class SleepTimer:
    def __init__(self, plugin):
        self.plugin = plugin
        self.mode = None  # TIME or SONGS while it runs
        self.ends = None  # TIME: time.monotonic() when the minutes run out
        self.songs_left = 0  # SONGS: this song and the ones after it, this one counted
        self.finish = True  # TIME: the song playing when the minutes run out plays to its end
        self.fade_on = True
        self.token = 0
        self.last = None  # the song identity song_started last saw
        self.base = None  # the client's audioVolume before the fade, while the fade runs
        self._apply = None  # MediaController.setPlayerVolume, found once

    # -- what runs

    def running(self):
        return self.mode is not None

    def minutes_left(self):
        """Whole minutes left of a TIME timer, rounded up; None otherwise."""
        if self.mode != TIME or self.ends is None:
            return None
        return max(1, int((self.ends - time.monotonic() + 59) // 60))

    def at_song_end(self):
        """Whether the music stops after the song playing now."""
        stop_after = self.plugin.stop_after
        if stop_after is None:
            return False
        return stop_after == self.plugin.song_identity(_controller().getPlayingMessageObject())

    # -- start and stop

    def start(self, minutes, finish=True, fade=True):
        self.cancel()
        self.mode = TIME
        self.ends = time.monotonic() + minutes * 60
        self.finish, self.fade_on = bool(finish), bool(fade)
        self.wait(self.token)

    def start_songs(self, count, fade=True):
        """Stops after count songs, this one the first; False when nothing plays."""
        self.cancel()
        identity = self.plugin.song_identity(_controller().getPlayingMessageObject())
        if identity is None:
            return False
        self.mode = SONGS
        self.songs_left = max(1, int(count))
        self.fade_on = bool(fade)
        self.last = identity
        if self.songs_left == 1:
            self.plugin.stop_after = identity
        self.wait(self.token)
        return True

    def until_song_end(self, fade=True):
        return self.start_songs(1, fade)

    def cancel(self):
        self.token += 1
        if self.mode == SONGS or self.at_song_end():
            self.plugin.stop_after = None
        self.mode = None
        self.ends = None
        self.songs_left = 0
        self.restore()

    def done(self):
        self.token += 1
        self.mode = None
        self.ends = None
        self.songs_left = 0
        self.restore()

    def song_started(self):
        """A new song (plugin.song_started, after its own "stop after" check): one song less to go."""
        if self.mode != SONGS:
            return
        playing = _controller().getPlayingMessageObject()
        identity = self.plugin.song_identity(playing)
        if identity is None or identity == self.last:
            return  # the same song again (a resume or a repeat): not one more
        self.last = identity
        self.songs_left -= 1
        if self.songs_left <= 0:
            # the plugin paused this one (the last song ended), or the listener skipped past the last
            _log("sleep timer: the songs are over")
            self.done()
            return
        self.restore()  # a song cut short while fading: the next one is heard at its own volume
        if self.songs_left == 1:
            self.plugin.stop_after = identity

    # -- the clock

    def wait(self, token, delay=None):
        if delay is None:
            delay = self.next_delay()
        run_on_ui_thread(lambda: self.check(token), int(max(50, delay)))

    def next_delay(self):
        if self.mode == TIME and self.ends is not None:
            left = (self.ends - time.monotonic()) * 1000
            fading = self.fade_on and not self.finish
            before_fade = left - FADE_SECONDS * 1000 if fading else left
            return min(left, min(STEP_MS, before_fade) if before_fade > 0 else FADE_STEP_MS)
        if self.mode == SONGS and self.songs_left == 1 and self.fade_on:
            left = song_seconds_left(_controller().getPlayingMessageObject())
            if left is not None:
                before_fade = (left - FADE_SECONDS) * 1000
                return min(SONG_STEP_MS, before_fade) if before_fade > 0 else FADE_STEP_MS
        return SONG_STEP_MS

    def check(self, token):
        if token != self.token or self.mode is None:
            return  # cancelled, set again, or the plugin was unloaded
        if self.mode == TIME:
            self.check_time(token)
        else:
            self.check_songs(token)

    def check_time(self, token):
        left = self.ends - time.monotonic()
        if left > 0.05:
            if self.fade_on and not self.finish and left <= FADE_SECONDS:
                self.fade(left / FADE_SECONDS)
            self.wait(token)
            return
        controller = _controller()
        playing = controller.getPlayingMessageObject()
        if self.finish and playing is not None and not controller.isMessagePaused():
            # the minutes are over: this song plays to its end, and the music stops there
            identity = self.plugin.song_identity(playing)
            if identity is not None:
                _log("sleep timer: time is up, finishing the song")
                self.mode = SONGS
                self.songs_left = 1
                self.last = identity
                self.plugin.stop_after = identity
                self.wait(token)
                return
        if playing is not None and not controller.isMessagePaused():
            # already silent after the fade: at once, the client's own pause fade would have nothing to fade
            controller.pauseMessage(playing, self.base is None)
        _log("sleep timer: paused")
        self.done()

    def check_songs(self, token):
        if self.songs_left == 1:
            controller = _controller()
            playing = controller.getPlayingMessageObject()
            if self.plugin.stop_after is None:
                # the plugin used the mark (the music paused), or the listener took it off in a song menu
                self.done()
                return
            if self.fade_on and not controller.isMessagePaused():
                left = song_seconds_left(playing)
                if left is not None and left <= FADE_SECONDS:
                    self.fade(left / FADE_SECONDS)
        self.wait(token)

    # -- the volume

    def fade(self, share):
        """The volume at share (1 -> 0) of where it was, squared: the ear hears the first steps down the most."""
        try:
            controller = _controller()
            fields = self.plugin.media_fields
            if fields is None:
                return
            animator = fields.get(controller, "audioVolumeAnimator")
            if animator is not None and animator.isRunning():
                # a new song fades itself in to full (MediaController.playMessage): the night fade goes on instead
                animator.removeAllListeners()
                animator.cancel()
            if self.base is None:
                self.base = max(0.0, min(1.0, fields.float(controller, "audioVolume"))) or 1.0
            self.set_volume(controller, self.base * max(0.0, min(1.0, share)) ** 2)
        except Exception as e:
            _log("sleep timer fade: %s" % e)

    def restore(self):
        """The volume back to where it was before the fade (the music is paused by then, or the timer was turned off)."""
        base, self.base = self.base, None
        if base is None:
            return
        try:
            self.set_volume(_controller(), base)
        except Exception as e:
            _log("sleep timer restore: %s" % e)

    def set_volume(self, controller, value):
        fields = self.plugin.media_fields
        fields.set_float(controller, "audioVolume", float(value))
        if self._apply is None:
            try:
                method = controller.getClass().getDeclaredMethod("setPlayerVolume")
                method.setAccessible(True)
                self._apply = method
            except Exception:
                self._apply = False
        if self._apply:
            self._apply.invoke(controller)
            return
        player = fields.get(controller, "audioPlayer")
        if player is not None:
            player.setVolume(float(value))
