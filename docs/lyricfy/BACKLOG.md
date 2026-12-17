# LyricFy Module Backlog & Porting Roadmap

Consolidated cleanroom backlog adapted from legacy `LyricFyProject` open tasks, design plans, and `docs/lyricfy-inventory/`, cross-checked against `modules/lyricfy/` (v1.8.9 after Phase 1 stabilization).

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
- [ ] **Text case options**: `capitalize_first_letter` (first character of each line uppercase) and `all_caps` (with optional `all_caps_exclude_backing` so backing vocals keep normal case).
- [ ] **Automatic music-gap pause rows**: insert synthetic pause rows (`♪` / 3-dot pulse) when gap between consecutive timed lines is `>= 5.0 s` (currently only explicit blank lines from client `Lyrics` become pause rows).
- [ ] **Pause glyph animation parity**: ensure pause indicator animation obeys configured lit/hold/tail timeline across all brightness modes (including "None").
- [ ] **Configurable scroll timings**: expose `free_scroll_return_sec` (currently hardcoded `USER_SCROLL_MS = 3000`) and `scroll_offset_sec` (early scroll lead before line start).
- [ ] **Expose already-implemented hidden `Pane.java` tuning knobs** (keep UI clean via an "Advanced" collapsible/sub-section so defaults stay simple):
  - Sweep: `P_SWEEP_WORD_CURVE`, `P_SWEEP_EARLY`, `P_SWEEP_REVERSE`, `P_SWEEP_SOFT_DP`.
  - Fade/Morph: `P_CHAR_RAMP_PCT`, `P_DECELERATE`, `P_BLUR_DP`, `P_GAP_DP`.
  - Wheel (untimed): `P_WHEEL_RADIUS` + wire `P_WHEEL_DRIFT` (reserved slot).
  - Gestures/Scrub: pill padding/corner radius; separate active vs inactive shadow radius if needed.
- [ ] **MoreVoices 3rd voice / ensemble center alignment**: carry `group` / `voice >= 2` metadata through `extras` (and TTML agent mapping) so ensemble/chorus lines align centered in `Pane.java`.

### Search & Cache (`search.py`, `cache.py`, `succubus.py`)
- [x] **4-tier quality priority** (`v1.8.9`): upgrade `search.judge()` from `word > line > plain` to **`syllable > word > line > plain`** (detect sub-word/syllable spans vs whole-word spans).
- [ ] **Offline cache upgrade & next-track preload**:
  - When a cached track is only line-synced or plain, opportunistically check higher-tier sources in the background (with cooldown) and silently upgrade cache.
  - Preload lyrics for the next track in the playback queue in the background so track transitions are instant.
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
