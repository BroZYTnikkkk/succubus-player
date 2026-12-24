# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Searches that answer sooner (BroNik 2026-12-23, P-237).

An extension's search is JavaScript that asks its service one address after another: Deezer's asks for songs, albums,
artists and playlists, 200 ms each. The addresses of two searches differ only in the words, so the next search asks for
all of them at once, and the extension gets each answer when it comes to it. What it asks for differently goes the usual
way, and an extension whose addresses are never the same is left alone.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, quote_plus, urlsplit

MOST = 6  # addresses asked at once
MISSES = 2  # searches in a row that used nothing asked ahead: no more of it
WORDS = "\0"


def spellings(query):
    """How the words may stand in an address: encodeURIComponent, a form's +, everything encoded."""
    return [quote(query, safe="!~*'()"), quote_plus(query), quote(query, safe="")]


def template(url, query):
    """(address without the words, which spelling), or None when the words are not there or could be something else."""
    parts = urlsplit(url)
    start = url.find(parts.netloc) + len(parts.netloc)
    head, tail = url[:start], url[start:]
    for which, words in enumerate(spellings(query)):
        if words and tail.count(words) == 1:
            return head + tail.replace(words, WORDS), which
    return None


def key_of(args):
    return json.dumps(args, sort_keys=True, default=str)


class Ahead:
    """The addresses each search has asked for, by extension and filter."""

    def __init__(self):
        self.known = {}  # (ext, filter) -> [(template, spelling, the request's other arguments)]
        self.misses = {}

    def begin(self, place, query, ask):
        """A search starts. ask(args) makes one request. None: nothing is known yet, it only learns."""
        search = Search(place, query)
        known = self.known.get(place) or []
        if known and self.misses.get(place, 0) < MISSES:
            pool = ThreadPoolExecutor(max_workers=min(MOST, len(known)), thread_name_prefix="mornye-ahead")
            words = spellings(query)
            for url, which, rest in known[:MOST]:
                args = [url.replace(WORDS, words[which])] + rest
                search.early[key_of(args)] = pool.submit(ask, args)
            pool.shutdown(wait=False)  # its threads end with their requests
        return search

    def end(self, search):
        place = search.place
        if search.early or search.used:
            self.misses[place] = 0 if search.used else self.misses.get(place, 0) + 1
        if search.asked:
            self.known[place] = search.asked


class Search:
    def __init__(self, place, query):
        self.place = place
        self.query = query
        self.asked = []
        self.early = {}
        self.used = 0


    def answer(self, args, wait):
        """The answer asked for ahead, or None: the request goes the usual way. args: h_request's, the address first."""
        url, method, body = str(args[0]), str(args[1] or "GET").upper(), args[2]
        if method == "GET" and not body:
            found = template(url, self.query)
            if found is not None and len(self.asked) < MOST:
                self.asked.append((found[0], found[1], list(args[1:])))
        future = self.early.pop(key_of(list(args)), None)
        if future is None:
            return None
        try:
            answer = future.result(timeout=wait)
        except Exception:
            return None
        if not isinstance(answer, dict) or answer.get("error"):
            return None
        self.used += 1
        return answer
