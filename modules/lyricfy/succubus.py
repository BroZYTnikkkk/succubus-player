# LyricFy module for Succubus Player: the glue between the player and LyricFy's own code.

"""What LyricFy gives the player.

lyrics_source: LyricFy's lookup (its cache, the user's .lrc in Saved Messages, its search addon, its server) for the
    player's own lyrics screen. The player calls it on exteraGram's lyrics thread before the client's own search; it
    returns the lyrics as TTML, which exteraGram reads with words, voices and backing lines, and as plain text for
    lyrics without timings (exteraGram's TTML reader drops lines that have no begin time).
lyrics_viewer: LyricFy's full-screen viewer (the button in the player's lyrics, or "Экран текста: LyricFy").

And one change to how LyricFy runs, made from here so its own file stays as its author wrote it: its preload of the
current and next song (preload_current_and_next) is called on the UI thread several times per song change, and its
cache_get reads and parses the TTML from disk there. Inside the player it runs once, on a thread of its own, and skips
a song the player is already looking up; the player's lookup waits for a preload of the same song instead of searching
twice.
"""

import threading
import time

PRELOAD_DELAY = 0.35  # the burst of calls that comes with one song change (playMessage, setPlaylist...) becomes one
JOIN_PRELOAD = 8.0  # seconds a lookup waits for LyricFy's own preload of the same song

_undo = []


def setup(api):
    found = {}
    inflight = set()  # cache keys the player is looking up right now
    state = {"queued": False}

    class Namespace:
        """LyricFy.plugin's globals as attributes. Not sys.modules[type(core).__module__]: the file sets
        __name__ = "LyricFy" (its display name), so its classes' __module__ names no module."""

        def __init__(self, globals_):
            self.__dict__["_g"] = globals_

        def __getattr__(self, name):
            try:
                return self._g[name]
            except KeyError:
                raise AttributeError(name)

    def code(instance):
        """The namespace LyricFy.plugin ran in: its TrackInfo, LyricsResult and helpers."""
        kind = type(instance)
        if found.get("kind") is not kind:
            found.clear()
            for value in vars(kind).values():
                function = getattr(value, "__func__", value)
                if hasattr(function, "__globals__") and "TrackInfo" in function.__globals__:
                    found.update(kind=kind, space=Namespace(function.__globals__))
                    break
        return found.get("space")

    def preload_off_ui(instance):
        """LyricFy's preload_current_and_next, moved off the UI thread (see the module's doc)."""
        if getattr(instance, "_succubus_preload", False):
            return
        lyricfy = code(instance)
        if lyricfy is None:
            return

        def run():
            time.sleep(PRELOAD_DELAY)
            state["queued"] = False
            try:
                if not lyricfy.is_music():
                    return
                for track in (lyricfy.get_current_track_info(), lyricfy.get_next_track_info()):
                    if track is not None and track.query and track.cache_key not in inflight:
                        instance.preload_track(track)
            except Exception as e:
                api.log("preload: %s" % e)

        def soon():
            if not state["queued"]:
                state["queued"] = True
                threading.Thread(target=run, name="succubus-lyricfy-preload", daemon=True).start()

        instance.preload_current_and_next = soon  # MediaPlayHook and the player-alert hooks call it on the instance
        instance._succubus_preload = True

        def undo():
            try:
                del instance.preload_current_and_next
                instance._succubus_preload = False
            except Exception:
                pass

        _undo.append(undo)

    def core():
        instance = api.host.plugin_instance("lyricfy", "lyricfy")
        if instance is None:
            api.log("the LyricFy core is not loaded")
        else:
            preload_off_ui(instance)
        return instance

    def open_viewer():
        instance = core()
        if instance is not None:
            instance._open_lyrics_viewer_or_prompt()

    def cached(instance, lyricfy, track):
        try:
            item = instance.cache_get(track.cache_key)
            return lyricfy.LyricsResult.from_cache(item) if item else None
        except Exception as e:
            api.log("cache: %s" % e)
            return None

    def search(instance, lyricfy, track):
        reg = lyricfy._get_registry()
        steps = [getattr(reg, "saved_messages_lrc_provider", None) if reg is not None else None,
                 getattr(reg, "lyrics_search_provider", None) if reg is not None else None,
                 instance._try_vps_search]
        for step in steps:
            if step is None:
                continue
            try:
                data = step(track)
            except Exception as e:
                api.log("%s: %s" % (getattr(step, "__name__", "search"), e))
                continue
            result = lyricfy._lyrics_result_from_search_dict(track, data) if data else None
            if result is not None:
                try:
                    instance.cache_put(track.cache_key, result.to_cache())
                except Exception:
                    pass
                return result
        return None

    def find(title, artist, duration, cache_only=False):
        """{"ttml", "plain", "source", "words", "synced"} or None. Blocks: call off the UI thread."""
        instance = core()
        lyricfy = code(instance) if instance is not None else None
        if lyricfy is None or not title:
            return None
        track = lyricfy.TrackInfo(title, artist or "", float(duration or 0))
        key = track.cache_key
        result = cached(instance, lyricfy, track)
        if result is None and not cache_only:
            preload = (getattr(instance, "_active_preloads", None) or {}).get(key)
            if preload is not None and preload.is_alive():
                preload.join(JOIN_PRELOAD)  # LyricFy is already looking for this song: its answer, not a second search
                result = cached(instance, lyricfy, track)
            else:
                inflight.add(key)
                try:
                    result = search(instance, lyricfy, track)
                finally:
                    inflight.discard(key)
        if result is None or not result.lines:
            return None
        item = result.to_cache()
        words = bool(result.synced) and any(line.get("word_spans") for line in result.lines)
        plain = "\n".join(str(line.get("text") or "").strip() for line in result.lines
                          if not line.get("pause") and not line.get("bg"))
        return {"ttml": lyricfy._lyrics_to_ttml(item), "plain": plain.strip(),
                "source": "LyricFy · %s" % (result.source or "?"), "words": words, "synced": bool(result.synced)}

    api.provide("lyrics_viewer", open_viewer)
    api.provide("lyrics_source", find)
    core()  # the preload moves off the UI thread now, not at the first lookup


def teardown():
    while _undo:
        _undo.pop()()
