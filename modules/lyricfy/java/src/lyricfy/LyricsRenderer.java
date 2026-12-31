// LyricFy for Succubus Player. Apple Music / Lyricify Fluid renderer with ZERO per-frame allocations.
package lyricfy;

import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RecordingCanvas;
import android.graphics.RenderEffect;
import android.graphics.RenderNode;
import android.graphics.Shader;
import android.os.Build;
import android.text.StaticLayout;
import android.text.TextPaint;

import java.util.ArrayList;

/**
 * Fluid lyrics renderer:
 * - O(visible) cascade spring scroll with staggered wave delays (~35 ms/line, capped 260 ms)
 * - Word-by-word feathered sweep + gentle word lift + lightweight active glow (zero per-frame allocations)
 * - 5 discrete GPU RenderEffect blur levels (API 31+) with zero thrashing during touch/scroll
 * - Full-duration breathing 3-dot pause indicator
 * - Smart idle sleep return value so paused/settled frames never burn 120 Hz
 */
final class LyricsRenderer {

    private static final float CASCADE_STEP_MS = 35f;
    private static final long CASCADE_MAX_MS = 260L;
    private static final float WORD_LIFT_DP = 2.2f;
    private static final float BG_WORD_LIFT_DP = 1.4f;
    private static final float GLOW_RADIUS_DP = 9f;
    private static final float CREDIT_ALPHA = 0.30f;
    private static final long COME_MS = 450L;
    private static final float[] BLUR_FACTORS = {0f, 0.25f, 0.50f, 0.75f, 1.0f};

    // Pre-allocated reusable rendering objects (ZERO allocations inside onDraw)
    private final Matrix sweepMatrix = new Matrix();
    private final Paint dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint rulePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private LinearGradient sweepGradLtr;
    private LinearGradient sweepGradRtl;
    private int sweepGradColor;
    private boolean sweepGradInit;

    // 5 discrete RenderEffect blur levels (API 31+)
    private final RenderEffect[] blurEffects = Build.VERSION.SDK_INT >= 31 ? new RenderEffect[5] : null;
    private float blurCachePx = -1f;

    // Scroll & cascade tracking state
    float scrollPx;
    float prevScrollPx;
    float topSlack;
    int active = -1;
    int lastScrollActive = -1;
    boolean placed;
    long lastFrameMs;
    long frameId;

    LyricsRenderer() {
        dotPaint.setStyle(Paint.Style.FILL);
        rulePaint.setStyle(Paint.Style.FILL);
    }

    void resetForNewSong(boolean keepPlaced) {
        active = -1;
        lastScrollActive = -1;
        topSlack = 0f;
        placed = keepPlaced;
        lastFrameMs = 0L;
    }

    void onEndlessShift(float droppedPx, int newActive) {
        scrollPx -= droppedPx;
        prevScrollPx = scrollPx;
        topSlack = Math.max(0f, -scrollPx);
        active = newActive;
        lastScrollActive = newActive;
        placed = true;
    }

    void invalidateBlurCache() {
        blurCachePx = -1f;
    }

    private void ensureSweepGradients(int color) {
        if (sweepGradInit && sweepGradColor == color) {
            return;
        }
        sweepGradInit = true;
        sweepGradColor = color;
        final int opaque = (color & 0x00FFFFFF) | 0xFF000000;
        final int clear = color & 0x00FFFFFF;
        sweepGradLtr = new LinearGradient(0f, 0f, 1f, 0f,
                new int[]{opaque, clear}, new float[]{0f, 1f}, Shader.TileMode.CLAMP);
        sweepGradRtl = new LinearGradient(0f, 0f, 1f, 0f,
                new int[]{clear, opaque}, new float[]{0f, 1f}, Shader.TileMode.CLAMP);
    }

    private void ensureBlurEffects(float maxBlurPx) {
        if (Build.VERSION.SDK_INT < 31 || blurEffects == null) {
            return;
        }
        if (Math.abs(blurCachePx - maxBlurPx) < 0.15f) {
            return;
        }
        blurCachePx = maxBlurPx;
        blurEffects[0] = null;
        for (int s = 1; s < 5; s++) {
            final float r = maxBlurPx * BLUR_FACTORS[s];
            blurEffects[s] = r > 0.25f
                    ? RenderEffect.createBlurEffect(r, r, Shader.TileMode.DECAL)
                    : null;
        }
    }

