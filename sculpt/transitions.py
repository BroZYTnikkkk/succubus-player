# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The transitions follow Mornye and Mornye Player (https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Transitions between songs: a crossfade before a song ends, AutoMix (the crossfade on the beat), and a short fade
when the listener switches songs.

The fade itself is Java (sculpt.Crossfade, on the frame clock). Python only decides when: once per song a check is
posted for the moment the fade must start (and every few seconds before that, so a seek is noticed); then it calls
MediaController.playNextMessage() and the playMessage hook hands the old player to Java. For AutoMix the end of the
song and the start of the next one are analyzed in Java (sculpt.AutoMix) about AHEAD seconds before; the plan below
(a port of Mornye's AutoMixPlan.create) says where the fade starts, how long it is and how fast the next song begins."""

import math
import os

from android_utils import run_on_ui_thread
from java import jclass
from java.lang import Boolean as JBoolean
from java.lang import Double as JDouble
from java.lang import Float as JFloat
from java.lang import Integer as JInteger

from .common import MEDIA_CONTROLLER, _log, run_on_work, sculpt_method
from .music import local_path

MIX_OFF, MIX_CROSSFADE, MIX_AUTOMIX = 0, 1, 2
SECONDS = (3, 5, 6, 8, 10, 12, 15)  # crossfade lengths offered
SECONDS_DEFAULT = 2  # 6 s
SKIP_SECONDS = (0.0, 0.5, 1.0, 2.0)  # the fade when the listener switches songs
SKIP_DEFAULT = 0
PAUSE_SECONDS = (0.0, 0.3, 0.5, 1.0, 2.0, 3.0)  # the fade on pause and play; 0.3 s is the client's own
PAUSE_DEFAULT = 3  # 1 s
NEAR = 12.0  # seconds before the fade: from here the check is posted for the exact moment
LATE = 1.0  # a fade shorter than this is no fade: the song ends its own way

# AutoMix
AHEAD = 45.0  # seconds before the end the two songs are analyzed
WINDOW = 24.0  # seconds of each song analyzed
OUTRO_EARLY = 8.0  # the beat of the end is looked for this much before the last second: fade-outs hide it
AUTO_FADE = 6.0  # AutoMix's crossfade when the end of the song says nothing better
# AutoMix length: chosen by the songs, or the listener's own seconds
LENGTH_AUTO, LENGTH_OWN = 0, 3  # stored values; 3 as in 0.90.0's dev builds, where 1 and 2 meant longer
LENGTH_SECONDS = (3, 4, 5, 6, 8, 10, 12)
OWN_DEFAULT = 6
EFFECT_AUTO, EFFECT_MUFFLED, EFFECT_ECHO = 0, 1, 2  # the old song: bass away when the beats differ / highs away / echo
JAVA_EFFECT = {EFFECT_AUTO: 0, EFFECT_MUFFLED: 1, EFFECT_ECHO: 2}
# how sure the beat must be and how much the next song's speed may change: usual, softer, softest
STRICTNESS = ((0.55, 0.08), (0.4, 0.10), (0.3, 0.12))


def _controller():
    return jclass(MEDIA_CONTROLLER).getInstance()


def _file(message):
    """The song's file on the phone (from the library, or a chat's song already downloaded), else None."""
    path = local_path(message)
    if path is not None:
        return path
    try:
        attach = message.messageOwner.attachPath
        if attach and os.path.exists(str(attach)):
            return str(attach)
        loader = jclass("org.telegram.messenger.FileLoader").getInstance(message.currentAccount)
        cached = loader.getPathToMessage(message.messageOwner)
        return str(cached.getAbsolutePath()) if cached.exists() else None
    except Exception:
        return None


def _has_file(message):
    """The song can start at once."""
    return _file(message) is not None


def _identity(message):
    return (int(message.getId()), int(message.getDialogId())) if message is not None else None


class Grid:
    """A beat grid inside an analyzed window (seconds), as sculpt.AutoMix returns it."""

    def __init__(self, text, sure):
        values = [float(x) for x in text.split()]
        values += [values[-1]] * (7 - len(values))
        bpm, phase, confidence, first_sound, offset, fade_start, last_sound = values[:7]
        self.bpm, self.phase, self.confidence, self.first_sound, self.offset = bpm, phase, confidence, first_sound, offset
        self.fade_start, self.last_sound = offset + fade_start, offset + last_sound  # seconds in the song
        self.reliable = confidence >= sure and 60 <= bpm <= 180
        self.period = 60.0 / bpm if bpm > 0 else 0.0

    def beat_at_or_after(self, seconds):
        if self.period <= 0:
            return seconds
        return self.phase + math.ceil((seconds - self.phase) / self.period) * self.period


class Plan:
    def __init__(self, start, incoming_start, duration, rate, matched, reason, assisted):
        self.start, self.incoming_start, self.duration, self.rate = start, incoming_start, duration, rate
        self.matched, self.reason, self.assisted = matched, reason, assisted
        self.key = None


def mix_plan(out_len, in_len, outro, intro, crossfade, max_change, manual=0):
    """After Mornye's AutoMixPlan.create: on the beat when both songs have a sure one of near tempo and the next
    song starts soon; else a crossfade. Its length: manual seconds when the listener chose them (whole beats on the
    beat); else 8 beats on the beat, or the old song's own fade-out (4-10 s), or crossfade seconds.
    Both end where the old song goes quiet, and the next one starts where its sound does. Seconds."""
    if out_len < 20 or in_len < 20:
        return None
    maximum = min(60.0, out_len / 2, in_len / 2)
    end = out_len
    fade = float(manual or crossfade)
    if outro is not None:
        end = max(out_len - 30.0, min(out_len, outro.last_sound))
        fading = end - outro.fade_start
        if fading >= 3.0 and not manual:
            fade = min(10.0, max(4.0, fading))
    fade = min(max(fade, 3.0), maximum)
    starts = intro.first_sound if intro is not None and intro.first_sound > 0.3 else 0.0
    plan = Plan(end - fade, starts, fade, 1.0, False, None, False)
    if outro is None or intro is None:
        plan.reason = "no analysis"
    elif not outro.reliable or not intro.reliable:
        plan.reason = "no sure beat"
    else:
        rate = min((outro.bpm / (intro.bpm * factor) for factor in (0.5, 1.0, 2.0)), key=lambda c: abs(c - 1))
        first_beat = intro.beat_at_or_after(intro.first_sound)
        if abs(rate - 1) > max_change:
            plan.reason = "tempo too far"
        elif first_beat > min(12.0, in_len * 0.1):
            plan.reason = "long intro"
        else:
            if manual:
                beats = max(round(manual / outro.period), math.ceil(3.0 / outro.period), 4)
                fade = min(beats * outro.period, maximum)
            else:
                fade = min(max(8 * outro.period, 3.0), min(8.0, maximum))
            phase = outro.offset + outro.phase
            plan = Plan(phase + math.floor((end - fade - phase) / outro.period) * outro.period,
                        first_beat, fade, rate, True, None, False)
    if not plan.matched and outro is not None and intro is not None:
        plan.assisted = (60 <= outro.bpm <= 180 and 60 <= intro.bpm <= 180
                         and outro.confidence >= 0.25 and intro.confidence >= 0.25)
    return plan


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
        new_round = getattr(plugin, "new_round", None)
        coming = new_round.first(controller, message) if new_round is not None else None
        if coming is not None:
            return coming  # a mixed queue goes round in a new order
        following = 0 if following >= songs.size() else songs.size() - 1
    return songs.get(following)


class Transitions:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.mixing = 0  # ms of the fade the next playMessage gets (a planned crossfade)
        self.detached = 0  # ms: a player was taken from MediaController, waiting for the new song
        self.plan = None  # AutoMix plan for (this song, the next one); Plan.key says which
        self.plan_asked = None  # the pair whose analysis was started
        self.mix_plan = None  # the plan of the crossfade starting now
        self.detached_plan = None
        self.analysis = {}  # (path, "outro"/"intro") -> sculpt.AutoMix text

    # -- settings

    def mode(self):
        return int(self.plugin.get_setting("mix_mode", MIX_OFF))

    def seconds(self):
        index = int(self.plugin.get_setting("mix_seconds", SECONDS_DEFAULT))
        return SECONDS[max(0, min(len(SECONDS) - 1, index))]

    def effect(self):
        return int(self.plugin.get_setting("automix_effect", EFFECT_AUTO))

    def automix_seconds(self):
        """The listener's own AutoMix length, or 0: chosen by the songs."""
        if int(self.plugin.get_setting("automix_length", LENGTH_AUTO)) != LENGTH_OWN:
            return 0
        return max(LENGTH_SECONDS[0], min(LENGTH_SECONDS[-1], int(self.plugin.get_setting("automix_own", OWN_DEFAULT))))

    def strictness(self):
        index = int(self.plugin.get_setting("automix_strict", 0))
        return STRICTNESS[max(0, min(len(STRICTNESS) - 1, index))]

    def skip_seconds(self):
        index = int(self.plugin.get_setting("skip_fade", SKIP_DEFAULT))
        return SKIP_SECONDS[max(0, min(len(SKIP_SECONDS) - 1, index))]

    def pause_seconds(self):
        index = int(self.plugin.get_setting("pause_fade", PAUSE_DEFAULT))
        return PAUSE_SECONDS[max(0, min(len(PAUSE_SECONDS) - 1, index))]

    # -- the fade on pause and play: the client's own volume animator (300 ms), made as long as the listener chose

    def volume_animator(self):
        """MediaController.audioVolumeAnimator now, or None."""
        return self.plugin.media_fields.get(_controller(), "audioVolumeAnimator")

    def before_resume(self):
        """Before resumeAudio: a pause without the fade (in the background, the player bringing a song back) left the
        volume up, and the client fades in from where it is. The song fades in from silence then too. Only with
        Telegram on screen, as the client's own pause fade: an animator may not run with the screen off."""
        if self.pause_seconds() <= 0:
            return
        controller = _controller()
        playing = controller.getPlayingMessageObject()
        if playing is None or not playing.isMusic() or not controller.isMessagePaused():
            return
        if not bool(jclass("org.telegram.ui.LaunchActivity").isResumed):
            return
        animator = self.volume_animator()
        if animator is not None and animator.isRunning():
            return  # the pause is still fading: the play goes back up from there
        fields = self.plugin.media_fields
        fields.set_float(controller, "audioVolume", 0.0)
        player = fields.get(controller, "audioPlayer")
        if player is not None:
            player.setVolume(0.0)

    def pause_fade(self, before, pausing):
        """After pauseMessage / resumeAudio: the animator they just started (not `before`) gets the chosen length.
        The client fades only when it can (a pause in the background is at once): this changes nothing then."""
        animator = self.volume_animator()
        if animator is None or (before is not None and animator.equals(before)) or not animator.isStarted():
            return
        ms = int(self.pause_seconds() * 1000)
        if pausing and ms > 0:
            playing = _controller().getPlayingMessageObject()
            if playing is not None:
                left = int(playing.getDuration() * (1.0 - float(playing.audioProgress)) * 1000) - 300
                ms = max(0, min(ms, left))  # the pause lands before the song ends by itself
        animator.setDuration(ms)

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
            self.detached_plan = self.mix_plan if self.mixing else None
        else:
            _log("crossfade: detach: %s" % result)

    def after_play(self):
        if not self.detached:
            return
        ms = self.detached
        plan = self.detached_plan
        self.detached = 0
        self.detached_plan = None
        if plan is None:
            result = str(self._method("attach").invoke(None, _controller(), JInteger(ms)))
        else:
            result = str(self._method("attachMix").invoke(
                None, _controller(), JInteger(ms), JInteger(int(plan.start * 1000) if plan.matched else -1),
                JInteger(int(plan.incoming_start * 1000)), JFloat(float(plan.rate)),
                JInteger(JAVA_EFFECT.get(self.effect(), 0)),
                JBoolean(bool(plan.assisted and self.effect() == EFFECT_AUTO))))
        if not result.startswith("ok"):
            _log("crossfade: attach: %s" % result)

    def silence(self, player):
        """Before VideoPlayer.play(): the song that fades in starts at silence, not at the player's full volume."""
        method = sculpt_method("sculpt.Crossfade", "silence")
        if method is not None:
            method.invoke(None, player)

    def holds_volume(self):
        """MediaController.setPlayerVolume must not run now: the fade-in sets the new song's volume."""
        method = sculpt_method("sculpt.Crossfade", "holds")
        return method is not None and bool(method.invoke(None))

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
        if self.mode() == MIX_AUTOMIX:
            fade = min(float(self.automix_seconds() or AUTO_FADE), duration / 3.0)
        else:
            fade = min(float(self.seconds()), duration / 3.0)
        remaining = duration - position
        start = duration - fade
        plan = None
        if self.mode() == MIX_AUTOMIX and remaining <= AHEAD:
            plan = self._automix(controller, message, duration, position)
            if plan is not None:
                start, fade = plan.start, plan.duration
        wait = start - position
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
        if plan is not None and wait < -0.5:
            plan = None  # a seek went past the planned beat: a plain crossfade from here
        self.mixing = int(min(remaining, fade) * 1000)
        self.mix_plan = plan
        if plan is not None:
            _log("automix: %s, %.1f s into the next song, speed %.3f%s" % (
                "on the beat" if plan.matched else "crossfade", self.mixing / 1000.0, plan.rate,
                ", " + plan.reason if plan.reason else ""))
        else:
            _log("crossfade: %.1f s into the next song" % (self.mixing / 1000.0))
        lyrics_next = getattr(self.plugin, "lyrics_next", None)
        if lyrics_next is not None:
            try:
                lyrics_next.mix_starting(message, next_song(self.plugin, controller, message), plan, self.mixing,
                                         int(position * 1000))
            except Exception as e:
                _log("lyrics mix: %s" % e)
        try:
            controller.playNextMessage()
        finally:
            self.mixing = 0
            self.mix_plan = None

    # -- AutoMix

    def _automix(self, controller, message, duration, position):
        """The plan for this song and the next, once the analysis is done; starts the analysis the first time."""
        following = next_song(self.plugin, controller, message)
        if following is None:
            return None
        key = (_identity(message), _identity(following))
        if self.plan is not None and self.plan.key == key:
            return self.plan
        if self.plan_asked == key:
            return None  # still analyzing: until then the plain crossfade stands
        self.plan_asked = key
        here, there = _file(message), _file(following)
        if here is None or there is None:
            return None
        in_len = float(following.getDuration() or 0)
        crossfade = AUTO_FADE
        manual = self.automix_seconds()
        sure, max_change = self.strictness()
        token = self.token

        def analyze(path, part, offset, length):
            cache_key = (path, part, int(offset))
            text = self.analysis.get(cache_key)
            if text is None:
                text = str(sculpt_method("sculpt.AutoMix", "analyze").invoke(
                    None, path, JDouble(offset), JDouble(length), JDouble(WINDOW)))
                if len(self.analysis) > 40:
                    self.analysis.pop(next(iter(self.analysis)))
                self.analysis[cache_key] = text
            return Grid(text, sure) if text else None

        def work():
            try:
                outro = analyze(here, "outro", max(0.0, duration - WINDOW - OUTRO_EARLY), WINDOW + OUTRO_EARLY)
                intro = analyze(there, "intro", 0.0, WINDOW)
                plan = mix_plan(duration, in_len, outro, intro, crossfade, max_change, manual)
            except Exception as e:
                _log("automix: analysis failed: %s" % e)
                return
            if plan is None:
                return
            plan.key = key
            _log("automix: plan %s at %.1f of %.1f s, %.1f s long, next from %.2f s; bpm %.1f / %.1f, sure %.2f / %.2f, "
                 "speed %.3f, quiet from %.1f s%s" % (
                     "on the beat" if plan.matched else "crossfade", plan.start, duration, plan.duration,
                     plan.incoming_start, outro.bpm if outro else 0, intro.bpm if intro else 0,
                     outro.confidence if outro else 0, intro.confidence if intro else 0, plan.rate,
                     outro.last_sound if outro else duration, ", " + plan.reason if plan.reason else ""))

            def adopt():
                self.plan = plan
                lyrics_next = getattr(self.plugin, "lyrics_next", None)
                if lyrics_next is not None:
                    lyrics_next.plan_changed()  # the endless text moves the next song's lines to the planned change
                if token == self.token:
                    self.token += 1  # the checks start over: the fade may now start earlier than planned before
                    self._post(self.token, 30)

            run_on_ui_thread(adopt)

        run_on_work(work)
        return None

    def _can_mix(self, controller, message):
        config = jclass("org.telegram.messenger.SharedConfig")
        if config.repeatMode == 2:
            return False  # the same song again: the client loops it
        stop_after = self.plugin.stop_after
        if stop_after is not None and self.plugin.song_identity(message) == stop_after:
            return False  # the music stops after this one
        following = next_song(self.plugin, controller, message)
        return following is not None and following.isMusic() and _has_file(following)
