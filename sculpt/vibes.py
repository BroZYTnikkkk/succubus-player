# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Modes (P-121, split in P-124): AutoMix and the endless playlist each have their own.

AutoMix (how two songs meet; only when the transition is AutoMix): Auto lets the songs choose (their passports: length,
shape, bass), Calm is long and soft without effects, Party short on the beat with the bass swapped, Focus very soft at
an even loudness, Own takes the listener's length, effect and strictness.

The endless playlist (which songs join the queue's end): Auto follows where the queue came from (endless.Endless),
Similar keeps close to the last songs, Discovery brings songs heard rarely or never, Calm and Energetic keep the mood.

Until 0.93.1 one setting ("vibe") chose both; migrate() moves it once."""

from .i18n import tr

# -- AutoMix

MIX_KEY = "automix_mode"
AUTO, CALM, PARTY, FOCUS, OWN = 0, 1, 2, 3, 4
MIX_ORDER = (AUTO, CALM, PARTY, FOCUS, OWN)

# -- the endless playlist

ENDLESS_KEY = "endless_mode"
E_AUTO, E_SIMILAR, E_DISCOVERY, E_CALM, E_ENERGETIC = 0, 1, 2, 3, 4
ENDLESS_ORDER = (E_AUTO, E_SIMILAR, E_DISCOVERY, E_CALM, E_ENERGETIC)

OLD_KEY = "vibe"  # 0.93.1 betas: Own, Calm, Party, Discovery, Focus for both
MIGRATED_KEY = "modes_split"


def mix_names():
    return {AUTO: tr("Авто"), CALM: tr("Спокойный"), PARTY: tr("Вечеринка"), FOCUS: tr("Фокус"), OWN: tr("Свой")}


def mix_descriptions():
    return {
        AUTO: tr("Переход выбирают сами песни: длину, вид, смену баса."),
        CALM: tr("Длинные мягкие переходы без эффектов."),
        PARTY: tr("Короткие переходы по такту со сменой баса."),
        FOCUS: tr("Очень мягкие переходы, ровная громкость."),
        OWN: tr("Свои длина перехода, уходящая песня и строгость такта (Настройки → Звук и переходы)."),
    }


def endless_names():
    return {E_AUTO: tr("Авто"), E_SIMILAR: tr("Похожие"), E_DISCOVERY: tr("Открытия"), E_CALM: tr("Спокойные"),
            E_ENERGETIC: tr("Энергичные")}


def endless_descriptions():
    return {
        E_AUTO: tr("Продолжает то, что играет: вся медиатека — почти вперемешку, автор или микс — в ту же сторону."),
        E_SIMILAR: tr("Тот же автор и похожие, тот же жанр, близкий темп."),
        E_DISCOVERY: tr("Песни, которые ты редко или вообще не слушал, и похожие авторы."),
        E_CALM: tr("Знакомые и спокойные песни."),
        E_ENERGETIC: tr("Тот же темп, энергия не падает."),
    }


def _read(plugin, key, order, default):
    try:
        value = int(plugin.get_setting(key, default))
    except (TypeError, ValueError):
        return default
    return value if value in order else default


def mix_mode(plugin):
    return _read(plugin, MIX_KEY, MIX_ORDER, AUTO)


def endless_mode(plugin):
    return _read(plugin, ENDLESS_KEY, ENDLESS_ORDER, E_AUTO)


def migrate(plugin):
    """Once: the old common mode becomes an AutoMix mode and an endless one."""
    try:
        if plugin.get_setting(MIGRATED_KEY, False):
            return
        old = plugin.get_setting(OLD_KEY, None)
        if old is not None:
            old = int(old)
            # old numbers: 0 Own, 1 Calm, 2 Party, 3 Discovery, 4 Focus
            if old != 0:
                plugin.set_setting("mix_mode", 2)  # every old mode mixed with AutoMix (transitions.MIX_AUTOMIX)
            mix = {1: CALM, 2: PARTY, 3: AUTO, 4: FOCUS}.get(old)
            if mix is None:
                own = (int(plugin.get_setting("automix_length", 0)) != 0 or int(plugin.get_setting("automix_effect", 0))
                       or int(plugin.get_setting("automix_strict", 0)))
                mix = OWN if own else AUTO
            plugin.set_setting(MIX_KEY, mix)
            plugin.set_setting(ENDLESS_KEY, {1: E_CALM, 2: E_ENERGETIC, 3: E_DISCOVERY, 4: E_SIMILAR}.get(old, E_AUTO))
        plugin.set_setting(MIGRATED_KEY, True)
    except Exception as e:
        plugin.report("modesMigrate", e)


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
    """The AutoMix mode's style; None for Own (the listener's settings)."""
    from .transitions import CURVE_S, CURVE_SMOOTH
    if mode == CALM:
        return MixStyle(beats=16, longest=16.0, shortest=10.0, curve=CURVE_SMOOTH, swap=False, effects=False,
                        strictness=0)
    if mode == PARTY:
        return MixStyle(beats=16, longest=8.0, curve=CURVE_S, swap=True, strictness=1)
    if mode == FOCUS:
        return MixStyle(beats=16, longest=16.0, shortest=12.0, curve=CURVE_SMOOTH, swap=False, effects=False,
                        strictness=0)
    if mode == OWN:
        return None
    return MixStyle(strictness=0)  # Auto: the songs choose


class Taste:
    """How a mode weighs the endless playlist's picks (endless.Endless.pick)."""

    def __init__(self, randomness=1.2, tempo=1.0, energy=0.8, related=0.8, favorite=0.7, author_plays=0.35,
                 never_heard=0.0, rarely_heard=0.0, heard_often=-0.25, calm=0.0, no_drop=0.0, author=1.5, genre=1.0,
                 album=0.5, decade=0.4, like=1.0):
        self.randomness = randomness
        self.tempo = tempo  # the tempo match of analysed songs
        self.energy = energy  # the energy match of analysed songs
        self.related = related  # an author heard together with the seeds' ones
        self.favorite = favorite
        self.author_plays = author_plays  # the authors heard most
        self.never_heard = never_heard  # a song never heard
        self.rarely_heard = rarely_heard  # heard once or twice
        # times log(plays): a song heard many times comes less often, never not at all (one kept coming back)
        self.heard_often = heard_often
        self.calm = calm  # the lower the song's energy, the better
        self.no_drop = no_drop  # a song calmer than the one playing sinks
        self.author = author  # the same author as a seed
        self.genre = genre
        self.album = album
        self.decade = decade
        self.like = like  # how much the likeness to the seeds counts at all (Auto over the whole library: little)
        self.analysed_only = False  # calm and energetic: songs not analysed yet are left out (endless.pick)
        self.spread = 0.0  # Auto over the library: a draw (endless.pick, Gumbel noise) instead of the best scores
        self.match = None  # Auto: (track, authors, genres, decade) -> a bonus for being what the queue was made of


