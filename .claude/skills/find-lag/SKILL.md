---
name: find-lag
description: Finds what makes Succubus Player (or the client around it) stutter on a real phone - late frames, slow threads, the function or plugin to blame - and proves a fix with before/after numbers. Use when someone says the player lags, stutters, freezes, drops frames, heats the phone or drains the battery ("лагает", "тормозит", "дёргается", "фризит", "подвисает", "греется"), and after adding any effect, animation or hook that runs on a frame.
---

# Find the lag

Measure first, then name the cause, then fix, then measure again the same way. Do not guess a cause from the code:
here it has often been another plugin, a texture upload or a second window.

Tool: `scripts/lag.py` in this skill (standard library only). It needs `adb`: the `ADB` variable with its path, or
`SCULPT_ANDROID_SDK`, or adb in PATH. It only reads, it never taps. With several phones set `ANDROID_SERIAL`.

```
python .claude/skills/find-lag/scripts/lag.py state
```

## Before anything

1. Read "Правила работы на телефоне" in `CLAUDE.md`. They apply here in full.
2. `state` says which client is in front and how long ago the phone was touched. A person is using it: measure
   only what they do themselves, do not tap and do not install.
3. Ask or work out **which action** lags (cover swipe, opening a tab, lyrics, just playing) and in which client.
   A lag is measured during that action. A still screen draws no frames and shows nothing.

## Steps

| Step | Command | What it answers |
|---|---|---|
| 1 | `measure --save before.json` | Is it really late, and is it the UI thread, RenderThread or a background thread? |
| 2 | `trace --seconds 5 --save t.txt` | Which frames are slow, what was inside them, was the thread working or waiting? |
| 3 | `probe out.plugin`, install, `probe-log` | Which Python function, line and plugin, or which Java method, holds the UI thread? |
| 4 | fix, `python build.py`, install, `measure --save after.json` | |
| 5 | `compare before.json after.json` | Did it help, or is that noise? |

Stop at the step that names the cause. The action must run the whole time a command records.

Step 3 puts a plugin on the phone: only when nobody is using it, with the player closed before the install.
Remove `succubus_lag_probe` afterwards, always. Do not install LagWatch or another detector for this.

## Reading the numbers

- `late %` is Android's own count of frames past their deadline. Noise between identical runs is large (7% and 50% have
  been seen in a row), so compare medians of 3+ runs; when `compare` says the ranges overlap, nothing is proven.
- CPU is in % of one core and for the whole app: other plugins draw on the same threads.

| What you see | Likely cause | Where to look |
|---|---|---|
| UI: long `Record View#draw()` | drawing code, or a Python hook on draw | `sculpt/frame.py`, Java `sculpt.Frame`; step 3 |
| UI: long `layout`, `measure`, `traversal` | `requestLayout` reaching the player's sheet | `sculpt.Fence`, `Words.hold`, views that change size |
| UI: `(no name: ...)` or much time outside named work | Python or app code in a runnable or a hook | step 3 |
| UI: long `postAndWait` | the UI thread waits for RenderThread: the cause is there | RenderThread part of the trace |
| UI: `mostly WAITING`, not in `postAndWait` | a lock: usually a background Python thread holding the GIL | step 3, then threads started at that moment |
| Render: `Texture upload`, `allocateImageMemory` | a bitmap that is too big or made anew | cover sizes, bitmaps created on a frame |
| Render: `flush layers`, `Drawing` | blur, glass, shadows, hardware layers | `graphics.py` flags `power.cut_*` |
| Render: `dequeueBuffer`, `mostly WAITING` | the GPU is behind: too much is drawn over and over | effects one by one, see below |
| Frames fine, CPU high | work off screen, a timer, another plugin | the thread's name in `measure` |

**Which effect costs the most:** the player has its own profiler: Графика и заряд → «Нагрузка на телефон» → «Проверить
эффекты» (`sculpt/load_meter.py`). It turns the effects off one at a time. Music must play.

**Whose fault:** the player or something else on the phone? `probe-log` has `plugin` lines. Without the probe, measure
the same action with the player's effects at «Низкая»: if nothing changes, it is not our drawing.

## Known causes (look here before inventing a new one)

- Python on every frame. Forbidden: move it to Java (`java/src/sculpt`), see `CLAUDE.md`.
- `postInvalidateOnAnimation` on the whole player for something small: it redraws everything at 120 Hz.
- Heavy work at the moment a song changes: it belongs in `song_settled`, not in `song_started`.
- Filling a long list again, or many tiles at once: `later_batch`, the ready list in `QueueScreen`.
- Text tilted in 3D without `LAYER_TYPE_HARDWARE`; `BlurMaskFilter` under a finger.
- Network or disk on the UI thread; reflection without a cached `Field`/`Method`; `import` inside a hot function.

More of them, with the reasons: "Ловушки Chaquopy и клиента" in `CLAUDE.md`.

## The answer

Say the cause with its number ("layout of the sheet, 33 of 84 ms"), the file and line, and how sure it is. Then the fix.
After the fix give before and after from `compare`, with the action, the client and the number of runs. If the gain is
within the noise, say so and do not claim it. A new general trap goes into `CLAUDE.md`, one line.