    /**
     * Advances springs and draws the visible frame.
     * Returns next wake delay in ms: 0 = next vsync, >0 = delayed wake, -1 = idle watch.
     */
    long render(Canvas canvas, LyricsModel model, LyricsLayout layout, LyricsTouch touch,
                double p, double durationSec, boolean playing, long now,
                int width, float areaHeight, float density, int color, int pad) {
        final ArrayList<LyricsModel.Row> rows = model.rows;
        final int count = rows.size();
        if (count == 0 || areaHeight <= 0f) {
            return -1L;
        }

        frameId++;
        final float dt = lastFrameMs == 0L
                ? 0.016f
                : Math.min(Spring.MAX_DT, Math.max(0.001f, (now - lastFrameMs) / 1000f));
        lastFrameMs = now;

        final boolean synced = model.synced;
        final boolean userDragging = touch.dragging || touch.scrubbing;
        final boolean flinging = touch.stepFling(this, layout.totalHeight, areaHeight);
        final boolean userScroll = userDragging || flinging || touch.isFreeScrolling(now) || touch.browsed;

        // 1. Find active row (O(log N)) and scroll focus row
        final int newActive = synced ? model.findActiveIndex(p) : -1;
        final int scrollActive = synced
                ? model.findActiveIndex(p + LyricsConfig.scrollOffsetSec())
                : -1;
        active = newActive;

        // 2. Compute target scrollPx
        final float focusY = areaHeight * LyricsConfig.focus();
        final float maxScroll = Math.max(0f, layout.totalHeight - areaHeight * 0.4f);
        prevScrollPx = scrollPx;

        boolean activeChanged = false;
        int cascadeDir = 0;

        if (!userScroll) {
            if (synced) {
                final int focusIdx = scrollActive >= 0 ? scrollActive : 0;
                final LyricsModel.Row focusRow = rows.get(focusIdx);
                float targetScroll = focusRow.laidY + focusRow.height * 0.5f - focusY;
                if (targetScroll < -topSlack) {
                    targetScroll = -topSlack;
                }
                if (targetScroll > 0f && topSlack > 0f) {
                    topSlack = Math.max(0f, topSlack - (targetScroll - scrollPx));
                }
                if (placed && focusIdx != lastScrollActive && LyricsConfig.scrollMode() != 2) {
                    activeChanged = true;
                    cascadeDir = focusIdx > lastScrollActive ? 1 : -1;
                }
                scrollPx = targetScroll;
                lastScrollActive = focusIdx;
            } else {
                // Clean readable progress-based scroll for plain / unsynced lyrics
                final float frac = durationSec > 1.0
                        ? LyricsConfig.clamp((float) (p / durationSec), 0f, 1f)
                        : 0f;
                final float scrollRange = Math.max(0f, layout.totalHeight - areaHeight * 0.65f);
                scrollPx = scrollRange * frac;
                lastScrollActive = -1;
            }
        } else {
            if (scrollPx < -areaHeight * 0.3f) {
                scrollPx = -areaHeight * 0.3f;
            } else if (scrollPx > maxScroll + areaHeight * 0.3f) {
                scrollPx = maxScroll + areaHeight * 0.3f;
            }
            if (scrollPx >= 0f) {
                topSlack = 0f;
            }
        }

        // 3. Find visible row range [visStart .. visEnd] via binary search on laidY (O(log N))
        final int visStart = Math.max(0, findFirstVisible(rows, scrollPx - areaHeight * 0.35f) - 3);
        final int visEnd = Math.min(count - 1, findLastVisible(rows, scrollPx + areaHeight * 1.35f) + 6);

        // 4. Step springs ONLY for visible rows (O(visible))
        final int brightnessMode = LyricsConfig.brightnessMode();
        final boolean scrubFlat = touch.scrubbing && LyricsConfig.scrubFlat();
        final float inactiveScale = (brightnessMode == 2 || !synced || scrubFlat) ? 1f : LyricsConfig.inactiveScale();
        final float inactiveAlpha = (brightnessMode == 2 || !synced) ? 0.92f : LyricsConfig.inactiveAlpha();
        final boolean instantScroll = userScroll || !placed || LyricsConfig.scrollMode() == 2;
        final boolean blurAllowed = Build.VERSION.SDK_INT >= 31
                && LyricsConfig.blurEnabled()
                && synced
                && !userScroll
                && !touch.scrubbing;
        final float maxBlurPx = blurAllowed ? LyricsConfig.blurDp() * density : 0f;
        if (blurAllowed) {
            ensureBlurEffects(maxBlurPx);
        }

        final boolean hardware = Build.VERSION.SDK_INT >= 29 && canvas.isHardwareAccelerated();
        final boolean glowOn = LyricsConfig.glowEnabled() && brightnessMode != 2;
        final boolean wordFadeOn = LyricsConfig.wordFade() && brightnessMode != 2;
        final float unfilledAlpha = LyricsConfig.unfilledAlpha();
        final float backingAlpha = LyricsConfig.backingAlpha();

        boolean anySpringMoving = false;
        boolean anyCascadePending = false;
        boolean anyWordAnimating = false;
        boolean anyPauseActive = false;
        boolean anyComingIn = false;

        // Leader index for cascade staggering
        final int leaderIdx = scrollActive >= 0 ? scrollActive : Math.max(0, newActive);

        final boolean bigJump = Math.abs(scrollPx - prevScrollPx) > areaHeight * 1.5f;

        for (int i = visStart; i <= visEnd; i++) {
            final LyricsModel.Row row = rows.get(i);
            final float targetScreenY = row.laidY - scrollPx;
            final boolean isActive = synced && !row.divider && !row.plain && model.isRowActive(i, p);
            final boolean isScrubTarget = touch.scrubbing && touch.isScrubRow(i);

            final float targetScale;
            final float targetAlpha;
            if (row.divider) {
                targetScale = 1f;
                targetAlpha = 0.52f;
            } else if (row.plain || !synced) {
                targetScale = 1f;
                targetAlpha = 0.92f;
            } else if (isActive || isScrubTarget) {
                targetScale = 1f;
                targetAlpha = 1f;
            } else {
                targetScale = inactiveScale;
                targetAlpha = row.past ? inactiveAlpha * 0.7f : inactiveAlpha;
            }

            final boolean recentlyVisible = row.springsInit && row.lastVisitedFrame == frameId - 1L;
            row.lastVisitedFrame = frameId;

            if (!row.springsInit || !placed || (bigJump && !recentlyVisible)) {
                row.springY.snap(targetScreenY);
                row.springScale.snap(targetScale);
                row.springAlpha.snap(targetAlpha);
                row.targetY = targetScreenY;
                row.prevTargetY = targetScreenY;
                row.cascadeDelayMs = 0L;
                row.cascadeStartMs = 0L;
                row.springsInit = true;
            } else if (instantScroll) {
                row.springY.snap(targetScreenY);
                row.targetY = targetScreenY;
                row.prevTargetY = targetScreenY;
                row.cascadeDelayMs = 0L;
                row.cascadeStartMs = 0L;
            } else {
                if (!recentlyVisible) {
                    // Newly scrolled into visible window: start smoothly from previous scroll position
                    final float prevScreenY = row.laidY - prevScrollPx;
                    row.springY.snap(prevScreenY);
                    row.prevTargetY = prevScreenY;
                }
                if (activeChanged || !recentlyVisible) {
                    final int dist = cascadeDir >= 0
                            ? Math.max(0, i - leaderIdx + 1)
                            : Math.max(0, leaderIdx - i + 1);
                    final int absDist = Math.abs(i - leaderIdx);
                    final int step = Math.min(dist, absDist + 1);
                    row.prevTargetY = row.springY.getValue();
                    row.targetY = targetScreenY;
                    row.cascadeStartMs = now;
                    row.cascadeDelayMs = Math.min(CASCADE_MAX_MS, Math.round(step * CASCADE_STEP_MS));
                } else if (Math.abs(targetScreenY - row.targetY) > 0.5f) {
                    row.targetY = targetScreenY;
                }

                if (row.cascadeDelayMs > 0L && now - row.cascadeStartMs < row.cascadeDelayMs) {
                    row.springY.setTarget(row.prevTargetY);
                    anyCascadePending = true;
                } else {
                    row.cascadeDelayMs = 0L;
                    row.springY.setTarget(row.targetY);
                }
                if (row.springY.step(dt)) {
                    anySpringMoving = true;
                }
            }

            row.springScale.setTarget(targetScale);
            row.springAlpha.setTarget(targetAlpha);
            if (row.springScale.step(dt)) {
                anySpringMoving = true;
            }
            if (row.springAlpha.step(dt)) {
                anySpringMoving = true;
            }

            final float screenY = row.springY.getValue();
            row.y = screenY + scrollPx;
            row.scale = row.springScale.getValue();
            row.alpha = row.springAlpha.getValue();
            row.activeMix = isActive ? 1f : 0f;

            // Soft fade-in for newly appended endless-text rows
            float comeAlpha = 1f;
            if (row.came > 0L) {
                final float elapsed = (now - row.came) / (float) COME_MS;
                if (elapsed < 1f) {
                    comeAlpha = smoothstep(Math.max(0f, elapsed));
                    anyComingIn = true;
                } else {
                    row.came = 0L;
                }
            }

            final float effectiveAlpha = row.alpha * comeAlpha;

            // Cull strictly off-screen rows after spring update
            final float rowBottom = screenY + row.height * row.scale;
            if (rowBottom < -40f * density || screenY > areaHeight + 40f * density) {
                continue;
            }

            // 5. Draw row
            if (row.divider) {
                drawDivider(canvas, row, screenY, effectiveAlpha, width, pad, density, color);
            } else if (row.blank) {
                if (drawPauseDots(canvas, row, screenY, effectiveAlpha, p, now, width, pad, density, color)) {
                    anyPauseActive = true;
                }
            } else if (row.layout != null) {
                final int desiredBlurStep;
                if (!blurAllowed || row.plain || isActive || isScrubTarget) {
                    desiredBlurStep = 0;
                } else {
                    final int dist = newActive >= 0 ? Math.abs(i - newActive) : 0;
                    desiredBlurStep = dist <= 1 ? 0 : Math.min(4, dist - 1);
                }

                final boolean hasWordSync = isActive && wordFadeOn
                        && row.wordStart != null && row.wordBoxes != null && row.wordBoxes.length > 0;
                final boolean hasBgWordSync = isActive && wordFadeOn
                        && row.backingLayout != null && row.bgStart != null
                        && row.bgBoxes != null && row.bgBoxes.length > 0;

                if (hasWordSync || hasBgWordSync) {
                    anyWordAnimating = true;
                }

                drawTextRow(canvas, row, screenY, effectiveAlpha, isActive, hasWordSync, hasBgWordSync,
                        desiredBlurStep, hardware, glowOn, unfilledAlpha, backingAlpha,
                        p, width, density, color);
            }
        }

        // Snap off-screen rows cleanly so they never hold stale targets when scrolled into view
        snapOffscreenBoundary(rows, visStart - 1, scrollPx, inactiveScale, inactiveAlpha);
        snapOffscreenBoundary(rows, visEnd + 1, scrollPx, inactiveScale, inactiveAlpha);

        placed = true;

        // 6. Draw clickable credits
        if (drawCredit(canvas, model, layout, layout.creditLayout, layout.ownEnd, true, areaHeight, pad, density, color, now)) {
            anyComingIn = true;
        }
        drawCredit(canvas, model, layout, layout.pastLayout, layout.pastEnd, false, areaHeight, pad, density, color, now);

        // 7. Smart idle sleep calculation
        if (anySpringMoving || anyCascadePending || anyWordAnimating || anyPauseActive
                || anyComingIn || flinging || userDragging || touch.scrubbing) {
            return 0L;
        }
        if (!playing || !synced) {
            return -1L;
        }
        // Compute time until next lyric row starts so static line-synced songs sleep cleanly
        final double nextEvent = findNextEventTime(rows, newActive, p);
        if (nextEvent > p) {
            final long waitMs = Math.round((nextEvent - p) * 1000.0);
            return Math.max(16L, Math.min(200L, waitMs));
        }
        return 200L;
    }

