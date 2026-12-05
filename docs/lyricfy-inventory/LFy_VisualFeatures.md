### 1. User-Visible Features
- **Blurred Album Cover Background**: Center-crops cover art to square, LANCZOS-downscales, applies PIL `GaussianBlur`, and displays it full-screen (`CENTER_CROP`) behind lyrics (L4466-4472, L5093-5144).
- **Cover Crossfade & Track-Change Fade**: Fades old cover and grain to black on track change (L4639-4674), crossfades new cover in (L4952-5018), or fades to black when no cover is found (L5019-5061).
- **Cover Edge Zoom**: Scales cover `ImageView` layers (`setScaleX`/`setScaleY`) between 100% and 125% to hide blur edge artifacts (L4735-4747).
- **Screen Grain Overlay**: Generates a screen-sized monochrome noise bitmap (`FIT_XY`) shown only while a cover bitmap is active to mask upscale banding (L4482-4490, L4503-4618).
- **Readability Dim & Vertical Vignette**: Draws a semi-transparent black overlay or 9-stop top-to-bottom cosine vignette above the cover and grain (L4491-4495, L4749-4778).
- **Quality Profiles**: Controls blur cache dimensions, decode downsampling, `RGB_565` vs `ARGB_8888` bitmap format, and requested iTunes art size (L235-238, L4687-4727, L4939-4944).
- **Multi-Source Cover Fetch & Next-Track Preload**: Extracts local Telegram cover (`AudioInfo` or `document.thumbs`), races iTunes/Deezer/YouTube in parallel, keeps the highest-resolution art, and preloads the next queue track (L4825-4910, L5160-5312, L5367-5440).
- **Hole-Punched Lyric Shadows**: Renders a hardware-layered `FrameLayout` behind each line containing a blurred black twin (`+1,+2` px) punched out by a sharp `DST_OUT` glyph copy so shadows never bleed through translucent text (L3583-3764).
- **Depth Blur on Distant Lyrics**: Progressively blurs lines beyond 1 step from `current_index` using background-rendered `StaticLayout` bitmaps (or live `BlurMaskFilter` fallback) while keeping active and adjacent lines sharp (L397-423, L867-1963, L2902-3115).
- **Scrub Flat Mode**: During gesture scrubbing (`_scrub_active`), clears depth blur to 0 on all lines and fades in inactive-radius shadows on every line (L3384-3423).
- **Pause-Icon Depth Blur**: Blurs pause-row `ImageView` icons to match line depth radius via `BlurMaskFilter`, `RenderScript`, downscale, or alpha-dim fallback (L2461-2899).
- **Settings, Cache & Log Tools**: Registers settings inside LyricFy (`settings_providers`), shows integration status in plugin settings, prunes/clears disk cache, and exports isolated debug logs (L190-210, L4127-4284, L5808-5855).

