// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.drawable.GradientDrawable;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;

import java.lang.ref.WeakReference;

/**
 * Material 3 Expressive Dock & Pill Mini-Player views:
 * 1) Spring-driven Floating / Attached / Compact Dock Pill indicator (Default Spatial 0.8 / 380),
 * 2) Wavy Circular Progress Ring + collapsing Play background (Fast Spatial 0.6 / 800) for the
 *    60dp Pill Mini-Player.
 *
 * Public API is strictly static (unique method names, never returns sculpt.* to Python).
 */
public final class M3eDock {
    private static final float TWO_PI = (float) (Math.PI * 2.0);
    private static final float RING_GAP_RAD = 0.16f;
    private static final float RING_STROKE_DP = 2.5f;
    private static final float RING_WAVE_AMP_DP = 1.5f;

    private M3eDock() {
    }

    // =========================================================================
    // 1. Spring-Driven Dock Pill Indicator
    // =========================================================================

    /**
     * Attaches or updates the M3E dock active-tab pill indicator inside holder (behind tab items).
     * vertical: false for portrait horizontal dock, true for landscape side rail.
     */
    public static void attachPill(ViewGroup holder, int color, boolean vertical, int pillWdp, int pillHdp) {
        if (holder == null) {
            return;
        }
        PillView view = findChild(holder, PillView.class);
        boolean fresh = false;
        if (view == null) {
            removeStaleByName(holder, PillView.class.getName());
            view = new PillView(holder.getContext());
            holder.addView(view, 0, M3eShapes.makeLayoutParams(holder, ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT, Gravity.NO_GRAVITY));
            fresh = true;
        }
        view.setStyle(color, vertical, pillWdp, pillHdp, -1, fresh);
    }

    /**
     * Updates pill color, orientation, dimensions, and cross-axis offset.
     * topOffsetDp >= 0 sets top offset (portrait) or left offset (landscape) in dp; < 0 centers on cross-axis.
     */
    public static void setPillStyle(ViewGroup holder, int color, boolean vertical, int pillWdp, int pillHdp,
                                    int topOffsetDp) {
        PillView view = findChild(holder, PillView.class);
        if (view != null) {
            view.setStyle(color, vertical, pillWdp, pillHdp, topOffsetDp, false);
        }
    }

    /** Moves the pill center along the dock axis with Default Spatial (0.8 / 380), or snaps if jump is true. */
    public static void movePill(ViewGroup holder, float centerPx, boolean jump) {
        PillView view = findChild(holder, PillView.class);
        if (view != null) {
            view.moveTo(centerPx, jump);
        }
    }

    /** Smoothly fades the dock pill indicator in or out using Default Effects (1.0 / 1600). */
    public static void setPillVisible(ViewGroup holder, boolean visible) {
        PillView view = findChild(holder, PillView.class);
        if (view != null) {
            view.setPillShown(visible);
        }
    }

    public static void releasePill(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        removeStaleByName(holder, PillView.class.getName());
    }

    // =========================================================================
    // 2. Wavy Circular Progress Ring + Collapsing Play Background (Mini-Player)
    // =========================================================================

    /**
     * Attaches the M3E wavy circular progress ring inside ringHolder and binds playBgView so its
     * circular tonal background collapses to 0 when playing and expands to 1 when paused.
     */
    public static void attachMiniRing(ViewGroup ringHolder, View playBgView, int ringColor, int trackColor,
                                      int playBgColor) {
        if (ringHolder == null) {
            return;
        }
        MiniRingView view = findChild(ringHolder, MiniRingView.class);
        if (view == null) {
            removeStaleByName(ringHolder, MiniRingView.class.getName());
            view = new MiniRingView(ringHolder.getContext());
            ringHolder.addView(view, 0, M3eShapes.makeLayoutParams(ringHolder, ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER));
        }
        view.bindPlayBg(playBgView);
        view.setColors(ringColor, trackColor, playBgColor);
    }

    /** Updates progress [0..1], playing state (springs wave amplitude & playBgView), and colors. */
    public static void updateMiniRing(ViewGroup ringHolder, float progress, boolean playing, int ringColor,
                                      int trackColor, int playBgColor) {
        MiniRingView view = findChild(ringHolder, MiniRingView.class);
        if (view != null) {
            view.update(progress, playing, ringColor, trackColor, playBgColor);
        }
    }

    /** The song went on, nothing else changed (MiniClock). */
    static void miniProgress(ViewGroup ringHolder, float progress) {
        MiniRingView view = findChild(ringHolder, MiniRingView.class);
        if (view != null) {
            view.go(progress);
        }
    }