    private void snapOffscreenBoundary(ArrayList<LyricsModel.Row> rows, int idx,
                                       float scrollPx, float inactiveScale, float inactiveAlpha) {
        if (idx < 0 || idx >= rows.size()) {
            return;
        }
        final LyricsModel.Row row = rows.get(idx);
        final float sy = row.laidY - scrollPx;
        row.springY.snap(sy);
        row.springScale.snap(row.divider || row.plain ? 1f : inactiveScale);
        row.springAlpha.snap(row.divider ? 0.52f : (row.plain ? 0.92f : inactiveAlpha));
        row.targetY = sy;
        row.prevTargetY = sy;
        row.cascadeDelayMs = 0L;
        row.y = row.laidY;
        row.springsInit = true;
    }

    private void drawTextRow(Canvas canvas, LyricsModel.Row row, float screenY, float alpha,
                             boolean isActive, boolean hasWordSync, boolean hasBgWordSync,
                             int blurStep, boolean hardware, boolean glowOn,
                             float unfilledAlpha, float backingAlpha,
                             double p, int width, float density, int color) {
        if (alpha <= 0.004f) {
            return;
        }

        // Base pass alpha: for word-synced active row, base is unfilledAlpha; otherwise full row alpha
        final float baseAlpha = hasWordSync ? unfilledAlpha * alpha : alpha;

        if (hardware) {
            ensureNodeRecorded(row, width, density, color, backingAlpha);
            if (Build.VERSION.SDK_INT >= 31 && row.blurStep != blurStep) {
                row.blurStep = blurStep;
                row.node.setRenderEffect(blurEffects != null ? blurEffects[blurStep] : null);
            }
        }

        canvas.save();
        canvas.translate(0f, screenY);
        if (Math.abs(row.scale - 1f) > 0.0005f) {
            canvas.scale(row.scale, row.scale, row.x + row.pivot, 0f);
        }

        if (!hasWordSync) {
            // Fast path for inactive rows and line-synced active rows: single cached RenderNode draw
            if (hardware && row.node != null) {
                row.node.setAlpha(baseAlpha);
                canvas.drawRenderNode(row.node);
            } else {
                drawRowDirect(canvas, row, baseAlpha, backingAlpha, density, color);
            }
            // Lightweight glow ONLY for active line-synced row when glow is enabled
            if (isActive && glowOn && !row.plain) {
                drawActiveLineGlow(canvas, row, alpha, density, color);
            }
        } else {
            // Word-synced active row: base pass (clipping out lifted singing word to avoid ghosting)
            // + completed words + feathered sweeping & lifting active word
            drawWordSyncedRow(canvas, row, alpha, baseAlpha, backingAlpha, hasBgWordSync,
                    hardware, glowOn, p, density, color);
        }

        canvas.restore();
    }

