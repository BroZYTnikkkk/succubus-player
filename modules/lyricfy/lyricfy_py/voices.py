"""What LFy MoreVoices and LFy AutoSync did to a song before it was shown, rewritten: done on a copy each time the
player asks, so the cache keeps the text as it was found and the switches take effect at the next song.

brackets: "(yeah, yeah)" and "[oh]" inside a timed line become that line's backing vocals, with their own word timings;
    a line that is all brackets only loses them.
same_time: a line that starts with the one before it (or before it) is that line's backing vocals.
autosync: lyrics without timings stretched over the song, each line by its share of the letters (AutoSync's "tier 0":
    rough, but the lines move). Its microphone experiments are left out.
"""

import copy
import re

from .model import Line

_BRACKET = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]|（([^（）]*)）")  # the last: Chinese and Japanese texts
_NO_BRACKETS = str.maketrans("()[]（）", " " * 6)
_NO_SPACE_BEFORE = set(",.!?;:、。，．？！；：")
_LAT_CYR_CHAR = re.compile(r"[A-Za-z\u0400-\u04FF]")


def _group_sep(prev_piece, next_piece):
    """LFy MoreVoices separator: ', ' between Latin/Cyrillic groups, newline for CJK/other scripts."""
    a = prev_piece[-1:] if prev_piece else ""
    b = next_piece[:1] if next_piece else ""
    return ", " if (_LAT_CYR_CHAR.match(a) and _LAT_CYR_CHAR.match(b)) else "\n"


def apply(song, brackets=True, same_time=False, autosync=False, duration=0.0):
    """A changed copy of song, or song itself when nothing applies."""
    if song is None:
        return song
    work = None
    if autosync and not song.synced and duration and duration > 0:
        work = copy.deepcopy(song)
        _autosync(work, float(duration))
    if not (work or song).synced or not (brackets or same_time):
        return work or song
    work = work or copy.deepcopy(song)
    if brackets:
        work.lines = _brackets(work.lines)
    if same_time:
        _same_time(work.lines)
    return work


# -- AutoSync

def _autosync(song, duration):
    weights = [max(1, len(line.text.strip())) for line in song.lines]
    total = float(sum(weights)) or 1.0
    t = 0.0
    for line, weight in zip(song.lines, weights):
        line.time = round(t, 2)
        t += duration * weight / total
        line.end = round(t, 2)
        line.words = []
    song.lines = [line for line in song.lines if line.text.strip()]
    song.synced = True


# -- backing vocals from lines sung at once

def _same_time(lines):
    for i in range(1, len(lines)):
        line, before = lines[i], lines[i - 1]
        if line.bg or before.bg or line.time is None or before.time is None:
            continue
        if line.time <= before.time + 0.01 and not (i + 1 < len(lines) and lines[i + 1].bg):
            line.bg = True


# -- backing vocals from brackets

def _clean(text, drop):
    """text without the ranges in drop, spaces collapsed, no space before punctuation, stripped:
    (new text, {old index: new index})."""
    out = []  # (char, old index)
    ranges = iter(sorted(drop))
    current = next(ranges, None)
    for i, c in enumerate(text):
        while current is not None and i >= current[1]:
            current = next(ranges, None)
        if current is not None and current[0] <= i < current[1]:
            continue
        if c.isspace():
            if out and out[-1][0] == " ":
                continue
            out.append((" ", i))
            continue
        if c in _NO_SPACE_BEFORE and out and out[-1][0] == " ":
            out.pop()
        out.append((c, i))
    while out and out[0][0] == " ":
        out.pop(0)
    while out and out[-1][0] == " ":
        out.pop()
    return "".join(c for c, _ in out), {old: new for new, (_, old) in enumerate(out)}


def _map_words(words, mapping, keep=lambda a: True):
    found = []
    for start, end, a, b in words:
        if not keep(a):
            continue
        inside = [mapping[i] for i in range(a, b) if i in mapping]
        if inside:
            found.append((start, end, inside[0], inside[-1] + 1))
    return found


def _brackets(lines):
    out = []
    for index, line in enumerate(lines):
        has_backing = index + 1 < len(lines) and lines[index + 1].bg
        if line.bg or line.voice > 0 or line.time is None or has_backing or not _BRACKET.search(line.text):
            out.append(line)
            continue
        text = line.text
        groups = [(m.start(), m.end()) for m in _BRACKET.finditer(text)]
        main, mapping = _clean(text, groups)
        if not main.strip():
            # all brackets: they go, the words stay on the line
            joined, mapping = _clean(text.translate(_NO_BRACKETS), [])
            line.text = joined
            line.words = _map_words(line.words, mapping)
            out.append(line)
            continue
        # the backing line: "(first, second)" or newline-separated for CJK, each group's words moved into it
        pieces = []
        seps = []
        back_words = []
        cursor = 1  # after "("
        for gi, (rs, re_) in enumerate(groups):
            inner = text[rs + 1:re_ - 1]
            lead = len(inner) - len(inner.lstrip())
            body = inner.strip()
            if not body:
                continue
            if pieces:
                sep = _group_sep(pieces[-1], body)
                seps.append(sep)
                cursor += len(sep)
            offset = rs + 1 + lead
            for start, end, a, b in line.words:
                if rs <= a < re_:
                    na = max(0, a - offset) + cursor
                    nb = min(len(body), max(a - offset + 1, b - offset)) + cursor
                    back_words.append([start, end, na, max(na + 1, nb)])
            pieces.append(body)
            cursor += len(body)
        if not pieces:
            line.text = main
            line.words = _map_words(line.words, mapping)
            out.append(line)
            continue
        joined_pieces = pieces[0]
        for sep, piece in zip(seps, pieces[1:]):
            joined_pieces += sep + piece
        back_text = "(" + joined_pieces + ")"
        if back_words:
            if back_words[0][2] == 1:
                back_words[0][2] = 0  # the first word takes the "(" when it starts at the first group
            if back_words[-1][3] == len(back_text) - 1:
                back_words[-1][3] = len(back_text)  # and the last takes ")" when it ends at the last group
        line.text = main
        line.words = _map_words(line.words, mapping, keep=lambda a: not any(rs <= a < re_ for rs, re_ in groups))
        out.append(line)
        back = Line(line.time, back_text, [tuple(w) for w in back_words], end=line.end, voice=line.voice, bg=True)
        back.group = line.group
        out.append(back)
    return out
