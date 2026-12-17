# LyricFy Module Backlog & Porting Roadmap

Consolidated cleanroom backlog adapted from legacy `LyricFyProject` open tasks, design plans, and `docs/lyricfy-inventory/`, cross-checked against `modules/lyricfy/` (v1.9.0 after Phase 1 stabilization and Phase 2 feature parity).

> **Principle:** Port functionality cleanly into `modules/lyricfy/` (Java DEX for all per-frame work; Python off the UI thread). Do **not** copy legacy `.plugin` code or revive multi-addon plugins.

---

## Phase 1 · Stabilization (Mandatory Before New Features)

Tracked in detail in [`AUDIT.md`](./AUDIT.md) (implemented and unit-verified in `v1.8.9`, awaiting on-device confirmation):
- [x] **Fix memory leaks** (`LEAK-01`..`LEAK-06`): Full-screen viewer cleanup on dismiss, `ChoiceBar` Java identity comparison (no orphaned duplicate bars), module-level cached `dynamic_proxy` classes (`PIT-02`), bounded/gated `Predict.GIVEN`, `Pane.onDetachedFromWindow()`/`clear()` cleanup, shared bounded search `ThreadPoolExecutor` + teardown cleanup of `search._session` & `saved._listed`.
- [x] **Fix lag / jank sources** (`PERF-01`..`PERF-05`): Move AyuGram `send_extras` off UI thread and remove double TTML parse; skip empty `drawLit` + GPU blur on line-synced songs; cache `sweepPoints` per `Row` and quantize `RenderEffect` blur cache; avoid per-frame reflection/shader/array allocations; gate `tokens.give()` when Predict & Syllables are off; reuse `TextPaint` instances.
- [x] **Fix ported & Java bugs** (`BUG-01`..`BUG-09`): Disable E5 (`SOUND_GAP_SHARE = 0.0`), fix `drawWords()` ramp overwrite, respect `P_WORD_FADE` in sweep, scale glow alpha with `row.v`, fix `PIT-10` shadow bleed on backing vocals, exclude dividers/plain/past rows from tap/scrub, add `getParent()` null checks, snap `row.scale` in static mode, reuse `_state["link"]`, add viewer save-button fade, fix `_from_lyricfy_model` whitespace word-drop and `Cache`/`saved` concurrency. (`P_WHEEL_DRIFT` kept documented as reserved slot for Phase 2.)

---

## Phase 2 · Core, Visual & Search Parity (Cleanroom)

Features present in legacy LyricFy / add-ons (`docs/lyricfy-inventory/`) not yet ported or only half-wired in `modules/lyricfy/`:

### Core & Display (`Pane.java` + `settings.py` + `voices.py`)
- [x] **Text case options** (`v1.9.0`): `P_CAP_FIRST` (first letter of each line uppercase) and `P_ALL_CAPS` (with `P_ALL_CAPS_NO_BG` to keep backing vocals in normal case), implemented 1:1 char-preserving in `Pane.java` so word offsets never shift.
- [x] **Automatic music-gap pause rows** (`v1.9.0`): `P_AUTO_PAUSE` inserts synthetic pause rows (`row.synthetic`, `row.blank`) for intro and inter-line silences `>= 5.0 s`, skipped transparently by endless-text continuity and `carryWords()`.
- [x] **Pause glyph animation parity** (`v1.9.0`): full-duration pause timeline (no 8-second cutoff on long interludes), configurable `P_PAUSE_LIT_MS`/`P_PAUSE_DIM_MS`/`P_PAUSE_LIT_CURVE`/`P_PAUSE_DIM_CURVE`, animating in all brightness modes including None (`P_BRIGHTNESS == 2`).
- [x] **Configurable scroll timings** (`v1.9.0`): exposed `P_FREE_SCROLL_SEC` (0..15 s return delay after touch, default 3 s) and `P_SCROLL_OFFSET` (-0.5..+1.0 s early scroll lead without shifting highlight/word timing).
- [x] **Expose already-implemented hidden `Pane.java` tuning knobs** (`v1.9.0`, gated behind `advanced_fx` toggle so defaults stay clean):
  - Sweep: `P_SWEEP_WORD_CURVE`, `P_SWEEP_EARLY`, `P_SWEEP_REVERSE`, `P_SWEEP_SOFT_DP`.
  - Fade/Morph: `P_CHAR_RAMP_PCT`, `P_UNFILLED_ALPHA`, `P_DECELERATE`, `P_BLUR_DP`, `P_GAP_DP`.
  - Wheel (untimed): `P_WHEEL_RADIUS` + wired `P_WHEEL_DRIFT` (per-line reading drift share, zero per-frame allocations).
  - Gestures/Scrub: `P_PILL_PAD_DP`, `P_PILL_RADIUS_PCT`.