### 2. Settings (`_create_settings_items`, L4127-4269)
- `lfy_bg_enabled` (`Switch`) — `"Включить красивый фон"` | default: `True` | choices: bool (L215, L225, L4133-4139)
- `lfy_bg_quality` (`Selector` / `Input` fallback) — `"Профиль качества"` | default: `1` (`"Сбалансированный"`) | choices: `["Экономный", "Сбалансированный", "Максимальный"]` (`0..2`) (L220, L230, L235, L4142-4146)
- `lfy_bg_dim_alpha` (`Input`) — `"Общее затемнение"` | default: `"145"` | choices: int `0..230` (L216, L226, L4147-4153, L4685)
- `lfy_bg_vignette_enabled` (`Switch`) — `"Мягкая виньетка"` | default: `True` | choices: bool (L221, L231, L4154-4160)
- `lfy_bg_vignette_strength` (`Input`) — `"Сила виньетки"` | default: `"52"` | choices: int `0..100`% (L222, L232, L4161-4167, L4733)
- `lfy_bg_cover_zoom_pct` (`Input`) — `"Масштаб обложки"` | default: `"106"` | choices: int `100..125`% (L223, L233, L4168-4174, L4736)
- `lfy_bg_blur_radius` (`Input`) — `"Размытие обложки"` | default: `"7"` | choices: int `0..100` (L217, L227, L4175-4183, L4781)
- `lfy_bg_cover_fade_ms` (`Input`) — `"Смена обложки"` | default: `"360"` | choices: int `100..1200` ms (L218, L228, L4184-4190, L4784)
- `lfy_bg_online_fallback` (`Switch`) — `"Искать обложку в сети"` | default: `True` | choices: bool (L219, L229, L4191-4197)
- `lfy_bg_screen_grain_enabled` (`Switch`) — `"Зерно поверх фона"` | default: `True` | choices: bool (L245, L247, L4198-4204)
- `lfy_bg_screen_grain_intensity` (`Input`) — `"Интенсивность зерна"` | default: `"35"` | choices: int `0..100` (L246, L248, L4205-4211, L4498)
- `text_shadow_enabled` (`Switch`) — `"Тень под текстом"` | default: `True` | choices: bool (L240, L4216-4222)
- `text_shadow_active_radius` (`Input`) — `"Тень активной строки (радиус)"` | default: `"8"` | choices: int `0..25` (L241, L4223-4229, L3488)
- `text_shadow_inactive_radius` (`Input`) — `"Тень остальных строк (радиус)"` | default: `"4"` | choices: int `0..25` (L242, L4230-4236, L3492)
- `depth_blur_enabled` (`Switch`) — `"Глубина (размытие дальних строк)"` | default: `True` | choices: bool (L243, L4237-4243)
- `depth_blur_max_radius` (`Input`) — `"Макс. радиус глубины"` | default: `"7"` | choices: int `0..35` (L244, L4244-4250, L417)
- Action buttons (no key): `"Экспортировать debug-лог Visual Features (буфер обмена)"` -> `_lsy_export_own_log` (L4255-4259, L5849-5853); `"Очистить кэш обложек и палитр"` -> `_clear_cache_click` (L4262-4267).
- Host setting read: `scroll_curve_mode` (from `controller._setting_int`) | default: `1` (SINE) | choices: `0..6` (L493-508).

### 3. Search, Matching, Sync & Animation Algorithms / Constants
- **Cover Matching** (L301-334): Strip `[\(\[\{][^\)\]\}]*[\)\]\}]` and `[^\w\s]`, collapse spaces, lowercase (`_normalize_match_text`, L306-312); keep tokens `len >= 2` (`_match_tokens`, L315-316). Score = `0.7 * (|Q & C| / |Q|) + 0.3 * SequenceMatcher(None, norm_Q, norm_C).ratio()` (L319-334). Accept iff `score >= COVER_MATCH_MIN_SCORE (0.55)` (L303, L5484, L5549, L5641).
- **Local & Online Cover Pipeline** (L4296-4429, L4825-4910, L5160-5440):
  - Local `AudioInfo`: only if `.mp3`/`.m4a` or MIME in `("audio/mpeg","audio/mp4","audio/m4a","audio/x-m4a")` (L4339-4349); polls `getCover()` `attempts=6`, `delay=0.2` s (L5174-5213); saves `embedded_<md5[:16]>.png` if `> 1024` B (L5224-5246). Fallback `document.thumbs`: picks max `w*h`, calls `FileLoader.loadFile` and polls `20 * 0.15` s (L5266-5309).
  - Online dedupe: `_COVER_INFLIGHT[(artist, title)]` `Event`, followers wait `timeout=30.0` s (L4296-4324).
  - Online search: runs iTunes, Deezer, YouTube threads in parallel, `thread.join(timeout=25.0)` (L5392-5400); outer worker `online_thread.join(timeout=30.0)` (L4881). Picks source with max `w*h` (L5406); replaces TG cover only if `online_area > tg_area` or no local cover shown (L4894-4902).
  - Preload: reads `SharedConfig.shuffleMusic` (aborts if True), `playOrderReversed`, `repeatMode == 2`, `forceLoopCurrentPlaylist` (`_peek_next_index`, L4352-4399); caches up to `_COVER_PRELOAD_MAX = 4` keys including `None` misses (L4404, L4421-4428).
  - Disk cache prune: `MAX_CACHE_FILES = 96`, `MAX_CACHE_BYTES = 64 MiB` (`64 * 1024 * 1024`), newest `mtime` kept, `.tmp` ignored (L260-261, L5808-5833).
