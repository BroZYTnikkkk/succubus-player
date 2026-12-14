# M3 Expressive Components Specification

Exact `dp` measurements and interaction rules from `m3.material.io` (May 2025).

## 1. Button Groups (Replaces Segmented Buttons)
- **Standard Button Group:** spaced buttons (`8 dp` gap) with **reactive width**: pressing or selecting a button widens it slightly while neighboring buttons narrow (`Fast Spatial` spring).
- **Connected Button Group:** joined buttons (`2 dp` inner gap) inside one visual control; outer corners `Full` (`50%`), inner corners `4–8 dp` (`ExtraSmall`/`Small`), selected item morphs to `Full` pill.
- **Sizes:** XS (`32 dp`), S (`40 dp`), M (`48–56 dp`), L (`72 dp`), XL (`96 dp`).
- **Player Transport usage:** `Prev` + `Play/Pause` + `Next` as a hero Button Group: `Play/Pause` larger (`64–72 dp` height, wider or prominent shape), side buttons tonal (`48–56 dp`), reactive press morph via `Fast Spatial`.

## 2. Split Buttons
- Primary action + attached dropdown/menu button separated by **`2 dp`** gap.
- Sizes: XS (`32 dp`), S (`40 dp`), M (`56 dp`), L (`72 dp`), XL (`96 dp`).
- Outer corners `Full` (`50%`), inner corners `4 dp` resting → `8 dp` pressed/open.
- Trailing chevron rotates `180°` and morphs shape when menu opens.
- **Succubus usage:** "Shuffle / Play all" on Library/Playlist headers, or "Download" + quality picker.

## 3. Floating Toolbar / Floating Dock
- **Horizontal floating bar:** pill container (`Full` radius), **`16 dp`** minimum margin from screen edges, `surfaceContainerHigh` (or live glass tinted with surface container), elevation via tonal contrast.
- **Vertical floating bar (landscape):** placed on the side edge with **`24 dp`** margin (matches `land_dock` in Succubus Player).
- Active tab indicator: **`64 × 32 dp`** `Full` pill (`secondaryContainer`) behind active icon, morphing smoothly between tabs with `Default Spatial` spring; label `12 sp` Medium/SemiBold underneath.

## 4. Wavy Progress Indicator & Wavy Slider
- Active track is a smooth sine wave while playing; **flattens smoothly to a straight line when paused** (amplitude springs `A → 0` via `Default Spatial`, `0.8 / 380`).
- Geometry parameters:
  - **Amplitude:** `3–4 dp` (adds `6–8 dp` to track bounding height — reserve vertical room so timestamps stay clear of the thumb).
  - **Wavelength:** `24–36 dp` (moves smoothly along phase while playing; stops gently on pause).
  - **Track thickness:** `4 dp` active and inactive; **gap** `4–6 dp` around the vertical pill thumb (`4 × 24–28 dp` rounded `2 dp` thumb, widens/grows slightly on drag).
- Inactive track stays flat (`surfaceContainerHighest` or translucent `onSurface` 24%).

## 5. Expressive Loading Indicator
- Replaces boring circular spinner for short waits (< 5 s, e.g. lyrics search, pull-to-refresh).
- Continuous morph loop through 5–7 expressive shapes (e.g., `SoftBurst → Cookie9Sided → Pentagon → Pill → Sunny → Flower → SoftBurst`) while rotating slowly, driven by spring steps (`Fast Spatial`) inside a `48 dp` container (`primaryContainer` + `onPrimaryContainer` icon or uncontained `primary`).

## 6. Grouped Lists (Segmented Cards) & List Items
- **List item height:** `72 dp` for media rows (`56 dp` cover art, `12 dp` cover radius, `16 dp` horizontal padding).
- **Grouped rows (Settings, Library sections, Queue):**
  - Instead of full-width hairline dividers, group related rows with **`2 dp` vertical gaps** and `surfaceContainer` fill:
  - Top row: corners `[20, 20, 4, 4] dp`
  - Middle rows: corners `[4, 4, 4, 4] dp`
  - Bottom row: corners `[4, 4, 20, 20] dp`
  - Single row: corners `[20, 20, 20, 20] dp`
  - Currently playing row: `primaryContainer` / `secondaryContainer` tint + `20 dp` all-around corners.

## 7. Flexible Large Top App Bar & Search Bar
- Expanded header: `32 sp` Bold (`Headline Large Emphasized`) below navigation row (`big_below = True`), collapsing smoothly to `22 sp` Bold (`Title Large`).
- Search bar: `56 dp` height, `28 dp` (`Full`) radius, `surfaceContainerHigh` fill, `16 dp` horizontal margin.
