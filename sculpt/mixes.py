# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# The kinds of mixes follow Mornye's Home (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""Mixes for Home, made from the songs on the phone, so they play at once and without the internet.

The kinds are Mornye's: an author and similar authors (a radio), an author's mix, a genre, songs of the favourite
authors not heard for a while, a decade, this year's songs, new songs not heard yet, the loved ones. Songs heard more
often come up more often. The shelf is made once a day (and again after a scan) and holds every kind before any kind
gets a second mix; each day starts from other authors and genres.

Songs from Telegram (P-129: the library's and a part of the chosen chats') join the author mixes, the radios and
"not heard yet" (BroNik); genres, decades, moods and the rest stay the phone's: those songs have no such tags, no
history and no passport."""

import datetime
import math
import random
import re
import time

from .common import UNKNOWN_ARTIST, _log
from .i18n import tr
from .music import split_artists, sort_text

MIX_SIZE = 40  # songs in a mix
SHELF_MAX = 14  # mixes on Home
MIN_SONGS = 8  # a mix with fewer is no mix
MOOD_MIN = 20  # songs that fit a mood (analysed ones only) before its mix shows
STALE_DAYS = 30  # "not heard for a while"
POOL_MOST = 1500  # songs of the chosen chats looked at for one shelf
FRESH_PER_SOURCE = 15  # the newest songs of each chosen chat that count as new


def _day():
    return datetime.date.today().toordinal()


POOL_WEIGHT = 0.25  # a song only in a chosen chat is picked less often than the person's own


def _weight(plays, track=None):
    """How likely a song is picked: songs heard more often a little more, never-heard songs still have a chance."""
    return (1.0 + math.log1p(plays)) * (POOL_WEIGHT if track is not None and track.get("pool") else 1.0)


def _pick(rng, tracks, plays, size=MIX_SIZE):
    """`size` songs drawn by weight without repeats (Efraimidis-Spirakis), then spread so that one author does not
    play twice in a row where it can be helped."""
    keyed = sorted(tracks, key=lambda t: -(rng.random() ** (1.0 / _weight(plays.get(t["path"], 0), t))))
    chosen = keyed[:size]
    rng.shuffle(chosen)
    spread = []
    waiting = list(chosen)
    while waiting:
        last = spread[-1]["artist"] if spread else None
        index = next((i for i, t in enumerate(waiting) if t["artist"] != last), 0)
        spread.append(waiting.pop(index))
    return spread


def _year(track):
    match = re.match(r"\s*(\d{4})", str(track.get("year") or ""))
    year = int(match.group(1)) if match else 0
    return year if 1900 < year <= datetime.date.today().year + 1 else 0


def _genres(track):
    return [g.strip() for g in re.split(r"\s*[;,/]\s*", track.get("genre", "")) if g.strip()]


def _authors_line(tracks, most=3):
    """"A, B and others": the authors met most often in the mix."""
    counts = {}
    for track in tracks:
        for name in split_artists(track["artist"])[:1]:
            counts[name] = counts.get(name, 0) + 1
    names = sorted(counts, key=lambda n: -counts[n])
    if not names:
        return ""
    if len(names) <= most:
        return ", ".join(names)
    return tr("%s и другие") % ", ".join(names[:most])


def _mix(kind, key, title, tracks, subtitle=None):
    return {"kind": kind, "key": key, "title": title, "tracks": tracks,
            "subtitle": subtitle if subtitle is not None else _authors_line(tracks)}


class Mixes:
    """The day's shelf, kept until the day or the list of songs changes."""

    def __init__(self, music):
        self.music = music
        self.made_for = None
        self.shelf = []

    def get(self):
        music = self.music
        # mood mixes grow with the songs analysed: the shelf is made again every 25 more
        key = (_day(), music.revision, _analysed(music) // 25, _telegram_revision(music))
        if key != self.made_for:
            started = time.time()
            self.shelf = make_shelf(music)
            self.made_for = key
            _log("mixes: %d in %.0f ms" % (len(self.shelf), (time.time() - started) * 1000))
        return self.shelf


def _telegram_revision(music):
    plugin = getattr(music, "plugin", None)
    library = getattr(plugin, "tg_library", None)
    sources = getattr(plugin, "sources", None)
    return (library.count() if library is not None else 0, sources.pool_size() // 50 if sources is not None else 0)


def _telegram(music, rng):
    """(the library's songs from Telegram, a part of the chosen chats' songs, their newest songs), as the lists keep
    songs (chat_songs.track_of)."""
    plugin = getattr(music, "plugin", None)
    library = getattr(plugin, "tg_library", None)
    sources = getattr(plugin, "sources", None)
    if library is None or sources is None:
        return [], [], []
    from .chat_songs import track_of
    saved = library.tracks()
    seen = {t["path"] for t in saved}
    pool, newest = [], []
    for item in sources.mixed_items():
        for i, ref in enumerate(sources.refs(item)):
            track = track_of(ref, sources.message(ref))
            if track["path"] in seen:
                continue
            seen.add(track["path"])
            track["pool"] = True
            pool.append(track)
            if i < FRESH_PER_SOURCE:
                newest.append(track)
    if len(pool) > POOL_MOST:
        pool = rng.sample(pool, POOL_MOST)
    return saved, pool, newest


def _analysed(music):
    passports = getattr(getattr(music, "plugin", None), "passports", None)
    return len(passports.items) if passports is not None else 0


def _sounds(music, tracks):
    """{path: (bpm, energy)} of the songs analysed (passport.py); a song not analysed yet is left out."""
    endless = getattr(getattr(music, "plugin", None), "endless", None)
    if endless is None:
        return {}
    found = {}
    for track in tracks:
        try:
            sound = endless._sound(track["path"])
        except Exception:
            sound = None
        if sound is not None:
            found[track["path"]] = (sound.bpm or 0.0, sound.energy)
    return found


def _danceable(bpm):
    """A tempo to dance to: 112..135, or half or double of it."""
    if not bpm:
        return False
    while bpm < 100:
        bpm *= 2.0
    while bpm > 160:
        bpm /= 2.0
    return 112.0 <= bpm <= 135.0


def mood_mixes(music, tracks, plays, rng):
    """Calm, energetic and party mixes from the analysed songs only, no guessing by genre (P-127): each shows once
    MOOD_MIN songs fit it. The lines are the person's own: the calmest and the most energetic part of their songs."""
    sounds = _sounds(music, tracks)
    if len(sounds) < MOOD_MIN:
        return []
    energies = sorted(e for _, e in sounds.values())
    low = energies[int(len(energies) * 0.3)]
    high = energies[int(len(energies) * 0.7)]
    middle = energies[len(energies) // 2]
    by_path = {t["path"]: t for t in tracks}
    calm = [by_path[p] for p, (_, e) in sounds.items() if e <= min(low, 0.55)]
    energetic = [by_path[p] for p, (_, e) in sounds.items() if e >= max(high, 0.45)]
    party = [by_path[p] for p, (b, e) in sounds.items() if e >= middle and _danceable(b)]
    found = []
    for kind, title, songs in (("calm", tr("Спокойные"), calm), ("energetic", tr("Энергичные"), energetic),
                               ("party", tr("Вечеринка"), party)):
        if len(songs) >= MOOD_MIN:
            found.append(_mix(kind, "", title, _pick(rng(kind), songs, plays)))
    return found


def make_shelf(music, day=None):
    tracks = list(music.tracks)
    day = _day() if day is None else day

    def rng(name):
        return random.Random("%d|%s" % (day, name))

    try:
        saved, pool, newest = _telegram(music, rng("telegram"))
    except Exception as e:
        _log("mixes: songs from Telegram: %s" % type(e).__name__)
        saved, pool, newest = [], [], []
    if len(tracks) + len(saved) + len(pool) < MIN_SONGS:
        return []
    plays = dict(music.plays)
    heard = {h["path"]: h["at"] for h in music.history}
    now = time.time()

    # the authors and genres the person plays most; the songs from Telegram count for the authors only
    by_artist, by_genre = {}, {}
    for track in tracks + saved + pool:
        for name in split_artists(track["artist"]):
            by_artist.setdefault(sort_text(name), (name, []))[1].append(track)
    for track in tracks:
        for genre in _genres(track):
            by_genre.setdefault(sort_text(genre), (genre, []))[1].append(track)
    by_artist.pop(sort_text(UNKNOWN_ARTIST), None)
    by_artist.pop("", None)

    def score(songs):
        return sum(plays.get(t["path"], 0) for t in songs)

    def own(songs):
        return sum(1 for t in songs if not t.get("pool"))

    # the authors the person has songs of come first: a chosen chat's authors do not crowd them out
    artists = sorted(by_artist.values(), key=lambda a: (-score(a[1]), -own(a[1]), -len(a[1])))
    genres = sorted(by_genre.values(), key=lambda g: (-score(g[1]), -len(g[1])))
    kinds = {}

    # an author and similar ones: authors whose genres are alike (the cosine of their genre counts)
    profiles = {}
    for name, songs in artists[:60]:
        counts = {}
        for track in songs:
            for genre in _genres(track):
                counts[sort_text(genre)] = counts.get(sort_text(genre), 0) + 1
        profiles[name] = counts

    def similar(name):
        mine = profiles.get(name) or {}
        if not mine:
            return []
        size = math.sqrt(sum(v * v for v in mine.values()))
        found = []
        for other, songs in artists[:60]:
            theirs = profiles.get(other) or {}
            if other == name or len(songs) < 3 or not theirs or sort_text(name) in sort_text(other):
                continue
            dot = sum(v * theirs.get(k, 0) for k, v in mine.items())
            if dot:
                found.append((dot / (size * math.sqrt(sum(v * v for v in theirs.values()))), other, songs))
        found.sort(key=lambda f: -f[0])
        return [(other, songs) for value, other, songs in found[:4] if value >= 0.5]

    big = [a for a in artists[:6] if len(a[1]) >= MIN_SONGS]
    start = day % len(big) if big else 0
    radios, artist_mixes = [], []
    for name, songs in big[start:] + big[:start]:
        friends = similar(name)
        if len(friends) >= 2 and len(radios) < 2:
            r = rng("radio" + name)
            own = _pick(r, songs, plays, MIX_SIZE // 2)
            others = [_pick(r, s, plays, MIX_SIZE // 2) for _, s in friends]
            mixed = [lst[i] for i in range(max(len(lst) for lst in others)) for lst in others if i < len(lst)]
            taken = {t["path"] for t in own}
            rest = [t for t in mixed if t["path"] not in taken][:MIX_SIZE - len(own)]
            # the author opens, then by turns: one of theirs, one of the others
            songs_out = [own[0]]
            pool_a, pool_b = own[1:], rest
            while pool_a or pool_b:
                if pool_b:
                    songs_out.append(pool_b.pop(0))
                if pool_a:
                    songs_out.append(pool_a.pop(0))
            radios.append(_mix("radio", name, tr("%s и похожие") % name, songs_out,
                               tr("Радио: %s") % ", ".join(n for n, _ in friends[:3])))
        elif len(artist_mixes) < 2:
            artist_mixes.append(_mix("artist", name, tr("Микс: %s") % name, _pick(rng("artist" + name), songs, plays),
                                     tr("Песни этого исполнителя")))
    kinds["radio"], kinds["artist"] = radios, artist_mixes

    # genres: the five played most, and one more of the rest, a different one each day
    usable = [g for g in genres if len(g[1]) >= MIN_SONGS and len(g[1]) < len(tracks) * 0.9]
    picked = usable[:7]
    if len(usable) > 7:
        picked.append(usable[7 + day % (len(usable) - 7)])
    kinds["genre"] = [_mix("genre", sort_text(name), name, _pick(rng("genre" + name), songs, plays)) for name, songs in picked]

    # songs of the ten authors played most that were not heard for a month
    favourite = [songs for _, songs in artists[:10]]
    stale_line = now - STALE_DAYS * 86400
    deep = {t["path"]: t for songs in favourite for t in songs
            if "chat" not in t and heard.get(t["path"], 0) < stale_line}
    if len(deep) >= MIN_SONGS:
        kinds["deep"] = [_mix("deep", "", tr("Давно не слушал"), _pick(rng("deep"), list(deep.values()), plays))]

    # decades and this year, where the tags have years
    years = [(t, _year(t)) for t in tracks]
    dated = [(t, y) for t, y in years if y]
    if len(dated) >= MIN_SONGS:
        decades = {}
        for track, year in dated:
            decades.setdefault(year // 10 * 10, []).append(track)
        mixes = []
        for decade in sorted(decades, key=lambda d: -score(decades[d])):
            songs = decades[decade]
            if len(songs) >= MIN_SONGS and len(songs) < len(dated) * 0.6:
                mixes.append(_mix("decade", str(decade), tr("%d-е") % (decade if decade >= 2000 else decade % 100),
                                  _pick(rng("decade%d" % decade), songs, plays)))
        kinds["decade"] = mixes[:3]
        this_year = datetime.date.today().year
        kinds["year"] = []
        for year in (this_year, this_year - 1, this_year - 2):
            songs = [t for t, y in dated if y == year]
            if len(songs) >= MIN_SONGS and len(songs) < len(dated) * 0.5:
                title = tr("Новое %d года") % year if year == this_year else tr("Песни %d года") % year
                kinds["year"].append(_mix("year", str(year), title, _pick(rng("year%d" % year), songs, plays)))

    # added lately, not heard yet
    fresh = [t for t in sorted(tracks, key=lambda t: -t.get("added", 0))[:200] if not plays.get(t["path"]) and t["path"] not in heard]
    fresh += saved[:40] + newest  # the newest from Telegram: the library's and the chosen chats'
    if len(fresh) >= MIN_SONGS:
        songs = _pick(rng("fresh"), fresh, {})
        where = tr("Новое на телефоне и в Telegram") if any("chat" in t for t in songs) else tr("Новое на телефоне")
        kinds["fresh"] = [_mix("fresh", "", tr("Ещё не слушал"), songs, where)]

    kinds["mood"] = mood_mixes(music, tracks, plays, rng)

    loved = music.favorite_tracks()
    if len(loved) >= MIN_SONGS:
        kinds["loved"] = [_mix("loved", "", tr("Любимое вперемешку"), _pick(rng("loved"), loved, plays))]

    # every kind gets a turn before any kind gets a second mix; the kinds start in a different order each day
    order = ["radio", "genre", "artist", "mood", "deep", "decade", "year", "fresh", "loved"]
    first = order[:3]
    rng("order").shuffle(first)
    order = first + order[3:]
    shelf, seen = [], []
    for turn in range(6):
        for kind in order:
            mixes = kinds.get(kind) or []
            if turn < len(mixes) and len(shelf) < SHELF_MAX:
                mix = mixes[turn]
                paths = {t["path"] for t in mix["tracks"]}
                # a mix that is mostly another one on the shelf stays out
                if any(len(paths & other) > len(paths) * 0.7 for other in seen):
                    continue
                seen.append(paths)
                shelf.append(mix)
    return shelf
