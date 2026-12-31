"""Looking lyrics up on the internet: seven services raced on a thread pool, the best sure answer kept.

What LFy Lyric Search 0.5.8 did, written anew: its services, its matching rules and numbers, its order of services
(the user's), the late upgrade (a better text found after a quick one was shown) and the retries in the background
after a total miss. Every function here blocks: call it off the UI thread."""

import base64
import html
import json
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import DefaultCookiePolicy

from . import model
from .text import from_filename, artist_match, confidence, similarity, title_core, title_match
from .words import tr

TIMEOUT = 6
SURE = 0.72  # match confidence from which an answer counts as this song
SAME_LENGTH = 4.0  # seconds the text's recording may differ by: a radio edit or a remaster has its own times
OTHER_LENGTH = 0.5  # the tier of a timed text made for another length: over plain text, under any that fits
OTHER_LENGTH_WAIT = 4.0  # seconds such a text waits for one that fits before it is shown
RACE_DEADLINE = 40.0
LATE_UPGRADE = 25.0
RETRY_DELAYS = (5, 15, 30, 60, 120, 180)
SERVER_AGAIN = (6, 15, 30)  # seconds between asks of LyricFy's server while it still looks for words
SERVER_URL = "http://107.175.89.165:8000"  # LyricFy's own server (its author's)

ORDER = ("unison", "server", "binilyrics", "kugou", "lrclib", "netease", "genius")
LABELS = {"server": "Сервер LyricFy", "kugou": "KuGou (по словам)", "binilyrics": "lrc.red (по словам)",
          "unison": "Unison (по словам)", "lrclib": "LRCLIB (по словам и строкам)", "netease": "NetEase",
          "genius": "Genius (только текст)"}
NAMES = {"server": "LyricFy", "kugou": "KuGou", "binilyrics": "lrc.red", "binimum": "Binimum", "unison": "Unison", "lrclib": "LRCLIB",
         "netease": "NetEase", "genius": "Genius"}

UA_APP = "ExteraGram-LyricFy-Lyrics/1.0 (@mrtwentis)"
UA_UNISON = "LyricFy/1.1 (+https://unison.betterlyrics.org; non-commercial)"
UA_DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
UA_MOBILE = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36"

_session = None
_session_lock = threading.Lock()
_pool_lock = threading.Lock()
_search_pool = None
_sub_pool = None
_cooldown = {}  # service -> time until which it is skipped (429, a dead server)


def _get_search_pool():
    global _search_pool
    with _pool_lock:
        if _search_pool is None:
            _search_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="lyricfy-search")
        return _search_pool


def _get_sub_pool():
    global _sub_pool
    with _pool_lock:
        if _sub_pool is None:
            _sub_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="lyricfy-sub")
        return _sub_pool


def close():
    """Closes the HTTP session and shuts down shared worker pools on module teardown."""
    global _session, _search_pool, _sub_pool
    with _session_lock:
        session, _session = _session, None
    if session is not None:
        try:
            session.close()
        except Exception:
            pass
    with _pool_lock:
        sp, _search_pool = _search_pool, None
        sub, _sub_pool = _sub_pool, None
    for pool in (sp, sub):
        if pool is not None:
            try:
                pool.shutdown(wait=False)
            except Exception:
                pass


def _http():
    global _session
    with _session_lock:
        if _session is None:
            import requests
            from requests.adapters import HTTPAdapter
            _session = requests.Session()
            # with its own cookie back NetEase answers every search with the same random songs (2026-12-19)
            _session.cookies.set_policy(DefaultCookiePolicy(blocked_domains=[".163.com"]))
            adapter = HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=1)
            _session.mount("http://", adapter)
            _session.mount("https://", adapter)
        return _session


def get(url, params=None, headers=None, timeout=TIMEOUT, retries=2):
    """A GET that retries on 429/5xx and on network errors, 0.7 s more each time. The response or None."""
    for attempt in range(retries + 1):
        try:
            response = _http().get(url, params=params, headers=headers or {"User-Agent": UA_APP}, timeout=timeout)
            if response.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                if response.status_code == 429:
                    return response
                time.sleep(0.7 * (attempt + 1))
                continue
            return response
        except Exception:
            if attempt >= retries:
                return None
            time.sleep(0.7 * (attempt + 1))
    return None


