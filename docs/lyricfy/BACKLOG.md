# LyricFY Module Backlog & Roadmap

Consolidated roadmap for `modules/lyricfy/` (**LyricFY — «Lyric For You · Reborn»**), updated for **`0.1.0-beta.1`** and enriched with open tasks, plans, and ideas migrated from the legacy LyricFy project (`agent_state.md`, `docs/plans/`, `docs/handoffs/IDEAS.md`, `docs/audits/2026-11-08/`).

> **Principle:** Adapt behavior cleanly into one unified module (`modules/lyricfy/`, Java DEX for all per-frame work; Python off the UI thread). Do **not** copy legacy `.plugin` code or revive multi-addon plugins. High-level tracking across Succubus Player lives in [`ROADMAP.md`](../../ROADMAP.md).

---

## Completed Baseline · Reborn `0.1.0-beta.1`

Everything shipped in the `Reborn` rewrite (`0.1.0-dev.1..10` → signed pre-release **`lyricfy-beta` / `0.1.0-beta.1`**, tag `lyricfy-v0.1.0-beta.1`, keeping public `modules/index.json` on `1.9.8`):

- [x] **Modular Java engine (replacing legacy 3,825-line `Pane.java`)**: `Spring.java`, `LyricsConfig.java`, `LyricsModel.java`, `LyricsLayout.java`, `LyricsMath.java`, `LyricsRenderer.java`, `LyricsTouch.java`, `BackdropView.java`, `FontMorph.java`, and thin `Pane.java` facade (100% compatible with `Pane.SIGNATURES` and `fit()`).
- [x] **Dynamic typography & font morphing**: per-wave dynamic weight (`min → max`) for main text and backing vocals (system variable font scan + 25-step ramp + `PathMeasure` bridge verified via real `measureText`), custom `fvar`/`wght` OpenType parser with static-font toast warning, two-font `PathMeasure` vector morphing, multi-script custom fonts, and ligature fix (`-liga` + cluster merge).
- [x] **Fluid wave, scroll & backdrop**: unclamped `smoothstep` proportional wave/weight curves, dynamic line-synced and `fadeOut` pacing (no fixed ~140 ms `activeMixSpring` cap), glow & fluid mesh backdrop (`AGSL` + `RhythmTap`), immersive viewer mode, stronger above-center blur, and endless-lyrics stability fixes.
- [x] **Non-visual & search parity**: 4-tier quality judge (`syllable > word > line > plain`), sequential/parallel 7-service search (`search.py`), offline cache upgrade & RAM next-track prewarm, optional `/tokenize` pre-pass with graceful fallback (`tokens.py`), MoreVoices ensemble/3rd-voice alignment, text case options (`P_CAP_FIRST`, `P_ALL_CAPS`, `P_ALL_CAPS_NO_BG`), auto pause rows (`P_AUTO_PAUSE`), full-duration pause glyph, configurable scroll timings, and exposed advanced tuning knobs.
- [x] **Predict v2 foundations (in `Predict.java`)**: `effectiveWindow`, `joinPlan`, optional rhyme-pair tempo stabilization (`rhymeSync`), and `SOUND_GAP_SHARE = 0.0` (E5 off).
- [x] **Diagnostics & release channels**: in-memory ring buffer (400 events) + debug export; automated `lyricfy-dev` GitHub CI; signed `<id>-beta` pre-release channel in `sculpt/modules/host.py` & `modules_ui.py` (`pack_sbm.py --catalog-json --sign`); **36/36** LyricFY tests + **8/8** host beta/dev channel tests passing.
- [x] **Migrated & retired legacy items** (closed or superseded by `Reborn`):
  - Scrub-by-hold gesture (ported natively into `LyricsTouch.java`).
  - GitHub Releases distribution with `semver` channels & rollback (`<id>-beta` / `<id>-dev`).
  - Legacy Python core stabilization (`LineState`, `KF-13` self-deadlock, `KF-11` VPS disk full, legacy `Wave 6.3` / `Track A` / `Track B`).
  - Phase 1 audit leaks/jank/bugs (`LEAK-01..06`, `PERF-01..05`, `BUG-01..09`) — superseded by clean Java rewrite (verify on device below).