    /** Records static row text (main + backing + sub) into cached RenderNode ONCE (PIT-10 safe shadow). */
    private void ensureNodeRecorded(LyricsModel.Row row, int width, float density, int color, float backingAlpha) {
        if (Build.VERSION.SDK_INT < 29) {
            return;
        }
        if (row.node == null) {
            row.node = new RenderNode("lyricfy-row");
            row.node.setClipToBounds(false);
        }
        if (row.recorded) {
            return;
        }
        final int nodeW = Math.max(1, width);
        final int nodeH = Math.max(1, (int) Math.ceil(row.height));
        row.node.setPosition(0, 0, nodeW, nodeH);
        final RecordingCanvas rc = row.node.beginRecording(nodeW, nodeH);
        try {
            final float shadowDp = LyricsConfig.shadowDp();
            final float shadowR = shadowDp > 0.1f ? shadowDp * density : 0f;
            final int shadowColor = 0x66000000;
            final float shadowDy = shadowR * 0.35f;

            // Main layout recorded at FULL alpha (node.setAlpha handles uniform fading -> PIT-10 safe)
            if (row.layout != null) {
                final TextPaint tp = row.layout.getPaint();
                rc.save();
                rc.translate(row.x, 0f);
                try {
                    tp.setShader(null);
                    tp.setColor(withAlpha(color, 1f));
                    if (shadowR > 0f) {
                        tp.setShadowLayer(shadowR, 0f, shadowDy, shadowColor);
                    } else {
                        tp.clearShadowLayer();
                    }
                    row.layout.draw(rc);
                } finally {
                    tp.clearShadowLayer();
                    tp.setShader(null);
                    tp.setColor(color);
                }
                rc.restore();
            }

            float yOff = row.layout != null ? row.layout.getHeight() : 0f;

            // Backing vocal: PIT-10 safe isolated full-alpha saveLayerAlpha ONCE inside RenderNode record
            if (row.backingLayout != null) {
                yOff += 2f * density;
                final TextPaint bp = row.backingLayout.getPaint();
                final int bgAlphaByte = Math.round(255f * LyricsConfig.clamp(backingAlpha, 0.1f, 1f));
                final float bgH = row.backingLayout.getHeight();
                final float padS = shadowR * 2f + 4f;
                final int layer = rc.saveLayerAlpha(
                        row.x - padS, yOff - padS,
                        row.x + row.backingLayout.getWidth() + padS, yOff + bgH + padS,
                        bgAlphaByte);
                rc.translate(row.x, yOff);
                try {
                    bp.setShader(null);
                    bp.setColor(withAlpha(color, 1f));
                    if (shadowR > 0f) {
                        bp.setShadowLayer(shadowR * 0.85f, 0f, shadowDy * 0.85f, shadowColor);
                    } else {
                        bp.clearShadowLayer();
                    }
                    row.backingLayout.draw(rc);
                } finally {
                    bp.clearShadowLayer();
                    bp.setShader(null);
                    bp.setColor(color);
                    rc.restoreToCount(layer);
                }
                yOff += bgH;
            }

            // Sub (translation / romanization)
            if (row.subLayout != null) {
                yOff += 3f * density;
                final TextPaint sp = row.subLayout.getPaint();
                rc.save();
                rc.translate(row.x, yOff);
                try {
                    sp.setShader(null);
                    sp.setColor(withAlpha(color, 0.72f));
                    sp.clearShadowLayer();
                    row.subLayout.draw(rc);
                } finally {
                    sp.setColor(color);
                }
                rc.restore();
            }
        } finally {
            row.node.endRecording();
        }
        row.recorded = true;
    }