def _json(response):
    try:
        return response.json() if response is not None and response.status_code == 200 else None
    except ValueError:
        return None


def _cooling(name):
    return _cooldown.get(name, 0) > time.time()


def _pick(track, items, min_title, min_artist, bonus=lambda item: 0):
    """items: dicts with title, artist, duration (s or None). The best that passes the gates, or None."""
    best, best_score = None, None
    for item in items:
        t_sim, conflict = title_match(track.title, item.get("title") or "")
        if conflict or t_sim < min_title:
            continue
        a_sim = artist_match(track.display_artist or track.artist, item.get("artist") or "")
        if track.artist and item.get("artist") and a_sim < min_artist:
            continue
        diff = abs(float(item.get("duration") or 0) - track.duration) if item.get("duration") and track.duration else 0
        if diff > 15:
            continue
        score = t_sim * 40 + a_sim * 30 + bonus(item) + max(0.0, 20 - 2 * diff)
        if best_score is None or score > best_score:
            best, best_score = item, score
    return best


def _song(song, name, title="", artist="", url="", length=0):
    """length: seconds the recording lasts at the service; a TTML says it itself (model.parse_ttml)."""
    if song is None:
        return None
    try:
        song.length = song.length or float(length or 0)
    except (TypeError, ValueError):
        pass
    song.source = NAMES.get(name, name)
    song.source_url = url
    song.title = title
    song.artist = artist
    return song


# -- the services

def lrclib(track):
    base = "https://lrclib.net/api"
    queries = [{"track_name": track.title, "artist_name": track.artist}, {"q": track.query},
               {"q": re.sub(r"[(\[][^)\]]*[)\]]", "", track.title).strip()}]
    found = {}

    found_lock = threading.Lock()

    def one(params):
        for item in _json(get(base + "/search", params={k: v for k, v in params.items() if v})) or []:
            if isinstance(item, dict) and item.get("id") is not None:
                with found_lock:
                    found[item["id"]] = item

    active = [q for q in queries if any(q.values())]
    pool = _get_sub_pool()
    futures = [pool.submit(one, q) for q in active]
    for fut in futures:
        try:
            fut.result(timeout=TIMEOUT * 3)
        except Exception:
            pass
    best, best_score = None, 55.0
    for item in found.values():
        name, who = item.get("trackName") or "", item.get("artistName") or ""
        t_sim, conflict = title_match(track.title, name)
        a_sim = artist_match(track.display_artist or track.artist, who)
        diff = abs(float(item.get("duration") or 0) - track.duration) if track.duration else 0
        synced = bool(item.get("syncedLyrics"))
        score = (90 if not conflict else 55) if synced else 12
        score += 3 if item.get("instrumental") else 0
        tc, nc = title_core(track.title), title_core(name)
        if tc and tc == nc:
            score += 32
        elif tc and nc and (tc in nc or nc in tc):
            score += 10 + 22 * min(len(tc), len(nc)) / float(max(len(tc), len(nc)))
        else:
            score += similarity(tc, nc) * 28
        score += 28 if a_sim >= 0.999 else a_sim * 24
        score += 22 if diff <= 2 else 14 if diff <= 5 else 5 if diff <= 12 else -min(20, diff / 3)
        score -= 30 if conflict else 0
        score -= 18 if t_sim < 0.25 else 0
        score -= 18 if a_sim < 0.25 else 0
        score += 18 if diff <= 12 and t_sim >= 0.75 else 0
        score += 12 if item.get("hasWordSync") and track.duration and diff <= 3 else 0  # by words, the same recording
        if score < best_score:
            continue
        if t_sim < 0.75 or conflict or (track.duration and diff > 15) or (track.artist and a_sim < 0.5):
            continue
        best, best_score = item, score
    if best is None:
        params = {"track_name": track.title, "artist_name": track.artist}
        if track.duration:
            params["duration"] = int(round(track.duration))
        best = _json(get(base + "/get", params=params))
        if not isinstance(best, dict) or not (best.get("syncedLyrics") or best.get("plainLyrics") or best.get("instrumental")):
            return None
        t_sim, conflict = title_match(track.title, best.get("trackName") or "")
        if conflict or t_sim < 0.75:
            return None
    url = "https://lrclib.net/api/get/%s" % best.get("id")
    if best.get("instrumental") and not best.get("syncedLyrics"):
        song = model.parse_lrc("[00:00.00]" + tr("Инструментал"))
    elif best.get("syncedLyrics") or best.get("hasWordSync"):
        song = model.parse_lyricsfile(best.get("lyricsfile")) if best.get("hasWordSync") else None
        if song is None or not song.words:
            song = model.parse_lrc(best.get("syncedLyrics") or "")
    else:
        song = model.parse_plain(best.get("plainLyrics") or "")
    return _song(song, "lrclib", best.get("trackName") or "", best.get("artistName") or "", url, best.get("duration"))


