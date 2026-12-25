# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The transitions follow Mornye and Mornye Player (https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Transitions between songs: a crossfade before a song ends, AutoMix (the crossfade on the beat), and a short fade
when the listener switches songs.

The fade itself is Java (sculpt.Crossfade, on the frame clock). Python only decides when: once per song a check is
posted for the moment the fade must start (and every few seconds before that, so a seek is noticed); then it calls
MediaController.playNextMessage() and the playMessage hook hands the old player to Java. For AutoMix the end of the
song and the start of the next one are analyzed in Java (sculpt.AutoMix) about AHEAD seconds before; the plan below
(a port of Mornye's AutoMixPlan.create) says where the fade starts, how long it is and how fast the next song begins.

A planned crossfade switches the song on the screen in its middle (P-84, BroNik 2026-12-16): the next song starts on
a lead player in Java (Crossfade.lead) while the client still shows the old one; at SWITCH_AT of the fade playNextMessage() runs and
Crossfade.handOver() gives the client the lead player, already playing."""

import math
import os
import time
from collections import deque

from android_utils import run_on_ui_thread
from java import jclass
from java.lang import Boolean as JBoolean
from java.lang import Double as JDouble
from java.lang import Float as JFloat
from java.lang import Integer as JInteger

from .common import profile_order, Fields, MEDIA_CONTROLLER, _log, on_ui, run_on_work, sculpt_method
from .music import local_path

MIX_OFF, MIX_CROSSFADE, MIX_AUTOMIX = 0, 1, 2
SECONDS = (3, 5, 6, 8, 10, 12, 15)  # crossfade lengths offered
SECONDS_DEFAULT = 2  # 6 s
SKIP_SECONDS = (0.0, 0.5, 1.0, 2.0)  # the fade when the listener switches songs
SKIP_DEFAULT = 0
PAUSE_SECONDS = (0.0, 0.3, 0.5, 1.0, 2.0, 3.0)  # the fade on pause and play; 0.3 s is the client's own
CLIENT_FADE_MS = 300
FOCUS_LOSS, FOCUS_LOSS_TRANSIENT = -1, -2  # AudioManager.AUDIOFOCUS_LOSS*
FOCUS_FADE_MS = 500  # another app or a call took the sound: the fade is heard over it, so it is short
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
# the song passport (P-119): skipping a quiet intro and outro, the fade's shape, the two songs' loudness
SKIP_NEVER, SKIP_NICE, SKIP_BOLD = 0, 1, 2
SKIP_LIMIT = {SKIP_NICE: 16.0, SKIP_BOLD: 30.0}  # the longest quiet end (nice: skipped whole) / cut (bold)
CURVE_SMOOTH, CURVE_S, CURVE_CUT = 0, 1, 2  # sculpt.Crossfade.CURVE_*
LEVEL_DB = 6.0  # the loudness of the two songs is leveled by this much at most
SWITCH_AT = 0.30  # how far into the fade the switch is posted (BroNik: 30-40 %); it lands ~0.3 s later, at 35-40 %
MID_SWITCH_MIN = 3.0  # seconds: a shorter fade switches the song at its start, as before
REPORTS = 20  # transitions kept for the report
DRIFT = 2.5  # seconds the old song may be off its expected place at the switch (a seek): then no switch in the middle
HIGH = 0.6  # energy (0..1) from which a part of a song counts as driving: most songs' main part is 0.6-0.75
CODE = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")}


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

    def trust(self, profile):
        """A window's beat that agrees with the whole song's tempo (the passport) is sure enough at a lower
        confidence: most of the song says the same."""
        if self.reliable or profile is None or self.bpm <= 0 or not 60 <= self.bpm <= 180:
            return
        if profile.agree < 0.6 or profile.conf < 0.25 or self.confidence < 0.25:
            return
        folded = self.bpm
        while folded < 80:
            folded *= 2
        while folded >= 160:
            folded /= 2
        self.reliable = abs(folded / profile.bpm - 1) <= 0.03


class Profile:
    """What the song passport knows about a whole song: its loudness, where its main part is, its energy by second."""

    def __init__(self, passport):
        self.loud = float(passport.get("loud", -14.0))
        self.bpm = float(passport.get("bpm", 0.0)) or 120.0
        self.conf = float(passport.get("conf", 0.0))
        self.agree = float(passport.get("agree", 0.0))
        self.first = float(passport.get("first", 0.0))
        self.last = float(passport.get("last", passport.get("dur", 0.0)))
        self.body = float(passport.get("body", self.first))
        self.outro_at = float(passport.get("outro_at", self.last))
        self.loudness = [CODE.get(c, 0) for c in passport.get("curve", "")]  # 63: the loudest second, 1 dB a step
        self.drive = [CODE.get(c, 0) for c in passport.get("flux", "")]  # 63: the song's strongest onsets
        self.intro = passport.get("intro")
        self.outro = passport.get("outro")
        self._by_second = None

    def energy(self, start, end):
        """0..1: how loud and driving the song is from start to end (seconds), half each."""
        a, b = max(0, int(start)), min(len(self.loudness), int(math.ceil(end)))
        if b <= a:
            return 0.0
        loud = sum(min(1.0, max(0.0, (v - 51) / 12.0)) for v in self.loudness[a:b]) / (b - a)
        # a song's onsets by second sit near a third of its strongest frames in its main part (16-21 of 63)
        drive = sum(min(1.0, v / 32.0) for v in self.drive[a:b]) / (b - a)
        return 0.5 * loud + 0.5 * drive

    def _at(self, seconds):
        """The energy at a moment, between the seconds' middles."""
        if self._by_second is None:
            self._by_second = [self.energy(s, s + 1) for s in range(len(self.loudness))]
        x = seconds - 0.5
        a = int(math.floor(x))
        if a < 0 or a + 1 >= len(self._by_second):
            return self._by_second[min(max(a, 0), len(self._by_second) - 1)] if self._by_second else 0.0
        return self._by_second[a] + (self._by_second[a + 1] - self._by_second[a]) * (x - a)

    def change(self, seconds):
        """How much the song changes at this moment: its energy a second after against a second before."""
        return abs(self._at(seconds + 1.0) - self._at(seconds - 1.0))

    def phrase(self, phase, period, until):
        """Which beat after phase (0..15) starts the song's 16-beat phrases, from where its energy changes over the
        last 90 s before until; None when no beat stands out. The energy is by second: a beat either way may be off."""
        if period <= 0:
            return None
        step = 16 * period
        scores = []
        for shift in range(16):
            first = phase + shift * period
            k = math.ceil((until - 90.0 - first) / step)
            total, count = 0.0, 0
            while first + k * step <= until - 2:
                at = first + k * step
                if at >= 2:
                    total += self.change(at)
                    count += 1
                k += 1
            scores.append((total / count if count else 0.0, shift))
        middle = sorted(score for score, _ in scores)[8]
        best, shift = max(scores)
        if best < 0.06 or best < middle * 1.5:
            return None
        return shift


class Plan:
    def __init__(self, start, incoming_start, duration, rate, matched, reason, assisted):
        self.start, self.incoming_start, self.duration, self.rate = start, incoming_start, duration, rate
        self.matched, self.reason, self.assisted = matched, reason, assisted
        self.key = None
        # from the song passports
        self.curve, self.out_gain, self.in_gain, self.swap = CURVE_SMOOTH, 1.0, 1.0, False
        self.phrase, self.cut_out, self.cut_in, self.kind = False, 0.0, 0.0, None


def _skip(out_len, in_len, end, starts, out_profile, in_profile, skip):
    """Where the old song is gone and where the new one starts, with a quiet outro and intro left out as the listener
    chose: never; where it sounds right (a quiet end of at most SKIP_LIMIT seconds, skipped whole); boldly (up to
    SKIP_LIMIT seconds of it). A couple of seconds of each stays inside the fade. Seconds."""
    if skip == SKIP_NEVER:
        return end, starts
    limit = SKIP_LIMIT.get(skip, 0.0)
    if out_profile is not None:
        tail = end - out_profile.outro_at
        if tail > 4.0 and (skip == SKIP_BOLD or tail <= limit):
            end = max(end - min(tail - 2.0, SKIP_LIMIT[SKIP_BOLD]), out_len * 0.5)
    if in_profile is not None:
        lead = in_profile.body - starts
        if lead > 5.0 and (skip == SKIP_BOLD or lead <= limit):
            starts = min(starts + min(lead - 4.0, SKIP_LIMIT[SKIP_BOLD]), in_len * 0.3)
    return end, starts


def _shape(plan, out_profile, in_profile, effect_auto):
    """The fade's shape from the energy where the old song leaves and the new one comes, and the loudness leveled:
    both driving and on the beat: an S with the bass swapped mid-way; both driving, no shared beat: an S as well
    (a quick cut there sounded like a skip, BroNik 2026-12-16);
    the new one driving after a calm end: an S; else the smooth equal-power fade."""
    if out_profile is None or in_profile is None:
        return
    leaving = out_profile.energy(plan.start - 4.0, plan.start + plan.duration * 0.5)
    coming = in_profile.energy(plan.incoming_start, plan.incoming_start + 8.0)
    if leaving >= HIGH and coming >= HIGH:
        plan.kind = "drive"
        plan.curve = CURVE_S
        plan.swap = plan.matched and effect_auto
    elif coming >= HIGH:
        plan.kind = "lift"
        plan.curve = CURVE_S
    else:
        plan.kind = "calm" if leaving < HIGH else "settle"
    difference = max(-LEVEL_DB, min(LEVEL_DB, in_profile.loud - out_profile.loud))
    if difference > 0.5:
        plan.in_gain = 10 ** (-difference / 20.0)
    elif difference < -0.5:
        plan.out_gain = 10 ** (difference / 20.0)


def mix_plan(out_len, in_len, outro, intro, crossfade, max_change, manual=0, out_profile=None, in_profile=None,
             skip=SKIP_NEVER, effect_auto=True, style=None):
    """After Mornye's AutoMixPlan.create: on the beat when both songs have a sure one of near tempo and the next
    song starts soon; else a crossfade. Its length: manual seconds when the listener chose them (whole beats on the
    beat); else 8 beats on the beat, or the old song's own fade-out (4-10 s), or crossfade seconds.
    Both end where the old song goes quiet, and the next one starts where its sound does. Seconds.
    With the song passports (profiles): a quiet outro and intro may be left out (skip), a fade on the beat starts on
    the old song's phrase, its length and shape follow the songs' energy, and their loudness is leveled.
    style (vibes.MixStyle): a mode's own length, shape and bass swap over the songs' choice."""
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
    starts = intro.first_sound if intro is not None and intro.first_sound > 0.3 else 0.0
    plain_end, plain_starts = end, starts
    end, starts = _skip(out_len, in_len, end, starts, out_profile, in_profile, skip)
    if out_profile is not None and in_profile is not None and not manual and end == plain_end:
        # no fade-out of its own to follow: a calm meeting gets a longer fade
        meeting = min(out_profile.energy(end - fade - 4.0, end), in_profile.energy(starts, starts + 8.0))
        if meeting < HIGH * 0.6:
            fade = max(fade, 8.0)
    if style is not None and not manual:
        fade = max(fade, style.shortest or 0.0)
        fade = min(fade, style.longest or fade)
    fade = min(max(fade, 3.0), maximum)
    plan = Plan(end - fade, starts, fade, 1.0, False, None, False)
    plan.cut_out, plan.cut_in = plain_end - end, starts - plain_starts
    if outro is None or intro is None:
        plan.reason = "no analysis"
    elif not outro.reliable or not intro.reliable:
        plan.reason = "no sure beat"
    else:
        rate = min((outro.bpm / (intro.bpm * factor) for factor in (0.5, 1.0, 2.0)), key=lambda c: abs(c - 1))
        first_beat = intro.beat_at_or_after(max(intro.first_sound, starts))
        if abs(rate - 1) > max_change:
            plan.reason = "tempo too far"
        elif first_beat - starts > min(12.0, in_len * 0.1):
            plan.reason = "long intro"
        else:
            if manual:
                beats = max(round(manual / outro.period), math.ceil(3.0 / outro.period), 4)
                fade = min(beats * outro.period, maximum)
            elif style is not None and style.beats:
                longest = style.longest or 12.0
                beats = style.beats if style.beats * outro.period <= longest else 8  # a slow song: half a phrase
                while style.shortest and beats * outro.period < style.shortest and 2 * beats * outro.period <= longest:
                    beats *= 2  # a fast song: whole phrases until the mode's shortest fade
                fade = min(max(beats * outro.period, 3.0), min(longest, maximum))
            elif out_profile is not None and in_profile is not None:
                leaving = out_profile.energy(end - 16 * outro.period, end)
                coming = in_profile.energy(first_beat, first_beat + 8.0)
                # calm songs meet over a whole phrase, unless it is slow: 12 s of two songs felt too long
                beats = 16 if leaving < HIGH and coming < HIGH and 16 * outro.period <= 10.0 else 8
                fade = min(max(beats * outro.period, 3.0), min(10.0 if beats == 16 else 8.0, maximum))
            else:
                fade = min(max(8 * outro.period, 3.0), min(8.0, maximum))
            phase = outro.offset + outro.phase
            begin = phase + math.floor((end - fade - phase) / outro.period) * outro.period
            on_phrase = False
            if out_profile is not None:
                shift = out_profile.phrase(phase, outro.period, end)
                if shift is not None:
                    # the latest half phrase (8 beats) the fade fits after, if it is at most 8 beats earlier
                    step = 8 * outro.period
                    first = phase + shift * outro.period
                    aligned = first + math.floor((end - fade - first) / step) * step
                    if begin - aligned <= step + 0.01 and aligned > out_len * 0.5:
                        begin, on_phrase = aligned, True
            plan = Plan(begin, first_beat, fade, rate, True, None, False)
            plan.cut_out, plan.cut_in, plan.phrase = plain_end - end, starts - plain_starts, on_phrase
    if not plan.matched and outro is not None and intro is not None:
        plan.assisted = (60 <= outro.bpm <= 180 and 60 <= intro.bpm <= 180
                         and outro.confidence >= 0.25 and intro.confidence >= 0.25)
    _shape(plan, out_profile, in_profile, effect_auto)
    if style is not None:
        if style.curve is not None:
            plan.curve = style.curve
        if style.swap is not None:
            plan.swap = bool(style.swap and plan.matched)
        if not style.effects:
            plan.assisted = False
    if plan.curve == CURVE_CUT and not manual:
        plan.duration = min(plan.duration, 4.0)  # a quick cut: the switch is in its middle
        plan.start = end - plan.duration
    return plan


def _name(message):
    """Author - title of a song, for the report."""
    try:
        return "%s - %s" % (message.getMusicAuthor(), message.getMusicTitle())
    except Exception:
        return "?"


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
        forward = config.playOrderReversed != profile_order(controller)
        direction = -1 if config.shuffleMusic or not forward else 1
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


class _Lead:
    """A crossfade whose next song plays on the lead player until the switch (SWITCH_AT of the fade)."""

    def __init__(self, old, following, plan, ms, old_at, token):
        self.old = _identity(old)
        self.key = _identity(following)
        self.following = following
        self.plan = plan
        self.ms = ms
        self.old_at = old_at  # ms in the old song where the fade started
        self.started = time.monotonic()
        self.token = token

    def elapsed_ms(self):
        return int((time.monotonic() - self.started) * 1000)


class _Landing:
    """What lyrics_next.mix_starting reads of a plan at the switch: where the new song is now, and its speed."""

    def __init__(self, incoming_start, rate):
        self.incoming_start = incoming_start
        self.rate = rate


class Transitions:
    def __init__(self, plugin):
        self.plugin = plugin
        self.token = 0
        self.stopped = False  # the plugin is going: nothing starts any more
        self.mixing = 0  # ms of the fade the next playMessage gets (a planned crossfade)
        self.detached = 0  # ms: a player was taken from MediaController, waiting for the new song
        self.plan = None  # AutoMix plan for (this song, the next one); Plan.key says which
        self.plan_asked = None  # the pair whose analysis was started
        self.mix_plan = None  # the plan of the crossfade starting now
        self.detached_plan = None
        self.lead = None  # _Lead until its switch
        self.detached_lead = None
        self.analysis = {}  # (path, "outro"/"intro") -> sculpt.AutoMix text
        self.launch_fields = None  # LaunchActivity's, found once
        self.pausing = False  # inside pauseMessage
        self.heard = 1.0  # the volume as it began
        self.focus_lost_at = 0.0  # when another app or a call last took the sound
        self.shown_before = None  # LaunchActivity.isResumed as it was, inside a pauseMessage
        self.reports = deque(maxlen=REPORTS)  # the last transitions, each a list of lines (developer mode report)

    # -- the transitions report (developer mode: Sound -> "Copy the transitions report")

    def _say(self, text):
        """To the log, and to the report: a plan or a start that is not the current record's opens a new one."""
        _log(text)
        try:
            starts = " into the next song" in text or "player switches at" in text
            record = self.reports[-1] if self.reports else None
            if (text.startswith("automix: plan") or record is None
                    or (starts and any(" into the next song" in l or "player switches at" in l for l in record[1:]))):
                record = [time.strftime("%H:%M:%S")]
                self.reports.append(record)
            if len(record) < 24:
                record.append(text)
        except Exception:
            pass

    def report_text(self):
        from .common import VERSION
        lines = ["Succubus %s, transitions report: mix mode %d, AutoMix mode %d, skip %d" % (
            VERSION, self.mode(), self.vibe(), self.intro_skip())]
        for record in self.reports:
            lines.append("")
            lines.append("== " + record[0])
            lines.extend(record[1:])
        if not self.reports:
            lines.append("(no transitions yet)")
        return "\n".join(lines)

    # -- settings

    def vibe(self):
        """The AutoMix mode (vibes.AUTO ... vibes.OWN)."""
        from .vibes import mix_mode
        return mix_mode(self.plugin)

    def style(self):
        """The AutoMix mode's vibes.MixStyle, or None: the listener's own settings (Own)."""
        from .vibes import mix_style
        return mix_style(self.vibe())

    def mode(self):
        return int(self.plugin.get_setting("mix_mode", MIX_OFF))

    def seconds(self):
        index = int(self.plugin.get_setting("mix_seconds", SECONDS_DEFAULT))
        return SECONDS[max(0, min(len(SECONDS) - 1, index))]

    def effect(self):
        if self.style() is not None:
            return EFFECT_AUTO  # a mode: nothing but the bass, and only where the mode lets it (plan.assisted)
        return int(self.plugin.get_setting("automix_effect", EFFECT_AUTO))

    def automix_seconds(self):
        """The listener's own AutoMix length, or 0: chosen by the songs."""
        if self.style() is not None or int(self.plugin.get_setting("automix_length", LENGTH_AUTO)) != LENGTH_OWN:
            return 0
        return max(LENGTH_SECONDS[0], min(LENGTH_SECONDS[-1], int(self.plugin.get_setting("automix_own", OWN_DEFAULT))))

    def strictness(self):
        style = self.style()
        if style is not None and style.strictness is not None:
            index = style.strictness
        else:
            index = int(self.plugin.get_setting("automix_strict", 0))
        return STRICTNESS[max(0, min(len(STRICTNESS) - 1, index))]

    def intro_skip(self):
        """AutoMix: SKIP_NEVER, SKIP_NICE or SKIP_BOLD."""
        return max(SKIP_NEVER, min(SKIP_BOLD, int(self.plugin.get_setting("automix_skip", SKIP_NEVER))))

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

    def on_screen(self):
        """Whether Telegram is on the screen: LaunchActivity.isResumed. By reflection, as jclass(...).isResumed is Android's
        own method Activity.isResumed(), which is always true as a value (P-228)."""
        if self.launch_fields is None:
            self.launch_fields = Fields("org.telegram.ui.LaunchActivity")
        return bool(self.launch_fields.get(None, "isResumed"))

    def drive(self, animator, ms, start=-1.0):
        """The client's volume animator goes to its end in ms by a timer, so with Telegram off the screen too, where no
        frame moves it. It used to stand still there: a song played from the headphones stayed at the silence its
        fade-in began with (BroNik 2026-12-23, P-228, P-231)."""
        method = sculpt_method("sculpt.VolumeFade", "run")
        if method is None:
            animator.end()  # no fade is better than a song that is not heard
            return
        method.invoke(None, animator, JInteger(int(ms)), JFloat(float(start)))

    def before_pause(self):
        """Before pauseMessage: the client fades only with Telegram on the screen (LaunchActivity.isResumed). For this one
        call the flag says whether to fade: outside too, but never when the headphones were pulled out."""
        unplugged = sculpt_method("sculpt.VolumeFade", "unplugged")
        self.heard = self.plugin.media_fields.float(_controller(), "audioVolume")
        fade = unplugged is not None and self.pause_seconds() > 0 and not unplugged.invoke(None)
        self.pausing = True
        shown = self.on_screen()
        if fade != shown:
            self.launch_fields.set(None, "isResumed", JBoolean(fade))
            self.shown_before = shown

    def focus_changed(self, change):
        """MediaController.onAudioFocusChange: below zero the sound is taken away."""
        if change in (FOCUS_LOSS, FOCUS_LOSS_TRANSIENT):
            self.focus_lost_at = time.monotonic()

    def after_pause(self):
        """Right after pauseMessage, whatever came of it: the client's flag as it was."""
        self.pausing = False
        shown, self.shown_before = self.shown_before, None
        if shown is not None:
            self.launch_fields.set(None, "isResumed", JBoolean(shown))

    def before_resume(self):
        """Before resumeAudio: a pause without the fade (the player bringing a song back) left the volume up, and the
        client fades in from where it is. The song fades in from silence then too."""
        if self.pause_seconds() <= 0:
            return
        controller = _controller()
        playing = controller.getPlayingMessageObject()
        if playing is None or not playing.isMusic() or not controller.isMessagePaused():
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
        """After pauseMessage / resumeAudio: the animator they just started (not `before`) gets the chosen length."""
        animator = self.volume_animator()
        if animator is None or (before is not None and animator.equals(before)) or not animator.isStarted():
            return
        ms = int(self.pause_seconds() * 1000)
        if pausing and ms > 0:
            if time.monotonic() - self.focus_lost_at < 0.5:  # the client pauses in a posted task right after
                ms = min(ms, FOCUS_FADE_MS)
            playing = _controller().getPlayingMessageObject()
            if playing is not None:
                left = int(playing.getDuration() * (1.0 - float(playing.audioProgress)) * 1000) - 300
                ms = max(0, min(ms, left))  # the pause lands before the song ends by itself
        self.drive(animator, ms, self.heard if pausing else -1.0)

    def new_song_fade(self):
        """After playMessage: the client fades every new song in with the same animator, in CLIENT_FADE_MS."""
        animator = self.volume_animator()
        if animator is not None and animator.isStarted():
            self.drive(animator, CLIENT_FADE_MS)

    @staticmethod
    def _method(name):
        method = sculpt_method("sculpt.Crossfade", name)
        if method is None:
            raise RuntimeError("sculpt.Crossfade.%s is missing" % name)
        return method

    # -- the playMessage hook

    def before_play(self, message):
        """Before MediaController.playMessage: a song that is heard now and is replaced by another fades out."""
        if self.stopped or self.detached:
            return  # the plugin is going, or the inner overload of the same call
        lead = self.lead
        if lead is not None:
            self.lead = None
            if message is not None and _identity(message) == lead.key:
                self._switch_detach(lead)
                return
            # another song: Crossfade.attachPlan drops the lead (or the next step does, if nothing is detached)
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
            self._say("crossfade: detach: %s" % result)

    def _switch_detach(self, lead):
        """The switch in the middle: the old player is taken out as for any crossfade; after_play hands over."""
        controller = _controller()
        result = str(self._method("detach").invoke(None, controller))
        if result == "ok":
            self.detached = max(300, self.mixing or lead.ms - lead.elapsed_ms())
            self.detached_lead = lead
        else:
            self._say("crossfade: detach for the switch: %s" % result)
            self._drop_lead()

    @staticmethod
    def _leading():
        method = sculpt_method("sculpt.Crossfade", "leading")
        return method is not None and bool(method.invoke(None))

    def _drop_lead(self):
        self.lead = None
        method = sculpt_method("sculpt.Crossfade", "dropLead")
        if method is not None:
            method.invoke(None)

    def after_play(self):
        self.new_song_fade()
        if not self.detached:
            return
        ms = self.detached
        plan = self.detached_plan
        lead = self.detached_lead
        self.detached = 0
        self.detached_plan = None
        self.detached_lead = None
        if lead is not None:
            result = str(self._method("handOver").invoke(None, _controller(), JInteger(ms)))
            if result != "ok":
                self._say("crossfade: switch in the middle: %s" % result)
            return
        if plan is None:
            result = str(self._method("attach").invoke(None, _controller(), JInteger(ms)))
        else:
            args = [_controller(), JInteger(ms), JInteger(int(plan.start * 1000) if plan.matched else -1),
                    JInteger(int(plan.incoming_start * 1000)), JFloat(float(plan.rate)),
                    JInteger(JAVA_EFFECT.get(self.effect(), 0)),
                    JBoolean(bool(plan.assisted and self.effect() == EFFECT_AUTO))]
            method = sculpt_method("sculpt.Crossfade", "attachPlan")
            if method is not None:
                result = str(method.invoke(None, *(args + [JInteger(plan.curve), JFloat(float(plan.out_gain)),
                                                           JFloat(float(plan.in_gain)), JBoolean(bool(plan.swap))])))
            else:
                result = str(self._method("attachMix").invoke(None, *args))
        if not result.startswith("ok"):
            self._say("crossfade: attach: %s" % result)

    def silence(self, player):
        """Before VideoPlayer.play(): the song that fades in starts at silence, not at the player's full volume."""
        method = sculpt_method("sculpt.Crossfade", "silence")
        if method is not None:
            method.invoke(None, player)

    def holds_volume(self):
        """MediaController.setPlayerVolume must not run now: the fade-in sets the new song's volume, or a pause begins (the
        client puts the volume to full first, a jump in the middle of a fade or of the sleep timer's last minute)."""
        if self.pausing:
            return True
        method = sculpt_method("sculpt.Crossfade", "holds")
        return method is not None and bool(method.invoke(None))

    # -- the planned crossfade

    def song_started(self):
        """After every playMessage (a new song, a resume): the check for this song's crossfade is posted again."""
        self.token += 1
        if self.stopped or self.mode() == MIX_OFF:
            return
        self._post(self.token, 800)

    def stop(self):
        """The plugin goes. The client's players answer only on the UI thread, and an update unloads the plugin on another
        one: a player let go there forgot its song without stopping it, and the song played on to its end with nobody
        to stop it (BroNik 2026-12-25, P-261)."""
        self.stopped = True
        on_ui(self._stop_now)

    def _stop_now(self):
        self.token += 1
        self.lead = None
        method = sculpt_method("sculpt.Crossfade", "stopAll")
        if method is not None:
            try:
                method.invoke(None)
            except Exception as e:
                self._say("crossfade stop: %s" % e)

    def _post(self, token, delay_ms):
        run_on_ui_thread(lambda: self._check(token), int(max(30, delay_ms)))

    def _check(self, token):
        if self.stopped or token != self.token or self.mode() == MIX_OFF:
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
        if self.lead is not None and self.lead.old == _identity(message) and self._leading():
            return  # the fade is on, the next song leads: a plan that came late must not start it again
        if not self._can_mix(controller, message):
            return
        if plan is not None and wait < -0.5:
            plan = None  # a seek went past the planned beat: a plain crossfade from here
        if self._start_lead(controller, message, plan, int(min(remaining, fade) * 1000), int(position * 1000), token):
            return
        self.mixing = int(min(remaining, fade) * 1000)
        self.mix_plan = plan
        if plan is not None:
            self._say("automix: %s, %.1f s into the next song, speed %.3f%s" % (
                "on the beat" if plan.matched else "crossfade", self.mixing / 1000.0, plan.rate,
                ", " + plan.reason if plan.reason else ""))
        else:
            self._say("crossfade: %.1f s into the next song" % (self.mixing / 1000.0))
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

    # -- the switch in the middle (P-84)

    def _start_lead(self, controller, message, plan, ms, old_at, token):
        """The fade starts with the next song on the lead player; the switch is posted for SWITCH_AT of it. False: the
        song switches now, the old way (a short fade, no file, no lead player in this DEX)."""
        if ms < MID_SWITCH_MIN * 1000:
            return False
        following = next_song(self.plugin, controller, message)
        path = _file(following) if following is not None else None
        method = sculpt_method("sculpt.Crossfade", "lead")
        if path is None or method is None:
            return False
        if plan is not None:
            effect = self.effect()
            args = [JInteger(int(plan.start * 1000) if plan.matched else -1), JInteger(int(plan.incoming_start * 1000)),
                    JFloat(float(plan.rate)), JInteger(JAVA_EFFECT.get(effect, 0)),
                    JBoolean(bool(plan.assisted and effect == EFFECT_AUTO)), JInteger(plan.curve),
                    JFloat(float(plan.out_gain)), JFloat(float(plan.in_gain)), JBoolean(bool(plan.swap))]
        else:
            args = [JInteger(-1), JInteger(0), JFloat(1.0), JInteger(0), JBoolean(False), JInteger(CURVE_SMOOTH),
                    JFloat(1.0), JFloat(1.0), JBoolean(False)]
        result = str(method.invoke(None, controller, path, JInteger(ms), *args))
        if result != "ok":
            self._say("crossfade: lead player: %s" % result)
            return False
        lead = self.lead = _Lead(message, following, plan, ms, old_at, token)
        if plan is not None:
            self._say("automix: %s, %.1f s, speed %.3f%s; the player switches at %d%%" % (
                "on the beat" if plan.matched else "crossfade", ms / 1000.0, plan.rate,
                ", " + plan.reason if plan.reason else "", SWITCH_AT * 100))
        else:
            self._say("crossfade: %.1f s; the player switches at %d%%" % (ms / 1000.0, SWITCH_AT * 100))
        run_on_ui_thread(lambda: self._switch(lead), int(ms * SWITCH_AT))
        return True

    def _switch(self, lead):
        """Half-way through the fade: the client moves on to the next song, which the lead player already plays."""
        if self.stopped or self.lead is not lead:
            return  # another song was chosen, or the plugin stopped
        try:
            leading = sculpt_method("sculpt.Crossfade", "leading")
            if leading is None or not bool(leading.invoke(None)):
                self.lead = None  # Java dropped it: a pause, or the client switched songs itself
                return
            controller = _controller()
            message = controller.getPlayingMessageObject()
            player = self.plugin.media_fields.get(controller, "audioPlayer")
            if message is None or player is None or _identity(message) != lead.old:
                self._drop_lead()
                return
            elapsed = lead.elapsed_ms()
            old_at = int(player.getCurrentPosition())
            if abs(old_at - (lead.old_at + elapsed)) > DRIFT * 1000:
                self._say("crossfade: the song was moved during the fade: no switch in the middle")
                self._drop_lead()
                self.token += 1
                self._post(self.token, 30)  # the checks start over from where the song is now
                return
            left = max(300, lead.ms - elapsed)
            lyrics_next = getattr(self.plugin, "lyrics_next", None)
            if lyrics_next is not None:
                try:
                    at = sculpt_method("sculpt.Crossfade", "leadPosition").invoke(None)
                    rate = float(lead.plan.rate) if lead.plan is not None else 1.0
                    lyrics_next.mix_starting(message, lead.following, _Landing(max(0, int(at)) / 1000.0, rate), left,
                                             old_at)
                except Exception as e:
                    _log("lyrics mix: %s" % e)
            self.mixing = left
            self.mix_plan = lead.plan
            try:
                controller.playNextMessage()
            finally:
                self.mixing = 0
                self.mix_plan = None
        except Exception as e:
            self.plugin.report("crossfade switch", e)
            try:
                self._drop_lead()
            except Exception:
                pass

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
        skip = self.intro_skip()
        effect_auto = self.effect() == EFFECT_AUTO
        style = self.style()
        token = self.token
        passports = getattr(self.plugin, "passports", None)
        songs = "%s -> %s" % (_name(message), _name(following))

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

        def profile(path):
            passport = passports.get(path) if passports is not None else None
            return Profile(passport) if passport is not None else None

        def work():
            try:
                out_profile, in_profile = profile(here), profile(there)
                # the passport has both windows already; the files are decoded only for a song without one
                if out_profile is not None and out_profile.outro:
                    outro = Grid(out_profile.outro, sure)
                else:
                    outro = analyze(here, "outro", max(0.0, duration - WINDOW - OUTRO_EARLY), WINDOW + OUTRO_EARLY)
                if in_profile is not None and in_profile.intro:
                    intro = Grid(in_profile.intro, sure)
                else:
                    intro = analyze(there, "intro", 0.0, WINDOW)
                for grid, known in ((outro, out_profile), (intro, in_profile)):
                    if grid is not None:
                        grid.trust(known)
                plan = mix_plan(duration, in_len, outro, intro, crossfade, max_change, manual, out_profile,
                                in_profile, skip, effect_auto, style)
            except Exception as e:
                self._say("automix: analysis failed: %s" % e)
                return
            if plan is None:
                return
            plan.key = key
            self._say("automix: plan %s at %.1f of %.1f s, %.1f s long, next from %.2f s; bpm %.1f / %.1f, sure %.2f / %.2f, "
                 "speed %.3f, quiet from %.1f s%s" % (
                     "on the beat" if plan.matched else "crossfade", plan.start, duration, plan.duration,
                     plan.incoming_start, outro.bpm if outro else 0, intro.bpm if intro else 0,
                     outro.confidence if outro else 0, intro.confidence if intro else 0, plan.rate,
                     outro.last_sound if outro else duration, ", " + plan.reason if plan.reason else ""))
            self._say("automix: mode %d; passports %s / %s; %s, curve %d, gain %.2f / %.2f, bass swap %s, on the phrase %s, "
                 "skipped %.1f s of the end and %.1f s of the start" % (
                     self.vibe(), "yes" if out_profile else "no", "yes" if in_profile else "no", plan.kind, plan.curve,
                     plan.out_gain, plan.in_gain, plan.swap, plan.phrase, plan.cut_out, plan.cut_in))
            self._say("automix: songs " + songs)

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