    /** Software / API 26-28 fallback draw when RenderNode is unavailable. */
    private void drawRowDirect(Canvas canvas, LyricsModel.Row row, float alpha, float backingAlpha,
                               float density, int color) {
        if (row.layout != null) {
            final TextPaint tp = row.layout.getPaint();
            canvas.save();
            canvas.translate(row.x, 0f);
            try {
                tp.setShader(null);
                tp.clearShadowLayer();
                tp.setColor(withAlpha(color, alpha));
                row.layout.draw(canvas);
            } finally {
                tp.setColor(color);
            }
            canvas.restore();
        }
        drawRowExtrasDirect(canvas, row, alpha, alpha, backingAlpha, density, color);
    }

    private void drawRowExtrasDirect(Canvas canvas, LyricsModel.Row row, float bgRowAlpha, float subRowAlpha,
                                     float backingAlpha, float density, int color) {
        float yOff = row.layout != null ? row.layout.getHeight() : 0f;
        if (row.backingLayout != null) {
            yOff += 2f * density;
            final TextPaint bp = row.backingLayout.getPaint();
            canvas.save();
            canvas.translate(row.x, yOff);
            try {
                bp.setShader(null);
                bp.clearShadowLayer();
                bp.setColor(withAlpha(color, bgRowAlpha * backingAlpha));
                row.backingLayout.draw(canvas);
            } finally {
                bp.setColor(color);
            }
            canvas.restore();
            yOff += row.backingLayout.getHeight();
        }
        if (row.subLayout != null) {
            yOff += 3f * density;
            final TextPaint sp = row.subLayout.getPaint();
            canvas.save();
            canvas.translate(row.x, yOff);
            try {
                sp.setShader(null);
                sp.clearShadowLayer();
                sp.setColor(withAlpha(color, subRowAlpha * 0.72f));
                row.subLayout.draw(canvas);
            } finally {
                sp.setColor(color);
            }
            canvas.restore();
        }
    }

    /** Lightweight single-pass active glow for line-synced rows (no GPU RenderEffect blur thrash). */
    private void drawActiveLineGlow(Canvas canvas, LyricsModel.Row row, float alpha, float density, int color) {
        if (row.layout == null || alpha <= 0.05f) {
            return;
        }
        final TextPaint tp = row.layout.getPaint();
        canvas.save();
        canvas.translate(row.x, 0f);
        try {
            tp.setShader(null);
            tp.setColor(withAlpha(color, alpha));
            tp.setShadowLayer(GLOW_RADIUS_DP * density, 0f, 0f, withAlpha(color, 0.42f * alpha));
            row.layout.draw(canvas);
        } finally {
            tp.clearShadowLayer();
            tp.setColor(color);
        }
        canvas.restore();
    }

