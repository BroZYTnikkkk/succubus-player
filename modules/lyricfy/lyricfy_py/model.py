"""A song's lyrics as LyricFy keeps them, and every format it reads: LRC (with word marks), TTML, KRC, QRC, YRC, LYS,
Musixmatch richsync JSON, plain text. It writes one: Apple-style TTML, the format of LyricFy 0.27's disk cache, which
exteraGram's own TtmlLyricsReader also reads (words, voices, backing lines as spans with ttm:role="x-bg")."""

import html
import json
import re
import time
import zlib

MUSIC_GAP = 5.0  # seconds without singing that the views show as a pause


_ENTITY = re.compile(r"&(?:#\d{1,6}|#[xX][0-9a-fA-F]{1,5}|[a-zA-Z]{2,8});")


def _decoded(text, words):
    """A line some services send with HTML entities in it (KuGou: "You&apos;re"), and its words' places after that."""
    out, places, pos, size = [], [], 0, 0
    for match in _ENTITY.finditer(text):
        char = html.unescape(match.group())
        out += [text[pos:match.start()], char]
        size += match.start() - pos + len(char)
        pos = match.end()
        places.append((match.start(), pos, size))  # what stood after `pos` is now after `size`

    def moved(at):
        shift = 0
        for start, end, now in places:
            if at <= start:
                break
            if at < end:
                return now
            shift = end - now
        return at - shift

    return "".join(out) + text[pos:], [(w[0], w[1], moved(w[2]), moved(w[3])) for w in words or []]


class Line:
    __slots__ = ("time", "end", "text", "words", "voice", "bg", "group")

    def __init__(self, time_, text, words=None, end=None, voice=0, bg=False, group=False):
        if text and "&" in text and _ENTITY.search(text):
            text, words = _decoded(text, words)
        self.time = time_  # seconds, or None in lyrics without timings
        self.end = end
        self.text = text
        self.words = words or []  # [(start s, end s or None, from char, to char)]
        self.voice = voice
        self.bg = bg  # a backing line: it belongs to the main line before it
        self.group = group  # sung by everyone (an ensemble voice)


class Song:
    def __init__(self, lines, synced, source="", source_url="", title="", artist="", saved_at=None):
        self.lines = lines
        self.synced = synced
        self.source = source
        self.source_url = source_url
        self.title = title
        self.artist = artist
        self.saved_at = saved_at or time.time()
        self.credit = ""  # who made the timings, and their page (Unison asks to show both with links)
        self.credit_url = ""
        self.length = 0.0  # seconds the recording these times were made for lasts; 0: the service does not say
        self.service = ""  # a .lrc file's text: the service it was saved from, when nobody edited it since

    @property
    def words(self):
        return self.synced and any(line.words for line in self.lines)

    def plain(self):
        return "\n".join(line.text for line in self.lines if not line.bg).strip()

    def rank(self):
        """3 words, 2 lines, 1 plain text, 0 nothing."""
        if not any(line.text.strip() for line in self.lines):
            return 0
        return 3 if self.words else 2 if self.synced else 1


# -- building lines from timed tokens

_CREDIT = re.compile(r"^\s*(作词|作曲|编曲|制作|监制|混音|和声|吉他|贝斯|鼓|词|曲|lyrics?\s*by|written\s*by|composer|composed\s*by|"
                     r"producer|produced\s*by|arranged\s*by|mixed\s*by|mastered\s*by|music\s*by)\s*[:：-]", re.IGNORECASE)


def _from_tokens(start, tokens, end=None, voice=0, bg=False):
    """tokens: [(start s, end s or None, text)]. Spaces glue onto the word before them."""
    text = ""
    words = []
    for t_start, t_end, piece in tokens:
        if not piece:
            continue
        if not piece.strip():
            text += piece
            continue
        lead = len(piece) - len(piece.lstrip())
        trail = len(piece) - len(piece.rstrip())
        text += piece[:lead]
        a = len(text)
        text += piece.strip()
        words.append([t_start, t_end, a, len(text)])
        text += piece[len(piece) - trail:] if trail else ""
    stripped = text.rstrip()
    lead = len(stripped) - len(stripped.lstrip())
    if lead:
        words = [[s, e, a - lead, b - lead] for s, e, a, b in words]
    text = stripped.lstrip()
    for i, word in enumerate(words):
        if word[1] is None:
            word[1] = words[i + 1][0] if i + 1 < len(words) else end
    if not text:
        return None
    return Line(start if start is not None else (words[0][0] if words else None), text,
                [tuple(w) for w in words], end=end, voice=voice, bg=bg)


