# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Covers from the internet for songs on the phone whose file has no picture.

The song's title and author go to the iTunes Search API, then to Deezer's open API; nothing else leaves the phone.
A hit counts only when its author and title are the song's (a wrong cover is worse than none); among those, the one
closest in length wins, so a live or a remix version is passed over for the album one.
"""

import json
import re
import urllib.parse
import urllib.request

from .common import _log

ITUNES = "https://itunes.apple.com/search"
DEEZER = "https://api.deezer.com/search/track"
AGENT = "Mozilla/5.0 (Linux; Android 14) SuccubusPlayer"
TIMEOUT = 8
MAX_PICTURE = 6 * 1024 * 1024
LENGTH_SLACK = 20  # seconds a hit may differ from the song before another hit of the same song is preferred

_EXT = re.compile(r"\.(mp3|m4a|flac|ogg|opus|wav|aac|wma|alac|ape)$", re.I)
_NUMBER = re.compile(r"^\d{1,3}\s*[.\-_)]\s+")
_NOISE = re.compile(r"\s*[(\[][^)\]]*(official|video|audio|lyric|clip|клип|remaster|visuali[sz]er|\bhq\b|\bhd\b|\bmv\b)"
                    r"[^)\]]*[)\]]", re.I)
_FEAT = re.compile(r"\s*[(\[]\s*(feat\.?|ft\.?|featuring|при уч\.?)\s[^)\]]*[)\]]|\s+(feat\.?|ft\.?|featuring)\s.*$", re.I)
_DASH = re.compile(r"\s+[-–—]\s+")
_FIRST_ARTIST = re.compile(r"\s*(?:,|;|&|\s/\s|\s\+\s|\s(?:feat\.?|ft\.?|featuring|vs\.?|x)\s)\s*", re.I)


def clean(title, artist, unknown=""):
    """(title, first author) as a search wants them: no file extension, track number, "(Official Video)" or
    "feat."; a file named "Author - Title" without tags gives both."""
    title = _EXT.sub("", (title or "").strip())
    artist = (artist or "").strip()
    if not artist or artist == unknown or artist == "<unknown>":
        artist = ""
        parts = _DASH.split(_NUMBER.sub("", title), 1)
        if len(parts) == 2:
            artist, title = parts
    title = _FEAT.sub("", _NOISE.sub("", _NUMBER.sub("", title))).strip()
    artist = _FIRST_ARTIST.split(artist)[0].strip() if artist else ""
    return title, artist


def _fold(text):
    return re.sub(r"\W+", "", (text or "").casefold().replace("ё", "е"))


def _same(found, wanted):
    """found names the same thing as wanted: equal letters, or one inside the other when the shorter is not tiny."""
    a, b = _fold(found), _fold(wanted)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return len(short) >= 4 and short in long_


def _pick(hits, title, artist, duration):
    """The picture url of the best hit: [(title, author, seconds, url)] -> url or None."""
    best = None
    for hit_title, hit_artist, seconds, url in hits:
        if not url or not _same(_FEAT.sub("", _NOISE.sub("", hit_title)), title):
            continue
        if artist and not _same(hit_artist, artist):
            continue
        if not artist and _fold(hit_title) != _fold(title):
            continue  # nothing but a title: only the exact one
        off = abs(seconds - duration) if duration and seconds else LENGTH_SLACK
        if best is None or off < best[0]:
            best = (off, url)
    return best[1] if best else None


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        return answer.read(MAX_PICTURE + 1)


def _itunes(title, artist, duration):
    query = urllib.parse.urlencode({"term": ("%s %s" % (artist, title)).strip(), "entity": "song", "limit": 15})
    data = json.loads(_get(ITUNES + "?" + query).decode("utf-8"))
    hits = []
    for hit in data.get("results") or []:
        art = str(hit.get("artworkUrl100") or "")
        hits.append((str(hit.get("trackName") or ""), str(hit.get("artistName") or ""),
                     int(hit.get("trackTimeMillis") or 0) // 1000, art.replace("100x100bb", "600x600bb")))
    return _pick(hits, title, artist, duration)


def _deezer(title, artist, duration):
    query = urllib.parse.urlencode({"q": ("%s %s" % (artist, title)).strip(), "limit": 15})
    data = json.loads(_get(DEEZER + "?" + query).decode("utf-8"))
    hits = []
    for hit in data.get("data") or []:
        album = hit.get("album") or {}
        hits.append((str(hit.get("title") or ""), str((hit.get("artist") or {}).get("name") or ""),
                     int(hit.get("duration") or 0), str(album.get("cover_xl") or album.get("cover_big") or "")))
    return _pick(hits, title, artist, duration)


def find(title, artist, duration=0, unknown=""):
    """Off the UI thread: (picture bytes or None, answered). answered is False when no service could be asked
    (no network): the song is tried again another time, not marked as having no cover anywhere."""
    title, artist = clean(title, artist, unknown)
    if not title:
        return None, True
    answered = False
    for name, source in (("itunes", _itunes), ("deezer", _deezer)):
        try:
            url = source(title, artist, int(duration or 0))
            answered = True
        except Exception as e:
            _log("cover online %s: %s" % (name, e))
            continue
        if not url:
            continue
        try:
            data = _get(url)
        except Exception as e:
            _log("cover online %s picture: %s" % (name, e))
            answered = False
            continue
        if 0 < len(data) <= MAX_PICTURE:
            return data, True
    return None, answered
