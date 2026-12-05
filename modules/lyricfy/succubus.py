# LyricFy module for Succubus Player: the glue between the player and LyricFy's own code.

"""What LyricFy gives the player.

lyrics_source: LyricFy's lookup (its cache, the user's .lrc in Saved Messages, its search addon, its server) for the
    player's own lyrics screen. The player calls it on exteraGram's lyrics thread when the client's search found no
    text timed by words; it returns the lyrics as TTML, which exteraGram reads with words, voices and backing lines.
lyrics_viewer: LyricFy's full-screen viewer (the button in the player's lyrics, or "Экран текста: LyricFy").
"""

import sys


def setup(api):
    def core():
        instance = api.host.plugin_instance("lyricfy", "lyricfy")
        if instance is None:
            api.log("the LyricFy core is not loaded")
        return instance

    def code(instance):
        """The namespace LyricFy.plugin ran in: its TrackInfo, LyricsResult and helpers."""
        return sys.modules.get(type(instance).__module__)

    def open_viewer():
        instance = core()
        if instance is not None:
            instance._open_lyrics_viewer_or_prompt()

    def find(title, artist, duration, cache_only=False):
        """{"ttml", "source", "words", "synced"} or None. Blocks: call off the UI thread."""
        instance = core()
        lyricfy = code(instance) if instance is not None else None
        if lyricfy is None or not title:
            return None
        track = lyricfy.TrackInfo(title, artist or "", float(duration or 0))
        result = None
        try:
            cached = instance.cache_get(track.cache_key)
            result = lyricfy.LyricsResult.from_cache(cached) if cached else None
        except Exception as e:
            api.log("cache: %s" % e)
        if result is None and not cache_only:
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
                    break
        if result is None or not result.lines:
            return None
        item = result.to_cache()
        words = bool(result.synced) and any(line.get("word_spans") for line in result.lines)
        return {"ttml": lyricfy._lyrics_to_ttml(item), "source": "LyricFy · %s" % (result.source or "?"),
                "words": words, "synced": bool(result.synced)}

    api.provide("lyrics_viewer", open_viewer)
    api.provide("lyrics_source", find)


def teardown():
    pass
