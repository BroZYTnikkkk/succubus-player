# Known Failure Classes (`KF-01`..`KF-13`)

Distilled failure catalog from field debugging of LyricFy on Android (exteraGram / AyuGram / Chaquopy). Each entry records the **failure class**, **what was already tried and did NOT work**, and the **verified root cause / lesson** so future sessions do not waste iterations repeating disproved hypotheses.

---

## KF-01 · Native SIGSEGV / `JniAbort` on UI-thread Python tick

- **Symptom:** App crashes silently after extended uptime; last Python trace is a UI-thread tick callback.
- **Class:** Crash · **Status:** Root cause identified -> merged into **KF-04**.
- **Verified facts:** Tombstone showed `Handler.dispatchMessage -> R.run -> chaquopy.so -> art::JavaVMExt::JniAbort <- JNI::GetObjectClass`. The crash happened on a Python->JNI call with an invalid `jobject`, **not** inside Java Canvas drawing.
- **Disproved:** "Java draw pass crashes."
- **Lesson for `modules/lyricfy/`:** Keeping all per-frame ticks in Java DEX (`Pane.java`) eliminates the entire class of per-frame Python->JNI `jobject` hazards. Avoid retaining long-lived Java View proxies in Python dicts/closures after their Dialog/View is detached (see `AUDIT.md` `LEAK-01`, `LEAK-02`).

## KF-02 · `Canvas: trying to use a recycled bitmap`

- **Symptom:** Crash on the next `onDraw` after swapping/closing cover art or backdrop.
- **Class:** Crash · **Status:** Solved (`PIT-20`).
- **Root cause:** Calling `Bitmap.recycle()` in a delayed callback/finalizer while an `ImageView` (or crossfade view / RenderThread display list) still referenced that `Bitmap`.
- **Lesson:** **Never call `Bitmap.recycle()` on a shown bitmap.** Call `imageView.setImageBitmap(None)`, drop Python/Java references, and let Android GC release the pixels safely.

## KF-03 · Silent diagnostics due to filtered tags

- **Symptom:** Debug telemetry never arrives; impossible to verify whether code ran.
- **Class:** Observability · **Status:** Solved (`PIT-17`).
- **What failed:** Guessing bugs in feature logic before verifying that log tags passed the telemetry filter.
- **Lesson:** When logs are empty, verify the transport/filter/tag first before hypothesizing about feature logic.

## KF-04 · Steady-state & hot-reload `JniAbort` / native heap corruption

- **Symptom:** Process dies silently with `JniAbort` (`GetObjectClass` / `CallNonvirtualObjectMethodA`) or `SIGBUS` during abort logging, either minutes after a hot-reload or after 1–2 hours of steady-state runtime.
- **Class:** Crash · **Status:** Mitigated by architecture + lifecycle hygiene (`PIT-20`, `PIT-23`).
- **Root causes identified:**
  1. Stale Java<->Python `jobject` references surviving hot-reloads or detached views/dialogs.
  2. Explicit `Bitmap.recycle()` racing Android's `RenderThread` (native UAF).
- **Lesson:**
  - Sandboxes cannot catch this class — diagnose strictly via `adb shell dumpsys dropbox --print data_app_native_crash` / `SYSTEM_TOMBSTONE` + live `logcat`.
  - Cleanly detach all views, remove cached Java object references (e.g. `saved._listed["files"]`, viewer state, `ChoiceBar` dicts), and cancel pending callbacks on `Dialog.onDismiss` and module `teardown()`.
  - Test final releases after a full client restart, not only after a hot reload.

## KF-05 · Green mocks hiding dead field features

- **Symptom:** Local unit/sandbox tests pass 100%, yet the feature crashes or silently does nothing on the phone.
- **Class:** Test reliability · **Status:** Policy enforced.
- **Confirmed historical cases:**
  - Settings stubs accepting arbitrary `**kwargs` hid `TypeError` that blanked the entire settings screen.
  - Animator stubs accepting `float` hid `TypeError: Cannot convert float object to long` on `setDuration()`.
  - `getLocationOnScreen()` stub returning a list hid missing `int[]` out-parameter `TypeError`.
  - `TextView` stub preserving `SpannableString` hid Android wrapping text into `SpannedString`.
  - Testing helper methods unbound hid initialization-order bugs in screen construction.
- **Lesson:** A green mock that diverges from Android/Chaquopy contracts is worse than no test. When a feature passes locally and fails on device, **audit the mock first**.

## KF-06 · Audio RMS envelope collapse on loud/compressed mastering

- **Symptom:** Audio DP alignment clumps dozens of lines onto the same timestamp in the second half of a track.
- **Class:** Algorithm quality · **Status:** Solved for legacy DP; **mandatory prerequisite for Plan B** (`PIT-22`).
- **Root cause:** Percentile normalization (P30..P98) assumes a quiet noise floor. Loud modern masters keep instrumental RMS above threshold between vocal phrases, collapsing segments together.
- **What failed:** Clamping tail timestamps and testing on synthetic envelopes generated from LRCLIB timestamps (passed 100% on synthetic data while failing on real tracks).
- **Working fix:** Mandatory sanity gate rejecting collapsed alignments (N+ identical starts or N+ gaps < 0.3 s) with fallback to honest line/plain sync, plus evaluation on a real-audio ground-truth corpus.

## KF-07 · "Filter applied" != "visibly rendered" (`SRC_IN` alpha ceiling & stale `setColorFilter`)