def _drop_credits(lines, title="", artist=""):
    kept = []
    for i, line in enumerate(lines):
        if len(line.text) < 100 and _CREDIT.match(line.text):
            continue
        if i == 0 and line.time is not None and line.time < 5 and " - " in line.text and title and \
                title.lower() in line.text.lower():
            continue
        kept.append(line)
    return kept


def _finish(lines, source, synced=True, title="", artist=""):
    lines = [line for line in lines if line is not None and line.text.strip()]
    lines = _drop_credits(lines, title, artist)
    if synced:
        # a backing line stays right after its main line, even when it starts before it
        groups = []
        for line in lines:
            if line.bg and groups:
                groups[-1].append(line)
            else:
                line.bg = False if not groups else line.bg
                groups.append([line])
        groups.sort(key=lambda group: group[0].time if group[0].time is not None else 0.0)
        lines = [line for group in groups for line in group]
        for i, line in enumerate(lines):
            if line.end is None:
                following = next((n.time for n in lines[i + 1:] if not n.bg and n.time is not None), None)
                guess = line.time + min(10.0, max(2.0, len(line.text) / 7.0))
                line.end = min(guess, following) if following is not None and following > line.time else guess
    return Song(lines, synced, source) if lines else None


# -- LRC

_LRC_STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
_LRC_WORD = re.compile(r"<(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)>")
_LRC_TAG = re.compile(r"^\[[a-zA-Z#]+:.*\]$")


def _stamp(minutes, seconds):
    seconds = seconds.replace(":", ".")
    if "." in seconds:
        whole, frac = seconds.split(".", 1)
        return int(minutes) * 60 + int(whole) + int(frac) / float(10 ** len(frac))
    return int(minutes) * 60 + int(seconds)


def is_lrc(text):
    return bool(_LRC_STAMP.search(text or ""))


def parse_lrc(text, source=""):
    entries = []  # (time, body)
    empties = []
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw or _LRC_TAG.match(raw):
            continue
        stamps = []
        rest = raw
        while True:
            match = _LRC_STAMP.match(rest)
            if not match:
                break
            stamps.append(_stamp(match.group(1), match.group(2)))
            rest = rest[match.end():]
        if not stamps:
            continue
        if not _LRC_WORD.sub("", rest).strip():
            empties.extend(stamps)
            continue
        for stamp in stamps:
            entries.append((stamp, rest, len(stamps) == 1))
    entries.sort(key=lambda e: e[0])
    empties.sort()
    lines = []
    for index, (start, body, single) in enumerate(entries):
        following = entries[index + 1][0] if index + 1 < len(entries) else None
        end = next((e for e in empties if e > start and (following is None or e <= following)), None)
        marks = list(_LRC_WORD.finditer(body)) if single else []
        if marks:
            tokens = []
            pieces = _LRC_WORD.split(body)
            # split gives [before, m, s, text, m, s, text...]
            if pieces[0].strip():
                tokens.append((start, None, pieces[0]))
            for k in range(1, len(pieces), 3):
                tokens.append((_stamp(pieces[k], pieces[k + 1]), None, pieces[k + 2]))
            # a mark with no text after it closes the word before it
            closed = []
            for t_start, t_end, piece in tokens:
                if not piece and closed:
                    closed[-1] = (closed[-1][0], t_start, closed[-1][2])
                else:
                    closed.append((t_start, t_end, piece))
            last_close = closed[-1][1] if closed and closed[-1][1] is not None else None
            line = _from_tokens(start, closed, end=end or last_close)
        else:
            clean = _LRC_WORD.sub("", body).strip()
            line = Line(start, clean, end=end) if clean else None
        lines.append(line)
    return _finish(lines, source)


