"""LyricFy's own tokenizer, the one its server handed out (syllables.py: pyphen dictionaries for English and
Russian, the server's engine for the rest), run here on the phone. Every line of a song LyricFy gives the player
is cut into sounds once, and lyricfy.Predict uses those cuts instead of its built-in guess when it times words."""

import threading

_lock = threading.Lock()
_engine = None  # the imported syllables module, False when it failed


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
    out = []
    word = -1
    last = 0
    for pair in cuts or ():
        start, end = int(pair[0]), int(pair[1])
        if not 0 <= start <= end <= len(text) or start < last:
            return None  # what the server's own check (vps_validate_spans) would turn down
        if word < 0 or any(c.isspace() for c in text[last:start]):
            word += 1
        out.append((start, end, word))
        last = end
    return out or None


def give(song, pane, log, need_predict=True, need_sounds=False):
    """Hands the cuts of needed lines of song to the pane's Predict, keyed by the line's text.
    Skipped entirely when both Predict and syllable highlighting are disabled."""
    if not need_predict and not need_sounds:
        return
    from java import jarray, jint
    seen = set()
    for line in song.lines:
        if line.words and not need_sounds:
            continue
        for text in (line.text, (line.text or "").strip()):
            if not text or text in seen:
                continue
            seen.add(text)
            cut = spans(text, log)
            if cut is None:
                continue
            flat = [value for triple in cut for value in triple]
            pane.syllables(text, jarray(jint)(flat))
