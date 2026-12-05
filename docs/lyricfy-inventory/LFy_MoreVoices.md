### Identity & Registry Contract (`addons/LFy_MoreVoices.plugin`, 902 lines)
- Plugin metadata: `__id__ = "lfy_morevoices"`, `__name__ = "LFy MoreVoices"`, `__version__ = "0.5.7"`, `__min_version__ = "11.12.1"`, `__author__ = "@mrtwentis"`, `__icon__ = "CoolCheeseBeefba/0"` (lines 37–49).
- Registry `sys.modules['_lyricfy_registry']` (`API_VERSION = "1.0"`, aborts if existing version not `None`/`"1.0"`, lines 726–736): registers `reg.line_text_transform = transform_lines` (if unoccupied/ours, lines 739–744), `reg.line_align_provider = line_align_provider` (if unoccupied/ours, lines 746–751), and appends `{"name": __name__, "version": __version__, "provider": _create_settings_items}` to `reg.settings_providers` (lines 753–764); reverses on `on_plugin_unload` and sets `_REMOTE_COMMA["stop"]` Event (lines 711–723, 769–785).

### 1) User-Visible Features
- **Bracket-to-backing extraction**: Splits non-empty `(...)` and `[...]` text out of non-`pause`/non-`meta`/non-`voice` lines into a single `"backing": True` line at the same `"time"`, or strips brackets and joins with `" "` on the main line if no outside text remains (lines 638–702, 296–316).
- **Word-span karaoke remapping**: Remaps `word_spans` character offsets onto the shortened main line and into the extracted backing line, extending first/last group spans across enclosing `(`/`)` and `", "` separators (lines 147–168, 285–291, 346–384, 421–428).
- **Multi-group backing joining**: Combines multiple bracketed groups from one line into `(...)`-wrapped runs separated by `", "` (when boundary chars are Latin/Cyrillic or remote rule returns `True`) or `"\n"` (otherwise) (lines 227–243, 386–441).
- **Segment metadata for LFy Predict**: Emits `"lfy_bx": {"gid": f"bx{line_idx}", "t": orig_text, "n": total_segs, "segs": ...}` on main and backing items when `total_segs >= 2` (lines 670, 679–683, 696–700).
- **Duet voice alignment**: Aligns solo lines of 1st vocalist `"left"`, 2nd vocalist `"right"` (requires >=2 solo lines), 3rd+ vocalists and `"ensemble"` lines `"center"`, aligns `"backing"` lines to their nearest preceding non-backing/non-pause/non-meta host, and defers `pause`/`meta`/non-duet tracks to global alignment (`None`) (lines 448–475, 527–633).
- **Shared settings & registration status UI**: Exposes LyricFy registry status (`line_text_transform`/`line_align_provider` state) and 6 base-storage settings in both the plugin settings page (`Plugin.create_settings`) and LyricFy's `settings_providers` (lines 753–765, 787–902).

### 2) Settings
All 6 keys live in LyricFy base storage (`reg.get_base_setting` / host settings UI, lines 71–84, 822–888); this plugin reads only `remove_arc_brackets` and `duet_align_enabled` (others are read/rendered by LyricFy base, lines 22–26, 813–819):
- `remove_arc_brackets` | `"Удалять дуговые скобки"` | `True` | `Switch` (`True` / `False`) — enable `()`/`[]` extraction into backing line (lines 661, 822–830).
- `duet_align_enabled` | `"Выравнивание дуэтов по голосам"` | `True` | `Switch` (`True` / `False`) — enable duet voice-based left/right/center alignment (lines 95–105, 554, 832–845).
- `backing_vocal_enabled` | `"Бэк-вокал для строк с одинаковым таймингом"` | `False` | `Switch` (`True` / `False`) — auto-detect backing vocal on identical/reversed adjacent line timestamps (lines 847–857).
- `backing_vocal_blend_pct` | `"Приглушение бэк-вокала (%)"` | `"45"` | `Input` (documented range `"1–99"`) — alpha blend % between inactive (0) and active (100) lines (lines 858–868).
- `backing_scale_influence_enabled` | `"Влияние масштаба неактивных строк на бэк-вокал"` | `True` | `Switch` (`True` / `False`) — `False` anchors backing scale between `18pt` and active; `True` between inactive and active (lines 869–878).
- `backing_scale_blend_pct` | `"Коэффициент масштаба бэк-вокала (%)"` | `"50"` | `Input` (documented range `"0–100"`) — interpolation % between the scale anchors above (lines 879–888).
- Boolean string parsing in `_base_bool_setting`: `"1"`, `"true"`, `"yes"`, `"да"`, `"on"` (case-insensitive, stripped) -> `True` (lines 79–81).

### 3) Search / Matching / Sync / Animation Logic & Constants
- **Search**: None in this file.
- **Bracket matching & text normalization** (lines 110–168, 248–350, 638–702):
  - `_BRACKET_RE = re.compile(r"(\(([^()]*)\)|\[([^\[\]]*)\])")` (line 110): non-nested `(...)` or `[...]`.
  - Skip line if not `dict`, `item.get("pause")`, `item.get("meta")`, truthy `item.get("voice")`, no `_BRACKET_RE` match, or `not _base_bool_setting("remove_arc_brackets", True)` (lines 649–664); `transform_lines` returns `None` when `changed == False` (line 702).
  - `_build_mapped_text` (lines 119–144): for main text (`collapse=True, no_space_before_punct=True`), collapses consecutive whitespace (`>=2` chars) into `" "` (single whitespace char preserved verbatim), pops trailing `" "` before `_NO_SPACE_BEFORE = set(",.!?;:\u3001\u3002\uFF0C\uFF0E\uFF1F\uFF01\uFF1B\uFF1A")` (line 113), strips leading/trailing whitespace, emits `mapping[orig_idx] = new_pos`. For bracket groups (lines 280–283), slices `(rs + 1, re_ - 1)` with `collapse=False, no_space_before_punct=False`; empty `g_text` is discarded.
  - `_map_span` (lines 147–168): clamps `hi = min(e, orig_len)`; maps `ns` = first `i in [s, hi)` in `mapping`, `ne` = `mapping[i] + 1` for last `i in [s, hi)` in `mapping`; drops if `e <= s`, `ns is None`, `ne is None`, or `ne <= ns`; preserves `"time"`.
  - Group span assignment (lines 285–291): assigns `sp` to a group if `rs <= int(sp.get("start_char", 0)) < re_`.
  - All-brackets line (`not main_text`, lines 296–316): joins non-empty `groups` with `" "` into `main_text`, remaps all `spans` via `union_map`, returns `groups = []` (no backing line).
  - Reading-order segments (lines 319–345): sequential `"o"` starting at `0` across non-whitespace main runs and non-empty groups; each segment stores `{"o", "s", "e", "os", "oe", "idx"}`. Emits `"lfy_bx"` if `total_segs = len(main_segs) + len(groups) >= 2` (lines 670, 679–682, 696–699).
- **Group separator & bracket span lighting** (lines 116, 173–243, 353–441):
  - `_LAT_CYR_RE = re.compile(r"[A-Za-z\u0400-\u04FF]")` (line 116); `_boundary_word(text, from_end)` returns `runs[-1]` or `runs[0]` (single matching char, or `""`, lines