def pair_translations(song):
    """A bilingual LRC (a file beside the song, one in Saved Messages): two lines with one time stamp are a line and
    its translation. The second goes under the first as its backing line, the way the pane draws a translation."""
    if song is None or not song.synced:
        return song
    previous = None
    for line in song.lines:
        if line.bg:
            continue
        if previous is not None and line.time is not None and previous.time == line.time and not line.words:
            line.bg, line.end = True, previous.end
            previous = None  # a third line with the same time is a line of its own
            continue
        previous = line
    return song


def shifted(song, seconds):
    """A copy of the song with every time moved by seconds (positive: the lines come later). Times stay at 0 or more."""
    if song is None or not seconds or not song.synced:
        return song

    def move(value):
        return None if value is None else max(0.0, value + seconds)

    lines = [Line(move(line.time), line.text, [(move(a), move(b), c, d) for a, b, c, d in line.words], move(line.end),
                  line.voice, line.bg, line.group) for line in song.lines]
    moved = Song(lines, song.synced, song.source, song.source_url, song.title, song.artist, song.saved_at)
    moved.credit, moved.credit_url, moved.length = song.credit, song.credit_url, song.length
    return moved

def parse_plain(text, source=""):
    rows = [row.strip() for row in (text or "").splitlines()]
    rows = [row for row in rows if not (row.startswith("[") and row.endswith("]"))]
    while rows and not rows[0]:
        rows.pop(0)
    while rows and not rows[-1]:
        rows.pop()
    lines = [Line(None, row) for row in rows]
    return Song(lines, False, source) if any(row for row in rows) else None


# -- TTML

_P = re.compile(r"<p\b([^>]*)>(.*?)</p>", re.DOTALL)
_BODY_DUR = re.compile(r"<body\b[^>]*\bdur=\"([^\"]+)\"")
_ATTR = re.compile(r"([\w:-]+)\s*=\s*\"([^\"]*)\"")
_TAG = re.compile(r"<(/?)(\w+:?\w*)\b([^>]*?)(/?)>")
_AGENT = re.compile(r"<ttm:agent\b([^>]*?)(?:/>|>(.*?)</ttm:agent>|>)", re.IGNORECASE | re.DOTALL)
_AGENT_NAME = re.compile(r"<ttm:name\b[^>]*>(.*?)</ttm:name>", re.IGNORECASE | re.DOTALL)
_GROUP_NAMES = frozenset(("all", "both", "chorus", "ensemble", "group", "хор", "вместе", "все"))


def ttml_time(value):
    if not value:
        return None
    s = value.strip()
    unit = 1.0
    if s.endswith("ms"):
        s, unit = s[:-2], 0.001
    elif s.endswith("s"):
        s = s[:-1]
    elif s.endswith("m"):
        s, unit = s[:-1], 60.0
    try:
        total = 0.0
        for part in s.split(":"):
            total = total * 60 + float(part)
        return total * unit
    except ValueError:
        return None


def _attrs(text):
    found = {}
    for key, value in _ATTR.findall(text or ""):
        found[key.split(":")[-1]] = html.unescape(value)
    return found


def _walk_p(content):
    """Spans of one <p>: [(begin, end, text, bg)] with free text as (None, None, text, bg)."""
    out = []
    stack = []  # (begin, end, bg, skip) of the open elements
    pos = 0

    def text(piece):
        if not piece or any(item[3] for item in stack):
            return
        piece = re.sub(r"\s+", " ", piece)  # the file's own line breaks and indentation are one space
        bg = any(item[2] for item in stack)
        timed = next((item for item in reversed(stack) if item[0] is not None), None)
        out.append((timed[0], timed[1], piece, bg) if timed is not None else (None, None, piece, bg))

    for match in _TAG.finditer(content):
        text(html.unescape(content[pos:match.start()]))
        pos = match.end()
        closing, name, attrs, selfclosing = match.groups()
        if name.split(":")[-1] == "br":
            text(" ")
            continue
        if closing:
            if stack:
                stack.pop()
            continue
        if selfclosing:
            continue
        a = _attrs(attrs)
        role = a.get("role", "")
        stack.append((ttml_time(a.get("begin")), ttml_time(a.get("end")), role == "x-bg",
                      role in ("x-translation", "x-roman")))
    text(html.unescape(content[pos:]))
    return out


