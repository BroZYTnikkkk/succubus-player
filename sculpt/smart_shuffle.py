# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Smart shuffle (P-126): the queue stays a shuffled queue, but on the go the few songs after the next one line up
behind each other, following what is playing (tempo, energy, another author, songs skipped before).

The next song is never moved. The WINDOW songs after it are ordered among themselves; a song moved back CAP places from
its random place in all stays where it is. Songs put on a place by hand (Play next, dragged) never move. A song without
a passport counts as an average one. Off by default: shuffle then is the client's own, nothing changed."""

from .i18n import tr

SMART_KEY = "smart_shuffle"
STRENGTH_KEY = "smart_strength"
WEAK, LIGHT, MEDIUM, STRONG = 0, 1, 2, 3
STRENGTHS = (WEAK, LIGHT, MEDIUM, STRONG)
WINDOW = 3  # the songs after the next one that line up
CAP = 3  # places a song may move back from its random place in all


def strength_names():
    return {WEAK: tr("Слабо"), LIGHT: tr("Легко"), MEDIUM: tr("Средне"), STRONG: tr("Сильно")}


def strength_descriptions():
    return {
        WEAK: tr("Почти обычное перемешивание, только самые неудачные соседи расходятся."),
        LIGHT: tr("Песни чуть подстраиваются друг под друга, порядок всё ещё случайный."),
        MEDIUM: tr("Заметно подстраивается под то, что играет."),
        STRONG: tr("Следующие песни выбираются по тому, что играет, случайность — меньше."),
    }


def on(plugin):
    return bool(plugin.get_setting(SMART_KEY, False))


def strength(plugin):
    try:
        value = int(plugin.get_setting(STRENGTH_KEY, LIGHT))
    except (TypeError, ValueError):
        return LIGHT
    return value if value in STRENGTHS else LIGHT
