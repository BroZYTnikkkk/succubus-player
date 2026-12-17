# LyricFy Module Audit (v1.8.8 -> v1.8.9)

Full audit of `modules/lyricfy/` (`Pane.java`, `Predict.java`, `succubus.py`, `lyricfy_py/*`) focused on **memory leaks**, **frame drops / UI-thread stalls**, and **bugs carried over from Python or introduced during the Java rewrite**.

> **Status (v1.8.9):** All Phase 1 fixes below (`LEAK-01`..`LEAK-06`, `PERF-01`..`PERF-05`, `BUG-01`..`BUG-09`) are implemented, compiled into `modules/lyricfy/lyricfy.dex`, and unit-verified locally; awaiting on-device verification. (`P_WHEEL_DRIFT` is documented as a reserved slot until Phase 2 tuning exposure.)

---

## 1. Memory Leaks (Fix First)

### [FIXED v1.8.9] LEAK-01 · Full-screen Viewer permanently leaks `Dialog`, `Activity Context`, `Bitmap`, `Pane`, `RenderNode`s, `ChoiceBar`, `ViewerFade` on every open/close
- **Where:** `modules/lyricfy/succubus.py:1246-1387`, `1526-1551`
- **Mechanism:**
  1. `open_viewer()` registers `root` (`FrameLayout` holding an `Activity` `Context`, `ImageView` with full-screen blurred cover `Bitmap`, `Pane` with all `StaticLayout`s and GPU `RenderNode`s, and `ViewerFade` with a `Hide` `Runnable` + `Touch` listener) into `lyricfy.bar.bars` and `lyricfy.bar.saves` (`succubus.py:1273`), attaches `Pane` via `lyricfy.pane.show(root, ...)` (`1269`), and stores the dict in `_state["viewer"]` (`1266`).
  2. When the user closes the viewer, `_sleep_player()`'s `Wake.onDismiss()` (`succubus.py:1376-1386`) **never**:
     - calls `lyricfy.pane.remove(root)` (leaking `Pane` + `RenderNode`s + `watch`/`scrubTick` callbacks),
     - calls `lyricfy.bar.remove(root)` (leaving `root` permanently pinned in `ChoiceBar.bars` and `ChoiceBar.saves`),
     - cancels `fade.timer` (`root.removeCallbacks(fade.timer)`) or pending `_viewer_cover` delayed posts (`1550-1551`),
     - detaches the cover bitmap (`cover.setImageBitmap(None)` — per `PIT-20`, detach-only, never `recycle()`),
     - pops `_state["viewer"]`.
  3. Even when `follow_viewer()` later notices `not viewer["dialog"].isShowing()` (`1531-1532`), it only pops `_state["viewer"]` — `ChoiceBar.bars` and `ChoiceBar.saves` **still** keep strong references to every closed viewer `root` forever, and `update_heart()` / `offer_save()` keep iterating over dead detached views on every track change!
  4. Calling `open_viewer()` while a previous viewer exists overwrites `_state["viewer"]` without closing/cleaning up the previous dialog.
- **User impact:** Every time the full-screen viewer is opened and closed, megabytes of `Bitmap` + `RenderNode` + `Activity` memory stay leaked until app restart; switching songs also wastes UI-thread JNI updating dead views.
- **Cleanroom fix:** Add a single idempotent `_close_viewer(lyricfy, viewer)` helper invoked from `Wake.onDismiss()`, `teardown()`, and before opening a new viewer: cancels `fade` timer & view animations, clears `cover.setImageBitmap(None)`, calls `lyricfy.pane.remove(root)` and `lyricfy.bar.remove(root)`, clears `viewer["bitmap"] = None`, and pops `_state["viewer"]` if it matches. Guard `_viewer_cover` with `dialog.isShowing()` and matching viewer token.