def parse_ttml(text, source=""):
    agents = {}
    for match in _AGENT.finditer(text or ""):
        a = _attrs(match.group(1))
        if a.get("id"):
            kind = (a.get("type") or "person").strip().lower()
            if kind != "group" and match.group(2):
                nm = _AGENT_NAME.search(match.group(2))
                if nm is not None:
                    label = html.unescape(re.sub(r"<[^>]+>", "", nm.group(1))).strip().lower()
                    if label in _GROUP_NAMES:
                        kind = "group"
            agents[a["id"]] = kind
    persons = [key for key, kind in agents.items() if kind == "person"]
    timing = re.search(r"itunes:timing=\"(\w+)\"", text or "")
    any_time = False
    lines = []
    for match in _P.finditer(text or ""):
        a = _attrs(match.group(1))
        begin, end = ttml_time(a.get("begin")), ttml_time(a.get("end"))
        agent = a.get("agent")
        group = agent is not None and agents.get(agent) == "group"
        voice = persons.index(agent) if agent in persons else 0
        pieces = _walk_p(match.group(2))
        main = [(s, e, t) for s, e, t, bg in pieces if not bg]
        back = [(s, e, t) for s, e, t, bg in pieces if bg]
        timed_main = any(s is not None for s, _, _ in main)
        if timed_main:
            line = _from_tokens(begin, [(s if s is not None else None, e, t) for s, e, t in main], end=end,
                                voice=voice)
            if line is not None:
                line.words = [w for w in line.words if w[0] is not None]
        else:
            joined = re.sub(r"\s+", " ", "".join(t for _, _, t in main)).strip()
            line = Line(begin, joined, end=end, voice=voice) if joined else None
        # a whole <p ttm:role="x-bg"> (LyricFy 0.27 wrote them so) is a backing line of its own
        if a.get("role") == "x-bg" and line is not None:
            line.bg = True
        if line is not None:
            line.group = group
            any_time = any_time or line.time is not None
            lines.append(line)
        if back:
            timed = [(s, e, t) for s, e, t in back]
            start = min((s for s, _, _ in timed if s is not None), default=begin)
            bline = _from_tokens(start, timed, end=max((e for _, e, _ in timed if e is not None), default=end),
                                 voice=voice, bg=True)
            if bline is not None:
                bline.words = [w for w in bline.words if w[0] is not None]
                lines.append(bline)
    synced = any_time and not (timing and timing.group(1) == "None")
    if not synced:
        for line in lines:
            line.time = None
            line.words = []
        lines = [line for line in lines if not line.bg]
        return Song(lines, False, source) if lines else None
    song = _finish([line for line in lines if line.time is not None], source)
    if song is not None:
        length = _BODY_DUR.search(text or "")
        song.length = (ttml_time(length.group(1)) or 0.0) if length else 0.0
    return song


# -- KRC, QRC, YRC, LYS, Musixmatch

KRC_KEY = bytes([0x40, 0x47, 0x61, 0x77, 0x5E, 0x32, 0x74, 0x47, 0x51, 0x36, 0x31, 0x2D, 0xCE, 0xD2, 0x6E, 0x69])


def krc_decrypt(data):
    """KuGou's .krc: a 4-byte header, XOR with a public 16-byte key, zlib. Text or None."""
    offsets = (8, 12, 0, 4) if data[:4] == b"krc1" else (0, 4)
    for offset in offsets:
        body = data[offset:]
        try:
            plain = zlib.decompress(bytes(b ^ KRC_KEY[i % 16] for i, b in enumerate(body)))
            return plain.decode("utf-8", errors="replace").lstrip("﻿")
        except Exception:
            continue
    return None


_KRC_LINE = re.compile(r"^\[(\d+),(\d+)\](.*)$")
_KRC_WORD = re.compile(r"<(\d+),(\d+),\d+>([^<]*)")


def parse_krc(text, source="", title="", artist=""):
    lines = []
    for raw in (text or "").splitlines():
        match = _KRC_LINE.match(raw.strip())
        if not match:
            continue
        start, length = int(match.group(1)) / 1000.0, int(match.group(2)) / 1000.0
        tokens = [(start + int(o) / 1000.0, start + (int(o) + int(d)) / 1000.0, t)
                  for o, d, t in _KRC_WORD.findall(match.group(3))]
        lines.append(_from_tokens(start, tokens, end=start + length) if tokens else None)
    return _finish(lines, source, title=title, artist=artist)


