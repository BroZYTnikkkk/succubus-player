# LyricFy Module Knowledge Base

Working documentation for developing and maintaining `modules/lyricfy/` inside Succubus Player, adapted from the legacy LyricFy project knowledge base.

## Files in this folder

| File | What it covers | When to read |
|---|---|---|
| [`PITFALLS.md`](./PITFALLS.md) | Confirmed Chaquopy / Android Canvas / exteraGram / AyuGram pitfalls (`PIT-01`..`PIT-31`), annotated for the Java DEX + Python module architecture | **Always** before editing `modules/lyricfy/` |
| [`KNOWN_FAILURES.md`](./KNOWN_FAILURES.md) | Failure classes (`KF-01`..`KF-13`): symptom, root cause, what was already tried and failed, and proven diagnostic method | Before debugging any crash, ANR, lag report, or silently broken feature |
| [`AUDIT.md`](./AUDIT.md) | Full audit of `modules/lyricfy/` (v1.8.8): confirmed memory leaks, frame-drop/UI-stall bottlenecks, and ported/new bugs with exact file/line references and cleanroom fixes | Before making code fixes or porting new features |
| [`BACKLOG.md`](./BACKLOG.md) | Prioritized stabilization & cleanroom feature-port roadmap consolidated from legacy open tasks, plans, and `docs/lyricfy-inventory/` | When picking the next task or planning a milestone |

## Core Architecture & Porting Rules

1. **Cleanroom adaptation into one unified module (`modules/lyricfy/`)**:
   - Port **behavior and functionality**, never copy legacy `.plugin` code or replicate the multi-addon / `_lyricfy_registry` architecture.
   - Legacy files in `reference/lyricfy-0.27/` and `docs/lyricfy-inventory/` are behavioral specifications only.
2. **Zero per-frame Python on the UI thread**:
   - Every per-frame operation (morph curves, sweep progress, depth blur, kinetic/morph scroll, touch/gestures/scrubbing, backdrop effects, Predict word timing) MUST run in Java DEX (`modules/lyricfy/java/src/lyricfy/` -> `lyricfy.dex`).
   - Python (`succubus.py`, `lyricfy_py/*`) runs off the UI thread for search, caching, parsing, and Saved Messages, crossing to the UI thread only for lightweight one-shot view/configuration updates.
3. **Java DEX <-> Python contract sync**:
   - Any change to a `public static` method name or parameter list in `Pane.java` MUST update `Pane.SIGNATURES` in `modules/lyricfy/succubus.py` and rebuild `modules/lyricfy/lyricfy.dex` via `python build_dex.py --module lyricfy` in the same change.
4. **Line endings (`-text` in `.gitattributes`)**:
   - Files under `modules/**` preserve existing LF/CRLF endings. Check a file's line endings before editing and keep them unchanged.

## Engineering Discipline (Field-Tested Rules)

1. **Two-iteration rule**:
   - A blind hypothesis is allowed at most once. If the same bug/symptom survives two attempts without measurable progress, **stop hypothesizing** and collect hard facts first:
     - Crash / ANR: `adb shell dumpsys dropbox --print data_app_native_crash` / `data_app_anr` / `SYSTEM_TOMBSTONE`.
     - Color / alpha / tint issues: software bitmap pixel probe (`View.draw` + `getPixel`), not just getter dumps (see `KF-07`, `KF-09`).
     - Lag / frame drops: `adb shell dumpsys gfxinfo` / `atrace` / method timing before changing render math (see `KF-10`).
     - Alignment / timing quality: offline batch evaluation on real tracks, never synthetic-only inputs (see `KF-06`).
2. **Mock fidelity**:
   - If a test passes locally while the feature is broken on a phone, inspect the mock first (`KF-05`, `KF-08`). Mocks must replicate real Android/Chaquopy parameter types, out-parameters, and side effects.
3. **Keep `PITFALLS.md` and `KNOWN_FAILURES.md` alive**:
   - When a new trap or failure class is confirmed in the field, record it here in the same change so future sessions never repeat the same diagnosis.
4. **Public repository hygiene**:
   - Never commit local machine paths, personal credentials, tokens, server administration details, or raw crash dumps containing private data.
