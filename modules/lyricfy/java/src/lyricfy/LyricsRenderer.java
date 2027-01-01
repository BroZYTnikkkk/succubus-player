// LyricFy for Succubus Player. Clean zero-alloc, clip-free Apple Music / Lyricify Fluid renderer.
package lyricfy;

import android.graphics.BlurMaskFilter;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.RecordingCanvas;
import android.graphics.RectF;
import android.graphics.RenderEffect;
import android.graphics.RenderNode;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Build;
import android.text.StaticLayout;
import android.text.TextPaint;

import java.util.ArrayList;
import java.util.Arrays;

/**
 * Cleanroom Stage 1 lyrics renderer:
 * - Zero per-frame allocations inside render() / draw*()
 * - Direct VisualRow / WordNode / GlyphNode rendering via drawTextRun (no StaticLayout clipping, no shadow layers)
 * - Scroll-anchor-stable dynamic height collapse (0..1) for pauses, standalone backing vocals, and inline backing blocks
 * - Multi-active overlap, duet midpoint scroll focus, O(visible) spring cascade, smooth touch blur removal
 * - API 31+ 9-level discrete RenderEffect cache with bounded RenderNode pool
 * - Strict idle sleep returning -1L when paused and settled
 */
final class LyricsRenderer {

    private static final float CASCADE_STEP_MS = 35f;
    private static final long CASCADE_MAX_MS = 260L;
    private static final float CREDIT_ALPHA = 0.30f;
    private static final long COME_MS = 450L;
    private static final int BLUR_STEPS = 8;
    private static final int BLUR_POOL_SIZE = 32;
    private static final int GLOW_POOL_SIZE = 6;
    private static final float BASE_LIFT_DP = 2.5f;
    private static final float LONG_EXTRA_LIFT_DP = 1.0f;
    private static final float BASE_SCALE_BOOST = 0.04f;
    private static final float LONG_EXTRA_SCALE_BOOST = 0.015f;
    private static final float EDGE_TOP_FADE_DP = 36f;
    private static final float EDGE_BOTTOM_FADE_DP = 48f;
    private static final float PRESS_SCALE_DIP = 0.025f;

    // Pre-allocated reusable rendering objects (ZERO allocations inside render / draw*)
    private final Matrix sweepMatrix = new Matrix();
    private final Paint dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint rulePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pressPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF pressRect = new RectF();
    private final RectF shadowBounds = new RectF();
    private final TextPaint glowPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint shadowPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint shadowCutPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final BlurMaskFilter[] dotBlurFilters = new BlurMaskFilter[BLUR_STEPS + 1];
    private final float[] tmpSweepFracs = new float[2];
    private final float[] tmpWheel4 = new float[4];
    private BlurMaskFilter shadowMaskFilter;
    private float shadowMaskRadius = -1f;
    private LinearGradient sweepLtr;
    private LinearGradient sweepRtl;
    private Typeface[] customFonts;
    private FontMorph fontMorph;
    private int shaderColor;
    private float shaderUnfilledAlpha = -1f;
    private boolean shadersReady;

    // Smooth global blur factor spring (1 -> 0 on touch/scroll, 0 -> 1 on auto-scroll resume)
    private final Spring blurFactorSpring = new Spring(190f, 28f, 0.005f, 0.01f);
    // Smooth track-change entrance fade (~220 ms critically damped)
    private final Spring trackFadeSpring = new Spring(360f, 38f, 0.005f, 0.01f);
    // Subtle tactile press feedback spring on row tap
    private final Spring pressSpring = new Spring(420f, 34f, 0.005f, 0.01f);
    private int visualPressedRow = -1;

    // API 31+ discrete RenderEffect[9] cache and pre-allocated bounded RenderNode pool
    private final RenderEffect[] blurEffects;
    private final RenderNode[] blurNodePool;
    private final LyricsModel.Row[] blurNodeOwners;
    private final long[] blurNodeLastFrame;
    private float blurCachePx = -1f;

    // Stage 3: True Active Glow / Bloom (API 31+ reusable RenderNode pool + API 24..30 / software fallback)
    private final RenderNode[] activeGlowNodes;
    private final boolean[] glowNodeEffectApplied;
    private final long[] glowSlotKeys = new long[GLOW_POOL_SIZE];
    private RenderEffect glowBlurEffect;
    private float glowEffectRadius = -1f;
    private int glowSlotCursor;
    private BlurMaskFilter glowMaskFilter;
    private float glowMaskRadius = -1f;

    // Scroll & cascade tracking state
    float scrollPx;
    float prevScrollPx;
    float topSlack;
    int active = -1;
    int lastScrollActive = -1;
    private double lastRenderP = Double.NaN;
    boolean placed;
    long lastFrameMs;
    long frameId;