_QRC_CONTENT = re.compile(r"LyricContent=\"(.*?)\"\s*/?>", re.DOTALL)
_QRC_WORD = re.compile(r"([^()]*)\((\d+),(\d+)\)")


def parse_qrc(text, source="", title="", artist=""):
    match = _QRC_CONTENT.search(text or "")
    body = html.unescape(match.group(1)) if match else (text or "")
    lines = []
    for raw in body.splitlines():
        head = _KRC_LINE.match(raw.strip())
        if not head:
            continue
        start, length = int(head.group(1)) / 1000.0, int(head.group(2)) / 1000.0
        tokens = [(int(s) / 1000.0, (int(s) + int(d)) / 1000.0, t) for t, s, d in _QRC_WORD.findall(head.group(3))]
        lines.append(_from_tokens(start, tokens, end=start + length) if tokens else None)
    return _finish(lines, source, title=title, artist=artist)


_YRC_WORD = re.compile(r"\((\d+),(\d+),(\d+)\)([^(]*)")


def parse_yrc(text, source="", title="", artist=""):
    lines = []
    for raw in (text or "").splitlines():
        head = _KRC_LINE.match(raw.strip())
        if not head:
            continue
        start, length = int(head.group(1)) / 1000.0, int(head.group(2)) / 1000.0
        found = _YRC_WORD.findall(head.group(3))
        tokens = [(int(s) / 1000.0, (int(s) + int(d)) / 1000.0, t) for s, d, _, t in found]
        voice = 1 if found and found[0][2] == "1" else 0
        line = _from_tokens(start, tokens, end=start + length, voice=voice) if tokens else None
        if line is not None and found and found[0][2] == "2":
            line.group = True
        lines.append(line)
    return _finish(lines, source, title=title, artist=artist)


_LYS_LINE = re.compile(r"^\[(\d+)\](.*)$")


def parse_lys(text, source="", title="", artist=""):
    lines = []
    for raw in (text or "").splitlines():
        head = _LYS_LINE.match(raw.strip())
        if not head:
            continue
        prop = int(head.group(1))
        tokens = [(int(s) / 1000.0, (int(s) + int(d)) / 1000.0, t) for t, s, d in _QRC_WORD.findall(head.group(2))]
        if not tokens:
            continue
        line = _from_tokens(tokens[0][0], tokens, end=tokens[-1][1], voice=1 if prop % 3 == 2 else 0,
                            bg=6 <= prop <= 8)
        lines.append(line)
    return _finish(lines, source, title=title, artist=artist)


_YAML_ROW = re.compile(r"^( *)(- +)?([A-Za-z_]+):(?: +(.*))?$")


def _yaml_scalar(value):
    value = (value or "").rstrip() if (value or "")[:1] not in ("'", '"') else value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    return value


def _ms(value):
    try:
        return int(value) / 1000.0
    except (TypeError, ValueError):
        return None


def parse_lyricsfile(text, source="", title="", artist=""):
    """LRCLIB's Lyricsfile 1.0 (YAML): only its "lines" with their "words", read without a YAML library."""
    items, section, base, target = [], None, None, None
    for raw in (text or "").splitlines():
        row = _YAML_ROW.match(raw)
        if not row:
            continue
        indent, dash, key, value = len(row.group(1)), row.group(2), row.group(3), row.group(4)
        if indent == 0 and not dash:
            section = key
            continue
        if section != "lines":
            continue
        if dash:
            base = indent if base is None else base
            target = {}
            if indent == base:
                items.append((target, []))
            elif items:
                items[-1][1].append(target)
        elif items and indent <= base + 2:
            target = items[-1][0]
        if target is not None and key != "words":
            target[key] = _yaml_scalar(value)
    lines = []
    for item, words in items:
        start, whole = _ms(item.get("start_ms")), (item.get("text") or "").strip()
        if start is None or not whole:
            continue
        end = _ms(item.get("end_ms"))
        pieces = [(_ms(w.get("start_ms")), _ms(w.get("end_ms")), w.get("text") or "") for w in words]
        if "".join(p[2] for p in pieces).strip() != whole:
            pieces = [(a, b, piece.strip() + " ") for a, b, piece in pieces]  # words kept without their spaces
        good = pieces and all(p[0] is not None for p in pieces) and "".join(p[2] for p in pieces).strip() == whole
        lines.append(_from_tokens(start, pieces, end=end) if good else Line(start, whole, end=end))
    return _finish(lines, source, title=title, artist=artist)