- **Cover Sizing, Blur, Vignette & Grain**:
  - `QUALITY_DECODE_CAPS = [1080, 1440]` (profile 2 uses `screen_max_side`, L237, L4712-4717); `inSampleSize` powers of 2 until `<= max_side`, `ARGB_8888` if `quality >= 2` else `RGB_565` (L4933-4944).
  - `_blur_max_side` (L4699-4710): `base_cap = (480, 640, 800)[profile]`; `ramp = clamp(blur / 20.0, 0, 1)`; `near_screen = min(screen, 1600)`; `cap = round(near_screen + (base_cap - near_screen) * ramp)`; returns `min(max(cap, base_cap), screen)`.
  - `_online_cover_side` (L4719-4727): `max(1200, min(screen, 2400))` for `profile >= 2`, else `min((600, 900)[profile], screen)`.
  - Blur cache PNG key `"{src}|{mtime}|{size}|blur={blur}|side={max_side}|sq|v7"` (`md5[:16]`, valid if `> 512` B; L5103-5109).
  - Vignette (`_apply_dim_style`, L4749-4778): `edge = min(245, base + round(strength * 0.78))`, `center = max(0, base - round(strength * 0.22))`; 9 `TOP_BOTTOM` stops `k=0..8`: `t = abs(k-4)/4.0`, `a = center + (edge-center) * (0.5 - 0.5*cos(pi*t))`.
  - Grain (`_update_screen_grain`, `_generate_screen_grain_async`, L249, L4508-4598): `alpha = clamp(intensity / 100.0 * 0.45, 0, 0.45)` (`0` when `bg_bitmap is None`); screen noise pixels capped at `6_000_000` (scaled by `sqrt(6_000_000 / (w*h))`).
- **Host Sync & No-Op Gate**:
  - Registry slots (`_lyricfy_registry`, `BACKGROUND_HOST_API_VERSION = "1.0"`, L211, L5735-5755): `background_factory`, `text_effects_strategy`, `text_effects_transition`, `settings_providers`. `on_line_changed` is a no-op (L4676-4679).
  - `_vf_strategy_is_noop` (L3193-3320): skips JNI if not `_scrub_active`, settings (cached `_VF_NOOP_SETTINGS_TTL = 1.0` s) & target & cooldown unchanged, `view`/`row` identity unchanged, `_vf_depth_state` == target, no pending bitmap work, no active animators; forces full JNI pass every `_VF_NOOP_STRICT_EVERY = 8` calls per line. Logs perf warning if `calls > _VF_EFFECTS_RATE_LOG_THRESHOLD (40)` per 1.0 s (L3133, L3158-3162).