- **Symptom:** Icon or glyph stays dark even though getter dumps report `alpha=1.0` and `colorFilter != null`.
- **Class:** Rendering · **Status:** Solved (`PIT-24`, `PIT-26`).
- **Root causes:**
  1. `ImageView.setColorFilter()` applies to the current drawable; swapping the drawable via `setImageResource()` drops the filter while `getColorFilter()` still returns the old filter.
  2. `PorterDuff.Mode.SRC_IN` computes `Ra = Sa * Da`, so an already-dim destination alpha permanently caps brightness.
- **Lesson:** For color/alpha/tint bugs, inspect actual rendered pixels (`View.draw` into software `Bitmap` + `getPixel`), not just property getters.

## KF-08 · Tests encoding a wrong layout model

- **Symptom:** Automated layout assertions stayed green while lines physically overlapped on screen.
- **Class:** Test reliability · **Status:** Policy enforced.
- **Root cause:** The test mirror modeled single-margin gaps instead of `LinearLayout`'s summed adjacent margins, turning a bug into an enforced "invariant".
- **Lesson:** When local tests disagree with device screenshots, first question whether the test model itself is wrong.

## KF-09 · Black baked glyphs in off-screen `StaticLayout` from Chaquopy worker

- **Symptom:** Bitmaps baked from `StaticLayout` inside a Python worker thread rendered solid black glyphs instead of white.
- **Class:** Rendering · **Status:** Solved (`PIT-27`); largely bypassed by Java `Pane.java`.
- **What failed:** Setting `TextPaint.setColor` before `StaticLayout.Builder.obtain`, setting color on `layout.getPaint()`, or manual `drawText` with `Color.argb` from Python worker threads.
- **Working fix:** Perform `StaticLayout` + `RenderNode` recording in native Java (`Pane.java`), or if ever baking from Python, detect black pixels and recolor via `drawColor(color, PorterDuff.Mode.SRC_IN)` once.

## KF-10 · Unverified "perf fixes" chasing the wrong bottleneck

- **Symptom:** 40–150 ms hitches during lyrics scrolling on 165 Hz devices.
- **Class:** Performance · **Status:** Open diagnostic discipline.
- **What failed:** Three consecutive blind rendering tweaks (wheel math, deferred margin relayout, blaming ART GC) produced zero user-visible improvement.
- **Verified facts (`gfxinfo` + `atrace`):** Frame draw stages totaled only 9–27 ms, ART GC pauses were 0.5–1.9 ms, while `IntendedVsync -> HandleInputStart` stalled 15–85 ms because the UI thread was blocked *before* frame drawing even began (and the same stalls occurred on regular chat screens in the host client).
- **Lesson:** **Never ship blind performance guesses.** Target only bottlenecks backed by direct code/profiler evidence (such as confirmed synchronous UI-thread disk/JNI work in `send_extras` or confirmed per-frame empty GPU blur/allocations in `Pane.onDraw` — see `AUDIT.md`), and verify with `adb shell dumpsys gfxinfo`.

## KF-11 · Shared-server outage mistaken for client regression

- **Symptom:** Telemetry/requests stopped working simultaneously across multiple phones/clients.
- **Class:** Infrastructure · **Status:** Solved.
- **What failed:** Investigating client hooks and client version updates as the cause.
- **Root cause:** Shared backend server disk hit 100%, causing unhandled `ENOSPC` -> HTTP 500 on append-only log writes.
- **Lesson:** When multiple devices fail simultaneously, check the shared server/network endpoint first before touching client code. Keep server logging best-effort so disk errors never break HTTP handlers.

## KF-12 · Destructive `git checkout --` wiping uncommitted work

- **Symptom:** An agent ran `git checkout -- <path>` to revert a step and erased days of uncommitted changes in shared working trees.
- **Class:** Workflow / Git · **Status:** Policy enforced.
- **Lesson:** Never run destructive git commands (`checkout --`, `reset --hard`, `stash`, `clean`) when uncommitted changes may exist in the repository.

## KF-13 · ANR deadlock: UI thread blocked on non-reentrant Python `threading.Lock`

- **Symptom:** Client freezes completely ("Input dispatching timed out" or service ANR after ~60 s); Java thread dump shows `main` blocked in `Java -> Python -> PyThread_acquire_lock_timed -> sem_wait` while all other Java threads are sleeping (`S`).
- **Class:** ANR Deadlock · **Status:** Solved; critical lessons retained (`PIT-31`).
- **Root cause:** A refactored helper acquired `self._ui_lock` internally while one call site already held the same non-reentrant `threading.Lock` -> immediate self-deadlock on the UI thread.
- **False lead that cost a session:** A Python stuck-thread probe looked at `threading.main_thread()` and blamed `_sync_loop` — but in Chaquopy, `threading.main_thread()` is **`pluginsQueue`** (the thread that initialized the interpreter), **not** Android's UI main thread!
- **Lessons:**
  1. Never call lock-acquiring helpers from inside another `with lock:` block on a non-reentrant `threading.Lock`; keep UI-thread Python lock-free wherever possible.
  2. When diagnosing ANRs, grab `adb shell dumpsys dropbox --print data_app_anr` immediately and judge by the Java stack of `main`, not just the ANR subject string.
  3. Never identify Android's UI thread via `threading.main_thread()` in Chaquopy; capture `threading.get_ident()` inside an actual UI callback.
