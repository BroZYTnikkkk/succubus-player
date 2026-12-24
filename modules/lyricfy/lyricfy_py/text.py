"""Comparing song names: normalisation, similarity, the conflicts that make two names different songs.

The rules and numbers are LyricFy's (LFy Lyric Search 0.5.8), written anew."""

import re

_KEY_JUNK = re.compile(r"[^\wа-яё()\[\]]+", re.IGNORECASE)
_ARTIST_CUT = re.compile(r"[,&]| feat\.? | ft\.? | x | and ", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:,|/|&|;|\bfeat\.?|\bfeaturing\b|\bft\.?|\bwith\b|\bvs\.?|\bx\b|、)\s*", re.IGNORECASE)
_ARTIST_FILLER = {"the", "a", "an", "and", "feat", "ft", "of", "with", "vs"}
_FILE_EXT = re.compile(r"\.(mp3|flac|wav|m4a|ogg|opus|aac)$", re.IGNORECASE)

_VERSION = re.compile(r"\b(remix|version|верси\w*|live|acoustic|акустик\w*|cover|кавер|karaoke|instrumental|"
                      r"инструментал\w*|remaster\w*|edit|sped up|slowed(?: \+? ?reverb)?|radio|extended|deluxe|bonus|"
                      r"demo|mono|stereo|hybrid|bootleg|vip|mix)\b", re.IGNORECASE)
_INFO = re.compile(r"\b(from the|from|series|movie|film|soundtrack|album|game|anime|theme song|main theme|ost|score|"
                   r"opening|ending|op|ed)\b", re.IGNORECASE)
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10}
_PART = re.compile(r"\b(?:pt|part|часть|vol|volume|act|chapter)\.?\s*([0-9]+|[ivx]+|one|two|three|four|five|six|seven|"
                   r"eight|nine|ten)\b", re.IGNORECASE)
_BARE_ROMAN = re.compile(r"\s(ii|iii|iv|v|vi|vii|viii|ix|x)$", re.IGNORECASE)
_GROUPS = re.compile(r"[(\[]([^)\]]*)[)\]]")
_DESC = re.compile(r"[(\[]\s*([^)\]]*?)\s+(remix|mix|edit|version|rework|bootleg|flip)\s*[)\]]|"
                   r"\s-\s+([^-]*?)\s+(remix|mix|edit|version|rework|bootleg|flip)\s*$", re.IGNORECASE)
_DESC_IGNORE = {"the", "a", "an", "original", "official", "radio", "extended", "club"}
_SUFFIXES = ("d", "ed", "r", "er", "ing", "less", "ful", "able", "ness")


def clean(value):
    return "" if value is None else str(value).strip()


def normalize_key(*parts):
    """LyricFy's normalize_key: the cache keys are made with it, so it may never change."""
    text = " ".join(clean(p) for p in parts if clean(p)).lower()
    return re.sub(r"\s+", " ", _KEY_JUNK.sub(" ", text)).strip()


def first_artist(artist):
    """Featured and second artists confuse the services: only the first one is searched for."""
    return _ARTIST_CUT.split(artist)[0].strip() if artist else ""


def from_filename(name):
    name = _FILE_EXT.sub("", clean(name)).replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", name).strip()


class Track:
    """The song being looked for. cache_key is LyricFy 0.27's, so its cached texts are found again."""

    def __init__(self, title, artist, duration, query_fallback=""):
        self.title = clean(title)
        self.display_artist = clean(artist)
        self.artist = first_artist(self.display_artist)
        self.duration = float(duration or 0)
        self.query_fallback = clean(query_fallback)
        self.isrc = ""  # the recording's code from the song's own tags (filetags.py), when its file is on the phone
        if not self.title and self.query_fallback:
            self.title = from_filename(self.query_fallback)

    @property
    def query(self):
        if self.artist and self.title:
            return "%s %s" % (self.artist, self.title)
        return self.title or self.query_fallback

    @property
    def cache_key(self):
        return normalize_key("lrclib", "gapnotes_v7", self.artist, self.title, self.query_fallback)

    def variant(self, title, artist):
        track = Track(title, artist, self.duration, self.query_fallback)
        track.isrc = self.isrc
        return track

    def __repr__(self):
        return "%s - %s" % (self.artist, self.title)


# -- similarity

def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", clean(text).lower().replace("ё", "е"))).strip()


def _grams(text, n):
    s = text.replace(" ", "")
    if len(s) < n:
        return {s} if s else set()
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def _levenshtein_ratio(a, b):
    a, b = a.replace(" ", ""), b.replace(" ", "")
    if not a or not b:
        return 0.0
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return max(0.0, 1.0 - previous[-1] / float(len(b)))


