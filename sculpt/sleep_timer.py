# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The sleep timer: after the chosen minutes the music fades out and pauses; or it stops at the end of the song.

The last FADE_SECONDS the volume goes down to silence by itself (BroNik 2026-12-15: no sudden pause in the night),
then the song pauses and the volume is put back, so the next play is as loud as before. Checked once a minute, and
every FADE_STEP_MS while fading: a long wait posted at once would outlive a plugin reload."""

import time

from android_utils import run_on_ui_thread
from java import jclass

from .common import MEDIA_CONTROLLER, _log

PRESETS = (15, 30, 45, 60, 90)  # minutes
CUSTOM_MAX = 720  # minutes: twelve hours
STEP_MS = 60000
FADE_SECONDS = 60.0
FADE_STEP_MS = 200


def _controller():
    return jclass(MEDIA_CONTROLLER).getInstance()


class SleepTimer:
    def __init__(self, plugin):
        self.plugin = plugin
        self.ends = None  # time.monotonic() when the music stops
        self.token = 0
        self.base = None  # the client's audioVolume before the fade, while the fade runs
        self._apply = None  # MediaController.setPlayerVolume, found once

    def minutes_left(self):
        """Whole minutes left, rounded up; None when the timer is off."""
        if self.ends is None:
            return None
        return max(1, int((self.ends - time.monotonic() + 59) // 60))

    def at_song_end(self):
        """Whether the music stops after the song playing now (the menu's "Until the end of the song")."""
        stop_after = self.plugin.stop_after
        if stop_after is None:
            return False
        return stop_after == self.plugin.song_identity(_controller().getPlayingMessageObject())

    def start(self, minutes):
        self.cancel()
        self.ends = time.monotonic() + minutes * 60
        self.wait(self.token)

    def until_song_end(self):
        """The minutes go: the music stops when this song ends, the way "Stop after this song" does."""
        self.cancel()
        playing = _controller().getPlayingMessageObject()
        identity = self.plugin.song_identity(playing)
        self.plugin.stop_after = identity
        return identity is not None

    def cancel(self):
        self.token += 1
        self.ends = None
        if self.at_song_end():
            self.plugin.stop_after = None
        self.restore()

    def wait(self, token):
        left = (self.ends - time.monotonic()) * 1000 if self.ends is not None else 0
        before_fade = left - FADE_SECONDS * 1000
        delay = min(STEP_MS, before_fade) if before_fade > 0 else FADE_STEP_MS
        run_on_ui_thread(lambda: self.check(token), int(max(50, min(left, delay))))

    def check(self, token):
        if token != self.token or self.ends is None:
            return  # cancelled, set again, or the plugin was unloaded
        left = self.ends - time.monotonic()
        if left > 0.05:
            if left <= FADE_SECONDS:
                self.fade(left / FADE_SECONDS)
            self.wait(token)
            return
        self.ends = None
        controller = _controller()
        playing = controller.getPlayingMessageObject()
        if playing is not None and not controller.isMessagePaused():
            # already silent after the fade: at once, the client's own pause fade would have nothing to fade
            controller.pauseMessage(playing, self.base is None)
        self.restore()
        _log("sleep timer: paused")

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
