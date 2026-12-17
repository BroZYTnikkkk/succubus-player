---
name: m3-expressive
description: Material 3 Expressive (m3.material.io, May 2025) design system, spring motion physics, shape morphing, components, and Android View/Java DEX mapping for Succubus Player. Use whenever designing, reviewing, prototyping, or implementing Material 3 Expressive UI, themes, or animations.
---

# Material 3 Expressive (Succubus Player)

Single source of truth for Material 3 Expressive (`m3.material.io`) in this repository.
**Token-saving rule:** do NOT read every reference file at once. Read only the slice needed for the current task:

| Task | Read first |
|---|---|
| Spring animations, transitions, interruptible motion | `references/motion.md` |
| Corner radii, 35 shapes, press/toggle shape morphing | `references/shapes.md` |
| Dynamic color, surface containers, emphasized typography | `references/color-type.md` |
| Button groups, floating dock, split buttons, wavy slider, lists | `references/components.md` |
| Mapping M3E to Succubus Player (Android View + Java DEX, no Compose) | `references/android-views.md` |
| Interactive browser prototype before writing Java/Python | `scripts/preview_template.html` |

## Non-negotiable M3E rules (never violate)

1. **Spring physics, not arbitrary durations.** Use the 6 official M3E spring tokens (`fast`/`default`/`slow` × `spatial`/`effects`). Never overshoot opacity or color (`dampingRatio = 1.0` for effects; `< 1.0` only for spatial motion).
2. **Shape communicates state.** Pressed, checked, and playing states morph their shape (e.g., circle ↔ rounded square / scalloped cookie, connected group inner corners `4–8 dp` vs outer `50%`). Do not leave static rectangles with only an alpha ripple.
3. **Tone-based surfaces, not heavy shadows.** Separate hierarchy with `surfaceContainerLowest` → `surfaceContainerHighest` and `tonal` containers; avoid blurry drop shadows for elevation.
4. **Emphasized typography pairs.** Pair emphasized weights/sizes for hero titles and active controls with calmer baseline styles for secondary metadata.
5. **Succubus Player invariants:**
   - **No Python on frame.** Every per-frame spring, wave, or shape morph runs in Java DEX (`java/src/sculpt/*.java`).
   - **Colors from real cover pixels.** Never take exteraGram's `PlayerColors.glow` or invented hues.
   - **Do not break other themes.** `MornyeStyle` and `_StartRowStyle` currently inherit from `ExpressiveStyle` — decouple them before changing shared M3E layout/tokens.
   - **Both clients.** Must work on exteraGram 13.2+ and AyuGram 13.1.1 (no Jetpack Compose, no Android 14+-only APIs without fallback).

## MD3 vs M3 Expressive (do not slip back into static MD3)

- **Motion:** MD3 uses fixed durations/Bezier easing → **M3E uses 6 spring tokens** (`MotionScheme.expressive()`), interruptible, spatial overshoot + critically damped effects.
- **Shape:** MD3 has static corners + ripple → **M3E morphs shape by state** (circle ↔ rounded square / 35 expressive shapes on press, toggle, Play/Pause).
- **Controls:** MD3 uses flat `SegmentedButton` & docked `BottomAppBar` → **M3E uses reactive `ButtonGroup`, `ConnectedButtonGroup` (`2 dp` gap), `SplitButton`, `FloatingToolbar` (`16 dp` portrait / `24 dp` landscape), `WavySlider`, and `ExpressiveLoadingIndicator`**.
- **Lists & Type:** MD3 uses flat rows with hairline dividers → **M3E uses Segmented Grouped Lists** (`2 dp` gaps, `[20,20,4,4]` / `[4,4,4,4]` / `[4,4,20,20]`) and **Emphasized + Baseline** type pairs.

## Official M3E references

- Guidelines & blog (May 2025 player mockups & motion): `https://m3.material.io/blog` and `https://m3.material.io/components` (`toolbars`, `button-groups`, `split-button`, `sliders`, `loading-indicator`).
- Official Figma kit (exact tokens, spacing, 35 shapes): `https://www.figma.com/@materialdesign` (*Material 3 Design Kit*).
- Live Android reference: **Material 3 Catalog** (Compose, Google Play / AOSP).

## Low-token workflow for UI & animations

1. **Inspect references first** (official M3E specs + real player screenshots) — never design blind.
2. **Prototype first in HTML** (`scripts/preview_template.html`), then **run `unslop` rules** (strict 4px spacing grid, aligned columns, quiet chrome, zero slop) and **visually verify the rendered screenshot** before showing to the user.
3. **Lock tokens** (dp, sp, corner radii, spring `stiffness`/`dampingRatio`) from `references/*.md` — never guess numbers by trial and error.
4. **Implement in one clean pass** (Java DEX for per-frame math, `ExpressiveLook`/`ExpressiveStyle` for tokens), then verify once on device (`build_dex.py` → `build.py`).
