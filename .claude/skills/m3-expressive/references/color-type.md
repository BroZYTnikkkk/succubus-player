# M3 Expressive Color & Emphasized Typography

## Color System (Dynamic Color + Surface Containers)

M3 Expressive uses **tonal surface steps** instead of drop shadows to show elevation and containment.

### Surface Container Hierarchy (lowest → highest)
| Role | Dark theme feel | Light theme feel | Use for |
|---|---|---|---|
| `surfaceContainerLowest` | Deepest canvas | Purest white canvas | Base backdrop / deepest background |
| `surfaceContainerLow` | Subtle lift | Soft off-white | Grouped list container backdrop, quiet panels |
| `surfaceContainer` | Default card surface | Soft tinted neutral | Standard cards, list item groups, default containers |
| `surfaceContainerHigh` | Prominent surface | Slightly deeper tint | Search bar, dialogs, floating toolbar, active sheets |
| `surfaceContainerHighest` | Strongest neutral container | Distinct neutral fill | Tonal unselected chips, progress inactive track, hover/press base |

### Semantic Accent Roles
- `primary` / `onPrimary`: single hero action per screen (e.g., Play/Pause or primary FAB).
- `primaryContainer` / `onPrimaryContainer`: emphasized tonal hero (active Play state, active pill, highlighted playing row).
- `secondaryContainer` / `onSecondaryContainer`: tonal icon buttons, active navigation pill indicator, secondary toggles.
- `tertiaryContainer` / `onTertiaryContainer`: playful accent contrast (e.g., badges, mix tags, wavy accent highlights).
- `outlineVariant`: subtle `0.5–1 dp` dividers when needed (prefer surface contrast + `2–4 dp` gaps between grouped rows over harsh lines).

### Succubus Player Color Invariants
- **Extract from real cover pixels** (existing player palette pipeline). Never use exteraGram's `PlayerColors.glow` or invented purple hues on red covers.
- **Contrast check mandatory:** text on containers must meet **≥ 4.5:1** (body) and **≥ 3:1** (large titles, icons, active controls) in **both dark and light themes** (especially light theme with bright/white album covers — see `onTonal` fixes in `ROADMAP.md` P-9).
- **Color transitions:** always animate with **Effects springs** (`dampingRatio = 1.0`, `stiffness = 800` for backdrop, `1600` for controls) using ARGB/Lab interpolation — never overshoot channels.

## Emphasized Typography Scale (30 Styles: 15 Baseline + 15 Emphasized)

M3 Expressive pairs **Emphasized** styles (heavier weight, tighter display tracking) with **Baseline** styles to create instant visual hierarchy.

| Role | Baseline | Emphasized (M3E) | Succubus Player mapping |
|---|---|---|---|
| `Display Small` | 36 sp / Regular | 36 sp / Medium–Bold, tight tracking | Hero empty state / Wrapped stats numbers |
| `Headline Large` | 32 sp / Regular | **32 sp / Bold** (`big_sp = 32`) | Large Top App Bar tab title (Home, Library, Settings) |
| `Headline Small` | 24 sp / Regular | **24 sp / SemiBold–Bold** | Sheet headers, Playlist/Mix title |
| `Title Large` | 22 sp / Regular | **22 sp / Bold** (`title_sp = 22`) | Player song title, collapsed top bar, section headers (`preview_sp`) |
| `Title Medium` | 16 sp / Medium | **16 sp / Bold** | Track title in list rows, queue header |
| `Title Small` | 14 sp / Medium | **14 sp / Bold** (`section_sp = 14`) | Settings group headers, chip labels |
| `Body Large` | 16 sp / Regular | 16 sp / Medium | Player artist name (`artist_sp = 16`), empty state text |
| `Body Medium` | 14 sp / Regular | 14 sp / Medium | Track subtitle/artist in list (`row_sub_sp = 14`) |
| `Label Large` | 14 sp / Medium | **14 sp / SemiBold** | Filled/tonal button labels, pill tabs |
| `Label Medium` | 12 sp / Medium | **12 sp / SemiBold** | Dock tab labels, timestamps under seek bar, quality badge |

### Typography Rules
- Never make both title and subtitle bold in the same pair: **Emphasized title + Baseline subtitle** creates clean contrast.
- Keep `maxLines = 1` with marquee/ellipsize for player title & artist so multi-line text never shifts the transport controls.
- Use tabular numerals (`fontFeatureSettings = "tnum"`) for seek timestamps (`1:24 / 3:45`) so numbers don't jitter every second.