def _isrcs(track):
    """Up to three recordings of the song in Deezer's open catalogue, the closest first: [{isrc, title, artist}]."""
    if not track.artist or not track.title:
        return []
    data = _json(get("https://api.deezer.com/search", params={"q": track.query, "limit": 15}, retries=0)) or {}
    items = [{"isrc": i.get("isrc"), "title": i.get("title") or "", "artist": (i.get("artist") or {}).get("name") or "",
              "duration": i.get("duration")} for i in data.get("data") or [] if isinstance(i, dict) and i.get("isrc")]
    if track.duration:  # a radio edit has its own ISRC and its own times
        items = [i for i in items if i["duration"] and abs(i["duration"] - track.duration) <= 4]
    found = []
    while items and len(found) < 3:
        best = _pick(track, items, 0.85, 0.5)
        if best is None:
            break
        found.append(best)
        items = [i for i in items if i["isrc"] != best["isrc"]]
    return found


def binilyrics(track):
    """lrc.red. Its texts lie by ISRC, and its own search misses many songs it has (Russian ones above all): the ISRC
    is taken from the song's tags, else asked of Deezer. Binimum's search hands out the same texts and is not asked:
    of 28 songs it had none that lrc.red missed (2026-12-24)."""
    if _cooling("binilyrics"):
        return None
    headers = {"User-Agent": UA_APP}
    lines_only = None

    def hits_by_isrc():
        if track.isrc:
            yield {"isrc": track.isrc, "title": track.title, "artist": track.display_artist, "tag": True}
        yield from _isrcs(track)

    in_doubt = None  # by the code in the tags, with no length to check it by: Deezer naming the same code will do
    for hit in hits_by_isrc():
        if hit["isrc"] == track.isrc and not hit.get("tag"):
            lines_only = lines_only or in_doubt
            if in_doubt is not None and in_doubt.words:
                return in_doubt
            continue
        url = "https://lrc.red/s/%s.ttml" % hit["isrc"]
        response = get(url, headers=headers, retries=1)
        if response is not None and response.status_code == 429:
            _cooldown["binilyrics"] = time.time() + 180
            return lines_only
        if response is None or response.status_code != 200:
            continue
        song = _song(model.parse_ttml(response.text), "binilyrics", hit["title"], hit["artist"], url)
        if song is not None and hit.get("tag") and track.duration and not (song.length and fits(track, song.length)):
            in_doubt = None if song.length else song  # nothing but the length tells a wrong code in the tags
            continue
        if song is not None and song.words:
            return song
        lines_only = lines_only or song
    response = get("https://lrc.red/search.json", params={"q": track.query}, headers=headers)
    if response is not None and response.status_code == 429:
        _cooldown["binilyrics"] = time.time() + 180
        return lines_only
    hits = (_json(response) or {}).get("hits") or []
    best = _pick(track, [h for h in hits if isinstance(h, dict) and h.get("isrc")], 0.65, 0.35)
    if best is None:
        return lines_only
    url = "https://lrc.red/s/%s.ttml" % best["isrc"]
    response = get(url, headers=headers)
    if response is None or response.status_code != 200:
        return lines_only
    song = _song(model.parse_ttml(response.text), "binilyrics", best.get("title") or "", best.get("artist") or "", url)
    return song if song is not None and (song.words or lines_only is None) else lines_only