def taste(mode):
    if mode == E_CALM:
        want = Taste(energy=1.0, never_heard=-0.6, heard_often=0.0, calm=0.8)
        want.analysed_only = True
        return want
    if mode == E_ENERGETIC:
        want = Taste(tempo=1.8, energy=1.0, no_drop=2.0)
        want.analysed_only = True
        return want
    if mode == E_DISCOVERY:
        return Taste(randomness=1.6, related=1.3, favorite=0.2, author_plays=0.1, never_heard=1.0, rarely_heard=0.5,
                     heard_often=-0.4)
    if mode == E_SIMILAR:
        return Taste(randomness=0.8, tempo=1.4, energy=1.2, related=1.1, never_heard=-0.3)
    return Taste()


def open_mix_sheet(player, done=None):
    """The AutoMix modes as a sheet over the player; a pick is kept at once."""
    from .sheets import pick
    plugin = player.plugin
    labels, texts = mix_names(), mix_descriptions()
    options = [(labels[m], texts[m]) for m in MIX_ORDER]

    def chosen(index):
        set_mix_mode(plugin, MIX_ORDER[index])
        if done is not None:
            done()

    return pick(player.context, tr("Режим AutoMix"), options, MIX_ORDER.index(mix_mode(plugin)), chosen, owner=player,
                text=tr("Как сводить песни."))