    /**
     * Word-by-word feathered sweep + gentle word lift + lightweight glow.
     * ZERO per-frame allocations (reuses pre-allocated LinearGradient + Matrix + WordBox[]).
     */
    private void drawWordSyncedRow(Canvas canvas, LyricsModel.Row row, float alpha, float baseAlpha,
                                   float backingAlpha, boolean hasBgWordSync,
                                   boolean hardware, boolean glowOn, double p,
                                   float density, int color) {
        if (row.layout == null) {
            return;
        }
        ensureSweepGradients(color);

        final LyricsModel.WordBox[] boxes = row.wordBoxes;
        final double[] ws = row.wordStart;
        final double[] we = row.wordEnd;
        final float maxLiftPx = WORD_LIFT_DP * density;
        final float featherPx = Math.max(8f * density,
                (LyricsConfig.sweepSoft() ? LyricsConfig.sweepSoftDp() : 28f) * density);
        final float glowR = glowOn ? GLOW_RADIUS_DP * density : 0f;
        final float vPad = glowR + 2f * density;

        // 1. Draw unlit base via cached RenderNode, clipping out any actively lifting word to avoid double vision
        final float mainH = row.layout.getHeight();
        final boolean hasExtras = row.backingLayout != null || row.subLayout != null;
        float maxW = row.layout.getWidth();
        if (row.backingLayout != null) {
            maxW = Math.max(maxW, row.backingLayout.getWidth());
        }
        if (row.subLayout != null) {
            maxW = Math.max(maxW, row.subLayout.getWidth());
        }
        final float clipLeft = Math.min(0f, row.x - glowR - 4f * density);
        final float clipRight = row.x + maxW + glowR + 4f * density;

        canvas.save();
        if (hasExtras) {
            canvas.clipRect(clipLeft, -glowR, clipRight, mainH + 1f);
        }
        for (int b = 0; b < boxes.length; b++) {
            final LyricsModel.WordBox box = boxes[b];
            final int w = box.wordIndex;
            if (p > ws[w] && p < we[w]) {
                final float u = wordProgress(p, ws[w], we[w]);
                if (maxLiftPx * Spring.wordLiftCurve(u) > 0.25f) {
                    canvas.clipOutRect(row.x + box.left - 1f, box.top, row.x + box.right + 1f, box.bottom);
                }
            }
        }
        if (hardware && row.node != null) {
            row.node.setAlpha(baseAlpha);
            canvas.drawRenderNode(row.node);
        } else {
            drawRowDirect(canvas, row, baseAlpha, backingAlpha, density, color);
        }
        canvas.restore();

        // Keep untimed backing vocals and sub (translation) crisp at full row alpha below main line
        if (hasExtras) {
            if (hardware && row.node != null) {
                final float extraTop = mainH + 1f;
                if (row.backingLayout != null) {
                    final float bgEnd = mainH + 2f * density + row.backingLayout.getHeight() + 1f;
                    canvas.save();
                    canvas.clipRect(clipLeft, extraTop, clipRight, bgEnd);
                    row.node.setAlpha(hasBgWordSync ? baseAlpha : alpha);
                    canvas.drawRenderNode(row.node);
                    canvas.restore();
                    if (row.subLayout != null) {
                        canvas.save();
                        canvas.clipRect(clipLeft, bgEnd, clipRight, row.height + glowR);
                        row.node.setAlpha(alpha);
                        canvas.drawRenderNode(row.node);
                        canvas.restore();
                    }
                } else if (row.subLayout != null) {
                    canvas.save();
                    canvas.clipRect(clipLeft, extraTop, clipRight, row.height + glowR);
                    row.node.setAlpha(alpha);
                    canvas.drawRenderNode(row.node);
                    canvas.restore();
                }
            } else {
                drawRowExtrasDirect(canvas, row, hasBgWordSync ? baseAlpha : alpha, alpha,
                        backingAlpha, density, color);
            }
        }

        // 2. Overlay completed and currently sweeping main words
        drawWordOverlay(canvas, row.layout, boxes, ws, we, row.x, 0f,
                alpha, baseAlpha, maxLiftPx, featherPx, glowOn, glowR, vPad, p, color);

        // 3. Overlay backing vocal words if timed
        if (hasBgWordSync && row.backingLayout != null && row.bgBoxes != null) {
            final float bgTop = row.layout.getHeight() + 2f * density;
            final float bgFullAlpha = alpha * backingAlpha;
            final float bgUnlitAlpha = bgFullAlpha * LyricsConfig.unfilledAlpha();
            drawWordOverlay(canvas, row.backingLayout, row.bgBoxes, row.bgStart, row.bgEnd,
                    row.x, bgTop, bgFullAlpha, bgUnlitAlpha, BG_WORD_LIFT_DP * density,
                    featherPx * 0.8f, false, 0f, 2f * density, p, color);
        }
    }

