# Mapping M3 Expressive to Succubus Player (Android View + Java DEX)

Succubus Player hooks exteraGram (`13.2.2`) and AyuGram (`13.1.1`) using **Python (Chaquopy) + Java DEX (`java/src/sculpt/*.java`)** over standard Android `View` / `Canvas`. There is **no Jetpack Compose**.

## Where M3E Lives in This Repo

- **Tab & screen tokens:** `ExpressiveLook` in `sculpt/looks.py` (`key = "m3e"`).
- **Player layout & styling:** `ExpressiveStyle` in `sculpt/styles.py` (`key = DESIGN_M3E`).
- **Per-frame Java rendering (`java/src/sculpt/`):**
  - `Frame.java` — player frame, cover, buttons, recolor, mode transitions.
  - `SeekLine.java` — wavy progress / slider drawing.
  - `TabLight.java` — dock indicator animation.
  - `QueueList.java` — `RecyclerView` rows and playing highlight.
  - `Backdrop.java` / `Glass.java` / `Bars.java` — background, blur, visualizer.
  - `Md3.java` — native exteraGram M3 `Switch` tinted with player palette.

## Critical Architecture Pitfalls (Read Before Editing)

1. **Inheritance trap (`MornyeStyle`, `_StartRowStyle`):**
   - `MornyeStyle` and `_StartRowStyle` in `sculpt/styles.py` currently inherit from `ExpressiveStyle`.
   - Before redesigning `ExpressiveStyle` for `0.99.0`, **decouple** dependent styles (freeze their values or inherit from a shared base) so M3E changes never silently break Mornye or other themes.
2. **No Python on animation frames:**
   - Never run `Handler.postDelayed` or `ValueAnimator` listeners in Python per frame.
   - Put all `Spring1D` loops, shape-morphing `Path`s, wavy slider phase, and button-group width physics in `java/src/sculpt/*.java`, and expose tiny setter methods (`setPlaying(boolean)`, `setPressed(boolean)`, `setPalette(...)`) to Python.
3. **Zero per-frame allocations in `onDraw`:**
   - Pre-allocate `Paint`, `Path`, `RectF`, and `float[8]` corner arrays as fields. Reuse `path.rewind()` each frame.
4. **Client compatibility (exteraGram 13.2 + AyuGram 13.1):**
   - Use only standard Android SDK `Canvas` / `Path` / `GradientDrawable` / `View` APIs (min-safe, no Compose, no Android 14+-only calls without `Build.VERSION.SDK_INT` guard).
   - Never pull colors from `PlayerColors.glow`; use the plugin's real-pixel cover palette (`colors.tonal`, `colors.onTonal`, `colors.accent`, etc.).
5. **Module-friendly theme architecture (for `0.99.0` / `ID-15`):**
   - Keep M3E tokens declarative inside `ExpressiveLook` / `ExpressiveStyle` (pure data attributes + clean helper methods) so themes can later be registered via `api.provide("theme:...", ...)` in the module system.
6. **Build order:**
   - After editing `java/src/sculpt/*.java`: `python build_dex.py` → `python build.py`.
   - Measure smoothness with `adb shell dumpsys gfxinfo <pkg>` after adding any new per-frame effect.