def similarity(a, b):
    """0..1. Bigram and trigram overlap, Levenshtein for near misses; different numbers in the names halve it."""
    a, b = _plain(a), _plain(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    parts = []
    for n in (2, 3):
        ga, gb = _grams(a, n), _grams(b, n)
        parts.append(len(ga & gb) / float(max(len(ga), len(gb))) if ga and gb else 0.0)
    base = sum(parts) / 2.0
    if base < 0.8:
        base = max(base, _levenshtein_ratio(a, b))
    if "".join(re.findall(r"\d", a)) != "".join(re.findall(r"\d", b)):
        base *= 0.5
    return base


def _part_number(token):
    token = token.lower()
    if token.isdigit():
        return int(token)
    return _ROMAN.get(token) or _WORD_NUM.get(token)


def title_core(title):
    """The name without version markers and info subtitles; part numbers are kept as "part N"."""
    text = clean(title).lower()

    def group(match):
        inner = match.group(1)
        return " " if _VERSION.search(inner) or _INFO.search(inner) else " %s " % inner

    text = _GROUPS.sub(group, text)
    pieces = [p for p in re.split(r"\s+-\s+", text)]
    kept = [pieces[0]] + [p for p in pieces[1:] if not (_VERSION.search(p) or _INFO.search(p))]
    text = " ".join(kept)
    text = _PART.sub(lambda m: " part %s " % (_part_number(m.group(1)) or m.group(1)), text)
    text = _BARE_ROMAN.sub(lambda m: " part %d" % _ROMAN[m.group(1).lower()], text)
    return _plain(text)


def _parts(core):
    return set(re.findall(r"part (\d+)", core))


def _descriptor(title):
    match = _DESC.search(clean(title))
    if not match:
        return ""
    name = match.group(1) if match.group(1) is not None else match.group(3)
    words = [w for w in _plain(name).split() if w not in _DESC_IGNORE]
    return " ".join(words)


def _derived(a, b):
    """Same words except one that differs only by a suffix: "love" and "loved" are different songs."""
    wa, wb = a.split(), b.split()
    if len(wa) != len(wb) or wa == wb:
        return False
    diffs = [(x, y) for x, y in zip(wa, wb) if x != y]
    if len(diffs) != 1:
        return False
    x, y = sorted(diffs[0], key=len)
    for suffix in _SUFFIXES:
        if y == x + suffix:
            return True
        if x.endswith("e") and y == x[:-1] + suffix and suffix[0] in "ei":
            return True
        if len(x) > 1 and y == x + x[-1] + suffix:
            return True
    return False


def title_match(a, b):
    """(similarity, conflict): conflict means the two names are different versions or parts of a song."""
    ca, cb = title_core(a), title_core(b)
    sim = similarity(ca, cb)
    if sim < 0.75:
        short, long_ = sorted((ca, cb), key=len)
        if len(short) >= 4 and long_.startswith(short + " ") and _INFO.search(long_[len(short):]):
            sim = max(sim, 0.9)
    conflict = bool(_VERSION.search(clean(a))) != bool(_VERSION.search(clean(b)))
    if _parts(ca) != _parts(cb):
        conflict = True
    da, db = _descriptor(a), _descriptor(b)
    if da and db and da not in db and db not in da:
        conflict = True
        sim = min(sim, 0.45)
    if _derived(ca, cb):
        conflict = True
        sim = min(sim, 0.45)
    return sim, conflict


_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_LATIN = dict(zip("абвгдезийклмнопрстуфхыэіїєґ", "abvgdeziiklmnoprstufhieiieg"))
_LATIN.update({"ж": "zh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ь": "", "ю": "iu", "я": "ia"})


def _sound(name):
    """A name in one rough Latin spelling, Cyrillic or not: "Макс Корж" and "Max Korzh" come out the same."""
    text = "".join(_LATIN.get(c, c) for c in _plain(name)).replace(" ", "")
    for a, b in (("kh", "h"), ("ph", "f"), ("x", "ks"), ("w", "v"), ("y", "i"), ("j", "i")):
        text = text.replace(a, b)
    text = re.sub(r"c(?!h)", "k", text)
    return re.sub(r"(.)\1+", r"\1", text)


def _same_sound(a, b):
    """0..1 for two names in different alphabets (lrc.red keeps "Скриптонит" as Scriptonite); 0 in the same one."""
    if bool(_CYRILLIC.search(a)) == bool(_CYRILLIC.search(b)):
        return 0.0
    x, y = _sound(a), _sound(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    return 0.8 if _levenshtein_ratio(x, y) >= 0.85 else 0.0  # Каста and Basta are two artists


def artist_match(a, b):
    na = {_plain(x) for x in _ARTIST_SPLIT.split(clean(a)) if _plain(x)}
    nb = {_plain(x) for x in _ARTIST_SPLIT.split(clean(b)) if _plain(x)}
    if not na and not nb:
        return 0.5
    if not na or not nb:
        return 0.0
    common = len(na & nb) / float(max(len(na), len(nb)))
    if common:
        return common
    heard = sum(max(_same_sound(x, y) for y in nb) for x in na) / float(max(len(na), len(nb)))
    if heard:
        return heard
    wa = {w for x in na for w in x.split()} - _ARTIST_FILLER
    wb = {w for x in nb for w in x.split()} - _ARTIST_FILLER
    if wa and wb and (wa <= wb or wb <= wa):
        return 0.8
    return len(wa & wb) / float(max(len(wa), len(wb), 1))


def confidence(track, title, artist, timed):
    """How sure a found text is this song: 0.72 and up counts as sure."""
    t_sim, conflict = title_match(track.title, title)
    a_sim = artist_match(track.display_artist or track.artist, artist)
    value = t_sim * 0.6 + a_sim * 0.4
    if conflict:
        value -= 0.15
    if t_sim < 0.75:
        value *= 0.4
    if timed:
        value += 0.05
    return value