def kugou(track):
    items = []
    for keyword in ("%s %s" % (track.title, track.artist), track.title):
        data = _json(get("http://mobilecdn.kugou.com/api/v3/search/song",
                         params={"keyword": keyword.strip(), "page": 1, "pagesize": 10}))
        items = [{"hash": i.get("hash"), "title": i.get("songname") or "", "artist": i.get("singername") or "",
                  "duration": i.get("duration")} for i in ((data or {}).get("data") or {}).get("info") or []]
        if items:
            break
    best = _pick(track, [i for i in items if i["hash"]], 0.60, 0.30)
    if best is None:
        return None
    data = _json(get("http://krcs.kugou.com/search", params={
        "ver": 1, "man": "yes", "client": "mobi", "keyword": best["title"],
        "duration": int(float(best.get("duration") or track.duration) * 1000), "hash": best["hash"]}))
    for candidate in ((data or {}).get("candidates") or [])[:5]:
        duration = float(candidate.get("duration") or 0)
        duration = duration / 1000.0 if duration > 1000 else duration
        t_sim, conflict = title_match(track.title, candidate.get("song") or best["title"])
        if conflict or t_sim < 0.6 or (track.duration and duration and abs(duration - track.duration) > 15):
            continue
        if track.artist and artist_match(track.artist, candidate.get("singer") or best["artist"]) < 0.3:
            continue
        body = _json(get("http://lyrics.kugou.com/download", params={
            "ver": 1, "client": "pc", "id": candidate.get("id"), "accesskey": candidate.get("accesskey"),
            "fmt": "krc", "charset": "utf8"}))
        content = (body or {}).get("content")
        if not content:
            continue
        text = model.krc_decrypt(base64.b64decode(content))
        song = model.parse_krc(text, title=best["title"], artist=best["artist"]) if text else None
        if song is not None and song.words:
            return _song(song, "kugou", best["title"], best["artist"], length=duration or best.get("duration"))
    return None


UNISON = "https://unison.betterlyrics.org"


def _unison_credit(song, data):
    """The song's page and who sent it in: Unison's terms ask to show both, as links."""
    submitter = data.get("submitter") or {}
    video, author = str(data.get("videoId") or ""), str(submitter.get("keyId") or data.get("submitterKeyId") or "")
    if song is not None:
        song.source_url = "%s/song/%s" % (UNISON, urllib.parse.quote(video)) if video else UNISON
        song.credit = str(submitter.get("displayName") or "").strip()
        song.credit_url = "%s/curator/%s" % (UNISON, urllib.parse.quote(author)) if author else ""
    return song


def unison(track):
    if _cooling("unison"):
        return None
    base = UNISON
    headers = {"User-Agent": UA_UNISON, "Accept": "application/json"}
    params = {"song": track.title, "artist": track.artist}
    if track.duration:
        params["duration"] = int(round(track.duration))
    response = get(base + "/lyrics", params=params, headers=headers)
    if response is not None and response.status_code == 404 and "duration" in params:
        params.pop("duration")
        response = get(base + "/lyrics", params=params, headers=headers)
    if response is not None and response.status_code == 429:
        _cooldown["unison"] = time.time() + 120
        return None
    data = _json(response)
    data = data.get("data", data) if isinstance(data, dict) else None
    if not data or not data.get("lyrics"):
        found = _json(get(base + "/lyrics/search", params={"q": track.query}, headers=headers))
        found = found.get("data", found) if isinstance(found, dict) else found
        items = [{"id": i.get("id"), "title": i.get("song") or i.get("title") or "", "artist": i.get("artist") or "",
                  "duration": i.get("duration")} for i in (found if isinstance(found, list) else []) if isinstance(i, dict)]
        best = _pick(track, [i for i in items if i["id"] is not None], 0.65, 0.35)
        if best is None:
            return None
        data = _json(get(base + "/lyrics/%s" % best["id"], headers=headers))
        data = data.get("data", data) if isinstance(data, dict) else None
        if not data:
            return None
    if data.get("hidden") or not data.get("lyrics"):
        return None
    title, artist = data.get("song") or track.title, data.get("artist") or track.artist
    if title_match(track.title, title)[1] or title_match(track.title, title)[0] < 0.65:
        return None
    body, fmt = data["lyrics"], str(data.get("format") or "").lower()
    song = model.parse_ttml(body) if fmt == "ttml" else model.parse_any(body)
    return _unison_credit(_song(song, "unison", title, artist, length=data.get("duration")), data)