### [FIXED v1.8.9] LEAK-02 · `ChoiceBar` compares Java `ViewGroup` with Python `is` / `is not`, orphaning duplicate button bars inside `LyricsView`
- **Where:** `modules/lyricfy/succubus.py:1000, 1015, 1218, 1329` (compare `_identity_of` at `succubus.py:897-902`)
- **Mechanism:** In Chaquopy, reading a Java `View` across JNI creates a new Python wrapper object (`PIT-30`, already documented by `_identity_of` in the same file!). `ChoiceBar.put()` checks `if entry is None or entry[0] is not host:`. When a new wrapper arrives for the **same** `LyricsView`:
  - `entry[0] is not host` evaluates `True`,
  - `_make()` / `_make_save()` adds a **brand-new** `LinearLayout` bar and save button into `host` **without removing the previous ones**, overwriting `self.bars[hc]` / `self.saves[hc]` and permanently orphaning the old child views inside `LyricsView`!
  - Worse, `ChoiceBar.hide()` (`1218`) checks `entry[0] is host` — so if the wrapper differs, `hide()` silently skips hiding the buttons over loading/error states.
- **Cleanroom fix:** Key `bars` and `saves` by `_identity_of(host)` (and compare with `entry[0].equals(host)`). If a stale entry exists for the same key with a different view, call `removeView` before replacing. Also remove the stale entry cleanly on detach/dismiss.

### [FIXED v1.8.9] LEAK-03 · Per-call `dynamic_proxy` class definitions violate `PIT-02`
- **Where:** `modules/lyricfy/succubus.py:1093` (`Hold`), `1298` (`Touch`), `1306` (`Hide`), `1376` (`Wake`), `1400` (`Close`)
- **Mechanism:** Five `class X(dynamic_proxy(...))` classes are defined **inside methods/functions**, allocating brand-new JVM/Chaquopy proxy classes every time a save button or full-screen viewer is created (compare `saved.py:61-86`, which properly caches `_listener_class` at module level). Also `Hold.onLongClick(inner, view)` lacks `*args` (`PIT-02`).
- **Cleanroom fix:** Hoist all 5 proxy classes to lazily initialized module-level cached classes that delegate to a callback (`self._cb`), with `*args` in every Java callback method.

### [FIXED v1.8.9] LEAK-04 · `Predict.GIVEN` static `ConcurrentHashMap` grows unboundedly forever
- **Where:** `modules/lyricfy/java/src/lyricfy/Predict.java:33-34`, `modules/lyricfy/lyricfy_py/tokens.py:48-61`, `modules/lyricfy/succubus.py:220`
- **Mechanism:** `Predict.GIVEN` is a `static final ConcurrentHashMap<String, int[][]>` with no cap, no eviction, and no clear. `tokens.give()` inserts every line (and stripped variant) of every song found by LyricFy — **even when both `P_PREDICT` and `P_SOUNDS` are OFF (the defaults)**! Over a long listening session, thousands of line strings and `int[][]` arrays accumulate permanently in JVM heap.
- **Cleanroom fix:**
  1. Only call `tokens.give()` when `P_PREDICT` or `P_SOUNDS` is enabled (and skip lines that already have real word timings unless `P_SOUNDS` is on).
  2. Replace `Predict.GIVEN` with a bounded LRU cache (e.g. `LinkedHashMap` synchronized, max ~512 entries) and clear or bound it cleanly.