def open_endless_sheet(player, done=None):
    """The endless playlist's modes as a sheet over the player."""
    from .sheets import pick
    plugin = player.plugin
    labels, texts = endless_names(), endless_descriptions()
    options = [(labels[m], texts[m]) for m in ENDLESS_ORDER]

    def chosen(index):
        set_endless_mode(plugin, ENDLESS_ORDER[index])
        if done is not None:
            done()

    return pick(player.context, tr("Бесконечный плейлист"), options, ENDLESS_ORDER.index(endless_mode(plugin)), chosen,
                owner=player, text=tr("Что добавлять в конец очереди, когда она кончается.") + analysed_note(plugin))


def analysed_note(plugin):
    """" Calm and energetic: counted N of M." The two take only the songs the player has listened to (passport.py)."""
    passports = getattr(plugin, "passports", None)
    if passports is None:
        return ""
    done, total = passports.counts()
    if total and done >= total:
        return ""
    return " " + tr("«Спокойные» и «Энергичные» берут только посчитанные песни: посчитано %d из %d.") % (done, total)


def set_mix_mode(plugin, mode):
    plugin.set_setting(MIX_KEY, int(mode))
    transitions = getattr(plugin, "transitions", None)
    if transitions is not None:
        transitions.plan = None  # the next transition is planned again in the new mode
        transitions.plan_asked = None
        transitions.song_started()


def set_endless_mode(plugin, mode):
    plugin.set_setting(ENDLESS_KEY, int(mode))


def auto_taste(source):
    """Auto (P-125): the endless playlist goes on the way its queue came. source: queues.QueueStore.active_source()."""
    from .music import sort_text
    kind = str(source.get("kind") or "")
    value = source.get("value")
    if kind.startswith("mix:"):
        kind = kind[4:]
    if kind in ("library", "added", "recent", "selection"):
        # the whole library: almost random, with a light likeness, and the songs heard most come less
        want = Taste(like=0.35, randomness=0.0, favorite=0.4, author_plays=0.1, heard_often=-0.35)
        want.spread = 1.0
        return want
    if kind in ("artist", "radio", "album"):
        want = Taste(author=2.2, related=1.6, album=1.0 if kind == "album" else 0.5, randomness=1.0)
        name = sort_text(str(value or ""))
        if name and kind != "album":
            # the author of the queue, and in a radio their related authors through the seeds
            want.match = lambda track, authors, genres, decade: 2.5 if name in authors else 0.0
        return want
    if kind == "genre":
        want = Taste(genre=2.2, randomness=1.1, like=0.6)
        name = sort_text(str(value or ""))
        if name:
            want.match = lambda track, authors, genres, decade: 2.5 if name in genres else 0.0
        return want
    if kind in ("decade", "year"):
        want = Taste(decade=1.8, randomness=1.1, like=0.6)
        try:
            era = int(str(value)[:4]) // 10
        except (TypeError, ValueError):
            era = None
        if era is not None:
            want.match = lambda track, authors, genres, decade: 2.5 if decade == era else 0.0
        return want
    if kind == "loved":
        return Taste(favorite=2.0, author_plays=0.5, heard_often=-0.15)
    if kind in ("deep", "fresh"):
        return taste(E_DISCOVERY)
    if kind == "calm":
        return taste(E_CALM)
    if kind in ("energetic", "party"):
        return taste(E_ENERGETIC)
    return Taste()  # a playlist, a chat, an old queue: like the last songs heard