    public static void setMiniRingColors(ViewGroup ringHolder, int ringColor, int trackColor, int playBgColor) {
        MiniRingView view = findChild(ringHolder, MiniRingView.class);
        if (view != null) {
            view.setColors(ringColor, trackColor, playBgColor);
        }
    }

    public static void releaseMiniRing(ViewGroup ringHolder) {
        if (ringHolder == null) {
            return;
        }
        MiniRingView view = findChild(ringHolder, MiniRingView.class);
        if (view != null) {
            view.releasePlayBg();
        }
        removeStaleByName(ringHolder, MiniRingView.class.getName());
    }

    // -- Helpers

    @SuppressWarnings("unchecked")
    private static <T extends View> T findChild(ViewGroup holder, Class<T> type) {
        if (holder == null) {
            return null;
        }
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (type.isInstance(child)) {
                return (T) child;
            }
        }
        return null;
    }

    private static void removeStaleByName(ViewGroup holder, String className) {
        for (int i = holder.getChildCount() - 1; i >= 0; i--) {
            View child = holder.getChildAt(i);
            if (child != null && className.equals(child.getClass().getName())) {
                holder.removeViewAt(i);
            }
        }
    }

    private static float clamp01(float v) {
        return v < 0f ? 0f : (v > 1f ? 1f : v);
    }

    // -- Internal Views

    static final class PillView extends View {
        private final float dp;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();

        private final Spring1D posSpring = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D wSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D hSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D offsetSpring = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D alphaSpring = Spring1D.create(1f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);

        private int color;
        private boolean vertical;
        private boolean placed;
        private boolean hasExplicitOffset;
        private boolean offsetSnapped;
        private long lastMs;

        PillView(Context context) {
            super(context);
            this.dp = context.getResources().getDisplayMetrics().density;
            paint.setStyle(Paint.Style.FILL);
            setWillNotDraw(false);
            setClickable(false);
            setFocusable(false);
        }

        void setStyle(int nextColor, boolean isVertical, int wDp, int hDp, int topOffsetDp, boolean snap) {
            boolean orientChanged = vertical != isVertical;
            vertical = isVertical;
            Tint.to("m3e dock pill", color, nextColor, now -> {
                color = now;
                invalidate();
            });
            float targetW = Math.max(4f, (wDp > 0 ? wDp : (isVertical ? 56 : 64)) * dp);
            float targetH = Math.max(4f, (hDp > 0 ? hDp : 32) * dp);
            if (snap || orientChanged) {
                wSpring.snap(targetW);
                hSpring.snap(targetH);
            } else {
                wSpring.setTarget(targetW);
                hSpring.setTarget(targetH);
            }
            if (topOffsetDp >= 0) {
                float offPx = topOffsetDp * dp;
                if (snap || orientChanged || !offsetSnapped) {
                    offsetSpring.snap(offPx);
                    offsetSnapped = true;
                } else {
                    offsetSpring.setTarget(offPx);
                }
                hasExplicitOffset = true;
            } else {
                hasExplicitOffset = false;
                if (orientChanged) {
                    offsetSnapped = false;
                }
            }
            if (orientChanged) {
                placed = false;
            }
            wake();
        }

        void moveTo(float centerPx, boolean jump) {
            if (jump || !placed) {
                posSpring.snap(centerPx);
                placed = true;
            } else {
                posSpring.setTarget(centerPx);
            }
            wake();
        }

        void setPillShown(boolean shown) {
            alphaSpring.setTarget(shown ? 1f : 0f);
            wake();
        }

        private void wake() {
            lastMs = 0;
            postInvalidateOnAnimation();
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            lastMs = 0;
            if (hasMovingSprings()) {
                postInvalidateOnAnimation();
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            lastMs = 0;
        }

        @Override
        protected void onVisibilityChanged(View changedView, int visibility) {
            super.onVisibilityChanged(changedView, visibility);
            if (visibility == VISIBLE && isShown() && hasMovingSprings()) {
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        private boolean hasMovingSprings() {
            return !posSpring.isSettled()
                    || !wSpring.isSettled()
                    || !hSpring.isSettled()
                    || !offsetSpring.isSettled()
                    || !alphaSpring.isSettled();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            int vw = getWidth();
            int vh = getHeight();
            if (vw <= 0 || vh <= 0) {
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;

            if (!hasExplicitOffset) {
                float targetPw = Math.max(1f, wSpring.target);
                float targetPh = Math.max(1f, hSpring.target);
                float centered = vertical ? (vw - targetPw) * 0.5f : (vh - targetPh) * 0.5f;
                if (!offsetSnapped) {
                    offsetSpring.snap(centered);
                    offsetSnapped = true;
                } else {
                    offsetSpring.setTarget(centered);
                }
            }

            boolean moving = false;
            if (posSpring.step(dt)) {
                moving = true;
            }
            if (wSpring.step(dt)) {
                moving = true;
            }
            if (hSpring.step(dt)) {
                moving = true;
            }
            if (offsetSpring.step(dt)) {
                moving = true;
            }
            if (alphaSpring.step(dt)) {
                moving = true;
            }

            float alpha = clamp01(alphaSpring.value);
            if (placed && alpha > 0.004f && color != 0) {
                float pw = Math.max(1f, wSpring.value);
                float ph = Math.max(1f, hSpring.value);
                float left;
                float top;
                if (vertical) {
                    left = offsetSpring.value;
                    top = posSpring.value - ph * 0.5f;
                } else {
                    left = posSpring.value - pw * 0.5f;
                    top = offsetSpring.value;
                }
                rect.set(left, top, left + pw, top + ph);
                float radius = Math.min(pw, ph) * 0.5f;
                int baseA = (color >>> 24) & 0xff;
                paint.setColor(color);
                paint.setAlpha(Math.round(baseA * alpha));
                canvas.drawRoundRect(rect, radius, radius, paint);
            }

            if (moving && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }

    static final class MiniRingView extends View {
        private final float dp;
        private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path wavePath = new Path();
        private final RectF arcBounds = new RectF();
        private final GradientDrawable playBgDrawable = new GradientDrawable();

        private final Spring1D ampSpring = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D bgSpring = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D bgOpacity = Spring1D.create(1f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);

        private WeakReference<View> playBgRef = new WeakReference<>(null);
        private float progress;
        private boolean playing;
        private boolean stateInitialized;
        private float phase;
        private long lastMs;

        MiniRingView(Context context) {
            super(context);
            this.dp = context.getResources().getDisplayMetrics().density;
            float stroke = RING_STROKE_DP * dp;
            ringPaint.setStyle(Paint.Style.STROKE);
            ringPaint.setStrokeWidth(stroke);
            ringPaint.setStrokeCap(Paint.Cap.ROUND);
            ringPaint.setStrokeJoin(Paint.Join.ROUND);

            trackPaint.setStyle(Paint.Style.STROKE);
            trackPaint.setStrokeWidth(stroke);
            trackPaint.setStrokeCap(Paint.Cap.ROUND);

            playBgDrawable.setShape(GradientDrawable.OVAL);

            setWillNotDraw(false);
            setClickable(false);
            setFocusable(false);
        }

        void bindPlayBg(View playBgView) {
            playBgRef = new WeakReference<>(playBgView);
            if (playBgView != null && playBgView.getBackground() != playBgDrawable) {
                playBgView.setBackground(playBgDrawable);
            }
            applyPlayBgTransform();
        }

        void releasePlayBg() {
            View bgView = playBgRef.get();
            if (bgView != null) {
                bgView.setScaleX(1f);
                bgView.setScaleY(1f);
                bgView.setAlpha(1f);
                bgView.setVisibility(View.VISIBLE);
            }
            playBgRef = new WeakReference<>(null);
        }

        void setColors(int ringColor, int trackColor, int playBgColor) {
            ringPaint.setColor(ringColor);
            trackPaint.setColor(trackColor);
            playBgDrawable.setColor(playBgColor);
            View bgView = playBgRef.get();
            if (bgView != null && bgView.getBackground() != playBgDrawable) {
                bgView.setBackground(playBgDrawable);
            }
            invalidate();
        }

        void go(float nextProgress) {
            if (Math.abs(nextProgress - progress) > 0.0005f) {
                progress = nextProgress;
                invalidate();
            }
        }

        void update(float nextProgress, boolean nextPlaying, int ringColor, int trackColor, int playBgColor) {
            float clamped = clamp01(nextProgress);
            boolean progChanged = Math.abs(clamped - progress) > 0.0005f;
            boolean stateChanged = !stateInitialized || playing != nextPlaying;
            progress = clamped;
            playing = nextPlaying;

            ringPaint.setColor(ringColor);
            trackPaint.setColor(trackColor);
            playBgDrawable.setColor(playBgColor);
            View bgView = playBgRef.get();
            if (bgView != null && bgView.getBackground() != playBgDrawable) {
                bgView.setBackground(playBgDrawable);
            }

            float targetAmp = (playing && !Spring1D.motionCut()) ? 1f : 0f;
            float targetBg = playing ? 0f : 1f;
            if (!stateInitialized) {
                stateInitialized = true;
                ampSpring.snap(targetAmp);
                bgSpring.snap(targetBg);
                bgOpacity.snap(targetBg);
                applyPlayBgTransform();
            } else {
                ampSpring.setTarget(targetAmp);
                bgSpring.setTarget(targetBg);
                bgOpacity.setTarget(targetBg);
                if (Spring1D.motionCut()) {
                    applyPlayBgTransform();
                }
            }

            if (stateChanged || progChanged || shouldAnimate()) {
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        private boolean shouldAnimate() {
            return (playing && !Spring1D.motionCut()) || !ampSpring.isSettled()
                    || !bgSpring.isSettled() || !bgOpacity.isSettled();
        }

        private void applyPlayBgTransform() {
            View bgView = playBgRef.get();
            if (bgView == null) {
                return;
            }
            float raw = Math.max(0f, bgSpring.value);
            float alpha = clamp01(bgOpacity.value);
            if (alpha < 0.01f) {
                bgView.setAlpha(0f);
                bgView.setScaleX(0.06f);
                bgView.setScaleY(0.06f);
                if (bgView.getVisibility() != View.INVISIBLE) {
                    bgView.setVisibility(View.INVISIBLE);
                }
            } else {
                if (bgView.getVisibility() != View.VISIBLE) {
                    bgView.setVisibility(View.VISIBLE);
                }
                float scale = Math.max(0.06f, raw);
                bgView.setScaleX(scale);
                bgView.setScaleY(scale);
                bgView.setAlpha(alpha);
            }
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            lastMs = 0;
            if (shouldAnimate()) {
                postInvalidateOnAnimation();
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            lastMs = 0;
        }

        @Override
        protected void onVisibilityChanged(View changedView, int visibility) {
            super.onVisibilityChanged(changedView, visibility);
            if (visibility == VISIBLE && isShown() && shouldAnimate()) {
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        @Override
        protected void onDraw(Canvas canvas) {
            int w = getWidth();
            int h = getHeight();
            if (w <= 0 || h <= 0) {
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;

            boolean cut = Spring1D.motionCut();
            ampSpring.setTarget(playing && !cut ? 1f : 0f);
            bgSpring.setTarget(playing ? 0f : 1f);
            bgOpacity.setTarget(playing ? 0f : 1f);

            boolean animating = false;
            if (ampSpring.step(dt)) {
                animating = true;
            }
            if (bgSpring.step(dt)) {
                animating = true;
            }
            if (bgOpacity.step(dt)) {
                animating = true;
            }
            applyPlayBgTransform();

            if (playing && !cut) {
                phase = (phase + dt * 4.5f) % (float) (Math.PI * 200.0);
                animating = true;
            }

            float minDim = Math.min(w, h);
            float cx = w * 0.5f;
            float cy = h * 0.5f;
            float stroke = RING_STROKE_DP * dp;
            float maxAmp = RING_WAVE_AMP_DP * dp;
            float baseR = Math.max(2f * dp, minDim * 0.5f - stroke * 0.5f - maxAmp - 0.5f * dp);
            arcBounds.set(cx - baseR, cy - baseR, cx + baseR, cy + baseR);

            float spanRad = Math.max(0.02f, progress) * TWO_PI;

            // Inactive circular track arc with symmetric end gaps.
            if (spanRad < TWO_PI - RING_GAP_RAD * 2f) {
                float startDeg = -90f + (float) Math.toDegrees(spanRad + RING_GAP_RAD);
                float sweepDeg = (float) Math.toDegrees(TWO_PI - spanRad - RING_GAP_RAD * 2f);
                canvas.drawArc(arcBounds, startDeg, sweepDeg, false, trackPaint);
            }

            // Active circular wavy progress arc (flattens to exact GPU arc when paused).
            float amp = Math.max(0f, ampSpring.value) * maxAmp;
            if (amp < 0.04f) {
                canvas.drawArc(arcBounds, -90f, (float) Math.toDegrees(spanRad), false, ringPaint);
            } else {
                int steps = Math.max(24, Math.min(180, (int) Math.ceil(spanRad * 28f)));
                wavePath.rewind();
                double startA = -Math.PI * 0.5;
                for (int i = 0; i <= steps; i++) {
                    double a = startA + (i / (double) steps) * spanRad;
                    double r = baseR + Math.sin(a * 10.0 - phase * 1.1) * amp;
                    float x = cx + (float) (Math.cos(a) * r);
                    float y = cy + (float) (Math.sin(a) * r);
                    if (i == 0) {
                        wavePath.moveTo(x, y);
                    } else {
                        wavePath.lineTo(x, y);
                    }
                }
                canvas.drawPath(wavePath, ringPaint);
            }

            if (animating && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }
}
