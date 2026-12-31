"""LyricFy's own tokenizer, the one its server handed out (syllables.py: pyphen dictionaries for English and
Russian, the server's engine for the rest), run here on the phone, with optional VPS /tokenize pre-pass and strict
graceful fallback. Every line of a song LyricFy gives the player is cut into sounds once, and lyricfy.Predict uses
those cuts instead of its built-in guess when it times words."""

import re
import threading
import time

REMOTE_TIMEOUT = 4.0
REMOTE_COOLDOWN = 60.0

_lock = threading.Lock()
_engine = None  # the imported syllables module, False when it failed
_remote_cooldown_until = 0.0


def engine(log):
    global _engine
    with _lock:
        if _engine is None:
            try:
                from . import syllables
                _engine = syllables
            except Exception as e:
                log("syllables: %s" % e)
                _engine = False
        return _engine or None


def warm(log):
    """The dictionaries read ahead of the first song. On a background thread."""
    found = engine(log)
    if found is not None:
        found._hyph_dicts()


def _is_russian(text):
    """Heuristic language flag for VPS /tokenize payload (ru: bool)."""
    cyr = lat = 0
    for ch in text or "":
        code = ord(ch)
        if 0x0400 <= code <= 0x04FF:
            cyr += 1
        elif 0x41 <= code <= 0x5A or 0x61 <= code <= 0x7A:
            lat += 1
    return cyr > 0 and cyr >= lat


def _to_word_triples(text, cuts):
    """Validates [[start, end], ...] cuts against text and attaches word indices."""
    if not text or not cuts:
        return None
    out = []
    word = -1
    last = 0
    for pair in cuts:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            return None
        try:
            start, end = int(pair[0]), int(pair[1])
        except (TypeError, ValueError):
            return None
        if not 0 <= start <= end <= len(text) or start < last:
            return None  # what the server's own check (vps_validate_spans) would turn down
        if word < 0 or any(c.isspace() for c in text[last:start]):
            word += 1
        out.append((start, end, word))
        last = end
    return out or None


def spans(text, log):
    """[(start, end, word)] for one line, word counted by the spaces between sounds; None when it cannot."""
    found = engine(log)
    if found is None or not text or not text.strip():
        return None
    try:
        cuts = found.tokenize_line(text, None)
    except Exception as e:
        log("tokenize: %s" % e)
        return None
    return _to_word_triples(text, cuts)


def remote_tokenize(texts, server_url, log, timeout=REMOTE_TIMEOUT, post=None):
    """Optional VPS batch tokenization: POST {server_url}/tokenize with {"lines": [{"text": ..., "ru": bool}]}.
    Returns {text: [(start, end, word), ...]} for valid entries, or {} on any error (strict graceful fallback)."""
    global _remote_cooldown_until
    if not texts or not server_url:
        return {}
    if post is None and time.time() < _remote_cooldown_until:
        return {}
    base = re.sub(r"/(search|health|tokenize)?/*$", "", str(server_url).strip())
    if not base:
        return {}
    payload = {"lines": [{"text": t, "ru": _is_russian(t)} for t in texts]}
    try:
        if post is not None:
            response = post(base + "/tokenize", json=payload, timeout=timeout)
        else:
            from . import search
            response = search._http().post(base + "/tokenize", json=payload, timeout=timeout)
        if response is None or getattr(response, "status_code", 0) != 200:
            if post is None:
                _remote_cooldown_until = time.time() + REMOTE_COOLDOWN
            return {}
        data = response.json()
    except Exception as e:
        if post is None:
            _remote_cooldown_until = time.time() + REMOTE_COOLDOWN
        log("remote tokenize: %s" % e)
        return {}
    if isinstance(data, dict):
        results = data.get("results")
        if results is None:
            results = data.get("spans")
    elif isinstance(data, list):
        results = data
    else:
        results = None
    if not isinstance(results, list) or len(results) != len(texts):
        return {}
    out = {}
    for text, cuts in zip(texts, results):
        triples = _to_word_triples(text, cuts)
        if triples is not None:
            out[text] = triples
    return out


def _pack_ints(flat):
    try:
        from java import jarray, jint
        return jarray(jint)(flat)
    except ImportError:
        return list(flat)


def give(song, pane, log, need_predict=True, need_sounds=False, remote=False, server_url="", post=None):
    """Hands the cuts of needed lines of song to the pane's Predict, keyed by the line's text.
    Skipped entirely when both Predict and syllable highlighting are disabled (PERF-04).
    Runs off the UI thread; optionally queries VPS /tokenize with strict fallback to local syllables.py."""
    if not need_predict and not need_sounds:
        return
    seen = set()
    ordered = []
    for line in song.lines:
        if line.words and not need_sounds:
            continue
        for text in (line.text, (line.text or "").strip()):
            if not text or text in seen:
                continue
            seen.add(text)
            ordered.append(text)
    if not ordered:
        return
    remote_map = remote_tokenize(ordered, server_url, log, post=post) if (remote and server_url) else {}
    for text in ordered:
        cut = remote_map.get(text)
        if cut is None:
            cut = spans(text, log)
        if cut is None:
            continue
        flat = [value for triple in cut for value in triple]
        pane.syllables(text, _pack_ints(flat))
