## [LFy_Importer.plugin](../../reference/lyricfy-0.27/addons/LFy_Importer.plugin) (`__id__="lfy_importer"`, `__name__="LFy Importer"`, `__version__="1.1.1"`, `__min_version__="11.12.1"`, `__icon__="CoolCheeseBeefba/0"`, L43–49)

### 1. User-Visible Features
- Saved Messages lyric source (`saved_messages_lrc_provider`, L364–422): scans Telegram "Saved Messages" for matching lyric files (`.lrc`, `.ttml`, `.krc`, `.qrc`, `.yrc`, `.lys`, `.json`) after cache miss and before online search, returning raw/decoded text to LyricFy.
- KuGou `.krc` decryption (`_krc_decrypt_bytes`, L213–237): decrypts binary XOR+zlib `.krc` attachments into UTF-8 lyric text.
- Settings page (`_create_settings_items` / `create_settings`, L450–487, L584–585): renders 5-state integration status (`"msg_info"`), the Saved Messages toggle, and a log export row in plugin settings and LyricFy's `settings_providers`.
- Debug log export (`_importer_export_own_log`, L427–448): triggers `reg.export_debug_log(view, __name__)` to copy plugin logs to clipboard, or displays `BulletinHelper.show_error` if LyricFy is missing or export throws.
- Shared registry integration (`_register_with_lyricfy` / `_unregister_from_lyricfy`, L516–582): publishes `saved_messages_lrc_provider`, `importer_addon_version`, and `settings_providers` to `sys.modules['_lyricfy_registry']` (`API_VERSION="1.0"`) on load/unload.

### 2. Settings
- `key="saved_messages_lrc_enabled"` (`Switch`, L472–483):
  - **label**: `"Искать лирику в «Избранном»"` (L474; subtext L476–481, icon `"msg_search"` L482)
  - **default**: `True` (`DEFAULT_SAVED_MESSAGES_LRC = True`, L146, L475)
  - **choices**: boolean (`True` / `False`); stored in LyricFy base settings and read via `reg.get_base_setting(key, default)` (L120–141; string coercion accepts `"1"`, `"true"`, `"yes"`, `"on"` case-insensitively as `True`)
- Non-persisted settings UI elements (`_create_settings_items`, L468–486):
  - `Header("LFy Importer")` (L468)
  - `Text(text=status, icon="msg_info")` (L469; 5 status strings at L456–466)
  - `Divider()` (L470, L484)
  - `Header("Источник «Избранное»")` (L471)
  - `Text("Экспортировать debug-лог LFy Importer (буфер обмена)", icon="msg_copy", on_click=_importer_export_own_log)` (L485–486)

### 3. Search / Matching / Sync / Animation Logic
- **Sync & animation**: none in this file; LyricFy base parses returned text/raw formats and performs all timing/sync/animation (L13–17, L368).
- **Accepted extensions** (L161–167): `_LYRIC_EXTS = (".lrc", ".ttml", ".krc", ".qrc", ".yrc", ".lys", ".json")`, matched case-insensitively via `_LYRIC_EXT_RE = r"\.(lrc|ttml|krc|qrc|yrc|lys|json)$"` (L162).
- **Normalization** (`_norm_for_match`, L170–174): `lowercase` -> `"ё"` replaced by `"е"` (L172) -> `re.sub(r"[^0-9a-zа-я]+", " ", s)` (L173) -> collapse `\s+` to `" "` and `.strip()` (L174).
- **Filename match scoring** (`_lrc_filename_match_score(filename, title, artist)`, L177–196):
  1. Strip extension via `_LYRIC_EXT_RE` (L182–183); compute `fn = _norm_for_match(stem)`, `t = _norm_for_match(title)`, `a = _norm_for_match(artist)` (L184–188).
  2. If `not fn or not t`: return `0` (L186–187).
  3. If `a` is non-empty and `fn == f"{a} {t}"` or `fn == f"{t} {a}"`: return `3` (L189–191).
  4. If `fn == t`: return `3` (L192–193).
  5. If `f" {t} "` in `f" {fn} "`: return `2` (whole-title token match; L194–195).
  6. Otherwise return `0` (no score `1` partial substring match; L180–181, L196).
- **Candidate selection** (`saved_messages_lrc_provider`, L384–394):
  - Reject any candidate with `sc < 2` (minimum score threshold = `2`, L387–388).
  - Pick single best maximizing `(score, date)`: `sc > best[0] or (sc == best[0] and date > best[1])` (L389–390).
- **Saved Messages scan** (`_scan_saved_messages`, L148–157, L240–319):
  - Constants: `SAVED_MSG_PAGE_SIZE = 100` (L148), `SAVED_MSG_MAX_PAGES = 4` (L149, max ~400 messages), `SAVED_MSG_PAGE_TIMEOUT_SEC = 8.0` (L150).
  - `messagesDidLoad` arg indices: `_SM_ARG_DIALOG_ID = 0` (L154), `_SM_ARG_OBJECTS = 2` (L155), `_SM_ARG_IS_END = 9` (L156), `_SM_ARG_CLASS_GUID = 10` (L157).
  - Outer loop `for from_cache in (True, False)` (L247): Pass 1 queries local DB; if `found` is non-empty, skips server pass 2 (L317–318).
  - Inner loop `page in 0..3` (L249): allocates `guid = int(TgConnectionsManager.generateClassGuid())` (L250), registers `dynamic_proxy(NotificationCenterDelegate)` on `messagesDidLoad` (L255–274), invokes `loadMessages` with `max_id` (starts `0`, L248, L279–281), awaits `threading.Event.wait(8.0)` (L282–284), removes observer in `finally` (L285–289).
  - Collects `(mo, fn, date, doc)` for `mo.messageOwner.media.document` whose `getDocumentFileName` matches `_lyric_ext` (L296–309); updates `max_id = min(positive messageOwner.id on page)` (L305–307, L316); stops pagination if `got["end"]` or `page_min_id is None` (L314–315).