---

## Phase 0 · Completed — Full Legacy Python → Clean Java Parity (`P-268`, shipped in `0.1.0-beta.2`)

**Status: Completed (2027-01-01, `lyricfy-dev` `c276a6d`, tag `lyricfy-v0.1.0-beta.2`, signed `lyricfy-beta`, 36/36 tests green).**
Cross-check `modules/lyricfy/` (`0.1.0-beta.1`) against every specification in `docs/lyricfy-inventory/` and rewrite all missing user-visible functions from legacy Python LyricFy & its add-ons **from scratch in Java DEX** (zero legacy `.plugin` code copied, zero per-frame Python on UI thread; thin `lyricfy_py/` glue only for non-UI search/import/parsing).

- [x] **Gap matrix audit** (`docs/lyricfy-inventory/` → `Reborn 0.1.0-beta.1`): mark each feature of `LyricFy`, `AnimFeatures`, `VisualFeatures`, `OnlySweep`, `Gestures`, `MoreVoices`, `Predict`, `LyricSearch`, and `Importer` as *ported / partial / missing*.
- [x] **Visual & Backdrop parity (`VisualFeatures` → `BackdropView.java`, `LyricsRenderer.java`)**: cover crossfade & fade-to-black on track change, cover edge zoom (100–125%), backdrop quality profiles, pause-icon depth blur, hole-punched shadows / `scrub flat` transition.
- [x] **Animation & Sweep parity (`AnimFeatures`, `OnlySweep` → `LyricsRenderer.java`, `LyricsLayout.java`, `LyricsMath.java`)**: proactive spacing compensation & smooth chain disconnect, late-activation catch-up on mid-track open/seek, animation-only sync offset (`Off` / `Overlay` / `Replace`), multi-line wrapped sweep nuances, `Kinetic` / `Morph` / `Wheel` edge cases.
- [x] **Gestures parity (`Gestures` → `LyricsTouch.java`)**: single/double-tap matrix (active / inactive / empty area), expanded tap targets, edge priority swipe zones, scrub target pill & haptic rules.
- [x] **Non-UI parity (`MoreVoices`, `LyricSearch`, `Importer`, `Predict`)**: close any remaining small feature/setting gaps cleanly in `lyricfy_py/` and `Predict.java` (experimental audio `AutoSync` stays out of scope under `P-266`).
- [x] **Exit criteria**: exact-timing wake + 6 freeze fixes + full P-268 Java parity implemented, `lyricfy.dex` built (185 516 B, 27 classes), `tests/lyricfy/test_lyricfy.py` 36/36 green, published signed **`0.1.0-beta.2`** to `lyricfy-beta`.

---

## Phase 1 · Field Verification & Current Polishing (`P-14`, `B48`, `P-13`)

Active checks carried over from `agent_state.md` and `ROADMAP.md` for **`0.1.0-beta.2`** on device:

- [ ] **On-device verification of `0.1.0-beta.2` (Reborn)** (`P-14`):
  - Exact-timing word/backing-vocal hit accuracy (incl. 1.5x/2x speed & rapid line clusters), zero playback freezes (`heldP`/unfocused/stuck touch/`FontMorph`/`BackdropView`), hole-punched shadows (`P_SHADOW`), Classic Sweep (`P_BRIGHTNESS=1`), 3D Wheel untimed scroll (`P_WHEEL`), and edge swipe zones.
  - Smoothness of dynamic font weight transitions (system variable font & `PathMeasure` fallback) and proportional `smoothstep` wave across short/long words and line-synced tracks.
  - Pause glyph timeline (lit/hold/tail) in all brightness modes including `None` (`P_BRIGHTNESS == 2`) — migrated from legacy AF 0.19.12 verification.
  - Immersive mode, free-scroll return delay, swipe-to-switch, bracket backing-vocal splitting, late cache upgrade refresh, and Saved Messages `.lrc` import.
  - Verify whether legacy `fade-out` flicker / per-char acceleration (`AF`) and `KF-04` steady-state crashes (`JniAbort`/tombstone) are gone under the rewritten Java engine.
