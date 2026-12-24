# LyricFy 1.0 — the module, rewritten

LyricFy's author (@mrtwentis, Twentis) agreed on 2026-12-05 that LyricFy is rewritten from scratch as a Succubus
Player module: all of its features, none of its code run as is. The old plugin files (reference/lyricfy-0.27/LyricFy.plugin
and addons/) stay in the repository only as the reference for what it does; docs/lyricfy-inventory/ lists every
feature, setting and constant found in them.

Working knowledge base for maintaining and extending `modules/lyricfy/`: see [`docs/lyricfy/`](./lyricfy/README.md)
([`PITFALLS.md`](./lyricfy/PITFALLS.md), [`KNOWN_FAILURES.md`](./lyricfy/KNOWN_FAILURES.md),
[`AUDIT.md`](./lyricfy/AUDIT.md), [`BACKLOG.md`](./lyricfy/BACKLOG.md)).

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
- "Свой экран": the same pane, full screen, over the blurred cover. Its corner button shows only over a ready text.
- The buttons under the lines (LyricFy 1.7.0, BroNik 2026-12-11): ↻ goes round every text the services gave (searched
  once, kept 15 minutes); ♡ pins a text: ↻ over a pinned one shows the other only until the lyrics close (the player
  calls "lyrics_closed" when its screen leaves the lyrics, 0.91 on) or the song plays again, the last liked text is
  the pinned one; ⊖ asks for a second press within 4 s, then turns the text down for good. When every text is turned
  down, the bans start over and all of them show again.
- "Сохранить текст в песню" is a line under the last line of the pane (for a song on the phone, players 0.82 on),
  `Pane.saving(text, tap, hold)`; the song menu no longer has it. Since 1.7.2 a tap writes the very text on the screen
  (`sculpt/lyrics_save.py`, `shown_text`: the client's own lines, backing vocals in brackets; 13.1's words and backing
  lines come from `PaneLink.extras`), with no search, in the form and place chosen last; a long press asks for them. A
  text asked for over a pinned one becomes the pinned one when it is saved. Players before 0.92 keep their old sheet.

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

## The add-ons (LyricFy 1.1.0)

What LyricFy 0.27's add-ons did, rewritten into the module. Where it runs decides what it covers: the Python side
changes a song LyricFy found before the player gets it; the Java side (lyricfy.Pane) works on whatever lyrics the pane
shows.

- **Predict** (`java/src/lyricfy/Predict.java`, `Pane.predict`): words for lines that only have a start. Its embedded
  tokenizer (vowel groups, the silent e, Cyrillic й/ь/ъ, CJK one sound a character, numbers digit by digit or whole from
  five digits) and its timing model: a block's shortest sound (P10, or the song's P15), the pause after a line
  (`0.6 * (1 - occupancy)`), later sounds longer (`((i+1)/n)^0.5`), a 0.07 s floor, a 15 % gap between sounds, repeats
  sung alike and laid out after a repeat that has real words. "Подсветка по слогам" also cuts real word timings into
  syllables. Off by default, as in LyricFy. The server's syllable pack (`lyricfy_py/syllables.py`: pyphen dictionaries
  for English and Russian, the server's engine for the rest) runs inside the module now: every line of a song LyricFy
  finds is cut by it (`lyricfy_py/tokens.py`) and Predict uses those cuts before its own. Left out: rhyme groups
  (an experiment in LyricFy), the back-vocal curves, the evaluator, JOIN borrowing between lines.
- **MoreVoices** (`lyricfy_py/voices.py`, `Pane.layoutRows`, `Pane.drawLit`): "(yeah, yeah)" and "[oh]" in a timed line
  become its backing line with their own word timings (on by default); a line that starts with the one before is its
  backing (off); the backing line lights by its words; its brightness and size are settings; the second voice goes to
  the other side only when it has two lines or more. Left out: centring a third voice or an ensemble, which exteraGram's
  Lyrics does not tell apart (it knows two voices).
- **Gestures** (`Pane.onTouchEvent` and below): a tap seeks (after 340 ms, so a double tap can still come), a double tap
  on the current line pauses, on another line seeks and plays, off the lines plays or pauses; a tap between lines takes
  the nearest within 48 dp; a swipe left plays the next song, right goes to the start or, in the first 3 s, the song
  before; holding the current line (400 ms) and dragging scrubs line by line (dead zone 12 dp, up to 28 lines/s,
  `frac^1.5`, ratchet of one line), with haptics, a pill behind the target line, every line full size and sharp, the
  song paused while dragging and played again after. Left out: the edge strips that caught swipes on the loading and
  error screens (the pane is not there then).