def netease(track):
    headers = {"User-Agent": UA_DESKTOP, "Referer": "https://music.163.com"}
    for query in (track.query, "%s %s" % (track.artist, title_core(track.title))):
        data = _json(get("https://music.163.com/api/search/get",
                         params={"s": query, "type": 1, "offset": 0, "limit": 5}, headers=headers))
        songs = ((data or {}).get("result") or {}).get("songs") or []
        scored = []
        for item in songs:
            name = item.get("name") or ""
            who = ", ".join(a.get("name") or "" for a in item.get("artists") or [])
            t_sim, conflict = title_match(track.title, name)
            a_sim = artist_match(track.display_artist or track.artist, who)
            duration = float(item.get("duration") or 0) / 1000.0
            if conflict or t_sim < 0.6 or (track.artist and a_sim < 0.3) or \
                    (track.duration and duration and abs(duration - track.duration) > 15):
                continue
            far = max(0.0, abs(duration - track.duration) - SAME_LENGTH) if track.duration and duration else 0.0
            scored.append((t_sim * 2 + a_sim - far / 15.0, item, name, who))
        for _, item, name, who in sorted(scored, key=lambda s: -s[0])[:2]:
            lyric = _json(get("https://music.163.com/api/song/lyric",
                              params={"id": item.get("id"), "lv": 1, "kv": 1, "tv": -1}, headers=headers))
            text = ((lyric or {}).get("lrc") or {}).get("lyric") or ""
            song = model.parse_lrc(text) if model.is_lrc(text) else None
            if song is not None:
                return _song(song, "netease", name, who, length=float(item.get("duration") or 0) / 1000.0)
    return None


_GENIUS_HEADER = re.compile(r"^(.*\bLyrics|Текст песни.*)$", re.IGNORECASE)


def _genius_text(page):
    blocks = []
    for match in re.finditer(r"<div[^>]*data-lyrics-container=\"true\"[^>]*>", page):
        depth, pos, start = 1, match.end(), match.end()
        for tag in re.finditer(r"<(/?)div\b[^>]*>", page[pos:]):
            depth += -1 if tag.group(1) else 1
            if depth == 0:
                blocks.append(page[start:pos + tag.start()])
                break
    if blocks:
        text = "\n".join(blocks)
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
    else:
        match = re.search(r"\"lyrics\":\{\"body\":\{\"plain\":\"((?:[^\"\\]|\\.)*)\"", page)
        if not match:
            return ""
        text = json.loads("\"%s\"" % match.group(1))
    rows = [row.strip() for row in text.splitlines()]
    rows = [row for row in rows if not re.match(r"^\[.*\]$", row)]
    while rows and (not rows[0] or _GENIUS_HEADER.match(rows[0])):
        rows.pop(0)
    return "\n".join(rows).strip()


def genius(track):
    headers = {"User-Agent": UA_MOBILE, "X-Requested-With": "XMLHttpRequest", "Referer": "https://genius.com/search"}
    best, best_score = None, 40.0
    for query in dict.fromkeys([track.query, "%s %s" % (track.artist, title_core(track.title)), track.title]):
        if not query.strip():
            continue
        data = _json(get("https://genius.com/api/search/song", params={"q": query, "per_page": 5, "page": 1},
                         headers=headers))
        sections = ((data or {}).get("response") or {}).get("sections") or []
        for hit in (sections[0].get("hits") or []) if sections else []:
            result = hit.get("result") or {}
            name = result.get("title") or ""
            who = (result.get("primary_artist") or {}).get("name") or result.get("artist_names") or ""
            tc, nc = title_core(track.title), title_core(name)
            t_sim = similarity(tc, nc)
            a_sim = artist_match(track.display_artist or track.artist, who)
            score = 32 if tc == nc else (10 + 22 * min(len(tc), len(nc)) / float(max(len(tc), len(nc), 1))
                                         if tc and nc and (tc in nc or nc in tc) else t_sim * 28)
            score += 28 if a_sim >= 0.999 else 18 if a_sim >= 0.8 else a_sim * 24
            score -= 150 if t_sim < 0.25 else 0
            score -= 150 if track.artist and a_sim < 0.25 else 0
            if score > best_score and not (t_sim < 0.30 and a_sim < 0.93) and not title_match(track.title, name)[1]:
                best, best_score = (result, name, who), score
        if best is not None and title_core(best[1]) == title_core(track.title):
            break
    if best is None or not best[0].get("url"):
        return None
    response = get(best[0]["url"], headers={"User-Agent": UA_MOBILE})
    text = _genius_text(response.text) if response is not None and response.status_code == 200 else ""
    return _song(model.parse_plain(text), "genius", best[1], best[2], best[0]["url"]) if text else None


