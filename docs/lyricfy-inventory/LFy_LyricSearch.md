# LFy_LyricSearch (addons/LFy_LyricSearch.plugin, 3207 lines, v0.5.8, id lfy_lyric_search)

Addon that supplies ALL lyric search to LyricFy: 7 providers, parallel race, late upgrade, auto-retry, strict title/artist matching. Useless without LyricFy core. Python imports: requests, zlib, base64, html, ThreadPoolExecutor.

## 1. Features
- Unified search entry `search_track(track)` (L2861) -> `RaceSearch.get_lyrics`. Returns dict {synced_text, plain_text, source, source_url, matched_title, matched_artist, [raw, raw_format, model, word_synced_text, word_source, word_search_complete]}.
- 7 providers: server (VPS /search), kugou (KRC word-level), binilyrics (lrc.red Apple TTML word-level), unison (TTML/LRC), lrclib, netease, genius (plain text only).
- User-orderable provider priority (tap a row in settings = move up one; first row wraps to last). Persisted in addon's own file.
- Parallel race mode (default) vs sequential mode.
- Late upgrade slot: after a fast answer is shown, a higher-priority/word-level result replaces it.
- Auto-retry in background on total miss (6 attempts, query variants), result pushed to core via apply_retry_result.
- "Incomplete search" signal for pseudo-karaoke (server synthesized word tags from line timings).
- TTML->LRC-with-word-tags converter, KRC decrypt/convert, strict matching helpers (version/part/derivation conflicts).
- Settings screen: status text, provider order rows, 3 switches/input, "export debug log (clipboard)" row (L3205, `_lsy_export_own_log`).
- Debug logging `_lsy(tag,msg)` -> reg.debug_log(tag,msg,source=__name__) fallback plugin.log/print.

## 2. Settings (read via reg.get_base_setting; Switch/Input keys are stored in the BASE's settings, addon reads read-only)
| key | label | default | notes |
|---|---|---|---|
| vps_search_enabled | "Поиск на сервере (VPS)" | True | shared key; also needs LFy VPS present (reg.vps_tokenize_provider != None) |
| vps_search_url | (edited only on LFy VPS page) | "http://107.175.89.165:8000" | normalize_url strips trailing "/", "/search", "/health" |
| search_parallel_race | "Параллельный поиск (гонка источников)" | True | off => sequential |
| search_race_wait_sec_v2 | "Ждать приоритетнее, секунд" (Input) | "0" -> 0.0 | clamped [0,20]; comma->dot parse |
| search_auto_retry_enabled | "Авто-ретрай поиска в фоне" | True | |
Provider order file: `<ExternalCacheDir>/lfy_lyric_search/provider_order.json` = {"order":[ids]} (loader also accepts bare list). Default order: unison, server, binilyrics, kugou, lrclib, netease, genius. Legacy defaults (["server","kugou","binilyrics","unison",...] before 0.5.2 and ["unison","server","kugou","binilyrics",...] 0.5.2) are auto-migrated to current default. Unknown ids dropped; missing appended in default order. Labels: server "Сервер (VPS)", kugou "KuGou (пословный)", binilyrics "lrc.red (пословный)", unison "Unison (пословный)", lrclib "LRCLIB (синхр.)", netease "NetEase", genius "Genius (текст)".
Constants: NETWORK_TIMEOUT=6; HIGH_CONFIDENCE_THRESHOLD=0.72; VPS_SEARCH_TIMEOUT_SEC=15; SERVER_DEAD_COOLDOWN_SEC=15; RACE_TOTAL_DEADLINE_SEC=40; LATE_UPGRADE_MAX_WAIT_SEC=25; RETRY_DELAYS_SEC=(5,15,30,60,120,180); _RACES_MAX=4.