    LyricsRenderer() {
        dotPaint.setStyle(Paint.Style.FILL);
        rulePaint.setStyle(Paint.Style.FILL);
        pressPaint.setStyle(Paint.Style.FILL);
        shadowCutPaint.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_OUT));
        blurFactorSpring.snap(1f);
        trackFadeSpring.snap(1f);
        pressSpring.snap(0f);
        if (Build.VERSION.SDK_INT >= 31) {
            blurEffects = new RenderEffect[BLUR_STEPS + 1];
            blurNodePool = new RenderNode[BLUR_POOL_SIZE];
            blurNodeOwners = new LyricsModel.Row[BLUR_POOL_SIZE];
            blurNodeLastFrame = new long[BLUR_POOL_SIZE];
            for (int k = 0; k < BLUR_POOL_SIZE; k++) {
                blurNodePool[k] = new RenderNode("lyricfy-blur-" + k);
                blurNodePool[k].setClipToBounds(false);
            }
            activeGlowNodes = new RenderNode[GLOW_POOL_SIZE];
            glowNodeEffectApplied = new boolean[GLOW_POOL_SIZE];
            for (int k = 0; k < GLOW_POOL_SIZE; k++) {
                activeGlowNodes[k] = new RenderNode("lyricfy-glow-" + k);
                activeGlowNodes[k].setClipToBounds(false);
            }
        } else {
            blurEffects = null;
            blurNodePool = null;
            blurNodeOwners = null;
            blurNodeLastFrame = null;
            activeGlowNodes = null;
            glowNodeEffectApplied = null;
        }
    }

    /** Pre-allocates sweep shaders outside draw* whenever color or unfilledAlpha changes. */
    void setCustomFonts(Typeface[] faces) {
        this.customFonts = faces;
    }

    void setFontMorph(FontMorph morph) {
        this.fontMorph = morph;
    }

    private Typeface resolveFont(int slot, Typeface fallback) {
        return LyricsLayout.resolveFont(customFonts, slot, fallback);
    }

    private Typeface resolveMorphWeightFace(int slot, boolean isBacking, float holdFactor, Typeface baseFace) {
        if (fontMorph != null && fontMorph.hasCustomWeight(isBacking)) {
            return fontMorph.resolveWeightFace(slot, isBacking, holdFactor, baseFace);
        }
        return customFonts != null ? resolveFont(slot, baseFace) : baseFace;
    }

    /** Draws one non-complex LTR glyph with two-font vector morphing in solid-color mode (zero alloc). */
    private Typeface drawVectorGlyphSolid(Canvas canvas, char[] chars, LyricsModel.GlyphNode g,
                                          float gx, float baselineY, float hold,
                                          int drawColor, boolean isBacking, TextPaint paint, Typeface baseFace,
                                          Typeface currentFace) {
        if (hold <= 0.002f) {
            final Typeface inFace = fontMorph.resolveMorphInactiveFace(g.scriptSlot, isBacking, baseFace);
            if (inFace != currentFace) {
                paint.setTypeface(inFace);
                currentFace = inFace;
            }
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(drawColor);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.inactiveShiftX, baselineY, false, paint);
            return currentFace;
        }
        if (hold >= 0.998f) {
            final Typeface actFace = fontMorph.resolveMorphActiveFace(g.scriptSlot, isBacking, baseFace);
            if (actFace != currentFace) {
                paint.setTypeface(actFace);
                currentFace = actFace;
            }
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(drawColor);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.activeShiftX, baselineY, false, paint);
            return currentFace;
        }
        paint.setShader(null);
        paint.setAlpha(255);
        paint.setColor(drawColor);
        if (fontMorph.drawMorphedGlyph(canvas, chars, g.charStart, g.charCount, g.scriptSlot, isBacking,
                gx, baselineY, hold, paint, baseFace)) {
            return currentFace;
        }
        final int baseA = (drawColor >>> 24) & 0xFF;
        final int rgb = drawColor & 0x00FFFFFF;
        final int aIn = Math.round(baseA * (1f - hold));
        if (aIn > 0) {
            final Typeface inFace = fontMorph.resolveMorphInactiveFace(g.scriptSlot, isBacking, baseFace);
            if (inFace != currentFace) {
                paint.setTypeface(inFace);
                currentFace = inFace;
            }
            paint.setColor((aIn << 24) | rgb);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.inactiveShiftX, baselineY, false, paint);
        }
        final int aAct = Math.round(baseA * hold);
        if (aAct > 0) {
            final Typeface actFace = fontMorph.resolveMorphActiveFace(g.scriptSlot, isBacking, baseFace);
            if (actFace != currentFace) {
                paint.setTypeface(actFace);
                currentFace = actFace;
            }
            paint.setColor((aAct << 24) | rgb);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.activeShiftX, baselineY, false, paint);
        }
        paint.setColor(drawColor);
        return currentFace;
    }

    /** Draws one non-complex LTR glyph with two-font vector morphing while sweepLtr is active (zero alloc). */
    private Typeface drawVectorGlyphSweep(Canvas canvas, char[] chars, LyricsModel.GlyphNode g,
                                          float gx, float baselineY, float hold,
                                          int alphaByte, boolean isBacking, TextPaint paint, Typeface baseFace,
                                          Typeface currentFace) {
        if (hold <= 0.002f) {
            final Typeface inFace = fontMorph.resolveMorphInactiveFace(g.scriptSlot, isBacking, baseFace);
            if (inFace != currentFace) {
                paint.setTypeface(inFace);
                currentFace = inFace;
            }
            paint.setAlpha(255);
            paint.setShader(sweepLtr);
            if (alphaByte < 255) {
                paint.setAlpha(alphaByte);
            }
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.inactiveShiftX, baselineY, false, paint);
            paint.setShader(null);
            paint.setAlpha(255);
            return currentFace;
        }
        if (hold >= 0.998f) {
            final Typeface actFace = fontMorph.resolveMorphActiveFace(g.scriptSlot, isBacking, baseFace);
            if (actFace != currentFace) {
                paint.setTypeface(actFace);
                currentFace = actFace;
            }
            paint.setAlpha(255);
            paint.setShader(sweepLtr);
            if (alphaByte < 255) {
                paint.setAlpha(alphaByte);
            }
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.activeShiftX, baselineY, false, paint);
            paint.setShader(null);
            paint.setAlpha(255);
            return currentFace;
        }
        paint.setAlpha(255);
        paint.setShader(sweepLtr);
        if (alphaByte < 255) {
            paint.setAlpha(alphaByte);
        }
        if (fontMorph.drawMorphedGlyph(canvas, chars, g.charStart, g.charCount, g.scriptSlot, isBacking,
                gx, baselineY, hold, paint, baseFace)) {
            paint.setShader(null);
            paint.setAlpha(255);
            return currentFace;
        }
        final int aIn = Math.round(alphaByte * (1f - hold));
        if (aIn > 0) {
            final Typeface inFace = fontMorph.resolveMorphInactiveFace(g.scriptSlot, isBacking, baseFace);
            if (inFace != currentFace) {
                paint.setTypeface(inFace);
                currentFace = inFace;
            }
            paint.setAlpha(aIn);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.inactiveShiftX, baselineY, false, paint);
        }
        final int aAct = Math.round(alphaByte * hold);
        if (aAct > 0) {
            final Typeface actFace = fontMorph.resolveMorphActiveFace(g.scriptSlot, isBacking, baseFace);
            if (actFace != currentFace) {
                paint.setTypeface(actFace);
                currentFace = actFace;
            }
            paint.setAlpha(aAct);
            canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                    gx + g.activeShiftX, baselineY, false, paint);
        }
        paint.setShader(null);
        paint.setAlpha(255);
        return currentFace;
    }

    void prepareShaders(int color, float unfilledAlpha) {
        final float clamped = LyricsConfig.clamp(unfilledAlpha, 0.05f, 1f);
        if (shadersReady && shaderColor == color && Math.abs(shaderUnfilledAlpha - clamped) < 0.002f) {
            return;
        }
        shadersReady = true;
        shaderColor = color;
        shaderUnfilledAlpha = clamped;
        final int litOpaque = withAlpha(color, 1f);
        final int unlitFull = withAlpha(color, clamped);
        sweepLtr = new LinearGradient(0f, 0f, 1f, 0f,
                new int[]{litOpaque, unlitFull}, new float[]{0f, 1f}, Shader.TileMode.CLAMP);
        sweepRtl = new LinearGradient(0f, 0f, 1f, 0f,
                new int[]{unlitFull, litOpaque}, new float[]{0f, 1f}, Shader.TileMode.CLAMP);
    }

    /** Pre-builds the 9 discrete RenderEffect blur buckets and pause-dot BlurMaskFilters outside draw*. */
    void prepareBlurEffects(float maxBlurPx) {
        final float clamped = Math.max(0f, maxBlurPx);
        if (Math.abs(blurCachePx - clamped) < 0.15f) {
            return;
        }
        blurCachePx = clamped;
        dotBlurFilters[0] = null;
        for (int k = 1; k <= BLUR_STEPS; k++) {
            final float r = clamped * (k / (float) BLUR_STEPS);
            dotBlurFilters[k] = r > 0.35f && Build.VERSION.SDK_INT >= 28
                    ? new BlurMaskFilter(r, BlurMaskFilter.Blur.NORMAL)
                    : null;
        }
        if (Build.VERSION.SDK_INT < 31 || blurEffects == null) {
            return;
        }
        blurEffects[0] = null;
        for (int k = 1; k <= BLUR_STEPS; k++) {
            final float r = clamped * (k / (float) BLUR_STEPS);
            blurEffects[k] = r > 0.25f
                    ? RenderEffect.createBlurEffect(r, r, Shader.TileMode.DECAL)
                    : null;
        }
        releaseRenderNodes();
    }

    /** Pre-builds cached BlurMaskFilter for hole-punched lyric shadows outside draw*. */
    void prepareShadow(float shadowDp, float density) {
        final float r = shadowDp > 0.25f ? Math.max(0.5f, shadowDp * density) : 0f;
        if (Math.abs(shadowMaskRadius - r) < 0.25f) {
            return;
        }
        shadowMaskRadius = r;
        shadowMaskFilter = r > 0.4f && Build.VERSION.SDK_INT >= 28
                ? new BlurMaskFilter(r, BlurMaskFilter.Blur.NORMAL)
                : null;
    }

    /** Pre-builds cached glow RenderEffect (API 31+) and BlurMaskFilter (API 28+) outside draw*. */
    void prepareGlow(float configGlow, float density) {
        final float r = configGlow > 0.01f
                ? Math.max(4f * density, 9f * density * LyricsConfig.clamp(configGlow, 0.5f, 1.5f))
                : 0f;
        if (Build.VERSION.SDK_INT >= 31 && activeGlowNodes != null) {
            if (Math.abs(glowEffectRadius - r) >= 0.25f) {
                glowEffectRadius = r;
                glowBlurEffect = r > 0.5f
                        ? RenderEffect.createBlurEffect(r, r, Shader.TileMode.DECAL)
                        : null;
                for (int k = 0; k < GLOW_POOL_SIZE; k++) {
                    activeGlowNodes[k].discardDisplayList();
                    activeGlowNodes[k].setRenderEffect(glowBlurEffect);
                    glowNodeEffectApplied[k] = glowBlurEffect != null;
                }
            }
        }
        if (Build.VERSION.SDK_INT >= 28) {
            if (Math.abs(glowMaskRadius - r) >= 0.25f) {
                glowMaskRadius = r;
                glowMaskFilter = r > 0.5f
                        ? new BlurMaskFilter(r, BlurMaskFilter.Blur.NORMAL)
                        : null;
            }
        } else {
            glowMaskRadius = r;
            glowMaskFilter = null;
        }
    }

    void invalidateBlurCache() {
        blurCachePx = -1f;
        releaseRenderNodes();
    }

    void releaseRenderNodes() {
        if (Build.VERSION.SDK_INT < 31) {
            return;
        }
        if (blurNodePool != null) {
            for (int k = 0; k < BLUR_POOL_SIZE; k++) {
                blurNodePool[k].discardDisplayList();
                blurNodePool[k].setRenderEffect(null);
                final LyricsModel.Row owner = blurNodeOwners[k];
                if (owner != null) {
                    owner.blurNodeSlot = -1;
                    owner.recorded = false;
                    owner.blurStep = -1;
                    owner.recordedBgFactor = -1f;
                    blurNodeOwners[k] = null;
                }
                blurNodeLastFrame[k] = 0L;
            }
        }
        if (activeGlowNodes != null) {
            for (int k = 0; k < GLOW_POOL_SIZE; k++) {
                activeGlowNodes[k].discardDisplayList();
                activeGlowNodes[k].setRenderEffect(null);
                glowNodeEffectApplied[k] = false;
                glowSlotKeys[k] = 0L;
            }
        }
    }

    void resetForNewSong(boolean keepPlaced) {
        resetForNewSong(keepPlaced, false);
    }

    void resetForNewSong(boolean keepPlaced, boolean fadeIn) {
        active = -1;
        lastScrollActive = -1;
        lastRenderP = Double.NaN;
        topSlack = 0f;
        placed = keepPlaced;
        lastFrameMs = 0L;
        blurFactorSpring.snap(1f);
        visualPressedRow = -1;
        pressSpring.snap(0f);
        pressSpring.setTarget(0f);
        trackFadeSpring.snap(fadeIn ? 0f : 1f);
        trackFadeSpring.setTarget(1f);
        releaseRenderNodes();
    }

    void onEndlessShift(float droppedPx, int newActive) {
        scrollPx -= droppedPx;
        prevScrollPx = scrollPx;
        topSlack = Math.max(0f, -scrollPx);
        active = newActive;
        lastScrollActive = newActive;
        placed = true;
    }

    /**
     * Advances springs and draws the visible frame.
     * Returns next wake delay in ms: 0 = next vsync, >0 = delayed wake, -1 = strict idle sleep.
     */
    long render(Canvas canvas, LyricsModel model, LyricsLayout layout, LyricsTouch touch,
                double p, double durationSec, boolean playing, long now,
                int width, float areaHeight, float density, int color, int pad) {
        return render(canvas, model, layout, touch, p, durationSec, playing, 1f, now,
                width, areaHeight, density, color, pad, false);
    }

    long render(Canvas canvas, LyricsModel model, LyricsLayout layout, LyricsTouch touch,
                double p, double durationSec, boolean playing, long now,
                int width, float areaHeight, float density, int color, int pad, boolean compact) {
        return render(canvas, model, layout, touch, p, durationSec, playing, 1f, now,
                width, areaHeight, density, color, pad, compact);
    }

    long render(Canvas canvas, LyricsModel model, LyricsLayout layout, LyricsTouch touch,
                double p, double durationSec, boolean playing, float speed, long now,
                int width, float areaHeight, float density, int color, int pad, boolean compact) {
        final ArrayList<LyricsModel.Row> rows = model.rows;
        final int count = rows.size();
        if (count == 0 || areaHeight <= 0f) {
            return -1L;
        }

        frameId++;
        glowSlotCursor = 0;
        final float dt = lastFrameMs == 0L
                ? 0.016f
                : Math.min(Spring.MAX_DT, Math.max(0.001f, (now - lastFrameMs) / 1000f));
        lastFrameMs = now;

        trackFadeSpring.setTarget(1f);
        final boolean trackFadeMoving = trackFadeSpring.step(dt);
        final float trackFade = LyricsMath.clamp01(trackFadeSpring.getValue());

        final int currentPressed = touch.getPressedRowIndex();
        if (currentPressed >= 0 && currentPressed < count) {
            if (currentPressed != visualPressedRow) {
                visualPressedRow = currentPressed;
                pressSpring.snap(0f);
            }
            pressSpring.setTarget(1f);
        } else {
            pressSpring.setTarget(0f);
        }
        final boolean pressMoving = pressSpring.step(dt);
        final float pressAmount = LyricsMath.clamp01(pressSpring.getValue());
        if (currentPressed < 0 && pressAmount <= 0.002f && !pressMoving) {
            visualPressedRow = -1;
        }

        final boolean synced = model.synced;
        final boolean flinging = touch.stepFling(this, layout.totalHeight, areaHeight);
        final boolean fingerDown = touch.isFingerDown();
        final boolean dragging = touch.isDragging();
        final boolean scrubbing = touch.isScrubbing();
        final boolean freeScrolling = touch.isFreeScrolling(now);
        final boolean browsed = touch.isBrowsed();
        final boolean userScroll = dragging || flinging || scrubbing || freeScrolling || browsed;
        final boolean freezeHeights = dragging || scrubbing || flinging;

        // 1. Populate scratch timing arrays and compute active range + focus + duet partner
        model.ensureScratch(count);
        for (int i = 0; i < count; i++) {
            final LyricsModel.Row r = rows.get(i);
            model.scratchStart[i] = r.start;
            model.scratchVocalEnd[i] = r.vocalEnd;
            model.scratchEnd[i] = r.end;
            model.scratchDivider[i] = r.divider;
            model.scratchPast[i] = r.past;
            model.scratchPlain[i] = r.plain;
            model.scratchNoWords[i] = r.wordStart == null && r.bgStart == null;
            model.scratchBlank[i] = r.blank;
            model.scratchIsBg[i] = r.isBg;
        }

        LyricsMath.findCurrentSongRange(model.scratchPast, model.scratchDivider, model.scratchBlank,
                count, model.scratchSongRange);
        final int songStart = model.scratchSongRange[0];
        final int songEnd = model.scratchSongRange[1];
        final int fallbackFocus = (songStart >= 0 && songStart < count) ? songStart : 0;

        final double holdTail = Math.min(0.35, LyricsConfig.fadeOutSec() * 0.25);
        int firstActive = -1;
        int lastActive = -1;
        int scrollActive = -1;
        int duetPartner = -1;
        if (synced && songStart < songEnd) {
            LyricsMath.computeActiveRange(p, holdTail, model.scratchStart, model.scratchVocalEnd,
                    model.scratchEnd, model.scratchDivider, model.scratchPlain, model.scratchNoWords,
                    songStart, songEnd, model.scratchRange);
            firstActive = model.scratchRange[0];
            lastActive = model.scratchRange[1];
            scrollActive = LyricsMath.selectFocusIndex(p, LyricsConfig.scrollOffsetSec(), holdTail,
                    model.scratchStart, model.scratchVocalEnd, model.scratchEnd,
                    model.scratchDivider, model.scratchPlain, model.scratchNoWords,
                    model.scratchIsBg, songStart, songEnd);
            if (!Double.isNaN(lastRenderP) && p >= lastRenderP - 0.15
                    && placed && lastScrollActive >= songStart && lastScrollActive < songEnd
                    && scrollActive >= songStart && scrollActive < lastScrollActive) {
                final LyricsModel.Row prevFocusRow = rows.get(lastScrollActive);
                if (p + LyricsConfig.scrollOffsetSec() >= prevFocusRow.start
                        && !prevFocusRow.divider && !prevFocusRow.isPause) {
                    scrollActive = lastScrollActive;
                }
            }
            if (scrollActive >= 0) {
                duetPartner = LyricsMath.findDuetPartner(scrollActive, p, LyricsConfig.scrollOffsetSec(), holdTail,
                        model.scratchStart, model.scratchVocalEnd, model.scratchEnd,
                        model.scratchDivider, model.scratchPlain, model.scratchNoWords, songStart, songEnd);
            }
        }
        lastRenderP = p;
        active = firstActive >= 0 ? firstActive : (scrollActive >= 0 ? scrollActive : -1);

        // 2. Dynamic height collapse (0..1) with scroll-anchor compensation (frozen while dragging/scrubbing/flinging)
        final float gapPx = LyricsConfig.gapDp() * density;
        final float bgGapPx = LyricsLayout.BG_GAP_DP * density;
        boolean anyHeightMoving = false;
        boolean anyHeightChanged = false;

        if (synced && !freezeHeights) {
            final int hVisStart = Math.max(0, findFirstVisible(rows, scrollPx - areaHeight * 0.45f) - 4);
            final int hVisEnd = Math.min(count - 1, findLastVisible(rows, scrollPx + areaHeight * 1.45f) + 6);
            final int anchorIdx = findStableAnchor(rows, scrollActive, scrollPx, areaHeight);

            for (int i = 0; i < count; i++) {
                final LyricsModel.Row row = rows.get(i);
                final boolean inBuffer = i >= hVisStart && i <= hVisEnd;
                final boolean inCurrentSong = i >= songStart && i < songEnd;

                if (row.collapsible) {
                    final float targetH;
                    if (row.isPause) {
                        final double dur = row.end - row.start;
                        targetH = (inCurrentSong && dur >= 1.2 && p >= row.start - 0.15 && p <= row.end - 0.10) ? 1f : 0f;
                    } else if (row.isBg) {
                        targetH = (inCurrentSong && p >= row.start - 0.20 && p <= row.vocalEnd + holdTail) ? 1f : 0f;
                    } else {
                        targetH = 0f;
                    }
                    row.heightSpring.setTarget(targetH);
                    if (!placed) {
                        if (Math.abs(row.heightSpring.getValue() - targetH) > 1e-4f) {
                            row.heightSpring.snap(targetH);
                            anyHeightChanged = true;
                        }
                    } else if (inBuffer) {
                        final float before = row.heightSpring.getValue();
                        if (row.heightSpring.step(dt)) {
                            anyHeightMoving = true;
                        }
                        if (Math.abs(row.heightSpring.getValue() - before) > 1e-4f) {
                            anyHeightChanged = true;
                        }
                    } else if (Math.abs(row.heightSpring.getValue() - targetH) > 1e-3f) {
                        row.heightSpring.snap(targetH);
                        anyHeightChanged = true;
                    }
                }

                if (!row.isBg && row.bgVisualRows != null && row.bgVisualRows.length > 0) {
                    final float targetBgH;
                    if (row.bgStart != null && row.bgStart.length > 0) {
                        targetBgH = (inCurrentSong && p >= row.bgStartSec - 0.20 && p <= row.bgEndSec + holdTail) ? 1f : 0f;
                    } else {
                        final boolean rowAct = inCurrentSong && LyricsMath.isActive(row.divider, row.plain, true,
                                row.start, row.vocalEnd, row.end, holdTail, p);
                        targetBgH = rowAct ? 1f : 0f;
                    }
                    row.bgHeightSpring.setTarget(targetBgH);
                    if (!placed) {
                        if (Math.abs(row.bgHeightSpring.getValue() - targetBgH) > 1e-4f) {
                            row.bgHeightSpring.snap(targetBgH);
                            anyHeightChanged = true;
                        }
                    } else if (inBuffer) {
                        final float before = row.bgHeightSpring.getValue();
                        if (row.bgHeightSpring.step(dt)) {
                            anyHeightMoving = true;
                        }
                        if (Math.abs(row.bgHeightSpring.getValue() - before) > 1e-4f) {
                            anyHeightChanged = true;
                        }
                    } else if (Math.abs(row.bgHeightSpring.getValue() - targetBgH) > 1e-3f) {
                        row.bgHeightSpring.snap(targetBgH);
                        anyHeightChanged = true;
                    }
                }
            }

            if (anyHeightChanged) {
                final float deltaY = layout.recomputeDynamicY(model, anchorIdx, gapPx, bgGapPx);
                if (Math.abs(deltaY) > 1e-3f) {
                    scrollPx += deltaY;
                    prevScrollPx += deltaY;
                }
            }
        }

        // 3. Compute target scrollPx (with duet midpoint centering)
        final float focusY = areaHeight * LyricsConfig.focus();
        final float maxScroll = Math.max(0f, layout.totalHeight - areaHeight * 0.4f);
        prevScrollPx = scrollPx;

        boolean activeChanged = false;
        int cascadeDir = 0;

        if (!userScroll) {
            if (synced) {
                final int focusIdx = scrollActive >= 0 ? scrollActive : fallbackFocus;
                model.scratchY[focusIdx] = rows.get(focusIdx).laidY;
                model.scratchEffHeight[focusIdx] = rows.get(focusIdx).effHeight;
                if (duetPartner >= 0 && duetPartner < count) {
                    model.scratchY[duetPartner] = rows.get(duetPartner).laidY;
                    model.scratchEffHeight[duetPartner] = rows.get(duetPartner).effHeight;
                }
                final float focusCenterY = LyricsMath.computeFocusCenterY(
                        focusIdx, duetPartner, model.scratchY, model.scratchEffHeight, count);
                float targetScroll = focusCenterY - focusY;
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
                final float rawFrac = durationSec > 1.0
                        ? LyricsConfig.clamp((float) (p / durationSec), 0f, 1f)
                        : 0f;
                final float drift = LyricsConfig.wheelDrift();
                final float frac = LyricsConfig.clamp(rawFrac * (0.85f + 0.15f * drift), 0f, 1f);
                final float scrollRange = Math.max(0f, layout.totalHeight - areaHeight * 0.65f);
                scrollPx = scrollRange * frac;
                lastScrollActive = -1;
            }
        } else if (scrubbing && touch.getScrubRowIndex() >= 0 && touch.getScrubRowIndex() < count) {
            final LyricsModel.Row scrubRow = rows.get(touch.getScrubRowIndex());
            scrollPx = scrubRow.laidY + scrubRow.effHeight * 0.5f - focusY;
            if (scrollPx >= 0f) {
                topSlack = 0f;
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

        // 4. Smooth touch blur removal spring (1 -> 0 on touch/scroll, 0 -> 1 on auto-scroll)
        final float targetBlurFactor = (fingerDown || dragging || flinging || scrubbing || freeScrolling || browsed)
                ? 0f : 1f;
        blurFactorSpring.setTarget(targetBlurFactor);
        boolean blurFactorMoving = false;
        if (!placed) {
            blurFactorSpring.snap(targetBlurFactor);
        } else {
            blurFactorMoving = blurFactorSpring.step(dt);
        }
        final float blurFactor = blurFactorSpring.getValue();

        // 5. Find visible row range [visStart .. visEnd] via binary search on laidY (O(log N))
        final int visStart = Math.max(0, findFirstVisible(rows, scrollPx - areaHeight * 0.35f) - 3);
        final int visEnd = Math.min(count - 1, findLastVisible(rows, scrollPx + areaHeight * 1.35f) + 6);

        final int brightnessMode = LyricsConfig.brightnessMode();
        final boolean scrubFlat = scrubbing && LyricsConfig.scrubFlat();
        final float inactiveScale = (brightnessMode == 2 || !synced || scrubFlat) ? 1f : LyricsConfig.inactiveScale();
        final float inactiveAlpha = (brightnessMode == 2 || !synced) ? 0.92f : LyricsConfig.inactiveAlpha();
        final boolean instantTrack = dragging || flinging || !placed || LyricsConfig.scrollMode() == 2;
        final boolean hardware = Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated();
        final boolean blurEnabled = hardware && LyricsConfig.blurEnabled() && synced
                && blurEffects != null && blurCachePx > 0.25f;
        final float configGlow = Pane.glowMultiplier();
        final boolean glowEnabled = synced && !compact && configGlow > 0.01f && brightnessMode != 2;
        final boolean shadowEnabled = !compact && LyricsConfig.shadowDp() > 0.25f && shadowMaskFilter != null;
        final float slideScale = LyricsConfig.clamp(1500f / LyricsConfig.slideMs(), 0.38f, 3.0f);
        final float scrollStiff = Spring.SCROLL_STIFFNESS * slideScale;
        final float decelRatio = LyricsConfig.clamp(LyricsConfig.decelerate() / 2.6f, 0.55f, 1.85f);
        final float scrollDamp = 2f * (float) Math.sqrt(scrollStiff) * 0.98f * decelRatio;
        final int wheelMode = LyricsConfig.wheelMode();
        final float wheelRadiusPct = LyricsConfig.wheelRadiusPct();
        final float topFadePx = compact ? 0f : Math.min(EDGE_TOP_FADE_DP * density, areaHeight * 0.16f);
        final float bottomFadePx = compact ? 0f : Math.min(EDGE_BOTTOM_FADE_DP * density, areaHeight * 0.20f);
        final boolean wordFadeOn = LyricsConfig.wordFade() && brightnessMode != 2;
        final float unfilledAlpha = LyricsConfig.unfilledAlpha();
        final float backingAlpha = LyricsConfig.backingAlpha();
        final float featherPx = Math.max(8f * density,
                (LyricsConfig.sweepSoft() ? LyricsConfig.sweepSoftDp() : 28f) * density);
        final int innerWidth = Math.max(1, width - 2 * pad);

        final int blurFirst = firstActive >= 0 ? firstActive : (scrollActive >= 0 ? scrollActive : fallbackFocus);
        final int blurLast = firstActive >= 0
                ? lastActive
                : (duetPartner >= 0 ? Math.max(blurFirst, duetPartner) : blurFirst);
        final boolean blurAllAbove = LyricsConfig.focus() < 0.49f;
        final int leaderIdx = scrollActive >= 0 ? scrollActive : (firstActive >= 0 ? firstActive : fallbackFocus);
        final boolean bigJump = Math.abs(scrollPx - prevScrollPx) > areaHeight * 1.5f;

        boolean anySpringMoving = false;
        boolean anyCascadePending = false;
        boolean anyWordSweeping = false;
        boolean anyPauseVisible = false;
        boolean anyComingIn = false;
        boolean anyBlurMoving = false;

        // 6. Step springs & draw ONLY visible rows (O(visible))
        for (int i = visStart; i <= visEnd; i++) {
            final LyricsModel.Row row = rows.get(i);
            final float targetScreenY = row.laidY - scrollPx;
            final boolean inCurrentSong = i >= songStart && i < songEnd;
            final boolean isActive = synced && inCurrentSong && LyricsMath.isActive(
                    row.divider, row.plain, model.scratchNoWords[i],
                    row.start, row.vocalEnd, row.end, holdTail, p);
            final boolean isScrubTarget = scrubbing && touch.isScrubRow(i);

            final float targetScale;
            final float targetAlpha;
            final float targetActiveMix;
            if (row.divider) {
                targetScale = 1f;
                targetAlpha = 0.52f;
                targetActiveMix = 0f;
            } else if (row.plain || !synced) {
                targetScale = 1f;
                targetAlpha = 0.92f;
                targetActiveMix = 1f;
            } else if (isActive || isScrubTarget) {
                targetScale = 1f;
                targetAlpha = 1f;
                targetActiveMix = 1f;
            } else {
                targetScale = inactiveScale;
                targetAlpha = row.past ? inactiveAlpha * 0.7f : inactiveAlpha;
                targetActiveMix = 0f;
            }

            final boolean recentlyVisible = row.springsInit && row.lastVisitedFrame == frameId - 1L;
            row.lastVisitedFrame = frameId;

            if (!row.springsInit || !placed || (bigJump && !recentlyVisible)) {
                row.springY.snap(targetScreenY);
                row.springScale.snap(targetScale);
                row.springAlpha.snap(targetAlpha);
                row.activeMixSpring.snap(targetActiveMix);
                row.targetY = targetScreenY;
                row.prevTargetY = targetScreenY;
                row.cascadeDelayMs = 0L;
                row.cascadeStartMs = 0L;
                row.springsInit = true;
            } else if (instantTrack) {
                row.springY.snap(targetScreenY);
                row.targetY = targetScreenY;
                row.prevTargetY = targetScreenY;
                row.cascadeDelayMs = 0L;
                row.cascadeStartMs = 0L;
            } else {
                if (!recentlyVisible) {
                    final float prevScreenY = row.laidY - prevScrollPx;
                    row.springY.snap(prevScreenY);
                    row.prevTargetY = prevScreenY;
                }
                if (activeChanged && !userScroll) {
                    final int dist = cascadeDir >= 0
                            ? Math.max(0, i - leaderIdx + 1)
                            : Math.max(0, leaderIdx - i + 1);
                    final int absDist = Math.abs(i - leaderIdx);
                    final int step = Math.min(dist, absDist + 1);
                    row.prevTargetY = row.springY.getValue();
                    row.targetY = targetScreenY;
                    row.cascadeStartMs = now;
                    row.cascadeDelayMs = step == 0 ? 0L : Math.min(CASCADE_MAX_MS, Math.round(step * CASCADE_STEP_MS));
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
                row.springY.setParams(scrollStiff, scrollDamp);
                if (row.springY.step(dt)) {
                    anySpringMoving = true;
                }
            }

            row.springScale.setTarget(targetScale);
            row.springAlpha.setTarget(targetAlpha);
            row.activeMixSpring.setTarget(targetActiveMix);
            if (brightnessMode == 2) {
                row.springScale.snap(targetScale);
                row.springAlpha.snap(targetAlpha);
                row.activeMixSpring.snap(targetActiveMix);
            } else {
                if (row.springScale.step(dt)) {
                    anySpringMoving = true;
                }
                if (row.springAlpha.step(dt)) {
                    anySpringMoving = true;
                }
                final float mixSec;
                if (targetActiveMix < 0.5f) {
                    mixSec = Math.max(0.08f, LyricsConfig.fadeOutSec());
                } else if (wordFadeOn && (row.wordStart != null || row.bgStart != null)) {
                    final double rowDur = Math.max(0.08, row.vocalEnd - row.start);
                    final float cap = row.isBg ? 0.045f : 0.055f;
                    mixSec = Math.max(0.03f, (float) Math.min(cap, rowDur * (row.isBg ? 0.25 : 0.30)));
                } else {
                    mixSec = row.end > row.start
                            ? Math.max(0.06f, (float) ((row.end - row.start) * 0.30))
                            : 0.20f;
                }
                final float mixOmega = 4.6f / mixSec;
                row.activeMixSpring.setParams(mixOmega * mixOmega, 2f * mixOmega);
                if (row.activeMixSpring.step(dt)) {
                    anySpringMoving = true;
                }
            }

            final float screenY = row.springY.getValue();
            final float rowPress = (i == visualPressedRow) ? pressAmount : 0f;
            row.y = screenY + scrollPx;
            row.scale = row.springScale.getValue() * (1f - PRESS_SCALE_DIP * rowPress);
            row.alpha = row.springAlpha.getValue();
            row.activeMix = row.activeMixSpring.getValue();

            if (isScrubTarget) {
                touch.drawPill(canvas, color, density);
            }

            // Soft fade-in for newly appended endless-text rows
            float comeAlpha = 1f;
            if (row.came > 0L) {
                final float elapsed = (now - row.came) / (float) COME_MS;
                if (elapsed < 1f) {
                    comeAlpha = LyricsMath.smoothstep(elapsed);
                    anyComingIn = true;
                } else {
                    row.came = 0L;
                }
            }

            float baseAlpha = row.alpha * comeAlpha * trackFade;
            if (rowPress > 0.004f) {
                baseAlpha = Math.min(1f, baseAlpha + (1f - baseAlpha) * 0.24f * rowPress);
            }
            if (baseAlpha <= 0.004f) {
                continue;
            }

            // Cull strictly off-screen rows after spring update
            final float rowBottom = screenY + row.effHeight * row.scale;
            if (rowBottom < -40f * density || screenY > areaHeight + 40f * density) {
                continue;
            }

            final float rowEdgeFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                    ? LyricsMath.edgeFadeAlpha(screenY + row.effHeight * 0.5f, areaHeight, topFadePx, bottomFadePx)
                    : 1f;
            final float effectiveAlpha = baseAlpha * rowEdgeFade;

            if (rowPress > 0.004f && rowEdgeFade > 0.01f && !row.divider && !row.isPause) {
                drawPressHighlight(canvas, row, screenY, rowPress * rowEdgeFade * trackFade,
                        width, density, color);
            }

            // Draw row by type
            if (row.divider) {
                drawDivider(canvas, row, screenY, effectiveAlpha, width, pad, density, color);
            } else if (row.isPause) {
                final float h = row.heightSpring.getValue();
                if (h > 0.01f) {
                    final int pauseBlurStep = (!blurEnabled || isActive || isScrubTarget)
                            ? 0
                            : LyricsMath.blurStepForRow(i, blurFirst, blurLast, blurFactor, BLUR_STEPS, blurAllAbove);
                    if (drawPauseDots(canvas, row, screenY, effectiveAlpha, h, p, now, innerWidth,
                            density, color, pauseBlurStep)) {
                        anyPauseVisible = true;
                    }
                }
            } else if (row.isBg && row.plainLayout != null) {
                final float h = row.heightSpring.getValue();
                if (h > 0.01f) drawPlainRow(canvas, row, screenY, effectiveAlpha * LyricsMath.smoothstep(h) * backingAlpha, color, 1f, 1f, 0f);
            } else if (row.isBg) {
                final float h = row.heightSpring.getValue();
                if (h > 0.01f) {
                    final boolean bgWordSync = wordFadeOn && (isActive || row.activeMix >= 0.005f)
                            && ((row.bgVisualRows != null && row.bgStart != null)
                            || (row.visualRows != null && row.wordStart != null));
                    final boolean bgAnimating = drawStandaloneBackingRow(canvas, row, layout, screenY, baseAlpha, h,
                            backingAlpha, unfilledAlpha, bgWordSync, glowEnabled, configGlow, hardware,
                            featherPx, p, innerWidth, areaHeight, topFadePx, bottomFadePx, density, color);
                    if (bgWordSync && (isActive || bgAnimating)) {
                        anyWordSweeping = true;
                    }
                }
            } else if (row.plainLayout != null) {
                if (!synced && wheelMode != 2) {
                    LyricsMath.computeWheelTransform(screenY + row.effHeight * 0.5f, areaHeight * 0.5f,
                            areaHeight, wheelMode, wheelRadiusPct, tmpWheel4);
                    drawPlainRow(canvas, row, screenY, effectiveAlpha * tmpWheel4[3], color,
                            tmpWheel4[0], tmpWheel4[1], tmpWheel4[2]);
                } else {
                    drawPlainRow(canvas, row, screenY, effectiveAlpha, color, 1f, 1f, 0f);
                }
            } else if (row.visualRows != null && row.visualRows.length > 0) {
                final float targetBlur = (!blurEnabled || isActive || isScrubTarget)
                        ? 0f
                        : LyricsMath.blurStepForRow(i, blurFirst, blurLast, blurFactor, BLUR_STEPS, blurAllAbove)
                                / (float) BLUR_STEPS;
                if (row.blurLevel < 0f) {
                    row.blurLevel = targetBlur;
                } else {
                    final float blurTau = (isActive || isScrubTarget) ? 0.10f : 0.25f;
                    row.blurLevel += (targetBlur - row.blurLevel) * Math.min(1f, dt / blurTau);
                    if (Math.abs(targetBlur - row.blurLevel) < 0.002f) row.blurLevel = targetBlur;
                    else anyBlurMoving = true;
                }
                int desiredBlurStep = Math.round(row.blurLevel * BLUR_STEPS);
                if ((isActive || isScrubTarget) && row.activeMix > 0.05f) {
                    desiredBlurStep = 0;
                }

                final boolean hasWordSync = desiredBlurStep == 0 && wordFadeOn && row.wordStart != null
                        && (isActive || row.activeMix >= 0.005f);
                final float bh = row.bgVisualRows != null ? row.bgHeightSpring.getValue() : 0f;
                final boolean hasBgWordSync = desiredBlurStep == 0 && wordFadeOn && bh >= 0.005f
                        && row.bgVisualRows != null && row.bgStart != null
                        && (isActive || row.activeMix >= 0.005f
                        || (inCurrentSong && p >= row.bgStartSec - 0.05 && p <= row.bgEndSec + holdTail));

                final boolean rowAnimating = drawTimedRow(canvas, row, layout, screenY, baseAlpha, rowEdgeFade,
                        desiredBlurStep, hasWordSync, hasBgWordSync, bh, bgGapPx, unfilledAlpha, backingAlpha,
                        glowEnabled, shadowEnabled, isActive || isScrubTarget, brightnessMode,
                        configGlow, hardware, featherPx, p, innerWidth,
                        areaHeight, topFadePx, bottomFadePx, density, color);
                if (rowAnimating || (isActive && !hasWordSync && row.end > row.start
                        && (brightnessMode == 1 || p < row.start + (row.end - row.start) * 0.35))
                        || (hasWordSync && isActive && p <= row.vocalEnd)
                        || (hasBgWordSync && inCurrentSong && p >= row.bgStartSec - 0.05 && p <= row.bgEndSec + holdTail)) {
                    anyWordSweeping = true;
                }
            }
        }

        // Release slots held by rows no longer drawn.
        if (blurNodeOwners != null) {
            for (int k = 0; k < BLUR_POOL_SIZE; k++) {
                if (blurNodeOwners[k] != null && blurNodeLastFrame[k] != frameId) releaseBlurSlot(blurNodeOwners[k]);
            }
        }

        // Snap off-screen boundary rows cleanly
        snapOffscreenBoundary(rows, visStart - 1, scrollPx, inactiveScale, inactiveAlpha);
        snapOffscreenBoundary(rows, visEnd + 1, scrollPx, inactiveScale, inactiveAlpha);

        placed = true;

        // 7. Draw clickable credits
        if (drawCredit(canvas, model, layout, layout.creditLayout, layout.ownEnd, true,
                areaHeight, topFadePx, bottomFadePx, trackFade, pad, density, color, now)) {
            anyComingIn = true;
        }
        drawCredit(canvas, model, layout, layout.pastLayout, layout.pastEnd, false,
                areaHeight, topFadePx, bottomFadePx, trackFade, pad, density, color, now);

        // 8. Strict idle sleep computation
        final boolean animating = anyCascadePending || anyComingIn;
        final boolean springsMoving = anySpringMoving || anyHeightMoving || blurFactorMoving
                || anyBlurMoving || trackFadeMoving || pressMoving;
        final boolean touching = dragging || scrubbing || flinging;
        final boolean activeSweepOrPause = anyWordSweeping || anyPauseVisible;
        final long nextEventDelayMs = computeNextEventDelayMs(
                rows, active, songStart, songEnd, p, holdTail, LyricsConfig.scrollOffsetSec(),
                speed, freeScrolling, touch.userUntil, now);

        long wake = LyricsMath.computeNextWakeMs(playing, synced, animating, springsMoving,
                touching, activeSweepOrPause, nextEventDelayMs);
        if (wake < 0L && freeScrolling) {
            wake = Math.max(16L, Math.min(200L, touch.userUntil - now));
        }
        return wake;
    }

    private void drawPressHighlight(Canvas canvas, LyricsModel.Row row, float screenY,
                                    float pressAlpha, int width, float density, int color) {
        if (pressAlpha <= 0.004f) {
            return;
        }
        float left = Float.MAX_VALUE;
        float right = 0f;
        float contentH = row.effHeight > 0f ? row.effHeight : row.mainHeight;
        final LyricsModel.VisualRow[] vrows = row.visualRows != null ? row.visualRows : row.bgVisualRows;
        if (vrows != null && vrows.length > 0) {
            for (int k = 0; k < vrows.length; k++) {
                final LyricsModel.VisualRow vr = vrows[k];
                left = Math.min(left, vr.rowLeft);
                right = Math.max(right, vr.rowLeft + vr.width);
            }
            if (contentH <= 0f) {
                contentH = vrows[vrows.length - 1].bottomY;
            }
        } else if (row.plainLayout != null) {
            for (int line = 0; line < row.plainLayout.getLineCount(); line++) {
                left = Math.min(left, row.plainLayout.getLineLeft(line));
                right = Math.max(right, row.plainLayout.getLineRight(line));
            }
            contentH = row.plainLayout.getHeight();
        } else {
            return;
        }
        if (left >= right || contentH <= 0f) {
            return;
        }
        final float hPad = 10f * density;
        final float vPad = 6f * density;
        final float pivotX = row.x + row.pivotX;
        final float pivotY = screenY + row.pivotY;
        final float l = pivotX + (row.x + left - pivotX) * row.scale - hPad;
        final float r = pivotX + (row.x + right - pivotX) * row.scale + hPad;
        final float t = pivotY + (screenY - pivotY) * row.scale - vPad;
        final float b = pivotY + (screenY + contentH - pivotY) * row.scale + vPad;
        final float edge = 4f * density;
        pressRect.set(Math.max(edge, l), t, Math.min(width - edge, r), b);
        if (pressRect.width() <= 1f || pressRect.height() <= 1f) {
            return;
        }
        final float radius = Math.min(12f * density, pressRect.height() * 0.45f);
        pressPaint.setColor(withAlpha(color, 0.09f * pressAlpha));
        canvas.drawRoundRect(pressRect, radius, radius, pressPaint);
    }

    // -- Timed Lyric Row Rendering (Direct + API 31+ Blur RenderNode Pool + Stage 3 Bloom)

    private boolean drawTimedRow(Canvas canvas, LyricsModel.Row row, LyricsLayout layout,
                                 float screenY, float baseAlpha, float rowEdgeFade, int blurStep,
                                 boolean hasWordSync, boolean hasBgWordSync, float bgHeightFactor,
                                 float bgGapPx, float unfilledAlpha, float backingAlpha,
                                 boolean glowEnabled, boolean shadowEnabled, boolean isActive,
                                 int brightnessMode, float configGlow, boolean hardware,
                                 float featherPx, double p, int innerWidth,
                                 float areaHeight, float topFadePx, float bottomFadePx,
                                 float density, int color) {
        if (baseAlpha <= 0.004f) {
            return false;
        }
        canvas.save();
        canvas.translate(row.x, screenY);
        if (Math.abs(row.scale - 1f) > 0.0005f) {
            canvas.scale(row.scale, row.scale, row.pivotX, row.pivotY);
        }

        if (blurStep > 0 && !hasWordSync && !hasBgWordSync && Build.VERSION.SDK_INT >= 31 && blurNodePool != null) {
            final float blurAlpha = baseAlpha * rowEdgeFade;
            if (blurAlpha > 0.004f) {
                final RenderNode node = acquireBlurNode(row, layout, blurStep, bgHeightFactor,
                        bgGapPx, backingAlpha, innerWidth, density, color);
                if (node != null) {
                    node.setAlpha(blurAlpha);
                    canvas.drawRenderNode(node);
                    canvas.restore();
                    return false;
                }
            } else {
                canvas.restore();
                return false;
            }
        } else {
            releaseBlurSlot(row);
        }

        if (shadowEnabled && blurStep == 0) {
            drawRowShadow(canvas, row, layout, isActive, baseAlpha * rowEdgeFade,
                    row.blurLevel, innerWidth, density);
        }

        boolean anyAnimating = false;

        // Main VisualRows: active bloom behind crisp direct drawTextRun
        if (hasWordSync) {
            if (glowEnabled && row.activeMix > 0.005f) {
                drawWordSyncedGlow(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                        row.align, row.activeMix, row.vocalEnd, layout.mainPaint,
                        baseAlpha, configGlow, hardware, featherPx, p, innerWidth,
                        screenY, areaHeight, topFadePx, bottomFadePx, density, color);
            }
            anyAnimating |= drawVisualRowsWordSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                    row.align, row.activeMix, row.start, row.vocalEnd, layout.mainPaint,
                    baseAlpha, unfilledAlpha, featherPx, p,
                    screenY, areaHeight, topFadePx, bottomFadePx, density, color);
        } else if (brightnessMode == 1 && isActive && row.end > row.start) {
            LyricsMath.computeLineSweepFracs(p, row.start, row.end,
                    LyricsConfig.sweepEarlyPct(), LyricsConfig.sweepOutPct(),
                    LyricsConfig.sweepCurve(), tmpSweepFracs);
            final float reveal = tmpSweepFracs[0];
            final float dim = tmpSweepFracs[1];
            if (reveal < 0.999f || (dim > 0.001f && dim < 0.999f)) {
                anyAnimating = true;
            }
            if (glowEnabled && blurStep == 0 && row.activeMix > 0.02f) {
                final float lineGlowHold = row.activeMix * 0.85f * reveal
                        * LyricsMath.clamp01(1f - Math.max(0f, row.blurLevel) * 2f);
                if (lineGlowHold > 0.01f) {
                    drawLineSyncedGlow(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                            row.align, row.activeMix, layout.mainPaint,
                            baseAlpha, configGlow, lineGlowHold, hardware, innerWidth,
                            screenY, areaHeight, topFadePx, bottomFadePx, density, color);
                }
            }
            drawVisualRowsClassicLineSweep(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                    row.align, row.activeMix, reveal, dim, layout.mainPaint, baseAlpha,
                    unfilledAlpha, featherPx, screenY, areaHeight, topFadePx, bottomFadePx, color);
        } else {
            if (glowEnabled && blurStep == 0 && row.activeMix > 0.02f) {
                final float lineGlowHold = row.activeMix * 0.85f
                        * LyricsMath.clamp01(1f - Math.max(0f, row.blurLevel) * 2f);
                if (lineGlowHold > 0.01f) {
                    drawLineSyncedGlow(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                            row.align, row.activeMix, layout.mainPaint,
                            baseAlpha, configGlow, lineGlowHold, hardware, innerWidth,
                            screenY, areaHeight, topFadePx, bottomFadePx, density, color);
                }
            }
            drawVisualRowsLineSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                    row.align, row.activeMix, LyricsMath.lineSyncProgress(p, row.start, row.end, row.activeMix),
                    layout.mainPaint, baseAlpha, screenY, areaHeight, topFadePx, bottomFadePx, color);
        }

        // Inline backing vocal block (revealed smoothly by bgHeightSpring without hard edges)
        if (row.bgVisualRows != null && row.bgVisualRows.length > 0 && bgHeightFactor > 0.01f) {
            final float bgTop = row.mainHeight + bgGapPx;
            final float bgScale = 0.90f + 0.10f * bgHeightFactor;
            final float bgAlpha = baseAlpha * LyricsMath.smoothstep(bgHeightFactor) * backingAlpha;
            if (bgAlpha > 0.004f) {
                final float bgScreenY = screenY + bgTop;
                canvas.save();
                canvas.translate(0f, bgTop);
                canvas.scale(bgScale, bgScale, row.pivotX, 0f);
                if (hasBgWordSync) {
                    if (glowEnabled && bgHeightFactor > 0.05f) {
                        drawWordSyncedGlow(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                                row.align, bgHeightFactor, row.bgEndSec, layout.backingPaint,
                                bgAlpha, configGlow, hardware, featherPx * 0.85f, p, innerWidth,
                                bgScreenY, areaHeight, topFadePx, bottomFadePx, density, color);
                    }
                    anyAnimating |= drawVisualRowsWordSynced(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                            row.align, bgHeightFactor, row.bgEndSec, layout.backingPaint,
                            bgAlpha, unfilledAlpha, featherPx * 0.85f, p,
                            bgScreenY, areaHeight, topFadePx, bottomFadePx, density, color);
                } else {
                    drawVisualRowsLineSynced(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                            row.align, bgHeightFactor, layout.backingPaint, bgAlpha,
                            bgScreenY, areaHeight, topFadePx, bottomFadePx, color);
                }
                canvas.restore();
            }
        }

        // Translation / romanization subtext (StaticLayout only)
        if (row.subLayout != null) {
            final float subTop = row.mainHeight
                    + (row.bgFullHeight > 0f ? bgHeightFactor * (row.bgFullHeight + bgGapPx) : 0f)
                    + 3f * density;
            final float subEdge = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                    ? LyricsMath.edgeFadeAlpha(screenY + subTop + row.subLayout.getHeight() * 0.5f,
                            areaHeight, topFadePx, bottomFadePx)
                    : 1f;
            drawSubLayout(canvas, row.subLayout, subTop, baseAlpha * subEdge, color);
        }

        canvas.restore();
        return anyAnimating;
    }

    private void releaseBlurSlot(LyricsModel.Row row) {
        final int slot = row.blurNodeSlot;
        if (blurNodeOwners != null && slot >= 0 && slot < BLUR_POOL_SIZE && blurNodeOwners[slot] == row) {
            blurNodeOwners[slot] = null;
            blurNodeLastFrame[slot] = 0L;
            if (Build.VERSION.SDK_INT >= 29) blurNodePool[slot].discardDisplayList();
        }
        row.blurNodeSlot = -1;
        row.blurStep = 0;
        row.recorded = false;
        row.recordedBgFactor = -1f;
    }

    private RenderNode acquireBlurNode(LyricsModel.Row row, LyricsLayout layout, int blurStep,
                                       float bgHeightFactor, float bgGapPx, float backingAlpha,
                                       int innerWidth, float density, int color) {
        if (Build.VERSION.SDK_INT < 31 || blurNodePool == null) {
            return null;
        }
        int slot = row.blurNodeSlot;
        if (slot < 0 || slot >= BLUR_POOL_SIZE || blurNodeOwners[slot] != row) {
            slot = -1;
            long oldestFrame = Long.MAX_VALUE;
            int oldestSlot = 0;
            for (int k = 0; k < BLUR_POOL_SIZE; k++) {
                if (blurNodeOwners[k] == null) {
                    slot = k;
                    break;
                }
                if (blurNodeLastFrame[k] < oldestFrame) {
                    oldestFrame = blurNodeLastFrame[k];
                    oldestSlot = k;
                }
            }
            if (slot < 0) {
                if (oldestFrame == frameId) {
                    return null;
                }
                slot = oldestSlot;
                final LyricsModel.Row evicted = blurNodeOwners[slot];
                if (evicted != null) {
                    evicted.blurNodeSlot = -1;
                    evicted.recorded = false;
                    evicted.blurStep = -1;
                    evicted.recordedBgFactor = -1f;
                }
            }
            blurNodeOwners[slot] = row;
            row.blurNodeSlot = slot;
            row.recorded = false;
            row.blurStep = -1;
            row.recordedBgFactor = -1f;
        }
        blurNodeLastFrame[slot] = frameId;
        final RenderNode node = blurNodePool[slot];

        final boolean bgChanged = row.bgVisualRows != null
                && Math.abs(row.recordedBgFactor - bgHeightFactor) > 0.01f;
        if (!row.recorded || bgChanged) {
            final int padH = Math.round(8f * density);
            final int padV = Math.round(6f * density);
            final int contentH = Math.max(1, (int) Math.ceil(Math.max(row.effHeight, row.mainHeight)));
            final int nodeW = Math.max(1, innerWidth + 2 * padH);
            final int nodeH = Math.max(1, contentH + 2 * padV);
            node.setPosition(-padH, -padV, innerWidth + padH, contentH + padV);
            final RecordingCanvas rc = node.beginRecording(nodeW, nodeH);
            try {
                rc.translate(padH, padV);
                drawVisualRowsLineSynced(rc, row.chars, row.visualRows, row.isComplexOrRtl, false,
                        row.align, 0f, layout.mainPaint, 1f, 0f, 0f, 0f, 0f, color);
                if (row.bgVisualRows != null && row.bgVisualRows.length > 0 && bgHeightFactor > 0.01f) {
                    final float bgTop = row.mainHeight + bgGapPx;
                    final float bgScale = 0.90f + 0.10f * bgHeightFactor;
                    final float bgAlpha = LyricsMath.smoothstep(bgHeightFactor) * backingAlpha;
                    rc.save();
                    rc.translate(0f, bgTop);
                    rc.scale(bgScale, bgScale, row.pivotX, 0f);
                    drawVisualRowsLineSynced(rc, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                            row.align, 0f, layout.backingPaint, bgAlpha, 0f, 0f, 0f, 0f, color);
                    rc.restore();
                }
                if (row.subLayout != null) {
                    final float subTop = row.mainHeight
                            + (row.bgFullHeight > 0f ? bgHeightFactor * (row.bgFullHeight + bgGapPx) : 0f)
                            + 3f * density;
                    drawSubLayout(rc, row.subLayout, subTop, 1f, color);
                }
            } finally {
                node.endRecording();
            }
            row.recorded = true;
            row.recordedBgFactor = bgHeightFactor;
        }

        if (row.blurStep != blurStep) {
            row.blurStep = blurStep;
            node.setRenderEffect(blurEffects[blurStep]);
        }
        return node;
    }

    // -- Stage 3: True Active Glow / Bloom (API 31+ RenderNode + API 24..30 / software fallback)

    private void drawLineSyncedGlow(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                    boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                    TextPaint paint, float rowAlpha, float configGlow,
                                    float holdFactor, boolean hardware, int innerWidth,
                                    float screenY, float areaHeight, float topFadePx, float bottomFadePx,
                                    float density, int color) {
        if (chars == null || vrows == null || vrows.length == 0 || rowAlpha <= 0.004f) {
            return;
        }
        final float baseGlow = LyricsMath.computeGlowAlpha(configGlow, holdFactor, 0f, rowAlpha);
        if (baseGlow <= 0.004f) {
            return;
        }
        if (hardware && Build.VERSION.SDK_INT >= 31 && activeGlowNodes != null
                && glowBlurEffect != null && glowSlotCursor < GLOW_POOL_SIZE) {
            final int slot = glowSlotCursor++;
            final RenderNode node = activeGlowNodes[slot];
            if (!glowNodeEffectApplied[slot]) {
                node.setRenderEffect(glowBlurEffect);
                glowNodeEffectApplied[slot] = true;
            }
            final float glowR = Math.max(4f * density, glowEffectRadius);
            final int padPx = Math.max(16, (int) Math.ceil(glowR * 2.5f));
            final int contentW = Math.max(1, innerWidth);
            final int contentH = Math.max(1, (int) Math.ceil(vrows[vrows.length - 1].bottomY));
            final long key = (long) System.identityHashCode(vrows) * 1000003L
                    ^ ((long) Math.round(activeMix * 100f) << 32)
                    ^ ((long) Math.round(baseGlow * 255f) << 20)
                    ^ ((long) contentW << 10) ^ (color & 0xFFFFFFL);
            if (glowSlotKeys[slot] != key || !node.hasDisplayList()) {
                glowSlotKeys[slot] = key;
                node.setPosition(-padPx, -padPx, contentW + padPx, contentH + padPx);
                final RecordingCanvas rc = node.beginRecording(contentW + 2 * padPx, contentH + 2 * padPx);
                try {
                    rc.translate(padPx, padPx);
                    drawVisualRowsLineSynced(rc, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                            paint, baseGlow, screenY, areaHeight, topFadePx, bottomFadePx, color);
                } finally {
                    node.endRecording();
                }
            }
            node.setAlpha(1f);
            canvas.drawRenderNode(node);
            return;
        }

        // API 24..30 or software canvas fallback (pre-allocated glowPaint)
        glowPaint.setTypeface(paint.getTypeface());
        glowPaint.setTextSize(paint.getTextSize());
        glowPaint.setShader(null);
        glowPaint.setAlpha(255);
        final boolean useBlurMask = Build.VERSION.SDK_INT >= 28 && glowMaskFilter != null;
        glowPaint.setMaskFilter(useBlurMask ? glowMaskFilter : null);
        try {
            if (useBlurMask) {
                drawVisualRowsLineSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                        glowPaint, baseGlow, screenY, areaHeight, topFadePx, bottomFadePx, color);
            } else {
                final float off = 1.1f * density;
                final float passAlpha = baseGlow * 0.28f;
                canvas.save();
                canvas.translate(-off, 0f);
                drawVisualRowsLineSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                        glowPaint, passAlpha, screenY, areaHeight, topFadePx, bottomFadePx, color);
                canvas.translate(2f * off, 0f);
                drawVisualRowsLineSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                        glowPaint, passAlpha, screenY, areaHeight, topFadePx, bottomFadePx, color);
                canvas.restore();
            }
        } finally {
            glowPaint.setMaskFilter(null);
            glowPaint.setFontFeatureSettings(null);
            glowPaint.setShader(null);
            glowPaint.setAlpha(255);
        }
    }

    private void drawWordSyncedGlow(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                    boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                    double vocalEndSec, TextPaint paint,
                                    float rowAlpha, float configGlow, boolean hardware,
                                    float featherPx, double p, int innerWidth,
                                    float screenY, float areaHeight, float topFadePx, float bottomFadePx,
                                    float density, int color) {
        if (chars == null || vrows == null || vrows.length == 0 || rowAlpha <= 0.004f || configGlow <= 0.01f) {
            return;
        }
        if (hardware && Build.VERSION.SDK_INT >= 31 && activeGlowNodes != null
                && glowBlurEffect != null && glowSlotCursor < GLOW_POOL_SIZE) {
            final int slot = glowSlotCursor++;
            final RenderNode node = activeGlowNodes[slot];
            if (!glowNodeEffectApplied[slot]) {
                node.setRenderEffect(glowBlurEffect);
                glowNodeEffectApplied[slot] = true;
            }
            glowSlotKeys[slot] = 0L;
            final float glowR = Math.max(4f * density, glowEffectRadius);
            final int padPx = Math.max(16, (int) Math.ceil(glowR * 2.5f));
            final int contentW = Math.max(1, innerWidth);
            final int contentH = Math.max(1, (int) Math.ceil(vrows[vrows.length - 1].bottomY));
            node.setPosition(-padPx, -padPx, contentW + padPx, contentH + padPx);
            final RecordingCanvas rc = node.beginRecording(contentW + 2 * padPx, contentH + 2 * padPx);
            boolean drewAny = false;
            try {
                rc.translate(padPx, padPx);
                drewAny = drawWordSyncedGlowPass(rc, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                        vocalEndSec, paint, rowAlpha, configGlow, featherPx, p,
                        screenY, areaHeight, topFadePx, bottomFadePx, density, color, false);
            } finally {
                node.endRecording();
            }
            if (drewAny) {
                node.setAlpha(1f);
                canvas.drawRenderNode(node);
            }
            return;
        }

        // API 24..30 or software canvas fallback (pre-allocated glowPaint)
        glowPaint.setTypeface(paint.getTypeface());
        glowPaint.setTextSize(paint.getTextSize());
        glowPaint.setShader(null);
        glowPaint.setAlpha(255);
        final boolean useBlurMask = Build.VERSION.SDK_INT >= 28 && glowMaskFilter != null;
        glowPaint.setMaskFilter(useBlurMask ? glowMaskFilter : null);
        try {
            drawWordSyncedGlowPass(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                    vocalEndSec, glowPaint, rowAlpha, configGlow, featherPx, p,
                    screenY, areaHeight, topFadePx, bottomFadePx, density, color, !useBlurMask);
        } finally {
            glowPaint.setMaskFilter(null);
            glowPaint.setFontFeatureSettings(null);
            glowPaint.setShader(null);
            glowPaint.setAlpha(255);
        }
    }

    private boolean drawWordSyncedGlowPass(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                           boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                           double vocalEndSec, TextPaint paint,
                                           float rowAlpha, float configGlow, float featherPx, double p,
                                           float screenY, float areaHeight, float topFadePx, float bottomFadePx,
                                           float density, int color, boolean softWidePass) {
        final float textSize = paint.getTextSize();
        final float extraPx = complexOrRtl ? 0f : LyricsMath.INACTIVE_SPACING_RATIO * textSize;
        final float sizeScale = LyricsConfig.clamp(textSize / Math.max(1f, 22f * density), 0.70f, 1.35f);
        final float baseLiftPx = LyricsConfig.clamp(BASE_LIFT_DP * density * sizeScale, 1.4f * density, 3.4f * density);
        final float longExtraLiftPx = LyricsConfig.clamp(LONG_EXTRA_LIFT_DP * density * sizeScale, 0.6f * density, 1.4f * density);
        final float softOff = 1.1f * density;
        final boolean hasCustomWeight = fontMorph != null && fontMorph.hasCustomWeight(isBacking);
        final boolean hasCustomFonts = customFonts != null || hasCustomWeight;
        final boolean anyVectorMorph = !complexOrRtl && fontMorph != null && fontMorph.isVectorOrWeightBridgeActive(isBacking);
        final Typeface baseFace = paint.getTypeface();
        Typeface currentFace = baseFace;
        boolean drewAny = false;

        paint.setFontFeatureSettings(complexOrRtl ? null : LyricsLayout.NO_LIGATURES);
        try {
            paint.setShader(null);
            paint.setAlpha(255);
            boolean lastTimedSung = p >= vocalEndSec;
            float lastWordRise = p >= vocalEndSec ? 1f : 0f;
            float lastWordLongF = 0f;

            for (int r = 0; r < vrows.length; r++) {
                final LyricsModel.VisualRow vr = vrows[r];
                final int rStart = vr.charStart;
                final int rLen = vr.charEnd - rStart;
                if (rLen <= 0 || vr.words == null) {
                    continue;
                }
                final float vrFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                        ? LyricsMath.edgeFadeAlpha(screenY + (vr.topY + vr.bottomY) * 0.5f,
                                areaHeight, topFadePx, bottomFadePx)
                        : 1f;
                final float vrRowAlpha = rowAlpha * vrFade;
                if (vrRowAlpha <= 0.004f) {
                    continue;
                }

                if (complexOrRtl) {
                    for (int wi = 0; wi < vr.words.length; wi++) {
                        final LyricsModel.WordNode w = vr.words[wi];
                        final int wLen = w.charEnd - w.charStart;
                        if (wLen <= 0) {
                            continue;
                        }
                        final boolean isSpace = Character.isWhitespace(chars[w.charStart]);
                        final float wRise;
                        final float wLongF;
                        final float sweepVis;
                        if (w.timed) {
                            if (p <= w.startSec) {
                                lastTimedSung = false;
                                lastWordRise = 0f;
                                lastWordLongF = 0f;
                                continue;
                            }
                            if (p >= w.endSec) {
                                lastTimedSung = true;
                                sweepVis = 1f;
                            } else {
                                lastTimedSung = false;
                                sweepVis = segmentProgress(w, p);
                            }
                            wRise = p > vocalEndSec ? 1f
                                    : LyricsMath.glyphWaveProgress(p, w.startSec, w.endSec, 0, 1);
                            wLongF = LyricsMath.longSyllableFloat(p, w.startSec, w.endSec, w.isLong, activeMix);
                            lastWordRise = wRise;
                            lastWordLongF = wLongF;
                        } else {
                            if (!lastTimedSung) {
                                continue;
                            }
                            wRise = lastWordRise;
                            wLongF = isSpace ? 0f : lastWordLongF;
                            sweepVis = 1f;
                        }
                        if (isSpace) {
                            continue;
                        }
                        final float hold = LyricsMath.glyphHoldFactor(wRise, activeMix);
                        final float gAlpha = LyricsMath.computeGlowAlpha(
                                configGlow, hold * sweepVis, wLongF * sweepVis, vrRowAlpha);
                        if (gAlpha <= 0.004f) {
                            continue;
                        }
                        if (hasCustomFonts) {
                            final Typeface tf = resolveMorphWeightFace(w.scriptSlot, isBacking, hold, baseFace);
                            if (tf != currentFace) {
                                paint.setTypeface(tf);
                                currentFace = tf;
                            }
                        }
                        final float wx = vr.rowLeft + w.left;
                        final float lift = LyricsMath.glyphLiftPx(hold, wLongF, baseLiftPx, longExtraLiftPx);
                        final float wScale = LyricsMath.glyphScale(hold, wLongF, BASE_SCALE_BOOST, LONG_EXTRA_SCALE_BOOST);
                        final boolean transformed = lift > 0.05f || Math.abs(wScale - 1f) > 0.0005f;
                        if (transformed) {
                            canvas.save();
                            canvas.translate(0f, -lift);
                            canvas.scale(wScale, wScale, wx + w.width * 0.5f, vr.baselineY);
                        }
                        if (softWidePass) {
                            paint.setColor(withAlpha(color, gAlpha * 0.28f));
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx - softOff, vr.baselineY, w.rtl, paint);
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx + softOff, vr.baselineY, w.rtl, paint);
                        } else {
                            paint.setColor(withAlpha(color, gAlpha));
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx, vr.baselineY, w.rtl, paint);
                        }
                        if (transformed) {
                            canvas.restore();
                        }
                        drewAny = true;
                    }
                    continue;
                }

                // Standard LTR per-glyph bloom pass
                for (int wi = 0; wi < vr.words.length; wi++) {
                    final LyricsModel.WordNode w = vr.words[wi];
                    if (w.glyphs == null || w.glyphs.length == 0) {
                        continue;
                    }
                    final int wordMode;
                    if (!w.timed) {
                        wordMode = lastTimedSung ? 1 : 2;
                    } else if (p >= w.endSec) {
                        lastTimedSung = true;
                        wordMode = 1;
                    } else if (p <= w.startSec) {
                        lastTimedSung = false;
                        wordMode = 2;
                    } else {
                        lastTimedSung = false;
                        wordMode = 3;
                    }
                    if (wordMode == 2) {
                        if (w.timed) {
                            lastWordRise = 0f;
                            lastWordLongF = 0f;
                        }
                        continue;
                    }

                    final double segStartSec;
                    final double segEndSec;
                    if (w.timed && w.totalWidth > w.width + 0.5f) {
                        final double wDur = Math.max(0.0, w.endSec - w.startSec);
                        segStartSec = w.startSec + wDur * (w.segOffset / w.totalWidth);
                        segEndSec = w.startSec + wDur * ((w.segOffset + w.width) / w.totalWidth);
                    } else {
                        segStartSec = w.startSec;
                        segEndSec = w.endSec;
                    }

                    final float wordLongF = w.timed
                            ? LyricsMath.longSyllableFloat(p, w.startSec, w.endSec, w.isLong, activeMix)
                            : 0f;
                    float edgeEnd = 0f;
                    if (wordMode == 3) {
                        final LyricsModel.GlyphNode gFirst = w.glyphs[0];
                        final LyricsModel.GlyphNode gLast = w.glyphs[w.glyphs.length - 1];
                        final float wRenderLeft = vr.rowLeft + gFirst.baseX
                                + LyricsMath.glyphExtraSpacingOffset(
                                        gFirst.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        final float wRenderRight = vr.rowLeft + gLast.baseX + gLast.advance
                                + LyricsMath.glyphExtraSpacingOffset(
                                        gLast.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        final float segU = segmentProgress(w, p);
                        edgeEnd = LyricsMath.computeSweepEdge(
                                wRenderLeft, Math.max(1f, wRenderRight - wRenderLeft), segU, featherPx, false)
                                + featherPx;
                    }

                    final int gCount = w.glyphs.length;
                    float lastGlyphRiseInWord = lastWordRise;
                    for (int gi = 0; gi < gCount; gi++) {
                        final LyricsModel.GlyphNode g = w.glyphs[gi];
                        if (g.charCount <= 0) {
                            continue;
                        }
                        final boolean isSpace = Character.isWhitespace(chars[g.charStart]);
                        final float gRise = w.timed
                                ? (p > vocalEndSec ? 1f
                                        : LyricsMath.glyphWaveProgress(p, segStartSec, segEndSec, gi, gCount))
                                : lastWordRise;
                        if (w.timed) {
                            lastGlyphRiseInWord = gRise;
                        }
                        if (isSpace) {
                            continue;
                        }
                        final float gx = vr.rowLeft + g.baseX
                                + LyricsMath.glyphExtraSpacingOffset(
                                        g.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        final float sweepVis = wordMode == 3
                                ? LyricsMath.clamp01((edgeEnd - gx) / Math.max(1f, g.advance + featherPx))
                                : 1f;
                        if (sweepVis <= 0.01f) {
                            continue;
                        }
                        final float longF = w.timed ? wordLongF : lastWordLongF;
                        final float hold = LyricsMath.glyphHoldFactor(gRise, activeMix);
                        final float gAlpha = LyricsMath.computeGlowAlpha(
                                configGlow, hold * sweepVis, longF * sweepVis, vrRowAlpha);
                        if (gAlpha <= 0.004f) {
                            continue;
                        }
                        final boolean isVecMorph = anyVectorMorph && fontMorph.hasVectorMorph(g.scriptSlot, isBacking, baseFace);
                        final float lift = LyricsMath.glyphLiftPx(hold, longF, baseLiftPx, longExtraLiftPx);
                        final float gScale = LyricsMath.glyphScale(hold, longF, BASE_SCALE_BOOST, LONG_EXTRA_SCALE_BOOST);
                        final boolean transformed = lift > 0.05f || Math.abs(gScale - 1f) > 0.0005f;
                        if (transformed) {
                            canvas.save();
                            canvas.translate(0f, -lift);
                            canvas.scale(gScale, gScale, gx + g.advance * 0.5f, vr.baselineY);
                        }
                        if (isVecMorph) {
                            if (softWidePass) {
                                final int glowCol = withAlpha(color, gAlpha * 0.28f);
                                currentFace = drawVectorGlyphSolid(canvas, chars, g, gx - softOff, vr.baselineY,
                                        hold, glowCol, isBacking, paint, baseFace, currentFace);
                                currentFace = drawVectorGlyphSolid(canvas, chars, g, gx + softOff, vr.baselineY,
                                        hold, glowCol, isBacking, paint, baseFace, currentFace);
                            } else {
                                currentFace = drawVectorGlyphSolid(canvas, chars, g, gx, vr.baselineY,
                                        hold, withAlpha(color, gAlpha), isBacking, paint, baseFace, currentFace);
                            }
                        } else {
                            if (hasCustomFonts) {
                                final Typeface tf = resolveMorphWeightFace(g.scriptSlot, isBacking, hold, baseFace);
                                if (tf != currentFace) {
                                    paint.setTypeface(tf);
                                    currentFace = tf;
                                }
                            }
                            if (softWidePass) {
                                paint.setColor(withAlpha(color, gAlpha * 0.28f));
                                canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                        gx - softOff, vr.baselineY, false, paint);
                                canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                        gx + softOff, vr.baselineY, false, paint);
                            } else {
                                paint.setColor(withAlpha(color, gAlpha));
                                canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                        gx, vr.baselineY, false, paint);
                            }
                        }
                        if (transformed) {
                            canvas.restore();
                        }
                        drewAny = true;
                    }
                    if (w.timed) {
                        lastWordRise = lastGlyphRiseInWord;
                        lastWordLongF = wordLongF;
                    }
                }
            }
        } finally {
            paint.setTypeface(baseFace);
            paint.setFontFeatureSettings(null);
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(color);
        }
        return drewAny;
    }

    /** Line-synced direct drawTextRun across all VisualRows (zero allocations, Bidi-safe, ligature-safe). */
    private void drawVisualRowsLineSynced(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                          boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                          TextPaint paint, float alpha,
                                          float screenY, float areaHeight,
                                          float topFadePx, float bottomFadePx, int color) {
        drawVisualRowsLineSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                activeMix, paint, alpha, screenY, areaHeight, topFadePx, bottomFadePx, color);
    }

    private void drawVisualRowsLineSynced(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                          boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                          float weightProgress, TextPaint paint, float alpha,
                                          float screenY, float areaHeight,
                                          float topFadePx, float bottomFadePx, int color) {
        if (chars == null || vrows == null || vrows.length == 0 || alpha <= 0.004f) {
            return;
        }
        weightProgress = LyricsMath.clamp01(weightProgress);
        final float extraPx = complexOrRtl ? 0f : LyricsMath.INACTIVE_SPACING_RATIO * paint.getTextSize();
        final float effExtra = extraPx * (1f - LyricsMath.clamp01(activeMix));
        final boolean hasCustomWeight = fontMorph != null && fontMorph.hasCustomWeight(isBacking);
        final boolean hasWeightMorph = fontMorph != null && fontMorph.hasWeightMorph(isBacking);
        final boolean hasCustomFonts = customFonts != null || hasCustomWeight;
        final boolean anyVectorMorph = !complexOrRtl && fontMorph != null && fontMorph.isVectorOrWeightBridgeActive(isBacking);
        final boolean usePerGlyphSpacing = !complexOrRtl
                && (effExtra > 0.01f || anyVectorMorph || (hasWeightMorph && weightProgress < 0.995f));
        final Typeface baseFace = paint.getTypeface();
        Typeface currentFace = baseFace;
        paint.setFontFeatureSettings(complexOrRtl ? null : LyricsLayout.NO_LIGATURES);
        try {
            paint.setShader(null);
            paint.setAlpha(255);
            for (int r = 0; r < vrows.length; r++) {
                final LyricsModel.VisualRow vr = vrows[r];
                final int rStart = vr.charStart;
                final int rLen = vr.charEnd - rStart;
                if (rLen <= 0) {
                    continue;
                }
                final float vrFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                        ? LyricsMath.edgeFadeAlpha(screenY + (vr.topY + vr.bottomY) * 0.5f,
                                areaHeight, topFadePx, bottomFadePx)
                        : 1f;
                final float vrAlpha = alpha * vrFade;
                if (vrAlpha <= 0.004f) {
                    continue;
                }
                final int vrDrawColor = withAlpha(color, vrAlpha);
                paint.setColor(vrDrawColor);
                if (!complexOrRtl) {
                    if (usePerGlyphSpacing && vr.words != null) {
                        for (int wi = 0; wi < vr.words.length; wi++) {
                            final LyricsModel.WordNode w = vr.words[wi];
                            if (w.glyphs == null) {
                                continue;
                            }
                            for (int gi = 0; gi < w.glyphs.length; gi++) {
                                final LyricsModel.GlyphNode g = w.glyphs[gi];
                                if (g.charCount <= 0) {
                                    continue;
                                }
                                g.liftPx = 0f;
                                g.scale = 1f;
                                final float gx = vr.rowLeft + g.baseX
                                        + LyricsMath.glyphExtraSpacingOffset(
                                                g.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                                if (anyVectorMorph && !Character.isWhitespace(chars[g.charStart])
                                        && fontMorph.hasVectorMorph(g.scriptSlot, isBacking, baseFace)) {
                                    currentFace = drawVectorGlyphSolid(canvas, chars, g, gx, vr.baselineY,
                                            weightProgress, vrDrawColor, isBacking, paint, baseFace, currentFace);
                                } else {
                                    if (hasCustomFonts) {
                                        final Typeface tf = resolveMorphWeightFace(
                                                g.scriptSlot, isBacking, weightProgress, baseFace);
                                        if (tf != currentFace) {
                                            paint.setTypeface(tf);
                                            currentFace = tf;
                                        }
                                    }
                                    canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                            gx, vr.baselineY, false, paint);
                                }
                            }
                        }
                    } else if (vr.words != null) {
                        int batchStart = 0;
                        int batchEnd = 0;
                        float batchX = 0f;
                        Typeface batchFace = null;
                        byte batchScript = -1;
                        for (int wi = 0; wi < vr.words.length; wi++) {
                            final LyricsModel.WordNode w = vr.words[wi];
                            if (w.glyphs == null) {
                                continue;
                            }
                            for (int gi = 0; gi < w.glyphs.length; gi++) {
                                final LyricsModel.GlyphNode g = w.glyphs[gi];
                                if (g.charCount <= 0) {
                                    continue;
                                }
                                final Typeface tf = hasCustomFonts
                                        ? resolveMorphWeightFace(g.scriptSlot, isBacking, weightProgress, baseFace)
                                        : baseFace;
                                if (batchEnd > batchStart && batchEnd == g.charStart
                                        && batchFace == tf && batchScript == g.scriptSlot) {
                                    batchEnd = g.charStart + g.charCount;
                                } else {
                                    if (batchEnd > batchStart) {
                                        if (batchFace != currentFace) {
                                            paint.setTypeface(batchFace);
                                            currentFace = batchFace;
                                        }
                                        final int batchLen = batchEnd - batchStart;
                                        canvas.drawTextRun(chars, batchStart, batchLen,
                                                batchStart, batchLen, batchX, vr.baselineY, false, paint);
                                    }
                                    batchStart = g.charStart;
                                    batchEnd = g.charStart + g.charCount;
                                    batchX = vr.rowLeft + g.baseX;
                                    batchFace = tf;
                                    batchScript = g.scriptSlot;
                                }
                            }
                        }
                        if (batchEnd > batchStart) {
                            if (batchFace != currentFace) {
                                paint.setTypeface(batchFace);
                                currentFace = batchFace;
                            }
                            final int batchLen = batchEnd - batchStart;
                            canvas.drawTextRun(chars, batchStart, batchLen,
                                    batchStart, batchLen, batchX, vr.baselineY, false, paint);
                        }
                    } else {
                        if (hasCustomFonts) {
                            final Typeface tf = resolveMorphWeightFace(
                                    LyricsMath.SCRIPT_DEFAULT, isBacking, weightProgress, baseFace);
                            if (tf != currentFace) {
                                paint.setTypeface(tf);
                                currentFace = tf;
                            }
                        }
                        canvas.drawTextRun(chars, rStart, rLen, rStart, rLen,
                                vr.rowLeft, vr.baselineY, false, paint);
                    }
                } else if (vr.words != null) {
                    for (int wi = 0; wi < vr.words.length; wi++) {
                        final LyricsModel.WordNode w = vr.words[wi];
                        final int wLen = w.charEnd - w.charStart;
                        if (wLen <= 0) {
                            continue;
                        }
                        if (hasCustomFonts) {
                            final Typeface tf = resolveMorphWeightFace(
                                    w.scriptSlot, isBacking, weightProgress, baseFace);
                            if (tf != currentFace) {
                                paint.setTypeface(tf);
                                currentFace = tf;
                            }
                        }
                        canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                vr.rowLeft + w.left, vr.baselineY, w.rtl, paint);
                    }
                }
            }
        } finally {
            paint.setTypeface(baseFace);
            paint.setFontFeatureSettings(null);
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(color);
        }
    }

    /**
     * Clip-free single-pass word & glyph wave rendering:
     * - Per-glyph staggered wave lift & scale holding while line is active, smoothly lowering via activeMix
     * - Inactive extra letterSpacing closing smoothly to 0 as activeMix -> 1
     * - Long-syllable sustained hover + subtle scale/brightness emphasis
     * - Sweep shader aligned to rendered gx coordinates (zero color jump across unsung -> sweep -> sung)
     * - Complex/RTL rows drawn at WordNode level with full VisualRow shaping context (never splits ligatures)
     * Returns true if any visible glyph/word is currently mid-rise or mid-float.
     */
    /**
     * Hole-punched text shadow (VisualFeatures parity, PIT-10 compliant):
     * draws blurred black shadow (+1 dp, +2 dp) inside an isolated saveLayer and punches out the glyph
     * interior via DST_OUT so shadow never bleeds through semi-transparent text. Zero setShadowLayer.
     */
    private void drawRowShadow(Canvas canvas, LyricsModel.Row row, LyricsLayout layout,
                               boolean isActive, float rowAlpha, float blurLevel,
                               int innerWidth, float density) {
        if (shadowMaskFilter == null || row.visualRows == null || row.visualRows.length == 0 || rowAlpha <= 0.01f) {
            return;
        }
        final float depthCoupling = LyricsMath.clamp01(1f - Math.max(0f, blurLevel));
        final float shadowAlpha = (isActive ? 0.59f : 0.43f) * rowAlpha * depthCoupling;
        if (shadowAlpha <= 0.01f) {
            return;
        }
        final float pad = Math.max(4f * density, shadowMaskRadius * 2.2f);
        final float contentH = Math.max(row.mainHeight, row.visualRows[row.visualRows.length - 1].bottomY);
        shadowBounds.set(-pad, -pad, innerWidth + pad, contentH + pad);
        final int layer = canvas.saveLayer(shadowBounds, null);
        try {
            shadowPaint.setTypeface(layout.mainPaint.getTypeface());
            shadowPaint.setTextSize(layout.mainPaint.getTextSize());
            shadowPaint.setShader(null);
            shadowPaint.setAlpha(255);
            shadowPaint.setMaskFilter(shadowMaskFilter);
            canvas.save();
            canvas.translate(1f * density, 2f * density);
            drawVisualRowsLineSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                    row.align, row.activeMix, shadowPaint, shadowAlpha, 0f, 0f, 0f, 0f, 0xFF000000);
            canvas.restore();

            // Punch out glyph interiors so shadow only exists outside translucent glyphs
            shadowCutPaint.setTypeface(layout.mainPaint.getTypeface());
            shadowCutPaint.setTextSize(layout.mainPaint.getTextSize());
            shadowCutPaint.setShader(null);
            shadowCutPaint.setAlpha(255);
            shadowCutPaint.setColor(0xFF000000);
            drawVisualRowsLineSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, false,
                    row.align, row.activeMix, shadowCutPaint, 1f, 0f, 0f, 0f, 0f, 0xFF000000);
        } finally {
            shadowPaint.setMaskFilter(null);
            shadowPaint.setShader(null);
            shadowPaint.setAlpha(255);
            shadowCutPaint.setShader(null);
            shadowCutPaint.setAlpha(255);
            canvas.restoreToCount(layer);
        }
    }

    /**
     * Multi-line Classic Sweep (OnlySweep parity, P_BRIGHTNESS == 1) for line-synced rows
     * using pre-allocated sweepLtr/sweepRtl shaders without clipRect.
     */
    private void drawVisualRowsClassicLineSweep(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                                boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                                float revealFrac, float dimFrac, TextPaint paint, float rowAlpha,
                                                float unfilledAlpha, float featherPx,
                                                float screenY, float areaHeight, float topFadePx, float bottomFadePx,
                                                int color) {
        if (chars == null || vrows == null || vrows.length == 0 || rowAlpha <= 0.004f) {
            return;
        }
        float totalW = 0f;
        for (int r = 0; r < vrows.length; r++) {
            totalW += Math.max(1f, vrows[r].width);
        }
        if (totalW <= 1f) {
            drawVisualRowsLineSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                    paint, rowAlpha, screenY, areaHeight, topFadePx, bottomFadePx, color);
            return;
        }
        final boolean hasCustomWeight = fontMorph != null && fontMorph.hasCustomWeight(isBacking);
        final boolean hasCustomFonts = customFonts != null || hasCustomWeight;
        final Typeface baseFace = paint.getTypeface();
        paint.setFontFeatureSettings(complexOrRtl ? null : LyricsLayout.NO_LIGATURES);
        try {
            float cum = 0f;
            for (int r = 0; r < vrows.length; r++) {
                final LyricsModel.VisualRow vr = vrows[r];
                final int rStart = vr.charStart;
                final int rLen = vr.charEnd - rStart;
                final float spanW = Math.max(1f, vr.width);
                final float f0 = cum / totalW;
                final float f1 = (cum + spanW) / totalW;
                cum += spanW;
                if (rLen <= 0) continue;

                final float vrFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                        ? LyricsMath.edgeFadeAlpha(screenY + (vr.topY + vr.bottomY) * 0.5f,
                                areaHeight, topFadePx, bottomFadePx)
                        : 1f;
                final float vrAlpha = rowAlpha * vrFade;
                if (vrAlpha <= 0.004f) continue;

                final float localReveal = LyricsMath.clamp01((revealFrac - f0) / Math.max(1e-4f, f1 - f0));
                final float localDim = LyricsMath.clamp01((dimFrac - f0) / Math.max(1e-4f, f1 - f0));
                final int litColor = withAlpha(color, vrAlpha);
                final int unlitColor = withAlpha(color, vrAlpha * unfilledAlpha);
                final int alphaByte = Math.round(255f * LyricsConfig.clamp(vrAlpha, 0f, 1f));
                final boolean rtl = vr.words != null && vr.words.length > 0 && vr.words[0].rtl;

                if (localReveal <= 0.001f || localDim >= 0.999f) {
                    paint.setShader(null);
                    paint.setAlpha(255);
                    paint.setColor(unlitColor);
                    drawClassicSweepRowRuns(canvas, chars, vr, complexOrRtl, isBacking, activeMix,
                            hasCustomFonts, baseFace, rtl, paint);
                } else if (localReveal >= 0.999f && localDim <= 0.001f) {
                    paint.setShader(null);
                    paint.setAlpha(255);
                    paint.setColor(litColor);
                    drawClassicSweepRowRuns(canvas, chars, vr, complexOrRtl, isBacking, activeMix,
                            hasCustomFonts, baseFace, rtl, paint);
                } else if (localDim > 0.001f && localReveal >= 0.999f && sweepRtl != null && sweepLtr != null) {
                    // Trailing dim-out edge moving forward across revealed line
                    final LinearGradient dimGrad = rtl ? sweepLtr : sweepRtl;
                    final float edge = LyricsMath.computeSweepEdge(vr.rowLeft, spanW, localDim, featherPx, rtl);
                    sweepMatrix.setScale(featherPx, 1f);
                    sweepMatrix.postTranslate(edge, 0f);
                    dimGrad.setLocalMatrix(sweepMatrix);
                    paint.setAlpha(255);
                    paint.setShader(dimGrad);
                    if (alphaByte < 255) paint.setAlpha(alphaByte);
                    drawClassicSweepRowRuns(canvas, chars, vr, complexOrRtl, isBacking, activeMix,
                            hasCustomFonts, baseFace, rtl, paint);
                    paint.setShader(null);
                    paint.setAlpha(255);
                } else {
                    final LinearGradient grad = rtl ? sweepRtl : sweepLtr;
                    if (grad != null) {
                        final float edge = LyricsMath.computeSweepEdge(vr.rowLeft, spanW, localReveal, featherPx, rtl);
                        sweepMatrix.setScale(featherPx, 1f);
                        sweepMatrix.postTranslate(edge, 0f);
                        grad.setLocalMatrix(sweepMatrix);
                        paint.setAlpha(255);
                        paint.setShader(grad);
                        if (alphaByte < 255) paint.setAlpha(alphaByte);
                        drawClassicSweepRowRuns(canvas, chars, vr, complexOrRtl, isBacking, activeMix,
                                hasCustomFonts, baseFace, rtl, paint);
                        paint.setShader(null);
                        paint.setAlpha(255);
                    } else {
                        paint.setShader(null);
                        paint.setAlpha(255);
                        paint.setColor(litColor);
                        drawClassicSweepRowRuns(canvas, chars, vr, complexOrRtl, isBacking, activeMix,
                                hasCustomFonts, baseFace, rtl, paint);
                    }
                }
            }
        } finally {
            paint.setTypeface(baseFace);
            paint.setFontFeatureSettings(null);
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(color);
        }
    }

    private void drawClassicSweepRowRuns(Canvas canvas, char[] chars, LyricsModel.VisualRow vr,
                                         boolean complexOrRtl, boolean isBacking, float activeMix,
                                         boolean hasCustomFonts, Typeface baseFace, boolean rtl, TextPaint paint) {
        final int rStart = vr.charStart;
        final int rLen = vr.charEnd - rStart;
        if (rLen <= 0) return;
        if (!hasCustomFonts || vr.words == null) {
            if (paint.getTypeface() != baseFace) paint.setTypeface(baseFace);
            canvas.drawTextRun(chars, rStart, rLen, rStart, rLen, vr.rowLeft, vr.baselineY, rtl, paint);
            return;
        }
        Typeface currentFace = paint.getTypeface();
        if (complexOrRtl) {
            for (int wi = 0; wi < vr.words.length; wi++) {
                final LyricsModel.WordNode w = vr.words[wi];
                final int wLen = w.charEnd - w.charStart;
                if (wLen <= 0) continue;
                final Typeface tf = resolveMorphWeightFace(w.scriptSlot, isBacking, activeMix, baseFace);
                if (tf != currentFace) {
                    paint.setTypeface(tf);
                    currentFace = tf;
                }
                canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen, vr.rowLeft + w.left, vr.baselineY, w.rtl, paint);
            }
            return;
        }
        int batchStart = 0;
        int batchEnd = 0;
        float batchX = 0f;
        Typeface batchFace = null;
        byte batchScript = -1;
        for (int wi = 0; wi < vr.words.length; wi++) {
            final LyricsModel.WordNode w = vr.words[wi];
            if (w.glyphs == null) continue;
            for (int gi = 0; gi < w.glyphs.length; gi++) {
                final LyricsModel.GlyphNode g = w.glyphs[gi];
                if (g.charCount <= 0) continue;
                final Typeface tf = resolveMorphWeightFace(g.scriptSlot, isBacking, activeMix, baseFace);
                if (batchEnd > batchStart && batchEnd == g.charStart && batchFace == tf && batchScript == g.scriptSlot) {
                    batchEnd = g.charStart + g.charCount;
                } else {
                    if (batchEnd > batchStart) {
                        if (batchFace != currentFace) {
                            paint.setTypeface(batchFace);
                            currentFace = batchFace;
                        }
                        final int batchLen = batchEnd - batchStart;
                        canvas.drawTextRun(chars, batchStart, batchLen, batchStart, batchLen, batchX, vr.baselineY, false, paint);
                    }
                    batchStart = g.charStart;
                    batchEnd = g.charStart + g.charCount;
                    batchX = vr.rowLeft + g.baseX;
                    batchFace = tf;
                    batchScript = g.scriptSlot;
                }
            }
        }
        if (batchEnd > batchStart) {
            if (batchFace != currentFace) {
                paint.setTypeface(batchFace);
            }
            final int batchLen = batchEnd - batchStart;
            canvas.drawTextRun(chars, batchStart, batchLen, batchStart, batchLen, batchX, vr.baselineY, false, paint);
        }
    }

    private boolean drawVisualRowsWordSynced(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                             boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                             double vocalEndSec, TextPaint paint,
                                             float rowAlpha, float unfilledAlpha, float featherPx,
                                             double p, float screenY, float areaHeight,
                                             float topFadePx, float bottomFadePx,
                                             float density, int color) {
        return drawVisualRowsWordSynced(canvas, chars, vrows, complexOrRtl, isBacking, align, activeMix,
                0.0, vocalEndSec, paint, rowAlpha, unfilledAlpha, featherPx, p,
                screenY, areaHeight, topFadePx, bottomFadePx, density, color);
    }

    private boolean drawVisualRowsWordSynced(Canvas canvas, char[] chars, LyricsModel.VisualRow[] vrows,
                                             boolean complexOrRtl, boolean isBacking, int align, float activeMix,
                                             double rowStartSec, double vocalEndSec, TextPaint paint,
                                             float rowAlpha, float unfilledAlpha, float featherPx,
                                             double p, float screenY, float areaHeight,
                                             float topFadePx, float bottomFadePx,
                                             float density, int color) {
        if (chars == null || vrows == null || vrows.length == 0 || rowAlpha <= 0.004f) {
            return false;
        }
        final boolean charRampOn = LyricsConfig.charRamp();
        final float charRampPct = LyricsConfig.charRampPct();
        final boolean classicSweep = LyricsConfig.brightnessMode() == 1;
        final int sweepWordCurve = classicSweep ? LyricsConfig.sweepWordCurve() : 1;
        final int sweepLineCurve = classicSweep ? LyricsConfig.sweepCurve() : 0;
        final boolean trailingDimOn = classicSweep && LyricsConfig.sweepReverse()
                && LyricsConfig.sweepOutPct() > 0.5f && vocalEndSec > rowStartSec + 0.15;
        final double dimStartSec = trailingDimOn
                ? rowStartSec + (vocalEndSec - rowStartSec) * (LyricsConfig.sweepOutPct() / 100.0)
                : Double.POSITIVE_INFINITY;
        final double dimCursorSec = trailingDimOn && p > dimStartSec
                ? rowStartSec + (vocalEndSec - rowStartSec)
                        * LyricsMath.clamp01((float) ((p - dimStartSec) / Math.max(0.10, vocalEndSec - dimStartSec)))
                : -1.0;
        final float textSize = paint.getTextSize();
        final float extraPx = complexOrRtl ? 0f : LyricsMath.INACTIVE_SPACING_RATIO * textSize;
        final float sizeScale = LyricsConfig.clamp(textSize / Math.max(1f, 22f * density), 0.70f, 1.35f);
        final float baseLiftPx = LyricsConfig.clamp(BASE_LIFT_DP * density * sizeScale, 1.4f * density, 3.4f * density);
        final float longExtraLiftPx = LyricsConfig.clamp(LONG_EXTRA_LIFT_DP * density * sizeScale, 0.6f * density, 1.4f * density);
        final float effExtra = extraPx * (1f - LyricsMath.clamp01(activeMix));
        final boolean noTrackOffset = Math.abs(effExtra) < 1e-4f;
        final boolean hasCustomWeight = fontMorph != null && fontMorph.hasCustomWeight(isBacking);
        final boolean hasWeightMorph = fontMorph != null && fontMorph.hasWeightMorph(isBacking);
        final boolean hasCustomFonts = customFonts != null || hasCustomWeight;
        final boolean anyVectorMorph = !complexOrRtl && fontMorph != null && fontMorph.isVectorOrWeightBridgeActive(isBacking);
        final Typeface baseFace = paint.getTypeface();
        Typeface currentFace = baseFace;
        boolean anyAnimating = false;

        paint.setFontFeatureSettings(complexOrRtl ? null : LyricsLayout.NO_LIGATURES);
        try {
            boolean lastTimedSung = p >= vocalEndSec;
            float lastWordRise = p >= vocalEndSec ? 1f : 0f;
            float lastWordLongF = 0f;

            for (int r = 0; r < vrows.length; r++) {
                final LyricsModel.VisualRow vr = vrows[r];
                final int rStart = vr.charStart;
                final int rLen = vr.charEnd - rStart;
                if (rLen <= 0 || vr.words == null) {
                    continue;
                }
                final float vrFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                        ? LyricsMath.edgeFadeAlpha(screenY + (vr.topY + vr.bottomY) * 0.5f,
                                areaHeight, topFadePx, bottomFadePx)
                        : 1f;
                final float vrRowAlpha = rowAlpha * vrFade;
                if (vrRowAlpha <= 0.004f) {
                    continue;
                }
                final int litColor = withAlpha(color, vrRowAlpha);
                final int unlitColor = withAlpha(color, vrRowAlpha * unfilledAlpha);
                final int alphaByte = Math.round(255f * LyricsConfig.clamp(vrRowAlpha, 0f, 1f));

                if (complexOrRtl) {
                    // WordNode-level rendering preserving cursive Arabic/Indic shaping context
                    for (int wi = 0; wi < vr.words.length; wi++) {
                        final LyricsModel.WordNode w = vr.words[wi];
                        final int wLen = w.charEnd - w.charStart;
                        if (wLen <= 0) {
                            continue;
                        }
                        final float wx = vr.rowLeft + w.left;
                        final float wRise;
                        final float wLongF;
                        if (w.timed) {
                            wRise = p > vocalEndSec ? 1f
                                    : LyricsMath.glyphWaveProgress(p, w.startSec, w.endSec, 0, 1);
                            wLongF = LyricsMath.longSyllableFloat(p, w.startSec, w.endSec, w.isLong, activeMix);
                            if ((wRise > 0.001f && wRise < 0.999f)
                                    || (p > w.startSec && p < w.endSec)) {
                                anyAnimating = true;
                            }
                            lastWordRise = wRise;
                            lastWordLongF = wLongF;
                        } else {
                            wRise = lastWordRise;
                            wLongF = Character.isWhitespace(chars[w.charStart]) ? 0f : lastWordLongF;
                        }

                        final float hold = LyricsMath.glyphHoldFactor(wRise, activeMix);
                        if (hasCustomFonts) {
                            final Typeface tf = resolveMorphWeightFace(w.scriptSlot, isBacking, hold, baseFace);
                            if (tf != currentFace) {
                                paint.setTypeface(tf);
                                currentFace = tf;
                            }
                        }
                        final float lift = LyricsMath.glyphLiftPx(hold, wLongF, baseLiftPx, longExtraLiftPx);
                        final float wScale = LyricsMath.glyphScale(hold, wLongF, BASE_SCALE_BOOST, LONG_EXTRA_SCALE_BOOST);
                        final boolean transformed = !Character.isWhitespace(chars[w.charStart])
                                && (lift > 0.05f || Math.abs(wScale - 1f) > 0.0005f);
                        if (transformed) {
                            canvas.save();
                            canvas.translate(0f, -lift);
                            canvas.scale(wScale, wScale, wx + w.width * 0.5f, vr.baselineY);
                        }

                        final int wordLitColor = emphasizeLongColor(litColor, wLongF);
                        if (!w.timed) {
                            paint.setShader(null);
                            paint.setAlpha(255);
                            paint.setColor(lastTimedSung ? wordLitColor : unlitColor);
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx, vr.baselineY, w.rtl, paint);
                        } else if (p >= w.endSec) {
                            lastTimedSung = true;
                            paint.setShader(null);
                            paint.setAlpha(255);
                            paint.setColor(wordLitColor);
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx, vr.baselineY, w.rtl, paint);
                        } else if (p <= w.startSec) {
                            lastTimedSung = false;
                            paint.setShader(null);
                            paint.setAlpha(255);
                            paint.setColor(unlitColor);
                            canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                    wx, vr.baselineY, w.rtl, paint);
                        } else {
                            lastTimedSung = false;
                            final float segU = segmentProgress(w, p);
                            final LinearGradient grad = w.rtl ? sweepRtl : sweepLtr;
                            if (grad != null) {
                                final float edgeStart = LyricsMath.computeSweepEdge(
                                        wx, Math.max(1f, w.width), segU, featherPx, w.rtl);
                                final float pivot = wx + w.width * 0.5f;
                                final float shaderScale = transformed ? wScale : 1f;
                                sweepMatrix.setScale(featherPx / shaderScale, 1f);
                                sweepMatrix.postTranslate(pivot + (edgeStart - pivot) / shaderScale, 0f);
                                grad.setLocalMatrix(sweepMatrix);
                                paint.setAlpha(255);
                                paint.setShader(grad);
                                if (alphaByte < 255) {
                                    paint.setAlpha(alphaByte);
                                }
                                canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                        wx, vr.baselineY, w.rtl, paint);
                                paint.setShader(null);
                                paint.setAlpha(255);
                            } else {
                                paint.setShader(null);
                                paint.setAlpha(255);
                                paint.setColor(wordLitColor);
                                canvas.drawTextRun(chars, w.charStart, wLen, rStart, rLen,
                                        wx, vr.baselineY, w.rtl, paint);
                            }
                        }

                        if (transformed) {
                            canvas.restore();
                        }
                    }
                    continue;
                }

                // Standard LTR path: per-glyph wave with hold, extraLetterSpacing compensation & long float
                int batchState = 0; // 0 none, 1 lit, 2 unlit
                int batchStart = 0;
                int batchEnd = 0;
                float batchX = 0f;
                Typeface batchFace = null;
                byte batchScript = -1;

                for (int wi = 0; wi < vr.words.length; wi++) {
                    final LyricsModel.WordNode w = vr.words[wi];
                    if (w.glyphs == null || w.glyphs.length == 0) {
                        continue;
                    }

                    final int wordMode; // 1 = all lit, 2 = all unlit, 3 = sweeping
                    if (!w.timed) {
                        wordMode = lastTimedSung ? 1 : 2;
                    } else if (trailingDimOn && dimCursorSec >= w.endSec) {
                        lastTimedSung = false;
                        wordMode = 2;
                    } else if (p >= w.endSec) {
                        lastTimedSung = true;
                        wordMode = 1;
                    } else if (p <= w.startSec) {
                        lastTimedSung = false;
                        wordMode = 2;
                    } else {
                        lastTimedSung = false;
                        wordMode = 3;
                        anyAnimating = true;
                    }

                    final double segStartSec;
                    final double segEndSec;
                    if (w.timed && w.totalWidth > w.width + 0.5f) {
                        final double wDur = Math.max(0.0, w.endSec - w.startSec);
                        segStartSec = w.startSec + wDur * (w.segOffset / w.totalWidth);
                        segEndSec = w.startSec + wDur * ((w.segOffset + w.width) / w.totalWidth);
                    } else {
                        segStartSec = w.startSec;
                        segEndSec = w.endSec;
                    }

                    final float wordLongF = w.timed
                            ? LyricsMath.longSyllableFloat(p, w.startSec, w.endSec, w.isLong, activeMix)
                            : 0f;
                    if (w.timed && w.isLong && p > w.startSec && p < w.endSec) {
                        anyAnimating = true;
                    }

                    float edgeStart = 0f;
                    float edgeEnd = 0f;
                    if (wordMode == 3) {
                        final LyricsModel.GlyphNode gFirst = w.glyphs[0];
                        final LyricsModel.GlyphNode gLast = w.glyphs[w.glyphs.length - 1];
                        final float wRenderLeft = vr.rowLeft + gFirst.baseX
                                + LyricsMath.glyphExtraSpacingOffset(
                                        gFirst.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        final float wRenderRight = vr.rowLeft + gLast.baseX + gLast.advance
                                + LyricsMath.glyphExtraSpacingOffset(
                                        gLast.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        float segU = segmentProgress(w, p);
                        if (classicSweep) {
                            final boolean pauseAfter = wi + 1 >= vr.words.length
                                    || (vr.words[wi + 1].timed && vr.words[wi + 1].startSec - w.endSec > 0.35);
                            segU = LyricsMath.sweepWordEase(segU, sweepWordCurve, pauseAfter, sweepLineCurve);
                        }
                        edgeStart = LyricsMath.computeSweepEdge(
                                wRenderLeft, Math.max(1f, wRenderRight - wRenderLeft), segU, featherPx, false);
                        edgeEnd = edgeStart + featherPx;
                    }

                    final int gCount = w.glyphs.length;
                    float lastGlyphRiseInWord = lastWordRise;
                    for (int gi = 0; gi < gCount; gi++) {
                        final LyricsModel.GlyphNode g = w.glyphs[gi];
                        if (g.charCount <= 0) {
                            continue;
                        }
                        final float gx = vr.rowLeft + g.baseX
                                + LyricsMath.glyphExtraSpacingOffset(
                                        g.rowGlyphIdx, vr.glyphCount, align, extraPx, activeMix);
                        final boolean isSpace = Character.isWhitespace(chars[g.charStart]);

                        final float gRise;
                        if (w.timed) {
                            gRise = p > vocalEndSec ? 1f
                                    : LyricsMath.glyphWaveProgress(p, segStartSec, segEndSec, gi, gCount,
                                            charRampOn, charRampPct);
                            if (gRise > 0.001f && gRise < 0.999f) {
                                anyAnimating = true;
                            }
                            lastGlyphRiseInWord = gRise;
                        } else {
                            gRise = lastWordRise;
                        }

                        final float longF = w.timed ? wordLongF : (isSpace ? 0f : lastWordLongF);
                        final float hold = LyricsMath.glyphHoldFactor(gRise, activeMix);
                        final float lift = LyricsMath.glyphLiftPx(hold, longF, baseLiftPx, longExtraLiftPx);
                        final float gScale = LyricsMath.glyphScale(hold, longF, BASE_SCALE_BOOST, LONG_EXTRA_SCALE_BOOST);
                        g.liftPx = lift;
                        g.scale = gScale;

                        final boolean transformed = !isSpace
                                && (lift > 0.05f || Math.abs(gScale - 1f) > 0.0005f);

                        final int glyphMode; // 1 = lit, 2 = unlit, 3 = straddling sweep
                        if (wordMode != 3) {
                            glyphMode = wordMode;
                        } else if (gx + g.advance * 0.5f + g.advance * 0.5f * (transformed ? gScale : 1f) <= edgeStart) {
                            glyphMode = 1;
                        } else if (gx + g.advance * 0.5f - g.advance * 0.5f * (transformed ? gScale : 1f) >= edgeEnd) {
                            glyphMode = 2;
                        } else {
                            glyphMode = 3;
                        }

                        final boolean isVecMorph = anyVectorMorph && !isSpace
                                && fontMorph.hasVectorMorph(g.scriptSlot, isBacking, baseFace);
                        final Typeface tf = isVecMorph
                                ? baseFace
                                : (hasCustomFonts
                                        ? resolveMorphWeightFace(g.scriptSlot, isBacking, hold, baseFace)
                                        : baseFace);

                        if (!isVecMorph && !transformed && noTrackOffset && glyphMode != 3 && longF <= 0.01f
                                && (!hasWeightMorph || hold >= 0.998f)) {
                            if (batchState == glyphMode && batchEnd == g.charStart
                                    && batchFace == tf && batchScript == g.scriptSlot) {
                                batchEnd = g.charStart + g.charCount;
                            } else {
                                if (batchState != 0 && batchEnd > batchStart) {
                                    if (batchFace != currentFace) {
                                        paint.setTypeface(batchFace);
                                        currentFace = batchFace;
                                    }
                                    flushGlyphBatch(canvas, chars, batchStart, batchEnd,
                                            batchStart, batchEnd - batchStart,
                                            batchX, vr.baselineY, batchState == 1 ? litColor : unlitColor, paint);
                                }
                                batchState = glyphMode;
                                batchStart = g.charStart;
                                batchEnd = g.charStart + g.charCount;
                                batchX = gx;
                                batchFace = tf;
                                batchScript = g.scriptSlot;
                            }
                            continue;
                        }

                        if (batchState != 0 && batchEnd > batchStart) {
                            if (batchFace != currentFace) {
                                paint.setTypeface(batchFace);
                                currentFace = batchFace;
                            }
                            flushGlyphBatch(canvas, chars, batchStart, batchEnd,
                                    batchStart, batchEnd - batchStart,
                                    batchX, vr.baselineY, batchState == 1 ? litColor : unlitColor, paint);
                            batchState = 0;
                        }

                        if (transformed) {
                            canvas.save();
                            canvas.translate(0f, -lift);
                            canvas.scale(gScale, gScale, gx + g.advance * 0.5f, vr.baselineY);
                        }

                        if (isVecMorph) {
                            if (glyphMode == 3 && sweepLtr != null) {
                                final float pivot = gx + g.advance * 0.5f;
                                final float shaderScale = transformed ? gScale : 1f;
                                sweepMatrix.setScale(featherPx / shaderScale, 1f);
                                sweepMatrix.postTranslate(pivot + (edgeStart - pivot) / shaderScale, 0f);
                                sweepLtr.setLocalMatrix(sweepMatrix);
                                currentFace = drawVectorGlyphSweep(canvas, chars, g, gx, vr.baselineY,
                                        hold, alphaByte, isBacking, paint, baseFace, currentFace);
                            } else {
                                currentFace = drawVectorGlyphSolid(canvas, chars, g, gx, vr.baselineY,
                                        hold, glyphMode == 2 ? unlitColor : emphasizeLongColor(litColor, longF),
                                        isBacking, paint, baseFace, currentFace);
                            }
                        } else {
                            if (tf != currentFace) {
                                paint.setTypeface(tf);
                                currentFace = tf;
                            }
                            if (glyphMode == 3 && sweepLtr != null) {
                                final float pivot = gx + g.advance * 0.5f;
                                final float shaderScale = transformed ? gScale : 1f;
                                sweepMatrix.setScale(featherPx / shaderScale, 1f);
                                sweepMatrix.postTranslate(pivot + (edgeStart - pivot) / shaderScale, 0f);
                                sweepLtr.setLocalMatrix(sweepMatrix);
                                paint.setAlpha(255);
                                paint.setShader(sweepLtr);
                                if (alphaByte < 255) {
                                    paint.setAlpha(alphaByte);
                                }
                                canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                        gx, vr.baselineY, false, paint);
                                paint.setShader(null);
                                paint.setAlpha(255);
                            } else {
                                paint.setShader(null);
                                paint.setAlpha(255);
                                paint.setColor(glyphMode == 2 ? unlitColor : emphasizeLongColor(litColor, longF));
                                canvas.drawTextRun(chars, g.charStart, g.charCount, g.charStart, g.charCount,
                                        gx, vr.baselineY, false, paint);
                            }
                        }

                        if (transformed) {
                            canvas.restore();
                        }
                    }

                    if (w.timed) {
                        lastWordRise = lastGlyphRiseInWord;
                        lastWordLongF = wordLongF;
                    }
                }

                if (batchState != 0 && batchEnd > batchStart) {
                    if (batchFace != currentFace) {
                        paint.setTypeface(batchFace);
                        currentFace = batchFace;
                    }
                    flushGlyphBatch(canvas, chars, batchStart, batchEnd,
                            batchStart, batchEnd - batchStart,
                            batchX, vr.baselineY, batchState == 1 ? litColor : unlitColor, paint);
                }
            }
        } finally {
            paint.setTypeface(baseFace);
            paint.setFontFeatureSettings(null);
            paint.setShader(null);
            paint.setAlpha(255);
            paint.setColor(color);
        }
        return anyAnimating;
    }

    private static void flushGlyphBatch(Canvas canvas, char[] chars, int start, int end,
                                        int ctxStart, int ctxLen, float x, float baseY,
                                        int drawColor, TextPaint paint) {
        paint.setShader(null);
        paint.setAlpha(255);
        paint.setColor(drawColor);
        canvas.drawTextRun(chars, start, end - start, ctxStart, ctxLen, x, baseY, false, paint);
    }

    private boolean drawStandaloneBackingRow(Canvas canvas, LyricsModel.Row row, LyricsLayout layout,
                                             float screenY, float alpha, float heightFactor,
                                             float backingAlpha, float unfilledAlpha, boolean wordSync,
                                             boolean glowEnabled, float configGlow, boolean hardware,
                                             float featherPx, double p, int innerWidth,
                                             float areaHeight, float topFadePx, float bottomFadePx,
                                             float density, int color) {
        final float visAlpha = alpha * LyricsMath.smoothstep(heightFactor) * backingAlpha;
        if (visAlpha <= 0.004f) {
            return false;
        }
        boolean anyAnimating = false;
        final float bgScale = (0.90f + 0.10f * heightFactor) * row.scale;
        canvas.save();
        canvas.translate(row.x, screenY);
        canvas.scale(bgScale, bgScale, row.pivotX, row.effHeight * 0.5f);
        if (row.bgVisualRows != null && row.bgVisualRows.length > 0) {
            if (wordSync && row.bgStart != null) {
                if (glowEnabled && row.activeMix > 0.005f) {
                    drawWordSyncedGlow(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                            row.align, row.activeMix, row.bgEndSec, layout.backingPaint,
                            visAlpha, configGlow, hardware, featherPx * 0.85f, p, innerWidth,
                            screenY, areaHeight, topFadePx, bottomFadePx, density, color);
                }
                anyAnimating |= drawVisualRowsWordSynced(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                        row.align, row.activeMix, row.bgEndSec, layout.backingPaint,
                        visAlpha, unfilledAlpha, featherPx * 0.85f, p,
                        screenY, areaHeight, topFadePx, bottomFadePx, density, color);
            } else {
                drawVisualRowsLineSynced(canvas, row.bgChars, row.bgVisualRows, row.bgComplexOrRtl, true,
                        row.align, row.activeMix, layout.backingPaint, visAlpha,
                        screenY, areaHeight, topFadePx, bottomFadePx, color);
            }
        } else if (row.visualRows != null && row.visualRows.length > 0) {
            if (wordSync && row.wordStart != null) {
                if (glowEnabled && row.activeMix > 0.005f) {
                    drawWordSyncedGlow(canvas, row.chars, row.visualRows, row.isComplexOrRtl, true,
                            row.align, row.activeMix, row.vocalEnd, layout.backingPaint,
                            visAlpha, configGlow, hardware, featherPx * 0.85f, p, innerWidth,
                            screenY, areaHeight, topFadePx, bottomFadePx, density, color);
                }
                anyAnimating |= drawVisualRowsWordSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, true,
                        row.align, row.activeMix, row.vocalEnd, layout.backingPaint,
                        visAlpha, unfilledAlpha, featherPx * 0.85f, p,
                        screenY, areaHeight, topFadePx, bottomFadePx, density, color);
            } else {
                drawVisualRowsLineSynced(canvas, row.chars, row.visualRows, row.isComplexOrRtl, true,
                        row.align, row.activeMix, layout.backingPaint, visAlpha,
                        screenY, areaHeight, topFadePx, bottomFadePx, color);
            }
        }
        if (row.subLayout != null) {
            final float subTop = row.mainHeight > 0f ? row.mainHeight : row.bgFullHeight;
            final float subEdge = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                    ? LyricsMath.edgeFadeAlpha(screenY + subTop + row.subLayout.getHeight() * 0.5f,
                            areaHeight, topFadePx, bottomFadePx)
                    : 1f;
            drawSubLayout(canvas, row.subLayout, subTop, visAlpha * subEdge, color);
        }
        canvas.restore();
        return anyAnimating;
    }

    private static void drawPlainRow(Canvas canvas, LyricsModel.Row row, float screenY, float alpha, int color,
                                     float wheelScaleX, float wheelScaleY, float wheelTy) {
        if (row.plainLayout == null || alpha <= 0.004f) {
            return;
        }
        final TextPaint tp = row.plainLayout.getPaint();
        canvas.save();
        canvas.translate(row.x, screenY + wheelTy);
        final float baseScale = row.isBg ? (0.90f + 0.10f * row.heightSpring.getValue()) * row.scale : row.scale;
        final float sx = baseScale * wheelScaleX;
        final float sy = baseScale * wheelScaleY;
        final float pivot = row.isBg ? row.effHeight * 0.5f : row.pivotY;
        if (Math.abs(sx - 1f) > 0.0005f || Math.abs(sy - 1f) > 0.0005f) {
            canvas.scale(sx, sy, row.pivotX, pivot);
        }
        try {
            tp.setShader(null);
            tp.setAlpha(255);
            tp.setColor(withAlpha(color, alpha));
            row.plainLayout.draw(canvas);
        } finally {
            tp.setShader(null);
            tp.setAlpha(255);
            tp.setColor(color);
        }
        canvas.restore();
    }

    private static void drawSubLayout(Canvas canvas, StaticLayout subLayout, float yOff, float alpha, int color) {
        final TextPaint sp = subLayout.getPaint();
        canvas.save();
        canvas.translate(0f, yOff);
        try {
            sp.setShader(null);
            sp.setAlpha(255);
            sp.setColor(withAlpha(color, alpha * 0.72f));
            subLayout.draw(canvas);
        } finally {
            sp.setShader(null);
            sp.setAlpha(255);
            sp.setColor(color);
        }
        canvas.restore();
    }

    private void drawDivider(Canvas canvas, LyricsModel.Row row, float screenY, float alpha,
                             int width, int pad, float density, int color) {
        if (row.plainLayout == null || alpha <= 0.004f) {
            return;
        }
        final float cy = screenY + row.effHeight * 0.5f;
        final float textW = row.plainLayout.getWidth();
        final float textL = (width - textW) * 0.5f;
        final float textTop = cy - row.plainLayout.getHeight() * 0.5f;
        final float gap = 12f * density;
        final float ruleH = Math.max(1f, density);

        rulePaint.setColor(withAlpha(color, alpha * 0.45f));
        if (textL - gap > pad) {
            canvas.drawRect(pad, cy - ruleH * 0.5f, textL - gap, cy + ruleH * 0.5f, rulePaint);
        }
        if (textL + textW + gap < width - pad) {
            canvas.drawRect(textL + textW + gap, cy - ruleH * 0.5f, width - pad, cy + ruleH * 0.5f, rulePaint);
        }

        final TextPaint dp = row.plainLayout.getPaint();
        canvas.save();
        canvas.translate(textL, textTop);
        try {
            dp.setShader(null);
            dp.setAlpha(255);
            dp.setColor(withAlpha(color, alpha));
            row.plainLayout.draw(canvas);
        } finally {
            dp.setShader(null);
            dp.setAlpha(255);
            dp.setColor(color);
        }
        canvas.restore();
    }

    /**
     * Dynamic-height 3-dot instrumental pause indicator with sequential wave across [start, end]
     * and gentle exit contraction near end. Returns true while visible and animating.
     */
    private boolean drawPauseDots(Canvas canvas, LyricsModel.Row row, float screenY, float alpha,
                                  float heightFactor, double p, long now, int innerWidth,
                                  float density, int color, int pauseBlurStep) {
        final double dur = row.end - row.start;
        if (dur < 1.2 || heightFactor <= 0.01f) {
            return false;
        }
        final double litDur = LyricsConfig.pauseLitMs() > 0f
                ? LyricsConfig.pauseLitMs() / 1000.0
                : Math.min(0.65, dur * 0.18);
        final double dimDur = LyricsConfig.pauseDimMs() > 0f
                ? LyricsConfig.pauseDimMs() / 1000.0
                : Math.min(0.65, dur * 0.18);

        float env = LyricsMath.smoothstep(heightFactor);
        if (p >= row.start && p < row.start + litDur && litDur > 1e-4) {
            env *= pauseCurve((float) ((p - row.start) / litDur), LyricsConfig.pauseLitCurve());
        }
        if (p > row.end - dimDur && p <= row.end && dimDur > 1e-4) {
            env *= 1f - pauseCurve((float) ((p - (row.end - dimDur)) / dimDur), LyricsConfig.pauseDimCurve());
        }
        env = LyricsMath.clamp01(env);
        if (env <= 0.005f) {
            return p >= row.start - 0.15 && p <= row.end;
        }

        final float progress = LyricsMath.clamp01((float) ((p - row.start) / dur));
        final double exitWindow = Math.min(0.45, dur * 0.15);
        final float exitFrac = (p > row.end - exitWindow && exitWindow > 1e-4)
                ? LyricsMath.smoothstep((float) ((p - (row.end - exitWindow)) / exitWindow))
                : 0f;
        final float exitScale = 1f - 0.18f * exitFrac;
        final float hScale = (0.75f + 0.25f * heightFactor) * exitScale;

        final float baseRadius = 4.2f * density;
        final float spacing = 16f * density * (1f - 0.12f * exitFrac);
        final float totalW = spacing * 2f;
        final float localStartX;
        if (row.align == LyricsMath.ALIGN_CENTER) {
            localStartX = innerWidth * 0.5f - totalW * 0.5f;
        } else if (row.align == LyricsMath.ALIGN_RIGHT) {
            localStartX = innerWidth - totalW - baseRadius;
        } else {
            localStartX = baseRadius;
        }
        final float cy = screenY + (row.mainHeight * heightFactor) * 0.5f;
        final double phase = (now / 1000.0) * 3.1;
        final BlurMaskFilter blurFilter = (pauseBlurStep > 0 && pauseBlurStep < dotBlurFilters.length)
                ? dotBlurFilters[pauseBlurStep] : null;
        dotPaint.setMaskFilter(blurFilter);
        try {
            for (int k = 0; k < 3; k++) {
                final float dotFill = LyricsMath.clamp01((progress - k / 3f) * 3f);
                final float breathe = (float) Math.sin(phase - k * 0.78);
                final float dotScale = (0.84f + 0.24f * dotFill + 0.08f * breathe) * hScale * row.scale;
                final float liftY = -1.6f * density * breathe * env;
                final float dotAlpha = (0.26f + 0.74f * LyricsMath.smoothstep(dotFill)) * env * alpha;

                dotPaint.setColor(withAlpha(color, dotAlpha));
                canvas.drawCircle(row.x + localStartX + k * spacing, cy + liftY,
                        Math.max(0.5f, baseRadius * dotScale), dotPaint);
            }
        } finally {
            dotPaint.setMaskFilter(null);
        }
        return true;
    }

    private boolean drawCredit(Canvas canvas, LyricsModel model, LyricsLayout layout,
                               StaticLayout creditLayout, int end, boolean isOwn,
                               float areaHeight, float topFadePx, float bottomFadePx, float trackFade,
                               int pad, float density, int color, long now) {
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
                final float left = 1f - LyricsMath.smoothstep(elapsed);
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

        final float edgeFade = (topFadePx > 0.5f || bottomFadePx > 0.5f)
                ? LyricsMath.edgeFadeAlpha(top + creditLayout.getHeight() * 0.5f, areaHeight, topFadePx, bottomFadePx)
                : 1f;
        final float creditAlpha = CREDIT_ALPHA * trackFade * edgeFade;
        if (creditAlpha <= 0.004f) {
            return moving;
        }

        final TextPaint cp = creditLayout.getPaint();
        canvas.save();
        canvas.translate(pad, top);
        try {
            cp.setShader(null);
            cp.setAlpha(255);
            cp.setColor(withAlpha(color, creditAlpha));
            cp.linkColor = withAlpha(color, creditAlpha);
            creditLayout.draw(canvas);
        } finally {
            cp.setShader(null);
            cp.setAlpha(255);
            cp.setColor(color);
        }
        canvas.restore();
        return moving;
    }

    // -- Pure helpers (zero allocation)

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
        row.activeMixSpring.snap(0f);
        row.targetY = sy;
        row.prevTargetY = sy;
        row.cascadeDelayMs = 0L;
        row.y = row.laidY;
        row.springsInit = true;
    }

    private static int findFirstVisible(ArrayList<LyricsModel.Row> rows, float minY) {
        int lo = 0;
        int hi = rows.size() - 1;
        int ans = 0;
        while (lo <= hi) {
            final int mid = (lo + hi) >>> 1;
            final LyricsModel.Row r = rows.get(mid);
            if (r.laidY + r.effHeight >= minY) {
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

    private static int findStableAnchor(ArrayList<LyricsModel.Row> rows, int focus, float scroll, float height) {
        int best = -1;
        float bestDistance = Float.MAX_VALUE;
        final float reference = focus >= 0 && focus < rows.size()
                ? rows.get(focus).laidY : scroll;
        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (row.collapsible || row.laidY + row.effHeight < scroll || row.laidY > scroll + height) continue;
            final float distance = Math.abs(row.laidY - reference);
            if (distance < bestDistance) { bestDistance = distance; best = i; }
        }
        return best;
    }

    private final double[] tmpEventPair = new double[2];

    private static void pushEventTime(double t, double pFloor, double[] pair) {
        if (t > pFloor) {
            if (t < pair[0] - 1e-4) {
                pair[1] = pair[0];
                pair[0] = t;
            } else if (t > pair[0] + 1e-4 && t < pair[1]) {
                pair[1] = t;
            }
        }
    }

    private long computeNextEventDelayMs(ArrayList<LyricsModel.Row> rows, int activeIdx,
                                         int songStart, int songEnd,
                                         double p, double holdTail, double scrollOffsetSec,
                                         float speed, boolean freeScrolling, long userUntil, long now) {
        tmpEventPair[0] = Double.POSITIVE_INFINITY;
        tmpEventPair[1] = Double.POSITIVE_INFINITY;
        final int boundEnd = Math.min(rows.size(), Math.max(0, songEnd));
        final int scanStart = activeIdx >= songStart && activeIdx < boundEnd
                ? Math.max(songStart, activeIdx - 2)
                : Math.max(0, songStart);
        final double pFloor = p + 1e-4;
        for (int i = scanStart; i < boundEnd; i++) {
            final LyricsModel.Row r = rows.get(i);
            if (r.divider || r.plain) {
                continue;
            }
            // Early exit once row starts well beyond both earliest tracked events
            if (r.start - Math.max(0.25, Math.abs(scrollOffsetSec)) > tmpEventPair[1]
                    && tmpEventPair[1] < Double.POSITIVE_INFINITY) {
                break;
            }
            pushEventTime(r.start, pFloor, tmpEventPair);
            if (scrollOffsetSec > 0.001) {
                pushEventTime(r.start - scrollOffsetSec, pFloor, tmpEventPair);
            }
            if (r.isPause) {
                pushEventTime(r.start - 0.15, pFloor, tmpEventPair);
                pushEventTime(r.end - 0.10, pFloor, tmpEventPair);
            } else if (r.isBg) {
                pushEventTime(r.start - 0.20, pFloor, tmpEventPair);
                pushEventTime(r.vocalEnd + holdTail, pFloor, tmpEventPair);
            } else {
                pushEventTime(r.vocalEnd + holdTail, pFloor, tmpEventPair);
                pushEventTime(r.end, pFloor, tmpEventPair);
                if (r.bgVisualRows != null && r.bgStart != null) {
                    pushEventTime(r.bgStartSec - 0.20, pFloor, tmpEventPair);
                    pushEventTime(r.bgStartSec, pFloor, tmpEventPair);
                    pushEventTime(r.bgEndSec + holdTail, pFloor, tmpEventPair);
                }
            }
            if (r.wordStart != null) {
                for (int w = 0; w < r.wordStart.length; w++) {
                    final double ws = r.wordStart[w];
                    if (ws > pFloor) {
                        pushEventTime(ws, pFloor, tmpEventPair);
                        if (ws > tmpEventPair[1]) break;
                    }
                }
            }
            if (r.bgStart != null) {
                for (int w = 0; w < r.bgStart.length; w++) {
                    final double bs = r.bgStart[w];
                    if (bs > pFloor) {
                        pushEventTime(bs, pFloor, tmpEventPair);
                        if (bs > tmpEventPair[1]) break;
                    }
                }
            }
        }
        long delayMs = LyricsMath.computeClusterEventDelayMs(p, tmpEventPair[0], tmpEventPair[1], speed);
        if (freeScrolling && userUntil > now) {
            delayMs = Math.min(delayMs, userUntil - now);
        }
        return delayMs;
    }

    private static float segmentProgress(LyricsModel.WordNode w, double p) {
        final double dur = w.endSec - w.startSec;
        if (!(dur > 0.0)) {
            return 1f;
        }
        final float u = LyricsMath.clamp01((float) ((p - w.startSec) / dur));
        final float segW = Math.max(1f, w.width);
        if (w.totalWidth > segW + 0.5f) {
            return LyricsMath.clamp01((u * w.totalWidth - w.segOffset) / segW);
        }
        return u;
    }

    private static float pauseCurve(float t, int mode) {
        t = LyricsMath.clamp01(t);
        switch (mode) {
            case 1: return t;
            case 2: return t * t;
            case 3: return 1f - (1f - t) * (1f - t);
            default: return LyricsMath.smoothstep(t);
        }
    }

    static int withAlpha(int color, float alpha) {
        final int a = Math.round(((color >>> 24) & 0xFF) * LyricsMath.clamp01(alpha));
        return (a << 24) | (color & 0x00FFFFFF);
    }

    /** Subtle zero-alloc brightness emphasis on sustained long syllables (ready for Stage 3 bloom). */
    private static int emphasizeLongColor(int argb, float longFactor) {
        final float f = LyricsMath.clamp01(longFactor);
        if (f <= 0.01f) {
            return argb;
        }
        final float boost = 0.08f * f * f;
        final int a = Math.min(255, Math.round(((argb >>> 24) & 0xFF) * (1f + 0.06f * f)));
        final int r = (argb >>> 16) & 0xFF;
        final int g = (argb >>> 8) & 0xFF;
        final int b = argb & 0xFF;
        final int nr = r + Math.round((255 - r) * boost);
        final int ng = g + Math.round((255 - g) * boost);
        final int nb = b + Math.round((255 - b) * boost);
        return (a << 24) | (nr << 16) | (ng << 8) | nb;
    }
}