def _from_lyricfy_model(data):
    """LyricFy's own lyrics model v2 (its server answers with it): lines with time/end/voice/text/bg and words
    {s: first char, e: last char, t: start s, d: duration s}."""
    ensemble_ids = set()
    fmt = str(data.get("format") or "").strip().lower()
    for idx, v in enumerate(data.get("voices") or []):
        if not isinstance(v, dict):
            continue
        try:
            vid = int(v.get("id", idx))
        except (TypeError, ValueError):
            vid = idx
        vtype = str(v.get("type") or "").strip().lower()
        vname = str(v.get("name") or "").strip().lower()
        flag = v.get("flag")
        if (vtype == "group" or bool(v.get("group") or v.get("ensemble"))
                or vname in model._GROUP_NAMES or (flag == 2 and fmt != "lys")):
            ensemble_ids.add(vid)
    lines = []
    for item in data.get("lines") or []:
        raw_text = str(item.get("text") or "")
        lead = len(raw_text) - len(raw_text.lstrip())
        text = raw_text.strip()
        words = []
        for w in item.get("words") or []:
            start = float(w.get("t", -1))
            if start < 0:
                continue
            duration = w.get("d")
            a = max(0, int(w.get("s", 0)) - lead)
            b = min(len(text), int(w.get("e", 0)) - lead)
            if b <= a:
                continue
            words.append((start, start + float(duration) if duration else None, a, b))
        for i, (start, end, a, b) in enumerate(words):
            if end is None:
                words[i] = (start, words[i + 1][0] if i + 1 < len(words) else item.get("end"), a, b)
        try:
            voice = max(0, int(item.get("voice") or 0))
        except (TypeError, ValueError):
            voice = 0
        line = model.Line(item.get("time"), text, words, end=item.get("end"),
                          voice=voice, bg=bool(item.get("bg")))
        line.group = bool(item.get("group") or item.get("ensemble") or (voice in ensemble_ids))
        lines.append(line)
    return model._finish(lines, "LyricFy")


def server(track, url=SERVER_URL, note=None):
    """note: a dict that gets "more": True when the server answered before all its sources did; it goes on looking and
    has the rest a little later (Race.ask_again)."""
    if _cooling("server") or not url:
        return None
    url = re.sub(r"/(search|health)?/*$", "", url.strip())
    params = {"artist": track.artist, "track": track.title, "duration": int(round(track.duration))}
    if track.isrc:
        params["isrc"] = track.isrc
    try:
        response = _http().get(url + "/search", params=params, timeout=15)
        data = response.json() if response.status_code == 200 else None
    except Exception:
        _cooldown["server"] = time.time() + 15
        return None
    if not isinstance(data, dict):
        return None
    if note is not None:
        note["more"] = data.get("word_search_complete") is False or \
            (data.get("source") == "not_found" and data.get("line_search_complete") is False)
    song = None
    if isinstance(data.get("model"), dict):
        song = _from_lyricfy_model(data["model"])
    if song is None and data.get("raw"):
        song = model.parse_any(data["raw"], data.get("raw_format") or "")
    word_text = data.get("word_synced_text") or ""
    generated = str(data.get("word_source") or "").startswith("generated:") or data.get("word_source") == "unavailable"
    if song is None and "<" in word_text and not generated:
        song = model.parse_lrc(word_text)
    if song is None and data.get("synced_text"):
        song = model.parse_lrc(data["synced_text"])
    if song is None and data.get("plain_text"):
        song = model.parse_plain(data["plain_text"])
    return _song(song, "server", data.get("matched_title") or track.title, data.get("matched_artist") or track.artist)


SERVICES = {"server": server, "kugou": kugou, "binilyrics": binilyrics, "unison": unison, "lrclib": lrclib,
            "netease": netease, "genius": genius}


