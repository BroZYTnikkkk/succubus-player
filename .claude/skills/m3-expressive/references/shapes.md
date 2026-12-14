# M3 Expressive Shapes & Shape Morphing

Shape is a primary carrier of hierarchy and state in M3 Expressive.

## Corner Radius Scale (Official M3E Tokens)

| Token | Value | Typical Succubus Player usage |
|---|---|---|
| `None` | `0 dp` | Full-bleed edge dividers |
| `ExtraSmall` | `4 dp` | Inner corners of connected/split buttons (resting), compact badges |
| `Small` | `8 dp` | Filter chips, connected button inner corners (pressed), small pills |
| `Medium` | `12 dp` | List row cover thumbnails (`56 dp`), compact cards, menu items |
| `Large` | `16 dp` | Standard cards, grouped list outer corners, sheets inner blocks |
| `Large Increased` *(M3E)* | `20 dp` | Active queue highlight plate, medium action buttons, mini-player card |
| `ExtraLarge` | `28 dp` | Main player album cover, large tiles, dialogs, search bar (pill/28 dp) |
| `ExtraLarge Increased` *(M3E)* | `32 dp` | Top corners of modal bottom sheets, hero feature cards |
| `ExtraExtraLarge` *(M3E)* | `48 dp` | Extra-large expressive containers |
| `Full` | `50%` (pill / circle) | Floating toolbar, navigation pill indicator, circular icon buttons, resting Play/Pause |

## The 35 Expressive Shapes Library

Available in M3 Expressive for hero controls, avatars, badges, and loading indicators:
- **Basic / Geometric:** Circle, Square, Slanted, Arch, Fan, Arrow, Semicircle, Oval, Pill, Triangle, Diamond, Clamshell, Pentagon, Gem.
- **Organic / Cookies:** Sunny, Very Sunny, 4-Sided Cookie, 6-Sided Cookie, 7-Sided Cookie, 9-Sided Cookie, 12-Sided Cookie.
- **Floral / Clovers:** Ghostish, 4-Leaf Clover, 8-Leaf Clover, Burst, Soft Burst, Boom, Soft Boom, Flower, Puffy, Puffy Diamond.
- **Pixel / Other:** Pixel Circle, Pixel Triangle, Bun, Heart.

**Use with restraint:** reserve organic/cookie shapes for focal moments (Play/Pause morph, loading indicator, mix badges, active album/avatar accents) — never turn every list row into a wavy cookie.

## State-Driven Shape Morphing Rules

| Control | Resting | Pressed (`ACTION_DOWN`) | Checked / Active |
|---|---|---|---|
| **Icon Button (round)** | `Full` (circle) | Morphs to `Medium`–`Large` (`12–16 dp` rounded square) via **Fast Spatial** | Rounded square (`16 dp` / `Large`) with filled/tonal container |
| **Play / Pause (hero)** | Playing: rounded square (`20–24 dp`) or soft cookie; Paused: `Full` pill/circle | Slight squeeze + radius morph via **Fast Spatial** | Distinct silhouette between Playing and Paused |
| **Connected Button Group** | Outer corners `Full` (`50%`), inner corners `Small` (`8 dp`) or `ExtraSmall` (`4 dp`) | Pressed button widens slightly; adjacent buttons yield; inner corners soften | Selected button morphs to `Full` pill (or `Large` rounded rect) |
| **Grouped List Items** | First row: top `16–20 dp`, bottom `4 dp`; Middle: all `4 dp`; Last: top `4 dp`, bottom `16–20 dp`; Single: all `16–20 dp` | Active/pressed row smoothly increases corners toward `16–20 dp` | Playing row uses `Large Increased` (`20 dp`) tonal plate |

## Implementing Shape Morphing in Android View / Java DEX

1. **Corner-radius morph (90% of UI):** animate a single float `t` (`0..1`) with `Spring1D(0.6f, 800f)` and interpolate `float[8]` radii for `Path.addRoundRect(rect, radii, CW)` or `GradientDrawable.setCornerRadii(radii)`.
2. **Organic shape morph (Play button, Loading Indicator):** represent both shapes as closed cubic-Bezier or polar-radius tables with the **same number of control points** (e.g., 32–48 samples around `0..2π`), linearly interpolate `r(θ)` by spring `t`, and draw with a reusable `Path` (zero per-frame allocations).