- **Cover, Depth Blur, Shadow & Icon Animations**:
  - Cover fade-out on track switch: `280` ms (`_finish_fade_to_black` at `340` ms, L4649-4656); cover/empty fade-in: `lfy_bg_cover_fade_ms` (`100..1200`, def `360` ms) with cleanup at `+ 80` ms (L4970-5040, L5091).
  - Depth blur target (`_vf_depth_radius_for`, L397-423): `0.0` if `_scrub_active` or disabled or `distance <= 1`; else `max_radius * min(1.0, (distance - 1) / 5.0)`.
  - Curves (`_vf_curve`, L493-543): `0` linear `u`; `1` sine `(1-cos(pi*u))/2` (default); `2` smoothstep `u^2*(3-2u)`; `3` quad; `4` cubic; `5` quart; `6` circ.
  - Animations require `_vf_af_present()` (`line_transition_strategy` or `scroll_strategy` in registry, L477-489), else snap immediately.
  - Depth transition (`DEPTH_BLUR_TRANSITION_MS = 300` ms, L256): `ValueAnimator` with `LinearInterpolator` + `_vf_curve`, start delay `min(120, max(0, dist - 1)) * 30` ms (L1788-1798, L2978-2990). Quantized steps `_VF_DEPTH_STEPS = 12` (drops to `6.0` if `max_blur > 14.0`, L563-572); micro-delta `<= max_blur / 12` snaps without animating (L1936-1942, L3558-3563).
  - Bitmap crossfade (`L615-624`, `L736-738`, `L919-1178`, `L1671-1916`, `L2311-2437`): `0.25` px level keys `round(r*4)`; `lfy-vf-bm-render` worker (`Queue(maxsize=64)`) renders `StaticLayout` (`half = radius >= max_r * 0.8` -> half-size bitmap); skips `main` capture if text alpha `< 25`; if sampled darkest pixel (stride 8) has `a >= 100` and `R+G+B < 60`, repaints `SRC_IN`; `sh` punches glyphs via `DST_OUT`. Pool limits: `_VF_BM_BYTES_MAX = 12 MiB`, `_VF_BM_ROW_LEVELS_MAX = 5`, cooldown `_VF_BM_FAIL_COOLDOWN_S = 8.0` s; prewarm window `±10` lines, max `24` items, debounce `250` ms, tick `30` ms.
  - Shadow coupling & morph (`L250-258`, `L546-559`, `L3482-3494`, `L3864`, `L3937-4085`): `TEXT_SHADOW_DX = 1.0`, `DY = 2.0`, `ACTIVE_ALPHA = 150`, `INACTIVE_ALPHA = 110`; alpha dim factor = `clamp(round((ca/255)*4)/4, 0.25, 1.0)`; depth coupling `_vf_shadow_frac = clamp(1 - r/max_blur, 0, 1)`. Scrub fade-in `SHADOW_FADE_MS = 200` ms; active/inactive morph `max(60, duration_ms)` (default `320` ms), snaps radius `r1` and steps alpha by `10`.
  - Pause icon blur (`L2488-2899`): pad `max(1, round(2.5 * (0.57735 * max_r + 0.6)))`; integer radius `round(min(r, max_r))`, cache max `16` entries; probes `maskfilter` -> `renderscript` (radius capped `25.0`) -> `downscale` (`k = max(2, round(r))`) -> `dim` (`1.0 - 0.5 * min(1.0, r/max_r)`), requiring `>= 4` changed pixels to accept engine.

### 4. Network Endpoints & Formats
- **iTunes Search** (L5456-5492): `GET https://itunes.apple.com/search?term=<artist+title>&media=music&limit=5` (`UA: ExteraGram-LFy-Visual-Features/1.2`, `timeout=(5.0, 10.0)`, 2 tries, `0.8` s retry delay). Reads JSON `results[]` (`artistName`, `trackName`, `artworkUrl100`); replaces `"100x100bb"` with `"{side}x{side}bb"`.
- **Deezer Search** (L5611-5649): `GET https://api.deezer.com/search?q=<artist+title>&limit=5` (same UA/timeouts/retries). Reads JSON `data[]` (`title`, `artist.name`, `album.cover_xl` or `album.cover_big`).
- **YouTube Innertube Search** (L263, L5511-5594): `POST https://www.youtube.com/youtubei/v1/search?key=AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8` (`UA: Mozilla/5.0 (Linux; Android 10)`, `Content-Type: application/json`, `timeout=(5.0, 10.0)`, 2 tries, `0.8` s delay) with JSON `{"context":{"client":{"clientName":"WEB","clientVersion":"2.20240101.00.00"}},"query":"<artist+title>"}`. Walks up to depth `14` for `<= 8` `videoRenderer` nodes (`videoId`, `title.runs[0].text` or `title.simpleText`), then fetches `GET https://i.ytimg.com/vi/{videoId}/maxresdefault.jpg` or `hqdefault.jpg`.
- **Image Download** (`_download_image_to`, L259, L5314-5365): `GET <url>` (`stream=True`, `timeout=(5.0, 12.0)`, `UA: ExteraGram-LFy-Visual-Features/1.2`). Requires HTTP `200`, `Content-Type` starting with `image/` (if present), `Content-Length <= 8 MiB` (`8 * 1024 * 1024`); streams `64 KiB` chunks, rejecting `< 512` B or `> 8 MiB`.