# -- the race

def _tier(song):
    """3: syllable-level, 2: word-level, 1: line-level, 0: plain text."""
    if not song.synced:
        return 0
    if not song.words:
        return 1
    timed_lines = 0
    syl_lines = 0
    for line in song.lines:
        if not line.words or not line.text:
            continue
        timed_lines += 1
        text = line.text
        for i in range(1, len(line.words)):
            pa, pb = line.words[i - 1][2], line.words[i - 1][3]
            a, b = line.words[i][2], line.words[i][3]
            if a >= pb and not any(c.isspace() for c in text[pb:a]):
                left = text[pa:pb]
                right = text[a:b]
                if any(c.isalnum() for c in left) and any(c.isalnum() for c in right):
                    syl_lines += 1
                    break
    return 3 if timed_lines > 0 and syl_lines * 5 >= timed_lines else 2


def fits(track, length):
    """False when a text's times are of a recording of another length; True when nobody knows."""
    return not (track.duration and length) or abs(length - track.duration) <= SAME_LENGTH


def tier_for(track, song):
    """_tier, or OTHER_LENGTH for times made for another recording."""
    tier = _tier(song)
    return tier if not tier or fits(track, song.length) else OTHER_LENGTH


def judge(track, song):
    """(sure, tier, score): tier 3 syllables, 2 words, 1 lines, 0.5 times of another recording, 0 plain text."""
    tier = tier_for(track, song)
    value = confidence(track, song.title or track.title, song.artist or track.artist, song.synced)
    if song.source == "Genius":
        value -= 0.1
    return value >= SURE, tier, value