- [x] **MoreVoices 3rd voice / ensemble center alignment** (`v1.9.0`): preserved `voice >= 2` and `group` across `model.py` (`parse_ttml` + `<ttm:name>` ensemble matching), `search.py` (`_from_lyricfy_model`), `succubus.py` (`extras_for` 6-field payload + zero-overhead `rich_mode` meta pass), and `Pane.java` (`layoutRowsTimed` centering `row.group || row.voice >= 2`).

### Search & Cache (`search.py`, `cache.py`, `succubus.py`)
- [x] **4-tier quality priority** (`v1.8.9`): upgrade `search.judge()` from `word > line > plain` to **`syllable > word > line > plain`** (detect sub-word/syllable spans vs whole-word spans).
- [x] **Offline cache upgrade & next-track preload** (`v1.9.0`):
  - `cache_upgrade` (default `True`, 24 h cooldown persisted to bounded `upgrade_tried.json` max 500 keys): when a cached track is only line-synced or plain (`tier < 2`) and not user-chosen/pinned, opportunistically queries higher-tier providers off the UI thread and silently upgrades cache + refreshes screen.
  - Next-track RAM prewarm (`LyricFy.prewarm_next`): complements host `sculpt/lyrics_next.py` (which owns network look-ahead) with zero-network disk->RAM cache warming so track switches hit `song_ram()` in 0 ms.
- [ ] **VPS search ceiling analysis** (non-blocking): ~35% of listened tracks have no word-level source on any provider — motivates Phase 3–4 (Predict improvements & Plan B).

---

## Phase 3 · Predict v2 & Syllable Tokenization Improvements

Adapted from `prediction_v2.md`, `syllable_g2p_plan.md`, and legacy `Predict` / `PredictLite`:
- [ ] **Port remaining Predict timing improvements into `Predict.java`** (cleanroom Java, keeping E4/E5 off until validated):
  - Explicit `end`-based window capping & bracket tail handling (legacy E1–E2).
  - Multi-hop JOIN borrowing between tightly packed adjacent lines + tail boost.
  - Back-vocal bracket curves (dedicated curve for parenthesized backing phrases).
  - Rhyme-pair tempo synchronization (secondary to structural pauses; only paired rhymes within a block).
- [ ] **Offline Predict benchmark harness** (PC-only script in `tools/` or test dir):
  - Run `Predict.java` (compiled on JVM or parity script) against a word-synced ground-truth corpus measuring MAE, median error, and perceptual "early/late < 50 ms" metrics before accepting any timing formula change.
- [ ] **Language-aware syllable tokenization** (adapted from `syllable_g2p_plan.md`):
  - Track-level language prior + per-line refinement (so Latin != always EN, Cyrillic != always RU).
  - Optional background `/tokenize` prewarm from VPS for non-EN/RU languages where local `syllables.py` falls back to vowel heuristics.

---

## Phase 4 · Research — Plan B (Audio-Based DP Word Alignment)

Adapted from `plan_b_gt_corpus.md` and `KF-06`:
- **Motivation:** ~65% of tracks only have line-synced lyrics (no word timings on any provider); pure text prediction hits a structural-pause ceiling ("early >= 100 ms" on ~45% of words).
- **Prerequisites (strictly before writing DP code):**
  1. Assemble a local offline ground-truth corpus of ~35–40 real audio tracks that have verified word-level TTML/richsync timestamps (word-level lyrics serve as ground truth; line starts serve as input).
  2. Never validate audio DP on synthetic envelopes (`KF-06`) — loud modern mastering breaks naive RMS percentile segmentation.
  3. Enforce mandatory sanity gate (`PIT-22`): reject alignments with collapsed/clumped starts or sub-0.3 s bursts and fall back cleanly to line/text-predicted timings.

---

## Phase 5 · Lightweight Dev Diagnostics (Opt-In)

Adapted from lessons of `KF-03`, `KF-10`, `KF-13`:
- [ ] **In-memory ring buffer** (no per-event disk writes, no UI-thread locks) recording key lifecycle events (track load, source won, extras match, pane attach/detach, viewer open/close) with millisecond timestamps.
- [ ] **One-tap export / summary** in Developer settings + `Pane.describe()` frame/row diagnostics.
- [ ] **Never poll/block the UI thread** or assume `threading.main_thread()` is Android main (`PIT-31`).
