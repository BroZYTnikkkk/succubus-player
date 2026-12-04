# LyricFy module for Succubus Player: the glue between the player and LyricFy's own code.

"""The player's lyrics button opens LyricFy's viewer when "Экран текста" is LyricFy (Settings -> Lyrics)."""


def setup(api):
    def open_viewer():
        core = api.host.plugin_instance("lyricfy", "lyricfy")
        if core is None:
            api.log("the LyricFy core is not loaded")
            return
        core._open_lyrics_viewer_or_prompt()

    api.provide("lyrics_viewer", open_viewer)


def teardown():
    pass