def parse_richsync(text, source=""):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    lines = []
    for item in data if isinstance(data, list) else []:
        start = float(item.get("ts") or 0)
        end = item.get("te")
        letters = item.get("l") or []
        tokens = []
        word = None
        for k, letter in enumerate(letters):
            c = letter.get("c") or ""
            at = start + float(letter.get("o") or 0)
            if not c.strip():
                if word is not None:
                    tokens.append(word)
                    word = None
                tokens.append((at, None, c))
                continue
            word = (word[0], None, word[2] + c) if word is not None else (at, None, c)
        if word is not None:
            tokens.append(word)
        line = _from_tokens(start, tokens, end=float(end) if end is not None else None) if tokens else \
            (Line(start, str(item.get("x") or "").strip(), end=end) if str(item.get("x") or "").strip() else None)
        lines.append(line)
    return _finish(lines, source)


def parse_any(text, fmt="", source="", title="", artist=""):
    """Any lyrics text by its format name or, without one, by its look."""
    fmt = (fmt or "").lower().lstrip(".")
    if not text or not text.strip():
        return None
    try:
        if fmt == "ttml" or (not fmt and "<tt" in text[:400]):
            return parse_ttml(text, source)
        if fmt == "krc" or (not fmt and re.search(r"^\[\d+,\d+\]<\d+,\d+,\d+>", text, re.MULTILINE)):
            return parse_krc(text, source, title, artist)
        if fmt == "qrc" or (not fmt and "LyricContent=" in text):
            return parse_qrc(text, source, title, artist)
        if fmt == "yrc" or (not fmt and re.search(r"^\[\d+,\d+\]\(\d+,\d+,\d+\)", text, re.MULTILINE)):
            return parse_yrc(text, source, title, artist)
        if fmt == "lys":
            return parse_lys(text, source, title, artist)
        if fmt == "json":
            return parse_richsync(text, source)
    except Exception:
        return None
    if is_lrc(text):
        return parse_lrc(text, source)
    return parse_plain(text, source)


# -- LRC out