## 3. Algorithms
### Text normalization / similarity (L116-173)
- normalize_key: join parts, lowercase, replace non `[\w а-яё ()[]]` with space, collapse whitespace.
- ngram_similarity(a,b): base=(bigram_jaccard-ish + trigram)/2 where each = |A∩B|/max(|A|,|B|) over space-stripped ngram sets; if base<0.8 base=max(base, levenshtein_ratio) (ratio=1-dist/shorter_len, spaces removed); times digit factor (all digits concatenated; mismatch=0.5, else 1).
- _title_core (L259): strips parenthesised/bracketed groups and " - " dash parts that match version-marker regex (remix|version|верси|live|acoustic|акустик|cover|кавер|karaoke|instrumental|инструментал|remaster|edit|sped up|slowed(+reverb)|radio|extended|deluxe|bonus|demo|mono|stereo|hybrid|bootleg|vip|mix) or info-subtitle regex (from the series/movie/film/soundtrack/album/game/anime, theme song/from, main theme, OST, score, opening/ending, op/ed); part markers (pt/part/часть/vol/volume/act/chapter + number/roman/word-number, bare roman II..X) are normalized to " part N " and KEPT.
- _title_match(a,b) -> (sim, conflict): sim=ngram_similarity of cores; if sim<0.75 and shorter core>=4 chars is prefix (followed by space) of longer and remainder is info subtitle -> sim=max(sim,0.9). conflict = version marker present in exactly one side OR part mismatch (incl. one-sided) OR version descriptor conflict (remixer name inside "(X Remix)" / "- X Remix"; ignores the/a/an/original/official/radio/extended/club; conflict only if neither contains the other) OR morphological derivation conflict (same word count, word pair differs by suffix d/ed/r/er/ing/less/ful/able/ness, incl. e-drop and doubled consonant). desc/derivation conflict clamps sim to <=0.45.
- _artist_set_sim: split raw artist by `, / & ; feat. featuring ft. with vs. x 、`, normalize each; Jaccard (|∩|/max); if 0 -> word-set subset (ignoring the/a/an/and/feat/ft/of/with/vs) => 0.8, else common/max; both empty => 0.5; one empty => 0.
- _lrclib_same_trackish(a,b): no conflict, title sim>=0.75, artist set sim>=0.5 (or both empty), duration diff<=8 s (or missing).
- request_with_retry: retries=3 on 429/500/502/503/504 or exception, sleep 0.7*(attempt+1) s. Shared requests.Session, HTTPAdapter pool 20/20 max_retries=1 (_http_get/_http_request defer to monkeypatched requests.get).

### Match confidence (`_match_confidence`, L1558)
conf = t_sim*0.6 + a_sim*0.4; -0.15 if conflict; x0.4 if t_sim<0.75; +0.05 if synced/model/raw. No text => -1. Used by race pick and late upgrade; threshold 0.72.

### Generic candidate pick `_pick_scored_candidate` (L1837) for binilyrics / kugou / unison
Gates: title sim>=min_title and no conflict; artist sim>=min_artist (only if both artists known); |dur diff|<=15 s. Score = t_sim*40 + a_sim*30 + sync_bonus + max(0, 20 - 2*|dur diff|). Thresholds: binilyrics 0.65/0.35, kugou 0.60/0.30, unison 0.65/0.35. Unison bonus: syncType richsync or format ttml +25; linesync or lrc +10.

