# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The transitions follow Mornye and Mornye Player (https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Transitions between songs: a crossfade before a song ends, and a short one when the listener switches songs.

The fade itself is Java (sculpt.Crossfade, on the frame clock). Python only decides when: once per song a check is
posted for the moment the fade must start (and every few seconds before that, so a seek is noticed); then it calls
MediaController.playNextMessage() and the playMessage hook hands the old player to Java."""

import os

from android_utils import run_on_ui_thread
from java import jclass
from java.lang import Integer as JInteger

from .common import MEDIA_CONTROLLER, _log, sculpt_method
from .music import local_path

MIX_OFF, MIX_CROSSFADE = 0, 1
SECONDS = (3, 5, 6, 8, 10, 12, 15)  # crossfade lengths offered
SECONDS_DEFAULT = 2  # 6 s
SKIP_SECONDS = (0.0, 0.5, 1.0, 2.0)  # the fade when the listener switches songs
SKIP_DEFAULT = 0
NEAR = 12.0  # seconds before the fade: from here the check is posted for the exact moment
LATE = 1.0  # a fade shorter than this is no fade: the song ends its own way


def _controller():
    return jclass(MEDIA_CONTROLLER).getInstance()


def _has_file(message):
    """The song can start at once: a file on the phone, or a chat's song already downloaded."""
    if local_path(message) is not None:
        return True
    try:
        attach = message.messageOwner.attachPath
        if attach and os.path.exists(str(attach)):
            return True
        loader = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount)
        return bool(loader.getPathToMessage(message.messageOwner).exists())
    except Exception:
        return False


def next_song(plugin, controller, message):
    """The song MediaController will play next, or None at the end of the queue."""
    config = jclass("org.telegram.messenger.SharedConfig")
    try:
        songs = plugin.media_fields.get(controller, "shuffledPlaylist") if config.shuffleMusic else controller.getPlaylist()
    except Exception:
        songs = controller.getPlaylist()
    if songs is None or songs.size() < 2:
        return None
    index = songs.indexOf(message)
    if index < 0:
        return None
    try:
        direction = int(controller.getNextTrackDirection())
    except Exception:
        direction = -1 if config.shuffleMusic or not config.playOrderReversed else 1
    following = index + direction
    if following < 0 or following >= songs.size():
        if config.repeatMode != 1:
            return None
        following = 0 if following >= songs.size() else songs.size() - 1
    return songs.get(following)


class Transitions:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.mixing = 0  # ms of the fade the next playMessage gets (a planned crossfade)
        self.detached = 0  # ms: a player was taken from MediaController, waiting for the new song

    # -- settings

    def mode(self):
        return int(self.plugin.get_setting("mix_mode", MIX_OFF))

    def seconds(self):
        index = int(self.plugin.get_setting("mix_seconds", SECONDS_DEFAULT))
        return SECONDS[max(0, min(len(SECONDS) - 1, index))]

    def skip_seconds(self):
        index = int(self.plugin.get_setting("skip_fade", SKIP_DEFAULT))
        return SKIP_SECONDS[max(0, min(len(SKIP_SECONDS) - 1, index))]

    @staticmethod
    def _method(name):
        method = sculpt_method("sculpt.Crossfade", name)
        if method is None:
            raise RuntimeError("sculpt.Crossfade.%s is missing" % name)
        return method

    # -- the playMessage hook

    def before_play(self, message):
        """Before MediaController.playMessage: a song that is heard now and is replaced by another fades out."""
        if self.detached:
            return  # the inner overload of the same call
        ms = self.mixing
        if not ms:
            if self.plugin.song_ended:
                return  # the old song played to its end: nothing left to fade
            ms = int(self.skip_seconds() * 1000)
            if ms <= 0:
                return
        controller = _controller()
        playing = controller.getPlayingMessageObject()
        if playing is None or message is None or not playing.isMusic() or not message.isMusic():
            return
        if playing.getId() == message.getId() and playing.getDialogId() == message.getDialogId():
            return  # the same song: a resume or a replay
        if controller.isMessagePaused():
            return
        result = str(self._method("detach").invoke(None, controller))
        if result == "ok":
            self.detached = ms
        else:
            _log("crossfade: detach: %s" % result)

    def after_play(self):
        if not self.detached:
            return
        ms = self.detached
        self.detached = 0
        result = str(self._method("attach").invoke(None, _controller(), JInteger(ms)))
        if not result.startswith("ok"):
            _log("crossfade: attach: %s" % result)

    # -- the planned crossfade

    def song_started(self):
        """After every playMessage (a new song, a resume): the check for this song's crossfade is posted again."""
        self.token += 1
        if self.mode() == MIX_OFF:
            return
        self._post(self.token, 800)

    def stop(self):
        self.token += 1
        method = sculpt_method("sculpt.Crossfade", "stopAll")
        if method is not None:
            try:
                method.invoke(None)
            except Exception as e:
                _log("crossfade stop: %s" % e)

    def _post(self, token, delay_ms):
        run_on_ui_thread(lambda: self._check(token), int(max(30, delay_ms)))

    def _check(self, token):
        if token != self.token or self.mode() == MIX_OFF:
            return
        try:
            self._check_now(token)
        except Exception as e:
            self.mixing = 0
            self.plugin.report("crossfade", e)

    def _check_now(self, token):
        controller = _controller()
        message = controller.getPlayingMessageObject()
        if message is None or not message.isMusic():
            return
        if controller.isMessagePaused():
            return  # a resume goes through playMessage, which posts the check again
        player = self.plugin.media_fields.get(controller, "audioPlayer")
        if player is None:
            self._post(token, 1000)  # still loading
            return
        duration = player.getDuration() / 1000.0
        if duration <= 0:
            duration = float(message.getDuration() or 0)
        if duration <= 0:
            self._post(token, 1000)
            return
        position = max(0.0, player.getCurrentPosition() / 1000.0)
        fade = min(float(self.seconds()), duration / 3.0)
        remaining = duration - position
        wait = remaining - fade
        if wait > NEAR:
            self._post(token, min(10000.0, (wait - NEAR + 1.0) * 1000))
            return
        if wait > 0.05:
            self._post(token, wait * 1000)
            return
        if remaining < LATE:
            return  # a seek went past the fade: this song ends as usual
        if not self._can_mix(controller, message):
            return
        self.mixing = int(min(remaining, fade) * 1000)
        _log("crossfade: %.1f s into the next song" % (self.mixing / 1000.0))
        try:
            controller.playNextMessage()
        finally:
            self.mixing = 0

    def _can_mix(self, controller, message):
        config = jclass("org.telegram.messenger.SharedConfig")
        if config.repeatMode == 2:
            return False  # the same song again: the client loops it
        stop_after = self.plugin.stop_after
        if stop_after is not None and self.plugin.song_identity(message) == stop_after:
            return False  # the music stops after this one
        following = next_song(self.plugin, controller, message)
        return following is not None and following.isMusic() and _has_file(following)
