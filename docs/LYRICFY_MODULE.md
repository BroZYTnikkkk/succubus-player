# LyricFy 1.0 — the module, rewritten

LyricFy's author (@mrtwentis, Twentis) agreed on 2026-12-05 that LyricFy is rewritten from scratch as a Succubus
Player module: all of its features, none of its code run as is. The old plugin files (reference/lyricfy-0.27/LyricFy.plugin
and addons/) stay in the repository only as the reference for what it does; docs/lyricfy-inventory/ lists every
feature, setting and constant found in them.

## Why the rewrite

LyricFy's own screen measured 98% janky frames (median 73 ms) on the phone: a Python thread posts a tick to the UI
thread every 16-50 ms, and its add-ons run Python in ValueAnimator listeners on every frame, each touching dozens of
Java objects through JNI. Inside a Telegram client nothing per-frame may be Python.

## Shape

    modules/lyricfy/
        module.json        id lyricfy, version 1.x, entry succubus.py, dex lyricfy.dex
        succubus.py        setup(api): wires the parts below to the player
        lyricfy_py/        Python, never on the UI thread except to hand a finished result to a view
            text.py        comparing song names: similarity, version/part conflicts, the cache key
            model.py       the lyrics model; LRC, TTML, KRC, QRC, YRC, LYS, richsync in; TTML out
            search.py      seven services raced on a thread pool, the match score, late upgrade, retries
            cache.py       the TTML disk cache: same keys and files as LyricFy 0.27 (lyrics_cache/<sha256>.ttml), so
                           every text the old plugin found is still there
            saved.py       .lrc/.ttml files from Saved Messages (the old Importer)
            settings.py    the module's settings page in the player's settings
        java/src/lyricfy/  compiled by build_dex.py --module lyricfy into lyricfy.dex
            Pane.java      the lyrics view: lines drawn on one Canvas (StaticLayout per line, cached), the morph field,
                           the sweep, the depth blur, scrolling, taps; it reads the song's position itself every frame
            Field.java     the morph field: one curve for scale, alpha, colour, spacing and scroll
            Wheel.java     the "mill" for lyrics without timings
            Backdrop.java  the full-screen viewer's background: blurred cover, grain, vignette

## How it meets the player

- The player hands every Lyrics it shows (LyricsView.setLyrics, from tags, its cache, its search or LyricFy's) to
  the pane once; the pane draws over the client's LyricsView, which stays for its states (loading, not found,
  instrumental, the offer to search online).
- Search order inside exteraGram's LyricsRepository.request stays as in Succubus 0.60.1 (lyrics_more.py): LyricFy
  first, the client's providers after, the better of the two is kept.
- "Свой экран": the same pane, full screen, over the blurred cover.

## Host changes this needs

- module.json "dex": a DEX file of the module, loaded with InMemoryDexClassLoader whose parent is the player's own
  DEX loader (so module Java may use sculpt.* and the app's classes); Api.java_class(name).
- The entry may import its own package: the module folder is put on sys.path under succubus_mod_<id>.
- Api.settings(builder): the module's page in Settings -> Модули.

## State (2026-12-06, Succubus 0.61.0, LyricFy 1.0.0)

Run on the PC: text.py, model.py (round trip through its own TTML), cache.py, search.py, the race with its late
upgrade into the cache.
Run on the phone (exteraGram 13.2.2): the module loads with its DEX; the Pane over LyricsView (on a new song, on a
sheet opened over lyrics already loaded, while paused, after the module is reloaded under an open sheet); the cache
of LyricFy 0.27 read as it is; a fresh look-up (lrc.red by words in 5.3 s, then the LyricFy server as a late
upgrade); Saved Messages listed (in the background since); the settings page (choices, the sweep's own rows); the
full-screen viewer. 1.15 % janky frames over 15 s of playback with the pane (LyricFy 0.27: 98 %).
Fixed on the phone: rows whose display list the renderer dropped were never drawn again; the glow was cut into a box
by the lit text's clips (now a blurred copy of the lit part); a pane of an earlier load of the module is another
class (dropped); teardown removes the pane and shows the client's lines again.
Not seen yet: the refresh after a late upgrade on a playing song, a lyrics file actually in Saved Messages.
Not rewritten yet: AutoSync, Predict (word timings guessed for line-synced texts), Gestures, MoreVoices,
VisualFeatures (backdrop, grain, vignette) — see docs/lyricfy-inventory/.