- **Download & decoding** (`_read_saved_message_lrc_text`, L151, L199–237, L322–356):
  - Constant: `SAVED_MSG_DOWNLOAD_TIMEOUT_SEC = 15.0` (L151), disk poll sleep `0.25` s (L342).
  - Checks `fl.getPathToMessage(mo.messageOwner)`; if missing/non-existent, calls `fl.loadFile(doc, mo, 1, 0)` (fallback `fl.loadFile(doc, mo.messageOwner, 1, 0)`, priority `1` = `PRIORITY_NORMAL`, cache type `0`) and polls every `0.25` s up to `15.0` s until `f2.exists() and f2.length() > 0` (L325–342).
  - For `ext == "krc"` (L209–237, L350): calls `reg.krc_decrypt(b)` if available; fallback tries header offsets `(8, 12, 0, 4)` when `b[:4] == b"krc1"` else `(0, 4)`, XORs with 16-byte `_KRC_XOR_KEY = [0x40, 0x47, 0x61, 0x77, 0x5E, 0x32, 0x74, 0x47, 0x51, 0x36, 0x31, 0x2D, 0xCE, 0xD2, 0x6E, 0x69]` (L209–210), then `zlib.decompress` -> UTF-8 (`errors="replace"`).
  - For all other extensions (`_decode_lrc_bytes`, L199–206): tries `"utf-8-sig"`, then `"utf-16"`, fallback `"utf-8"` (`errors="replace"`).
- **Result classification & output dict** (L361, L400–419):
  - `_LRC_TIMECODE_RE = re.compile(r"\[\d{1,3}:\d{2}")` (L361).
  - Base fields: `{"source": "Избранное", "source_url": None, "matched_title": title, "matched_artist": artist}` (L401–406).
  - If `ext == "lrc"`: sets `"synced_text": raw` if `_LRC_TIMECODE_RE.search(raw)` matches, else `"plain_text": raw` (L407–412).
  - If `ext != "lrc"`: sets `"raw": raw`, `"raw_format": ext` (L413–416).
- **Registry slots** (`_LFY_SLOTS`, L495–498, L521–581):
  - Requires `reg.API_VERSION in (None, "1.0")` (else aborts, L521–525); sets `reg.API_VERSION = "1.0"` (L526).
  - `("saved_messages_lrc_provider", saved_messages_lrc_provider, "abort", "set_none")` (L496): aborts if occupied by another callable; sets `None` on unload if `==`.
  - `("importer_addon_version", "1.1.1", "overwrite", "del")` (L497): overwrites on load; `delattr` on unload.

### 4. Network Endpoints and Request/Response Formats
- **HTTP/REST/WebSocket endpoints**: none.
- **Telegram client internal APIs** (`org.telegram.messenger.*`, imported at L70–74):
  - `TgUserConfig.selectedAccount` (`int`), `TgUserConfig.getInstance(acc).clientUserId` (`int`, Saved Messages `dialog_id`, L378–379).
  - `TgMessagesController.getInstance(acc).loadMessages(dialogId, mergeDialogId=0, loadInfo=False, count=100, max_id, offset_date=0, fromCache, midDate=0, classGuid=guid, load_type=0, last_message_id=0, mode=0, threadMessageId=0, replyFirstUnread=0, loadIndex=page, isTopic=False)` (L30–32, L279–281): dispatches local SQLite read (`from_cache=True`) or Telegram MTProto history fetch (`from_cache=False`).
  - `TgNotificationCenter.getInstance(acc)` (`messagesDidLoad`, L245–289): callback `didReceivedNotification(nid, nacc, *args)` with `args[0]=dialogId`, `args[2]=objects` (iterable of `MessageObject` having `.messageOwner.id`, `.messageOwner.date`, `.messageOwner.media.document`), `args[9]=isEnd`, `args[10]=classGuid` (L33–34, L154–157, L256–267, L298–308).
  - `TgConnectionsManager.generateClassGuid()` (L250): integer GUID correlating `loadMessages` call with `messagesDidLoad`.
  - `TgFileLoader.getDocumentFileName(doc)` (L302); `TgFileLoader.getInstance(acc).getPathToMessage(mo.messageOwner)` -> `java.io.File` (L325, L338); `fl.loadFile(doc, mo, 1, 0)` / `fl.loadFile(doc, mo.messageOwner, 1, 0)` (L329, L332): downloads Telegram document to cache file on disk, read via `open(f.getAbsolutePath(), "rb")` (L346–347).
- **LyricFy in-process registry** (`sys.modules['_lyricfy_registry']`):
  - Outbound return dict (`saved_messages_lrc_provider(track)`): `None` or `{source, source_url, matched_title, matched_artist, (synced_text | plain_text | raw + raw_format)}` (L10–15, L401–416).
  - Inbound registry callables used: `reg.get_base_setting(key, default)` (L124, L133), `reg.debug_log(tag, message, source=__name__)` (L101–103), `reg.export_debug_log(view, __name__)` (L432, L441), `reg.krc_decrypt(bytes)` (L220–224).