class Race:
    """One song's search. When parallel=True (default), every service starts at once; the answer is the first sure
    word-level text of the highest service in the order, or after `wait` seconds since the first hit the best of what
    came. When parallel=False, services are queried strictly one-by-one in priority order until the first confident
    match."""

    def __init__(self, track, order, wait=0.0, server_url=SERVER_URL, use_server=True, skip=(), parallel=True):
        self.track = track
        self.skip = set(skip or ())  # fingerprints (choices.fingerprint) of texts the listener turned down
        self.order = [name for name in order if name in SERVICES and (use_server or name != "server")]
        self.wait = wait
        self.server_url = server_url
        self.parallel = bool(parallel)
        self.started = time.time()
        self.results = {}  # name -> Song or None
        self.note = {}  # what the server said besides the text (server)
        self.done = threading.Event()
        self.lock = threading.Condition()
        self.delivered = None
        if self.parallel:
            pool = _get_search_pool()
            for name in self.order:
                pool.submit(self._run, name)

    def _run(self, name):
        try:
            if name == "server":
                song = server(self.track, self.server_url, self.note)
            else:
                song = SERVICES[name](self.track)
        except Exception:
            song = None
        if song is not None and song.rank() == 0:
            song = None
        if song is not None and self.skip:
            from .choices import fingerprint
            if fingerprint(song) in self.skip:
                song = None
        with self.lock:
            self.results[name] = song
            self.lock.notify_all()

    def pending(self):
        if not self.parallel:
            return []
        return [name for name in self.order if name not in self.results]

    def best(self, sure_only=False):
        """(name, song, sure) of the best answer so far."""
        sure, unsure = [], []
        for position, name in enumerate(self.order):
            song = self.results.get(name)
            if song is None:
                continue
            is_sure, tier, value = judge(self.track, song)
            if is_sure:
                sure.append((-tier, position, name, song))
            elif not sure_only:
                bonus = 0.75 if tier == 3 else 0.60 if tier == 2 else 0.25 if tier == 1 else 0
                unsure.append((value + bonus, name, song))
        if sure:
            _, _, name, song = min(sure, key=lambda s: (s[0], s[1]))
            return name, song, True
        if unsure:
            _, name, song = max(unsure, key=lambda s: s[0])
            return name, song, False
        return None

    def run(self):
        """The answer: (name, song) or None. Blocks up to RACE_DEADLINE seconds."""
        deadline = self.started + RACE_DEADLINE
        if not self.parallel:
            for name in self.order:
                if time.time() >= deadline:
                    break
                if name not in self.results:
                    self._run(name)
                found = self.best()
                if found is not None:
                    _, song, sure = found
                    if sure and tier_for(self.track, song) != OTHER_LENGTH:
                        break
            found = self.best()
            self.delivered = found
            return (found[0], found[1]) if found is not None else None
        first_hit = None
        with self.lock:
            while True:
                found = self.best()
                if found is not None and first_hit is None:
                    first_hit = time.time()
                if found is not None:
                    name, song, sure = found
                    position = self.order.index(name)
                    higher = [n for n in self.pending() if self.order.index(n) < position]
                    if sure and tier_for(self.track, song) == OTHER_LENGTH:
                        if time.time() - first_hit >= OTHER_LENGTH_WAIT or not self.pending():
                            break
                        self.lock.wait(0.1)
                        continue
                    if position == 0 and sure:
                        break
                    if sure and not higher:
                        break
                    if sure and song.synced and self.wait <= 0.05:
                        break
                    if time.time() - first_hit >= self.wait and sure:
                        break
                if not self.pending() or time.time() >= deadline:
                    break
                self.lock.wait(0.1)
        found = self.best()
        self.delivered = found
        return (found[0], found[1]) if found is not None else None

    def everything(self, deadline=RACE_DEADLINE):
        """Waits for every service (up to deadline seconds from the start): all the answers, best first, as
        [(name, song)]. Sure ones by tier (words, lines, text) and the order; then the unsure ones by their score."""
        if not self.parallel:
            for name in self.order:
                if name in self.results:
                    continue
                if time.time() - self.started >= deadline:
                    break
                self._run(name)
        with self.lock:
            while self.pending() and time.time() - self.started < deadline:
                self.lock.wait(0.2)
            ranked = []
            for position, name in enumerate(self.order):
                song = self.results.get(name)
                if song is None:
                    continue
                is_sure, tier, value = judge(self.track, song)
                ranked.append(((0 if is_sure else 1, -tier if is_sure else -(value + 0.6 * tier), position), name, song))
        ranked.sort(key=lambda item: item[0])
        return [(name, song) for _, name, song in ranked]

    def upgrade(self):
        """After run(): a better sure answer from a service still running, waited for up to LATE_UPGRADE seconds
        from the race's start. (name, song) or None."""
        if self.delivered is None or not self.parallel:
            return None
        d_name, d_song, _ = self.delivered
        d_tier = tier_for(self.track, d_song)
        d_position = self.order.index(d_name)

        def better():
            for position, name in enumerate(self.order):
                song = self.results.get(name)
                if song is None or name == d_name:
                    continue
                is_sure, tier, _ = judge(self.track, song)
                if not is_sure or tier < d_tier:
                    continue
                if tier > d_tier or position < d_position:
                    return name, song
            return None

        with self.lock:
            while True:
                found = better()
                if found is not None:
                    return found
                if not self.pending() or time.time() - self.started > LATE_UPGRADE - 0.5:
                    return None
                self.lock.wait(1.0)

    def ask_again(self, tier, stopped=lambda: False):
        """The server answered before all its sources did: it is asked again while it looks on. ("server", song) once
        it has a text over `tier`, else None. Blocks up to a minute."""
        if tier >= 2:
            return None
        until = self.started + 16  # its first answer (server's own timeout)
        while "server" in self.pending() and time.time() < until and not stopped():
            time.sleep(0.2)
        if not self.note.get("more"):
            return None
        for delay in SERVER_AGAIN:
            until = time.time() + delay
            while time.time() < until:
                if stopped():
                    return None
                time.sleep(0.25)
            note = {}
            song = server(self.track, self.server_url, note)
            if song is not None and song.rank():
                from .choices import fingerprint
                sure, got, _ = judge(self.track, song)
                if sure and got > tier and fingerprint(song) not in self.skip:
                    return "server", song
            if not note.get("more"):
                return None
        return None


def retry_variants(track):
    """The forms of a missed song's name tried again later: the title alone, "A - B" split both ways, the file
    name, then the name as it is."""
    variants = [track.variant(track.title, "")]
    if " - " in track.title:
        left, right = [p.strip() for p in track.title.split(" - ", 1)]
        variants += [track.variant(right, left), track.variant(left, right)]
    if track.query_fallback:
        variants.append(track.variant(from_filename(track.query_fallback), ""))
    variants.append(track)
    return variants