    private void drawWordOverlay(Canvas canvas, StaticLayout layout, LyricsModel.WordBox[] boxes,
                                 double[] ws, double[] we, float offsetX, float offsetY,
                                 float litAlpha, float unlitAlpha, float maxLiftPx, float featherPx,
                                 boolean glowOn, float glowR, float vPad, double p, int color) {
        final TextPaint tp = layout.getPaint();
        final int alphaByte = Math.round(255f * LyricsConfig.clamp(litAlpha, 0f, 1f));
        final int litColor = withAlpha(color, litAlpha);
        final int unlitColor = withAlpha(color, unlitAlpha);

        canvas.save();
        canvas.translate(offsetX, offsetY);
        try {
            // Pass A: Completed words merged into per-line runs (fewer draw calls, seamless edges)
            int runLine = -1;
            float runL = 0f;
            float runR = 0f;
            float runTop = 0f;
            float runBot = 0f;

            for (int b = 0; b < boxes.length; b++) {
                final LyricsModel.WordBox box = boxes[b];
                final int w = box.wordIndex;
                final boolean done = p >= we[w];
                if (done) {
                    if (runLine == box.line) {
                        if (box.left < runL) runL = box.left;
                        if (box.right > runR) runR = box.right;
                        if (box.top < runTop) runTop = box.top;
                        if (box.bottom > runBot) runBot = box.bottom;
                    } else {
                        if (runLine >= 0) {
                            drawCompletedRun(canvas, layout, tp, runL, runTop, runR, runBot, vPad,
                                    litColor, glowOn, glowR, color, litAlpha);
                        }
                        runLine = box.line;
                        runL = box.left;
                        runR = box.right;
                        runTop = box.top;
                        runBot = box.bottom;
                    }
                } else if (runLine >= 0) {
                    drawCompletedRun(canvas, layout, tp, runL, runTop, runR, runBot, vPad,
                            litColor, glowOn, glowR, color, litAlpha);
                    runLine = -1;
                }
            }
            if (runLine >= 0) {
                drawCompletedRun(canvas, layout, tp, runL, runTop, runR, runBot, vPad,
                        litColor, glowOn, glowR, color, litAlpha);
            }

            // Pass B: Currently singing word(s) with feathered gradient sweep + gentle upward lift
            for (int b = 0; b < boxes.length; b++) {
                final LyricsModel.WordBox box = boxes[b];
                final int w = box.wordIndex;
                if (p < ws[w] || p >= we[w]) {
                    continue;
                }
                final float u = wordProgress(p, ws[w], we[w]);
                final float segW = Math.max(1f, box.right - box.left);
                final float segU = box.totalWidth > segW + 0.5f
                        ? LyricsConfig.clamp((u * box.totalWidth - box.segOffset) / segW, 0f, 1f)
                        : u;
                final float liftPx = maxLiftPx * Spring.wordLiftCurve(u);

                canvas.save();
                canvas.clipRect(box.left - 1f, box.top - liftPx - vPad, box.right + 1f, box.bottom + vPad);
                if (liftPx > 0.05f) {
                    canvas.translate(0f, -liftPx);
                }

                // If lifted, redraw unlit glyph at lifted position so unlit half lifts seamlessly with lit half
                if (liftPx > 0.25f) {
                    tp.setShader(null);
                    tp.clearShadowLayer();
                    tp.setColor(unlitColor);
                    layout.draw(canvas);
                }

                if (segU > 0.001f) {
                    final float edgeStart = box.rtl
                            ? box.right - segU * (segW + featherPx)
                            : box.left + segU * (segW + featherPx) - featherPx;
                    final LinearGradient grad = box.rtl ? sweepGradRtl : sweepGradLtr;
                    sweepMatrix.setScale(featherPx, 1f);
                    sweepMatrix.postTranslate(edgeStart, 0f);
                    grad.setLocalMatrix(sweepMatrix);

                    // PIT-03: reset alpha before applying shader; shader carries color, paint alpha scales uniformly
                    tp.setAlpha(255);
                    tp.setShader(grad);
                    if (alphaByte < 255) {
                        tp.setAlpha(alphaByte);
                    }
                    if (glowOn) {
                        tp.setShadowLayer(glowR, 0f, 0f, withAlpha(color, 0.50f * litAlpha * segU));
                    } else {
                        tp.clearShadowLayer();
                    }
                    layout.draw(canvas);
                }
                canvas.restore();
            }
        } finally {
            // PIT-08: always restore shared TextPaint state
            tp.setShader(null);
            tp.clearShadowLayer();
            tp.setAlpha(255);
            tp.setColor(color);
        }
        canvas.restore();
    }

    private static void drawCompletedRun(Canvas canvas, StaticLayout layout, TextPaint tp,
                                         float left, float top, float right, float bottom, float vPad,
                                         int litColor, boolean glowOn, float glowR, int color, float alpha) {
        canvas.save();
        canvas.clipRect(left - 1f, top - vPad, right + 1f, bottom + vPad);
        tp.setShader(null);
        tp.setColor(litColor);
        if (glowOn) {
            tp.setShadowLayer(glowR, 0f, 0f, withAlpha(color, 0.45f * alpha));
        } else {
            tp.clearShadowLayer();
        }
        layout.draw(canvas);
        canvas.restore();
    }

    private void drawDivider(Canvas canvas, LyricsModel.Row row, float screenY, float alpha,
                             int width, int pad, float density, int color) {
        if (row.layout == null || alpha <= 0.004f) {
            return;
        }
        final float cy = screenY + row.height * 0.5f;
        final float textW = row.layout.getWidth();
        final float textL = (width - textW) * 0.5f;
        final float textTop = cy - row.layout.getHeight() * 0.5f;
        final float gap = 12f * density;
        final float ruleH = Math.max(1f, density);

        rulePaint.setColor(withAlpha(color, alpha * 0.45f));
        if (textL - gap > pad) {
            canvas.drawRect(pad, cy - ruleH * 0.5f, textL - gap, cy + ruleH * 0.5f, rulePaint);
        }
        if (textL + textW + gap < width - pad) {
            canvas.drawRect(textL + textW + gap, cy - ruleH * 0.5f, width - pad, cy + ruleH * 0.5f, rulePaint);
        }

        final TextPaint dp = row.layout.getPaint();
        canvas.save();
        canvas.translate(textL, textTop);
        try {
            dp.setShader(null);
            dp.clearShadowLayer();
            dp.setColor(withAlpha(color, alpha));
            row.layout.draw(canvas);
        } finally {
            dp.setColor(color);
        }
        canvas.restore();
    }