### [FIXED v1.8.9] LEAK-05 · `Pane.onDetachedFromWindow()` and `Pane.clear()` leak animators, `VelocityTracker`, callbacks, and GPU `RenderNode`s
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:263-274, 540-561`
- **Mechanism:**
  - `onDetachedFromWindow()` (`540-543`) only calls `LIVE.remove(this)`. It does **not**:
    - cancel `leaving` or the untracked local `ValueAnimator in` created in `stopLeaving()` (`263-274`),
    - call `animate().cancel()`,
    - remove pending `watch`, `singleTap`, `scrubTick` callbacks (`PIT-15`),
    - increment `holdGeneration`,
    - recycle `tracker` (`VelocityTracker`),
    - call `discardAll()` to release GPU `RenderNode` display lists,
    - exit `scrubbing` (if detached mid-scrub, `pausedByScrub` can leave playback paused).
  - `clear()` (`555-561`) clears `rows` without stopping `leaving`/`comingIn`/`scrubTick`/`watch`/`singleTap` or resetting `scrubbing`/`timed`/`message`/`creditLayout`. If `clear()` runs during scrubbing, `scrubTick` or `drawPill()` can hit `IndexOutOfBoundsException` on `rows.get(timed[notch])`.
- **Cleanroom fix:** Store the fade-in animator in a field (`comingIn`), add a unified `stopTransient()` called by both `clear()` and `onDetachedFromWindow()` that cancels `leaving`, `comingIn`, `animate()`, removes `watch`/`singleTap`/`scrubTick`, increments `holdGeneration`, recycles `tracker`, cleanly exits scrubbing, and discards `RenderNode`s (plus clears `message = null; creditLayout = null;` in `clear()`).

### [FIXED v1.8.9] LEAK-06 · Unbounded thread pools and retained Java/Python objects in Python layer
- **Where:**
  - `modules/lyricfy/lyricfy_py/search.py:39, 128, 472-475`
  - `modules/lyricfy/lyricfy_py/saved.py:19, 130`
  - `modules/lyricfy/succubus.py:100-115, 198, 582`
- **Mechanism:**
  1. `Race.__init__` (`search.py:472-475`) spawns a brand-new `ThreadPoolExecutor(8)` for **every** song search and retry, calling `shutdown(wait=False)`. Inside it, `lrclib()` (`search.py:128`) spawns another `ThreadPoolExecutor(3)`. Skipping tracks rapidly while slow services time out (up to 15 s) piles up dozens of live threads and sockets.
  2. `search._session` (`search.py:39`) is never closed on `teardown()`.
  3. `saved._listed["files"]` (`saved.py:19, 130`) holds strong Java references to up to 400 `MessageObject` and `TLRPC.Document` instances across account switches and reloads, never cleared in `teardown()`.
  4. `LyricFy.found` (`succubus.py:198`) keeps full `Song` objects from all 8 services for 15 minutes and only prunes inside `texts()` (not on `find()` or `teardown()`). `PaneLink.saved` (`succubus.py:582`) grows without bound.
- **Cleanroom fix:** Use a single shared bounded `ThreadPoolExecutor` (e.g. `max_workers=8` for search + `max_workers=4` for sub-queries, cleanly shut down on `teardown()`), close `search._session` on `teardown()`, clear `saved._listed["files"]` on `teardown()` (and cache lightweight `(name, date, msg_id, account)` or clear on account change), cap/prune `found` and `PaneLink.saved`.

---

## 2. Performance / Lag / Frame-Drop Bottlenecks

### [FIXED v1.8.9] PERF-01 · Synchronous disk I/O + double TTML parse + pyphen tokenization + N×JNI calls on the UI thread (AyuGram 13.1)
- **Where:** `modules/lyricfy/succubus.py:617, 733-764`, `214-224`
- **Mechanism:** `PaneLink.show(view)` runs synchronously on the Android UI thread (from `LyricsView.setLyrics`). On AyuGram 13.1 (`legacy_lines() == True`), `send_extras(lyrics)` calls `self.lyricfy.find(*query, cache_only=True)` **right on the UI thread**:
  1. Reads `.ttml` from disk (`Cache.get`),
  2. Parses XML/TTML (`model.parse_ttml`),
  3. Runs `voices.apply()` (`copy.deepcopy`),
  4. Runs `tokens.give()` — imports/runs `syllables.py` (pyphen) on every line AND makes 1 JNI `Pane.syllables` call **per line**,
  5. Serializes the whole song back into TTML (`model.to_ttml`),
  6. Then `send_extras()` **parses the TTML string a second time** (`model.parse_ttml`, line 752),
  7. Matches lines, serializes JSON, and calls `Pane.extras` JNI.
- **User impact:** Noticeable UI hitch/freeze on every track switch or lyrics open in AyuGram (`PIT-29` violation).
- **Cleanroom fix:**
  1. Call `self.lyricfy.song(*query, cache_only=True)` directly instead of `find()` (eliminates redundant `to_ttml` + second `parse_ttml` + redundant `tokens.give`!).
  2. When cache RAM misses (or always for disk read/matching), run `extras` resolution on a background worker thread and post `Pane.extras(lyrics, json_text)` + invalidate back to the UI thread (guarded by `lyrics` identity check so stale responses drop silently).

### [FIXED v1.8.9] PERF-02 · Empty double `RenderNode` + GPU Gaussian Blur executed every frame (60–165 Hz) on ~65% of songs
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:1773, 2116-2206`
- **Mechanism:** Under default settings (`P_BRIGHTNESS = 0` Fade, `P_GLOW = 1` ON, `P_PREDICT = 0` OFF), ~65% of tracks are line-synced (`row.wordStart == null`). Yet `onDraw` checks only:
  ```java
  if (synced && row.v > 0.001f && s(P_BRIGHTNESS) != 2) {
      drawLit(canvas, row, top, p);
  }
  ```
  Inside `drawLit()`, neither `s(P_BRIGHTNESS) == 1` nor `on(P_WORD_FADE) && row.wordStart != null` is true — so it records **zero draw calls** into `row.lit`, then records `row.glow` drawing the empty `row.lit`, runs a full GPU `RenderEffect.createBlurEffect` pass on `row.glow`, and composites both `RenderNode`s — **every single frame at 120–165 Hz for nothing**!