- [ ] **Scroll micro-stutter arbitration (`KF-10`)**: if hitches return during fast scroll, capture a live `gfxinfo` / `atrace` stall window (15–85 ms `IntendedVsync → HandleInputStart`) before touching render math. Do **not** make blind render optimizations.
- [ ] **Numeric settings UX** (`B48`): add sliders and visible units next to numeric parameters in `settings.py` (instead of raw numeric labels).
- [ ] **Translation & romanization in AyuGram 13.1** (`P-13`): preserve `x-translation` / `x-roman` in `model.py` and pass via `send_extras` → `Pane.extras` (`row.sub`), showing only the UI language.
- [ ] **Legacy gesture / contract hygiene**: audit remaining touch edge cases in `LyricsTouch.java` (mirroring the open `Gestures` cleanup note) and keep `docs/lyricfy/PITFALLS.md` / `AUDIT.md` aligned with the modular `Reborn` classes.
- [ ] **Search ceiling analysis** (non-blocking): ~34.9% of listened tracks (211/693 in legacy VPS stats) have no word-level source on any provider — motivates Phases 2–4 below.
- [ ] **Optional VPS search-server maintenance** (server-side, out of module scope): graceful shutdown tuning for `lyricfy-search` (avoiding `TimeoutStopSec → SIGKILL` on restart) and keeping disk alerts clean.

---

## Phase 2 · Predict v2 & Rhythm Timing (`P-264`)

Remaining items migrated from `docs/plans/prediction_v2.md`, `CLAUDE_HANDOFF_RHYTHM_V24.md`, and `agent_state.md`:

- [ ] **Offline Predict benchmark harness**: evaluate `Predict.java` directly on JVM against the word-synced ground-truth corpus (Unison/TTML), measuring MAE, median error, and perceptual `early/late < 50 ms` rates before changing any formula.
- [ ] **Dedicated backing-vocal bracket curve**: separate timing curve for parenthesized backing phrases `( ... )` / `（ ... ）`.
- [ ] **Beat-grid / rhythm cadence between vocal phrases** (`CLAUDE_HANDOFF_RHYTHM_V24.md`): estimate tempo lattice from line timestamps to improve inter-phrase vocal pauses secondary to structural gaps.
- [ ] **Re-evaluate `E4`/`E5` after structural pauses**: vowel-lead targeting (`VOWEL_LEAD_FRAC`) and micro-gaps (`SOUND_GAP_SHARE`) remain disabled until the `late < 50 ms` trade-off improves on the offline benchmark.
- [ ] **Dormant repeat-layout transfer** (ported concept from legacy `PredictLite 1.6.8`): consider only if partially word-synced sources appear in the wild (0/306 in current cache corpus).

---

## Phase 3 · Language-Aware Tokenization, G2P & Rhyme Keys (`P-265`)

Migrated from `docs/plans/syllable_g2p_plan.md` and `docs/handoffs/IDEAS.md`:

- [ ] **Track-level language prior + per-line refinement**: stop assuming `Latin == EN` and `Cyrillic == RU`; pick the right hyphenation/tokenization rules per track and line.
- [ ] **Expanded offline `pyphen` pack**: decide target language set and verify dictionary licenses; use syllable count vs romanization sound count strictly as a **soft signal** (never a hard gate, since orthography and phonetics legitimately diverge).
- [ ] **Server-side G2P & `/tokenize` prewarm**: optional background `/tokenize` prewarm for non-EN/RU languages where local heuristics are weakest (candidate engines: `espeak-ng` / `epitran` on VPS, never heavy ML G2P on 1 vCPU).
- [ ] **Server-side phonetic rhyme keys (`vps_rhyme_provider`)**: expose canonical phonetic rhyme keys from the same CMUdict/G2P pass alongside `/tokenize` (eliminating divergence between local EN rhyme heuristics and server sound counts). Define key format (last syllable vs whole word) and RU normalization.

