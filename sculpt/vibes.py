# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Modes (P-121): one choice that sets both how AutoMix joins songs and which songs the endless playlist picks.

Own: the settings as chosen on the Sound screen, nothing changed. Calm: long soft transitions without effects, known
and calmer songs. Party: short transitions on the beat with the bass swapped, songs of the same tempo, the energy never
drops. Discovery: the usual AutoMix, songs heard rarely or never and related authors. Focus: very soft transitions at
an even loudness, an even tempo and energy, no new songs.

A mode other than Own always mixes with AutoMix; the skipping of intros and outros stays the listener's own choice.
Switched on the Sound screen and by a long press on the player's endless button."""

from .i18n import tr

SETTING_KEY = "vibe"
OWN, CALM, PARTY, DISCOVERY, FOCUS = 0, 1, 2, 3, 4
ORDER = (OWN, CALM, PARTY, DISCOVERY, FOCUS)


def names():
    return {OWN: tr("Свой"), CALM: tr("Спокойный"), PARTY: tr("Вечеринка"), DISCOVERY: tr("Открытия"),
            FOCUS: tr("Фокус")}


def descriptions():
    return {
        OWN: tr("Переходы и подбор — как выбрано ниже."),
        CALM: tr("Длинные мягкие переходы без эффектов. Знакомые и спокойные песни."),
        PARTY: tr("Короткие переходы по такту со сменой баса. Тот же темп, энергия не падает."),
        DISCOVERY: tr("Обычный AutoMix. Песни, которые ты редко или вообще не слушал, и похожие авторы."),
        FOCUS: tr("Очень мягкие переходы, ровная громкость. Ровный темп, без новых песен."),
    }


def current(plugin):
    try:
        value = int(plugin.get_setting(SETTING_KEY, OWN))
    except (TypeError, ValueError):
        return OWN
    return value if value in ORDER else OWN


class MixStyle:
    """How a mode shapes AutoMix's plan (transitions.mix_plan); None fields leave the songs' own choice."""

    def __init__(self, beats=None, longest=None, shortest=None, curve=None, swap=None, effects=True,
                 strictness=None):
        self.beats = beats  # on the beat: always this many beats
        self.longest = longest  # seconds, the longest fade
        self.shortest = shortest  # seconds, the shortest fade
        self.curve = curve  # transitions.CURVE_*: always this shape
        self.swap = swap  # True: the bass swaps whenever the beats match; False: never
        self.effects = effects  # False: nothing done to the old song's sound
        self.strictness = strictness  # index into transitions.STRICTNESS, or None for the listener's


def mix_style(mode):
    from .transitions import CURVE_S, CURVE_SMOOTH
    if mode == CALM:
        return MixStyle(beats=16, longest=16.0, shortest=10.0, curve=CURVE_SMOOTH, swap=False, effects=False,
                        strictness=0)
    if mode == PARTY:
        return MixStyle(beats=16, longest=8.0, curve=CURVE_S, swap=True, strictness=1)
    if mode == FOCUS:
        return MixStyle(beats=16, longest=16.0, shortest=12.0, curve=CURVE_SMOOTH, swap=False, effects=False,
                        strictness=0)
    if mode == DISCOVERY:
        return MixStyle(strictness=0)
    return None


class Taste:
    """How a mode weighs the endless playlist's picks (endless.Endless.pick)."""

    def __init__(self, randomness=1.2, tempo=1.0, energy=0.8, related=0.8, favorite=0.7, author_plays=0.35,
                 never_heard=0.0, rarely_heard=0.0, heard_often=0.0, calm=0.0, no_drop=0.0):
        self.randomness = randomness
        self.tempo = tempo  # the tempo match of analysed songs
        self.energy = energy  # the energy match of analysed songs
        self.related = related  # an author heard together with the seeds' ones
        self.favorite = favorite
        self.author_plays = author_plays  # the authors heard most
        self.never_heard = never_heard  # a song never heard
        self.rarely_heard = rarely_heard  # heard once or twice
        self.heard_often = heard_often  # times log(plays): heard many times
        self.calm = calm  # the lower the song's energy, the better
        self.no_drop = no_drop  # a song calmer than the one playing sinks


def taste(mode):
    if mode == CALM:
        return Taste(energy=1.0, never_heard=-0.6, heard_often=0.15, calm=0.8)
    if mode == PARTY:
        return Taste(tempo=1.8, energy=1.0, no_drop=2.0)
    if mode == DISCOVERY:
        return Taste(randomness=1.6, related=1.3, favorite=0.2, author_plays=0.1, never_heard=1.0, rarely_heard=0.5,
                     heard_often=-0.2)
    if mode == FOCUS:
        return Taste(randomness=0.6, tempo=1.5, energy=1.4, never_heard=-1.0)
    return Taste()


def open_sheet(player, done=None):
    """The modes as a sheet over the player; a pick is kept at once."""
    from .sheets import pick
    plugin = player.plugin
    labels, texts = names(), descriptions()
    options = [(labels[m], texts[m]) for m in ORDER]

    def chosen(index):
        set_mode(plugin, ORDER[index])
        if done is not None:
            done()

    return pick(player.context, tr("Режим"), options, ORDER.index(current(plugin)), chosen, owner=player,
                text=tr("Как сводить песни и что подбирать в бесконечный плейлист."))


def set_mode(plugin, mode):
    plugin.set_setting(SETTING_KEY, int(mode))
    transitions = getattr(plugin, "transitions", None)
    if transitions is not None:
        transitions.plan = None  # the next transition is planned again in the new mode
        transitions.plan_asked = None
        transitions.song_started()