def _lrc_stamp(seconds):
    hundredths = int(round(max(0.0, float(seconds or 0.0)) * 100))
    return "%02d:%02d.%02d" % (hundredths // 6000, hundredths // 100 % 60, hundredths % 100)


def _word_marks(line):
    """A line in Enhanced LRC's words: <mm:ss.xx> before each word, the spaces after a word kept with it, and the
    last word's end as a closing mark."""
    text = line.text
    out = []
    pos = 0
    for start, end, a, b in line.words:
        if a > pos:
            if out:
                out[-1] += text[pos:a]
            else:
                out.append(text[pos:a])
        out.append("<%s>%s" % (_lrc_stamp(start), text[a:b]))
        pos = b
    if pos < len(text):
        out.append(text[pos:])
    last_end = line.words[-1][1] if line.words else None
    if last_end is None:
        last_end = line.end
    if last_end is not None:
        out.append("<%s>" % _lrc_stamp(last_end))
    return "".join(out)


def to_lrc(song, words=False):
    """LRC: a time stamp at each line (backing lines are left out, as the plain text does). words: Enhanced LRC, a
    mark at each word too, for the lines that have them. LyricFy's own parse_lrc reads both back."""
    out = []
    lines = [line for line in song.lines if not line.bg and line.time is not None]
    for index, line in enumerate(lines):
        body = _word_marks(line) if words and line.words else line.text
        out.append("[%s]%s" % (_lrc_stamp(line.time), body))
        if not words and line.end is not None:
            following = lines[index + 1].time if index + 1 < len(lines) else None
            if following is None or following - line.end >= MUSIC_GAP:
                out.append("[%s]" % _lrc_stamp(line.end))  # an empty stamp: the singing stops here
    return "\n".join(out) + "\n" if out else ""


# -- TTML out

def _clock(seconds):
    seconds = max(0.0, float(seconds or 0.0))
    return "%02d:%06.3f" % (int(seconds // 60), seconds % 60)


def _spans(line):
    text = line.text
    if not line.words:
        return html.escape(text)
    out = []
    pos = 0
    for start, end, a, b in line.words:
        if a > pos:
            out.append(html.escape(text[pos:a]))
        out.append('<span begin="%s" end="%s">%s</span>' % (_clock(start), _clock(end if end is not None else start),
                                                              html.escape(text[a:b])))
        pos = b
    if pos < len(text):
        out.append(html.escape(text[pos:]))
    return "".join(out)


def to_ttml(song):
    """Apple-style TTML. A backing line goes into the main line before it as <span ttm:role="x-bg">, where
    exteraGram's reader looks for it."""
    voices = sorted({line.voice for line in song.lines if line.voice > 0})
    groups = any(line.group for line in song.lines)
    agents = ['      <ttm:agent type="person" xml:id="v0"><ttm:name>%s</ttm:name></ttm:agent>'
              % html.escape(song.artist or "Unknown")]
    agents += ['      <ttm:agent type="person" xml:id="v%d"><ttm:name>Voice %d</ttm:name></ttm:agent>' % (v, v)
               for v in voices]
    if groups:
        agents.append('      <ttm:agent type="group" xml:id="vg"><ttm:name>All</ttm:name></ttm:agent>')
    timing = "None" if not song.synced else "Word" if song.words else "Line"
    paragraphs = []
    for line in song.lines:
        if not line.text.strip():
            continue
        if line.bg and paragraphs and song.synced:
            head, tail = paragraphs[-1]
            tail.append('<span ttm:role="x-bg">%s</span>' % _spans(line))
            continue
        agent = ' ttm:agent="vg"' if line.group else (' ttm:agent="v%d"' % line.voice if line.voice > 0 else ' ttm:agent="v0"')
        if not song.synced or line.time is None:
            paragraphs.append(('<p%s>' % agent, [html.escape(line.text)]))
            continue
        end = line.end if line.end is not None and line.end > line.time else line.time + max(2.0, len(line.text) / 10.0)
        paragraphs.append(('<p begin="%s" end="%s"%s>' % (_clock(line.time), _clock(end), agent), [_spans(line)]))
    body = "\n".join("      %s%s</p>" % (head, "".join(tail)) for head, tail in paragraphs)
    return """<?xml version="1.0" encoding="utf-8"?>
<tt xmlns="http://www.w3.org/ns/ttml"
    xmlns:ttm="http://www.w3.org/ns/ttml#metadata"
    xmlns:itunes="http://music.apple.com/lyric-ttml-extensions"
    itunes:timing="%s">
  <head>
    <metadata>
      <ttm:title>%s</ttm:title>
%s
      <itunes:source>%s</itunes:source>
      <itunes:source_url>%s</itunes:source_url>
      <itunes:credit>%s</itunes:credit>
      <itunes:credit_url>%s</itunes:credit_url>
      <itunes:saved_at>%d</itunes:saved_at>
      <itunes:synced>%s</itunes:synced>
    </metadata>
  </head>
  <body%s>
    <div>
%s
    </div>
  </body>
</tt>""" % (timing, html.escape(song.title or "Unknown"), "\n".join(agents), html.escape(song.source or "LyricFy"),
            html.escape(song.source_url or ""), html.escape(song.credit or ""), html.escape(song.credit_url or ""),
            int(song.saved_at), "true" if song.synced else "false",
            ' dur="%.3fs"' % song.length if song.length else "", body)


def read_meta(text):
    """source, source_url, credit, credit_url, saved_at, title from a cached TTML's head."""
    found = {}
    for key in ("source", "source_url", "credit", "credit_url", "saved_at"):
        match = re.search(r"<itunes:%s>(.*?)</itunes:%s>" % (key, key), text or "", re.DOTALL)
        found[key] = html.unescape(match.group(1)).strip() if match else ""
    match = re.search(r"<ttm:title>(.*?)</ttm:title>", text or "", re.DOTALL)
    found["title"] = html.unescape(match.group(1)).strip() if match else ""
    return found