---

## Phase 4 · Research — Plan B (Audio-Based DP Word Alignment) (`P-266`)

Migrated from `docs/plans/plan_b_gt_corpus.md` and `KF-06`:

- **Motivation:** ~65.1% of tracks lack word-level timestamps on all providers; text-only prediction hits a structural-pause ceiling (`early >= 100 ms` on ~45% of words).
- **Mandatory prerequisites (before writing DP code):**
  1. Assemble a local offline ground-truth corpus of ~35–40 real audio tracks with verified word-level TTML/richsync timestamps (word timings = GT, line starts = input).
  2. Never validate audio DP on synthetic envelopes (`KF-06`) — loud modern mastering breaks naive RMS percentile segmentation.
  3. Confirm acceptance thresholds and personal offline corpus policy with the owner.
  4. Enforce strict sanity gate (`PIT-22`): reject collapsed/clumped starts or sub-0.3 s bursts and fall back cleanly to line/predicted timings.

---

## Phase 5 · Native Formats & Player Feature Plans (`P-26`, `P-40`, `P-44`, `P-267`)

- [ ] **Native lossless word-level formats** (`P-267`, migrated from `IDEAS.md`): store and parse `TTML`, `QRC`, `KRC`, `richsync` natively (preserving agents, multi-voice metadata, phonetic tracks) without lossy conversion into enhanced `.lrc`.
- [ ] **Lyricsfile 1.0 YAML parser** (sub-item of `P-267`, LRCLIB): parse/serialize `lyricsfile` (`lines[].words[]` with `text`/`start_ms`/`end_ms`) to stay ready as LRCLIB populates word-synced entries.
- [ ] **Shareable lyrics card** (`P-26`): image card export for selected lines.
- [ ] **Line animation presets** (`P-40`): selectable styles (at least Mornye + LyricFY, extensible).
- [ ] **Lyrics editor** (`P-44`): edit synced lyrics including LyricFY sources.

---

## Ideas Backlog (Not Scheduled — Owner Decision Required)

Migrated from legacy `docs/handoffs/IDEAS.md` (mirrored as `ID-22`..`ID-30` in [`ROADMAP.md`](../../ROADMAP.md)). Do **not** start without explicit owner confirmation:

| Legacy tag | Idea | Notes / Open questions |
|---|---|---|
| `[high / med]` | **Shazam-like song recognition** (`ID-22`) | Audio fingerprinting for unidentified tracks → auto LRC search. On-device vs server? |
| `[high / high]` | **Real-time AI lyrics translation/adaptation** (`ID-23`) | Generate translation aligned to original timestamps when none exists. Cost per song? On-device vs server? |
| `[med / low]` | **In-song lyrics search** (`ID-24`) | Search words/phrases inside a long song to jump straight to a verse/chorus. |
| `[med / med]` | **Custom multi-vocal coloring** (`ID-25`) | Let users pick colors per detected vocal/duet track (extending `MoreVoices`). |
| `[med / med]` | **Audio visualization overlay** (`ID-26`) | Reactive spectrum/waves over lyrics backdrop (builds on `RhythmTap` in `BackdropView`). |
| `[high / high]` | **Social layer** (`ID-27`) | Short synced lyrics clips (video/GIF), shared playlists with LRC, live listen-along sync. |
| `[med / high]` | **Streaming service integrations** (`ID-28`) | Real-time lyrics feeds from Spotify / Apple Music / Yandex Music. |
| `[med / med]` | **Podcasts & audiobooks mode** (`ID-29`) | Speech-synced text highlighting beyond music tracks. |
| `[low / low]` | **Smart prediction cache & product loop** (`ID-30`) | Precomputed spans/predictions for frequent tracks; opt-in minimal usage/timing feedback loop & architectural decision log. |