- **VisualFeatures**: a shadow under the still text (radius setting, everywhere); in the full-screen viewer the song's
  blurred cover (the player's own backdrop bitmap) under the lines, with black over it, a 9-stop cosine vignette and
  grain (`Pane.drawBackdrop`). Not over the player's own screen: the pane covers only the lyrics' part of it, and an
  overlay ending at its edges shows. Left out: LyricFy's own cover search (iTunes, Deezer, YouTube), quality profiles,
  cover zoom and fade, depth blur of pause icons. The player has its own cover and backdrop.
- **AutoSync** (`voices.py`): lyrics without timings stretched over the song by their letters (its "tier 0"), off by
  default. Left out: the microphone experiments (they record the room, not the song).

The pane also stopped freezing after a pause: while still it looks at the player every 200 ms (`Pane.watch`) and
draws again when the song plays, changes or jumps.

Checked on the phone (2026-12-06, exteraGram, KILLSWITCH by Au/Ra, a line-synced LRCLIB text): Predict guessed all
41 lines and lit them word by word; a double tap on the current line paused, on empty space played and paused; the
viewer showed the cover, vignette and grain and followed the player; scrubbing stepped to the last line with the pill
and flat lines; the settings page shows every new section. Not seen yet: a swipe (it would change the song), the
bracket split and AutoSync on a real song, syllable lighting.

## Sources (1.9.6 to 1.9.8, 2026-12-24)

- **lrc.red** (`binilyrics`): its texts lie by ISRC and its own search misses many songs it has, so the ISRC is asked
  of Deezer's open search first (name, artist and ±4 s must match: its first hit can be a cover), then `/s/<ISRC>.ttml`.
  It writes many Russian artists in Latin letters (Scriptonite): `text._same_sound` compares names across alphabets
  (0.85 at least: at 0.8 "Каста" was Basta). Since 1.9.8 the ISRC in the song's own tags goes first (`filetags.py`:
  the playing file, else the library's song of the same name, artist and length); a wrong one there is told only by
  the length in the TTML's `<body dur>`.
- **Binimum** is not asked any more (1.9.8): its answers are links to lrc.red. Of 28 songs it had none lrc.red missed;
  one ("Numb") it gave by syllables and lrc.red by words. `NAMES` keeps it for texts already in the cache.
- **Length** (1.9.8): `Song.length` is the recording's own. A timed text over 4 s off gets the tier `OTHER_LENGTH`
  (0.5: over plain text, under any that fits) and waits 4 s for one that fits. Nothing is thrown away for it.
- **LyricFy's server** answers before all its sources did (`word_search_complete: false`) and goes on looking:
  `Race.ask_again` asks it again after 6, 15 and 30 s until it is done. It gets the ISRC too (`isrc=`).
- **A text saved from a service says so** (P-187, the player's `sculpt/lyrics_save.py`): the first line is
  `[re:Succubus Player; <service>; <crc32 of the rest>]`. The client (`Lyrics.META`) and LyricFy pass over it, in a
  plain text too. `source_of` gives None for a text edited anywhere or without the line: that one is the listener's
  and nothing replaces it. A service's own steps back when LyricFy has a better one (`lyrics_better` for the tags,
  `LyricFy.song` for a .lrc beside the song); the file itself is never written without a tap.
- **LRCLIB**: `/api/search` already carries `hasWordSync` and `lyricsfile` (YAML), read by `model.parse_lyricsfile`.
- **Every text names its source** (1.9.7): `PaneLink.source_line` from `Lyrics.provider` ("the song's file" for source 0), drawn by
  `Pane.creditY` after the song's own last line, in an endless text over the next song's name; the last song keeps its line
  (`pastLinked`) while its lines are seen. "LyricFy" is a service too: the module's own server.
- **Unison** must be credited with links to the song and to who sent the text in (apps have until 2027-02-07):
  `Song.credit`, `PaneLink.send_credit`, `Pane.credit`. A new method of `lyricfy.Pane` also needs a line in
  `Pane.SIGNATURES` (succubus.py), or Python does not see it.