- **Cleanroom fix:** Compute `boolean hasLit` up front (matching `alphaOf`'s condition: sweep mode OR word-fade with `row.wordStart != null` OR lit backing vocals) and skip `drawLit()` completely when nothing is lit. Even when lit, skip `row.glow` re-recording if nothing changed since the previous frame.

### [FIXED v1.8.9] PERF-03 · Per-frame allocations and unnecessary GPU/reflection work inside `Pane.onDraw()`
- **Where:**
  - `Pane.java:2322, 2423-2474` (`sweepPoints` rebuilt every frame)
  - `Pane.java:2274-2293` (`drawRamp`: `new int[]`, `new float[]`, `new LinearGradient` + lambda capture every frame per active word)
  - `Pane.java:2379-2380` (`drawSweepLayout`: `new int[4]`, `new float[4]`, `new LinearGradient` every frame per wrapped line)
  - `Pane.java:1680, 352-371` (`followHost`: Java reflection `hostColor.getInt(parent)` every frame)
  - `Pane.java:1710, 1753-1761` (`RenderEffect.createBlurEffect` recreated across 10–15 rows/frame during `blurMix` fade or `frameWheel` scroll, plus instant snap at `userUntil`)
  - `Pane.java:1790` (unconditional `postInvalidateOnAnimation()` whenever `playing == true`)
- **Impact:** High GC churn and GPU shader/FBO reallocation on 120–165 Hz displays; unnecessary battery/GPU burn on static screens (e.g. plain lyrics or `P_BRIGHTNESS == 2` between line transitions).
- **Cleanroom fix:**
  1. Cache `float[][] sweepPoints` (and backing `bgSweepPoints`) on `Row`, invalidated only when `wordStart`/`P_SWEEP_EARLY` changes — eliminates thousands of array allocations/sec.
  2. Reuse pre-allocated scratch arrays (`rampColors`/`rampStops`, `sweepColors[4]`/`sweepStops[4]`) and avoid lambda allocation in `forEachSegment` on the hot path.
  3. Quantize blur `RenderEffect` instances in a small shared cache keyed by half-pixel radius (e.g. `RenderEffect[48]`, 0.5 px steps), eliminating per-frame native Skia `RenderEffect` allocations! Also ease `userUntil` blur transition smoothly instead of snapping in 1 frame.
  4. Avoid per-frame reflection in `followHost()` (throttle to e.g. every 250 ms or rely on `Pane.color()` / check only when `parent` changes).
  5. Only call `postInvalidateOnAnimation()` when something can actually change on the next frame (or schedule `postDelayed` to the next line transition when static in `P_BRIGHTNESS == 2` / long plain segments).

### [FIXED v1.8.9] PERF-04 · Heavy `syllables.py` (pyphen) tokenization + per-line JNI runs on every song even when disabled
- **Where:** `modules/lyricfy/succubus.py:220`, `modules/lyricfy/lyricfy_py/tokens.py:48-61`
- **Mechanism:** `LyricFy.find()` calls `tokens.give(song, self.pane, ...)` unconditionally on every track, loading pyphen dictionaries and making 40–100+ JNI `Pane.syllables` calls per song even though `P_PREDICT = 0` and `P_SOUNDS = 0` by default (so the results are never used!).
- **Cleanroom fix:** Gate `tokens.give()` on `predict_enabled or sounds_enabled` (read from `fx` settings). When enabled, skip lines that already have word timings unless `sounds_enabled` is true, and consider batching a whole song's cuts in one JNI call instead of N calls.

### [FIXED v1.8.9] PERF-05 · Repeated `TextPaint` and `Typeface.create()` allocations in `layoutRowsTimed()`
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:1295-1336, 1417`
- **Mechanism:** Allocates a new `TextPaint` and calls `Typeface.create(face, Typeface.NORMAL)` for every single divider, plain, backing, and translation row on every relayout, and allocates `new Paint()` in `drawDivider()`.
- **Cleanroom fix:** Reuse pre-created `dividerPaint`, `plainPaint`, `backingPaint`, `subPaint`, `rulePaint` fields on `Pane` (updating size/typeface once per `layoutRowsTimed()`).

---

## 3. Functional Bugs (Ported from Python or Introduced in Java)

### [FIXED v1.8.9] BUG-01 · `Predict.SOUND_GAP_SHARE = 0.15` (E5) accidentally enabled
- **Where:** `modules/lyricfy/java/src/lyricfy/Predict.java:18, 329`, `modules/lyricfy/java/src/lyricfy/Pane.java:1125`
- **Detail:** In LyricFy's evaluation history, E5 (`SOUND_GAP_SHARE`) was explicitly disabled (`0.0`) because uniform inter-sound micro-gaps degraded the perceptual "later < 50 ms" metric. It was ported as `0.15` into `Predict.java`.
- **Fix:** Set `SOUND_GAP_SHARE = 0.0` (consistent with LyricFy's verified baseline; keep constant documented for future re-evaluation after Plan B).

### [FIXED v1.8.9] BUG-02 · `drawWords()` paints solid color over an active word's gradient ramp
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:2211-2236`
- **Detail:** Inside the word loop, when word `w` is currently animating (`p < t + window`), `drawSolid(0, solidTo)` runs and sets `solidTo = -1`, then `drawRamp(a, b)` draws the gradient for word `w`. If the next word `w + 1` has a shorter `window` such that `p >= t_{w+1} + window_{w+1}`, line 2226 executes `solidTo = Math.max(-1, b_{w+1})`, and after the loop line 2235 calls `drawSolid(0, b_{w+1})` — **overwriting word `w`'s partially-lit gradient ramp with solid full-brightness text**!
- **Fix:** Track solid intervals per contiguous finished range `[rangeFrom, rangeTo)` instead of always drawing from `0` to `solidTo`, so an active word's ramp is never painted over.

### [FIXED v1.8.9] BUG-03 · `drawSweepLayout()` ignores `P_WORD_FADE` toggle
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:2322`
- **Detail:** Line 2322 checks `wordStart != null` without checking `on(P_WORD_FADE)`, so disabling "Слова по их таймингам" has no effect in Sweep mode.
- **Fix:** Check `on(P_WORD_FADE) && wordStart != null`.

### [FIXED v1.8.9] BUG-04 · Glow alpha pop and double-blending on `drawStill` + `drawLit`
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:1773, 2192-2204`
- **Detail:** `row.glow.setAlpha(0.8f)` is hardcoded instead of `0.8f * row.v`, so as a line fades out (`row.v -> 0.001f`), the glow stays near full intensity until `drawLit` abruptly stops being called at `row.v <= 0.001f` (visible pop/flicker).
- **Fix:** Scale `row.glow.setAlpha(0.8f * row.v)` and verify smooth handoff between `drawStill` and `drawLit`.

### [FIXED v1.8.9] BUG-05 · `PIT-10` recurrence: shadow bleed through translucent backing vocals
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:1390-1393, 1431-1438`
- **Detail:** `drawStill()` applies `shadow()` (`setShadowLayer`) to `backingLayout` whose paint alpha is `s(P_BACKING_ALPHA)` (default `0.6`). On Android Skia, `setShadowLayer` on semi-transparent text causes the dark shadow to bleed visibly through the translucent glyphs.
- **Fix:** Either render backing text at full alpha inside a layer / separate `RenderNode` with alpha `s(P_BACKING_ALPHA)`, or scale/omit `setShadowLayer` when alpha < 1.0 (or use an offscreen shadow-only pass with `DST_OUT` cutout per `PIT-10`).

### [FIXED v1.8.9] BUG-06 · Tap and hold-to-scrub can target non-lyric rows (dividers, plain lines, past-song lines)
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:2743-2766, 2774-2791, 2821-2854`
- **Detail:**
  - `rowAt()` (`2751`) skips only `row.blank` — tapping an endless-mode song divider (`row.divider`) or untimed line (`row.plain`) selects it and tries to seek to `row.start` (`0.0`).
  - `seekRow()` (`2780`) checks `row.blank || row.past` but not `row.divider || row.plain`.
  - `enterScrub()` (`2824`) includes `row.divider`, `row.plain`, and `row.past` in `timed[]`, allowing scrubbing onto song dividers or previous-song lines that cannot be sought!
- **Fix:** Add a helper `boolean isSeekable(Row r)` returning `!r.blank && !r.divider && !r.plain && !r.past` and use it in `rowAt()`, `seekRow()`, and `enterScrub()`.

### [FIXED v1.8.9] BUG-07 · Missing null check on `getParent()` in touch handlers
- **Where:** `modules/lyricfy/java/src/lyricfy/Pane.java:2653, 2660, 2845`
- **Detail:** Calls `getParent().requestDisallowInterceptTouchEvent(true)` without checking `parent != null` — can throw `NullPointerException` if view is detached during an active touch gesture.
- **Fix:** Guard with `ViewParent parent = getParent(); if (parent != null) parent.requestDisallowInterceptTouchEvent(true);`.

### [FIXED v1.8.9] BUG-08 · Dead/inconsistent settings & UI wiring
- **Where:**
  - `Pane.java:56` (`P_WHEEL_DRIFT`): defined and sent from Python settings, **never read anywhere in `Pane.java`**.
  - `Pane.java:1832-1834, 1852`: when `P_BRIGHTNESS == 2` ("Без анимации"), alpha snaps (`row.v >= 0.5f`), but `frameSynced` still continuously animates `row.scale` with `row.v`.
  - `succubus.py:1325-1331` (`ViewerFade.views`): includes `bars` and `close`, but omits `saves` (`self.lyricfy.bar.saves`), so the save button never fades out in immersive full-screen mode.
  - `succubus.py:1253`: `open_viewer()` constructs a throwaway `PaneLink(api, lyricfy)` instead of reusing `_state["link"]`.
- **Fix:** Wire `P_WHEEL_DRIFT` in `frameWheel()`, snap `row.scale` when `P_BRIGHTNESS == 2` (or clarify intended spec), include `saves` in `ViewerFade.views()`, and reuse `_state["link"]`.

### [FIXED v1.8.9] BUG-09 · Data integrity & concurrency issues in Python layer
- **Where:**
  - `modules/lyricfy/lyricfy_py/search.py:407` (`_from_lyricfy_model`): `words if text.strip() == text else []` silently discards **all** word timings from the LyricFy VPS if a line has leading/trailing whitespace instead of shifting char indices by the stripped prefix length!
  - `modules/lyricfy/lyricfy_py/cache.py:33-59, 74-77`: `Cache.get()` returns the live cached `Song` object, which `succubus.py:263-264` mutates in place; `Cache.put()` does not clean up `tmp` file in `except` on write failure.
  - `modules/lyricfy/lyricfy_py/saved.py:188-205`: `_listed["busy"] = False` and `_listed["seen"] = True` are written outside `_lock`, racing concurrent first-call lookups.
  - `modules/lyricfy/lyricfy_py/search.py:448-454` (`judge`): still uses 3 tiers (`word > line > plain`) instead of distinguishing **syllable > word > line > plain**.

---

## 4. Recommended Execution Order

1. **Stabilization Pass (Phase 1A — Leaks & Crashes):** `LEAK-01`..`LEAK-06`, `BUG-06`, `BUG-07`, `BUG-09` (Python & Java lifecycle safety).
2. **Performance Pass (Phase 1B — Zero Lag):** `PERF-01`..`PERF-05` (offload AyuGram `send_extras` off UI thread, eliminate empty GPU blur, cache `sweepPoints` & `RenderEffect`, gate `tokens.give()`, eliminate per-frame allocations).
3. **Rendering & Timing Accuracy Pass (Phase 1C — Ported Bugs):** `BUG-01`..`BUG-05`, `BUG-08` (disable E5 `SOUND_GAP_SHARE`, fix `drawWords` ramp overwrite, honor `P_WORD_FADE` in sweep, smooth glow alpha, fix backing shadow bleed, wire `P_WHEEL_DRIFT` & viewer save fade).
4. **Verification:** Rebuild `lyricfy.dex`, run local Python/Java tests, verify on device (`gfxinfo` frame stats + open/close full-screen viewer 10× + AyuGram track switch check).
5. **Feature Porting (Phase 2+):** Proceed with [`BACKLOG.md`](./BACKLOG.md) on top of a leak-free, zero-jank baseline.