### LRCLIB (class LrclibLyricsProvider L680)
1. Fast path (`get_lyrics_fast`): GET /api/search with track_name(+artist_name) else q; timeouts (2,4). Fallback 2: q="title artist" (2,3.5); fallback 3: title with ()/[] removed. Pool = items with syncedLyrics else plainLyrics; filter by _title_match (no conflict, sim>=0.70) if any survive; pick max(id) (newest upload). If result has synced_text, return immediately.
2. Full path: two threads in parallel: fielded search (/api/search track_name+artist_name, timeouts (3,6), retry 3) and keyword search (`_collect_keyword_candidates`): variants = {track_name+artist_name}, q=query, q=title, q=artist (flagged `_artist_only_query`), q=normalized "artist title", camelCase-split variants (q and fielded), clean-title variants; deduped; run in batches of 3 threads with 0.4 s sleep between batches, each join 3.5 s. Thread joins limited to NETWORK_TIMEOUT*2+3 s. Merge/dedupe by id (or normalized name/artist/duration).
3. `_choose_best_candidate` scoring: synced +90 (no conflict) / +55 (synced with conflict) / plain +12; instrumental +3; title exact +32, containment 10+22*coverage, else ngram*28; artist exact +28 else a_sim*24; duration diff<=2 +22, <=5 +14, <=12 +5, else -min(20, diff/3); conflict -30; t_sim<0.25 -18; artist sim<0.25 -18; artist-only query & t_sim<0.25 -12; duration within 12 and t_sim>=0.75 +18; version descriptor both present: equal/contained +24 else -40. Reject if best<55. Final gates: title sim>=0.75, |dur|<=15 s, artist sim>=0.5, no conflict.
4. If no best: `_get_exact` GET /api/get with attempts (title+artist+duration, title+artist, title only); synced/instrumental preferred, plain kept as fallback; then live refresh.
5. If best: canonical refresh (fielded search by best's canonical names), same-song pool (`_lrclib_same_trackish`), attach target = GET /api/get (strict name/artist(+duration rounded), also clean-title) because LRCLIB publish attaches to the OLDEST matching track; identity gate (title>=0.75 no conflict, artist>=0.5, dur<=8 s). Otherwise pool filter dur<=5 s, prefer synced, max(id). Always `_live_refresh` = GET /api/get/{id} (uncached).
6. Result: instrumental => synced_text "[00:00.00]Инструментал". source "LRCLIB", source_url https://lrclib.net/api/get/{id}.

### Genius (`_try_get_genius_lyrics` L1420) plain text only
Queries: track.query; normalized "artist title" if different; camel-split title (+artist) or raw title; artist alone (artist_only flagged). Stops early when a hit title equals target. Per query: song search page1 (5), page2 if no strong hit (ngram>=0.6 with target title or >=3 hits when no title), else multi search. Score: title exact +32 / contain 10+22*cov / ngram*28 (+6 if whitespace-insensitive equal); artist exact +28 / contain +18 / ngram*24; penalties: title sim<0.25 -150, artist sim<0.25 and not contained -150, artist-only&title<0.25 -35, both<0.2 -20. Reject <40; extra gate title_sim<0.30 and artist_sim<0.93. Then scrape HTML `data-lyrics-container="true"` divs (depth-counted), br->newline, strip tags/entities, drop "[Verse]" lines and "Lyrics"/"Текст песни" header lines; fallback regex `"lyrics":{"body":{"plain":"..."`. In race scoring Genius gets -0.1.

### lrc.red (BiniLyrics)
q = "artist title". Search -> hits (isrc,title,artist) -> pick -> TTML at /s/{isrc}.ttml -> `ttml_to_lrc`. 429 => 180 s cooldown. Returns raw TTML (raw_format "ttml") for native ingestion by core.

### KuGou
q="title artist" (fallback title only), search song pagesize 10 -> pick by hash -> krcs search (ver 1, man yes, client mobi, keyword=matched title, duration ms, hash) -> up to 5 candidates, filter `_krcs_candidate_ok` (title sim>=0.6 no conflict, artist>=0.3, dur<=15 s; duration >1000 treated as ms) -> download krc (base64) -> `krc_decrypt` (prefers reg.krc_decrypt; local fallback: XOR with 16-byte key cycling then zlib; "krc1" container skips (8,12,0,4) else (0,4)) -> `krc_to_lrc`: line "[start,len]" + tokens "<off,dur,x>text" -> "[mm:ss.xx]<mm:ss.xx>text..."; drops credit lines (<100 chars, regex for Lyrics by/Composer/作词/etc) and first header "Title - Artist" line if start<5000 ms. Requires "<" in output. Returns raw KRC (raw_format "krc"). The KRC key bytes at L1737 are a public algorithm constant (not a secret).

### Unison
Exact: GET /lyrics?song&artist&duration(int) (retry without duration on 404); fallback /lyrics/search?q then /lyrics/{id}. 429 => 120 s cooldown. Data: hidden=>skip; format ttml => ttml_to_lrc (raw kept), format lrc / syncType richsync|linesync => body as LRC; else plain text.

### NetEase
Queries: track.query, then "artist clean_title". search/get (limit 5, type 1). Song score = t_sim*2 + a_sim - 0.5 if conflict; top 2 tried; candidate gate title>=0.6 no conflict, artist>=0.3, dur (ms/1000) <=15 s. GET song/lyric (lv=1,kv=1,tv=-1) -> lrc.lyric. Line-level only.

### TTML parser (L1580-1732)
Regex `<p>` blocks; recursive span walker collecting {b,e,text,bg}; bg = ttm:role "x-bg"; time parse supports HH:MM:SS.fff, seconds "12.3s", MM:SS.ff. ttml_to_lrc: main-vocal line "[line begin]<t>word..." then a separate line for background words using first bg word's time; fractional centiseconds `_stamp_ms` = MM:SS.cc.

### Server provider (ServerSearchProvider L2368)
Requires LFy VPS present + enabled. GET {url}/search?artist&track&duration, timeout 15 s. Any exception => dead for 15 s (skipped). Accept if synced_text|plain_text|model(dict). Marks `_lfy_via_server`. If word_synced_text has "<" and synced_text does not: synced_text_line=old synced_text, synced_text=word text.

### Race (RaceSearch._race L2591)
- ThreadPoolExecutor(max(2,len(order))), all providers submitted at once. Race state stored in _RACES[normalize_key(artist,title)] (max 4, oldest dropped) for late upgrade.
- Loop (poll 0.1 s, deadline 40 s): after each completion recompute `_pick_best`. Winner = highest-priority among results with conf>=0.72, but word-level beats line-level tier (within tier, order position decides); fallback = max of conf + (0.60 word | 0.25 synced) (-0.1 genius), not "confident".
- Break conditions: best at order position 0; no higher-priority provider still pending; or best confident+synced and wait_sec<=0.05 (instant delivery, server keeps running for late upgrade); or time since first hit >= wait_sec. Pool shutdown(wait=False).
- Sequential: first provider (in order) returning anything wins.
- Word detection `_is_word_result`: model.lines, or raw+raw_format, or word_synced_text with "<", or synced_text with "<"; pseudo-word (word_source starts "generated:" or == "unavailable") excluded.
### Late upgrade (`lyrics_late_provider(track, delivered)` L2715)
Looks up race by key. Upgrade rule `_is_upgrade`: conf>=0.72; word beats non-word; never downgrade word->line; otherwise candidate must be higher in order than delivered; skip if same source with identical synced text. Checks already-finished results (word first, then higher-order), else waits on pending futures (only those that could upgrade) for budget = 25 s - elapsed since race start (abort if <=0.5 s), poll 1 s.
### Incomplete search (`is_search_incomplete`) True only when pseudo-word result AND "word_search_complete" present and false.
### Auto-retry (L2874-3007)
on_search_missed(track): if enabled, epoch++ and start one daemon thread "LyricSearchRetry". Waits delays 5,15,30,60,120,180 s (sleep in 0.5 s ticks, aborts on epoch change/addon reload). Attempt n uses variant[(n-1)%len]: [title only; if title is "A - B" (dash split) -> artist A/title B then swapped; query_fallback string (filename); "as is" title+artist LAST]. Each attempt runs the full search_track(variant). On hit: reg.apply_retry_result(cache_key, duration, data). Needs core's apply_retry_result.

## 4. Network (all GET)
- http://{vps_url}/search?artist=&track=&duration= (15 s). Response fields: synced_text, plain_text, model, word_synced_text, word_source, word_search_complete, source, matched_title/artist, raw, raw_format.
- LRCLIB https://lrclib.net/api/search (track_name, artist_name, q), /api/get (track_name, artist_name, duration), /api/get/{id}; headers User-Agent "ExteraGram-LyricFy-Lyrics/1.0 (@mrtwentis)", Accept json. Fields: id, trackName, artistName, duration, syncedLyrics, plainLyrics, instrumental.
- https://lrc.red/search.json?q= (hits[].isrc/title/artist), https://lrc.red/s/{isrc}.ttml. UA Chrome/126 Windows.
- http://mobilecdn.kugou.com/api/v3/search/song?keyword&page=1&pagesize=10 (data.info[].hash/songname/singername/duration); http://krcs.kugou.com/search?ver=1&man=yes&client=mobi&keyword&duration&hash (candidates[].id/accesskey/song/singer/duration); http://lyrics.kugou.com/download?ver=1&client=pc&id&accesskey&fmt=krc&charset=utf8 (content base64).
- https://unison.boidu.dev/lyrics?song&artist&duration ; /lyrics/search?q ; /lyrics/{id}; UA "LyricFy/1.1 (+https://unison.boidu.dev; non-commercial)"; body data.{lyrics,format,syncType,hidden,song,artist}.
- https://music.163.com/api/search/get?s&type=1&offset=0&limit=5 (result.songs[].id/name/artists[].name/duration); https://music.163.com/api/song/lyric?id&lv=1&kv=1&tv=-1 (lrc.lyric).
- https://genius.com/api/search/song?q&per_page=5&page ; /api/search/multi ; song page HTML scrape. Mobile Chrome UA, X-Requested-With XMLHttpRequest, Referer genius.com/search.
- No API keys/tokens in file.

## 5. Registry (sys.modules['_lyricfy_registry'], API_VERSION must be "1.0" or absent)
Publishes (overwrite, removed on unload via set_none if still ours): lyrics_search_provider=search_track, lyrics_late_provider, on_search_missed, is_search_incomplete. Appends {"name","version","provider"=_create_settings_items} to reg.settings_providers.
Consumes: get_base_setting(key,default), debug_log(tag,msg,source=), export_debug_log, krc_decrypt, apply_retry_result(cache_key,duration,data), vps_tokenize_provider (presence test of LFy VPS).
Track duck-type fields read: title, artist, query, duration, query_fallback, cache_key.