    /**
     * Full-duration breathing 3-dot pause indicator (no 8 s cutoff).
     * Returns true while actively animating on screen.
     */
    private boolean drawPauseDots(Canvas canvas, LyricsModel.Row row, float screenY, float alpha,
                                  double p, long now, int width, int pad, float density, int color) {
        final double dur = row.end - row.start;
        if (dur < 1.2 || p < row.start - 0.1 || p > row.end + 0.1) {
            return false;
        }
        final double litDur = LyricsConfig.pauseLitMs() > 0f
                ? LyricsConfig.pauseLitMs() / 1000.0
                : Math.min(0.65, dur * 0.18);
        final double dimDur = LyricsConfig.pauseDimMs() > 0f
                ? LyricsConfig.pauseDimMs() / 1000.0
                : Math.min(0.65, dur * 0.18);

        float env = 1f;
        if (p < row.start + litDur && litDur > 1e-4) {
            env *= pauseCurve((float) ((p - row.start) / litDur), LyricsConfig.pauseLitCurve());
        }
        if (p > row.end - dimDur && dimDur > 1e-4) {
            env *= 1f - pauseCurve((float) ((p - (row.end - dimDur)) / dimDur), LyricsConfig.pauseDimCurve());
        }
        env = LyricsConfig.clamp(env, 0f, 1f);
        if (env <= 0.005f) {
            return p >= row.start && p <= row.end;
        }

        final float progress = LyricsConfig.clamp((float) ((p - row.start) / dur), 0f, 1f);
        final float baseRadius = 4.2f * density;
        final float spacing = 16f * density;
        final float totalW = spacing * 2f;
        final float startX;
        if (row.align == 1) {
            startX = width * 0.5f - totalW * 0.5f;
        } else if (row.align == 2) {
            startX = width - pad - totalW - baseRadius;
        } else {
            startX = pad + baseRadius;
        }
        final float cy = screenY + row.height * 0.5f;
        final double phase = (now / 1000.0) * 3.1;

        for (int k = 0; k < 3; k++) {
            final float dotFill = LyricsConfig.clamp((progress - k / 3f) * 3f, 0f, 1f);
            final float breathe = (float) Math.sin(phase - k * 0.78);
            final float scale = (0.86f + 0.24f * dotFill + 0.10f * breathe) * row.scale;
            final float liftY = -1.6f * density * breathe * env;
            final float dotAlpha = (0.28f + 0.67f * smoothstep(dotFill)) * env * alpha;

            dotPaint.setColor(withAlpha(color, dotAlpha));
            canvas.drawCircle(startX + k * spacing, cy + liftY, baseRadius * scale, dotPaint);
        }
        return true;
    }

    private boolean drawCredit(Canvas canvas, LyricsModel model, LyricsLayout layout,
                               StaticLayout creditLayout, int end, boolean isOwn,
                               float areaHeight, int pad, float density, int color, long now) {
        if (creditLayout == null || model.rows.isEmpty()) {
            if (isOwn) layout.creditTop = Float.NaN;
            else layout.pastTop = Float.NaN;
            return false;
        }
        boolean moving = false;
        float at = layout.creditY(model, creditLayout, end, density);
        if (isOwn && layout.creditMoveAt > 0L) {
            final float elapsed = (now - layout.creditMoveAt) / (float) COME_MS;
            if (elapsed < 1f) {
                final float left = 1f - smoothstep(Math.max(0f, elapsed));
                at += (layout.creditFrom - at) * left;
                moving = true;
            } else {
                layout.creditMoveAt = 0L;
            }
        }
        final float top = at - scrollPx;
        if (top >= areaHeight || top <= -creditLayout.getHeight()) {
            if (isOwn) layout.creditTop = Float.NaN;
            else layout.pastTop = Float.NaN;
            return moving;
        }
        if (isOwn) layout.creditTop = top;
        else layout.pastTop = top;

        final TextPaint cp = creditLayout.getPaint();
        canvas.save();
        canvas.translate(pad, top);
        try {
            cp.setColor(withAlpha(color, CREDIT_ALPHA));
            cp.linkColor = withAlpha(color, CREDIT_ALPHA);
            creditLayout.draw(canvas);
        } finally {
            cp.setColor(color);
        }
        canvas.restore();
        return moving;
    }

    // -- Pure helpers (zero allocation)

    private static int findFirstVisible(ArrayList<LyricsModel.Row> rows, float minY) {
        int lo = 0;
        int hi = rows.size() - 1;
        int ans = 0;
        while (lo <= hi) {
            final int mid = (lo + hi) >>> 1;
            final LyricsModel.Row r = rows.get(mid);
            if (r.laidY + r.height >= minY) {
                ans = mid;
                hi = mid - 1;
            } else {
                lo = mid + 1;
            }
        }
        return ans;
    }

    private static int findLastVisible(ArrayList<LyricsModel.Row> rows, float maxY) {
        int lo = 0;
        int hi = rows.size() - 1;
        int ans = rows.size() - 1;
        while (lo <= hi) {
            final int mid = (lo + hi) >>> 1;
            if (rows.get(mid).laidY <= maxY) {
                ans = mid;
                lo = mid + 1;
            } else {
                hi = mid - 1;
            }
        }
        return ans;
    }

    private static double findNextEventTime(ArrayList<LyricsModel.Row> rows, int active, double p) {
        final int start = Math.max(0, active + 1);
        for (int i = start; i < rows.size(); i++) {
            final LyricsModel.Row r = rows.get(i);
            if (!r.divider && r.start > p) {
                return r.start;
            }
        }
        return -1.0;
    }

    private static float wordProgress(double p, double start, double end) {
        final double dur = end > start + 0.015 ? (end - start) : 0.25;
        return LyricsConfig.clamp((float) ((p - start) / dur), 0f, 1f);
    }

    private static float smoothstep(float t) {
        t = LyricsConfig.clamp(t, 0f, 1f);
        return t * t * (3f - 2f * t);
    }

    private static float pauseCurve(float t, int mode) {
        t = LyricsConfig.clamp(t, 0f, 1f);
        switch (mode) {
            case 1: return t;
            case 2: return t * t;
            case 3: return 1f - (1f - t) * (1f - t);
            default: return smoothstep(t);
        }
    }

    static int withAlpha(int color, float alpha) {
        final int a = Math.round(((color >>> 24) & 0xFF) * LyricsConfig.clamp(alpha, 0f, 1f));
        return (a << 24) | (color & 0x00FFFFFF);
    }
}
