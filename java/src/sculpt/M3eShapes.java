// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;

/**
 * Allocation-free Material 3 Expressive organic shape builders, Expressive Loading Indicator view,
 * and Instrumental Lyrics canvas view. Static methods only so Python never holds DEX instances.
 */
public final class M3eShapes {
    // 6 expressive morph shapes for the Loading Indicator (matches M3E spec & preview_template.html).
    public static final int SHAPE_SOFT_BURST = 0;
    public static final int SHAPE_COOKIE_9 = 1;
    public static final int SHAPE_PENTAGON = 2;
    public static final int SHAPE_PILL = 3;
    public static final int SHAPE_SUNNY = 4;
    public static final int SHAPE_FLOWER = 5;
    public static final int SHAPE_COUNT = 6;

    // Instrumental visualization modes.
    public static final int INST_SHAPE = 0;  // Rotating/breathing M3E organic figure + pulsing dots
    public static final int INST_DOTS = 1;   // 3 expressive pulsing wave dots

    private static final int COOKIE_STEPS = 96;
    private static final float COOKIE_DEPTH = 0.075f;
    private static final float[] COOKIE_COS = new float[COOKIE_STEPS + 1];
    private static final float[] COOKIE_SIN = new float[COOKIE_STEPS + 1];
    private static final float[] COOKIE_COS12 = new float[COOKIE_STEPS + 1];
    private static final float[] COOKIE_SIN12 = new float[COOKIE_STEPS + 1];

    private static final int MORPH_STEPS = 72;
    private static final int[] MORPH_LOBES = {8, 9, 5, 2, 10, 6};
    private static final float[] MORPH_DEPTHS = {0.22f, 0.14f, 0.18f, 0.26f, 0.24f, 0.25f};
    private static final float[] MORPH_COS = new float[MORPH_STEPS + 1];
    private static final float[] MORPH_SIN = new float[MORPH_STEPS + 1];
    private static final float[][] MORPH_R = new float[SHAPE_COUNT][MORPH_STEPS + 1];

    private static final int INST_STEPS = 80;
    private static final float INST_DEPTH = 0.11f;
    private static final float[] INST_COS = new float[INST_STEPS + 1];
    private static final float[] INST_SIN = new float[INST_STEPS + 1];
    private static final float[] INST_COS8 = new float[INST_STEPS + 1];
    private static final float[] INST_SIN8 = new float[INST_STEPS + 1];

    static {
        double twoPi = Math.PI * 2.0;
        for (int i = 0; i <= COOKIE_STEPS; i++) {
            double a = twoPi * i / COOKIE_STEPS;
            COOKIE_COS[i] = (float) Math.cos(a);
            COOKIE_SIN[i] = (float) Math.sin(a);
            COOKIE_COS12[i] = (float) Math.cos(12.0 * a);
            COOKIE_SIN12[i] = (float) Math.sin(12.0 * a);
        }
        for (int i = 0; i <= MORPH_STEPS; i++) {
            double a = twoPi * i / MORPH_STEPS;
            MORPH_COS[i] = (float) Math.cos(a);
            MORPH_SIN[i] = (float) Math.sin(a);
            for (int s = 0; s < SHAPE_COUNT; s++) {
                MORPH_R[s][i] = 1f + MORPH_DEPTHS[s] * (float) Math.cos(MORPH_LOBES[s] * a);
            }
        }
        for (int i = 0; i <= INST_STEPS; i++) {
            double a = twoPi * i / INST_STEPS;
            INST_COS[i] = (float) Math.cos(a);
            INST_SIN[i] = (float) Math.sin(a);
            INST_COS8[i] = (float) Math.cos(8.0 * a);
            INST_SIN8[i] = (float) Math.sin(8.0 * a);
        }
    }

    private M3eShapes() {
    }

    /**
     * Builds a smooth morph between an ellipse/circle (morph01 = 0) and a 12-lobe scalloped Cookie 12
     * (morph01 = 1) into out without per-call allocations.
     */
    public static void buildCookie12(Path out, float cx, float cy, float rx, float ry, float morph01, float angleRad) {
        if (out == null) {
            return;
        }
        out.rewind();
        float t = clamp01(morph01);
        float safeRx = Math.max(0.5f, rx);
        float safeRy = Math.max(0.5f, ry);
        float depth = t * COOKIE_DEPTH;
        float cosA = (float) Math.cos(angleRad);
        float sinA = (float) Math.sin(angleRad);
        for (int i = 0; i <= COOKIE_STEPS; i++) {
            float cos12 = COOKIE_COS12[i] * cosA - COOKIE_SIN12[i] * sinA;
            float scallop = 1f + depth * cos12;
            float x = cx + COOKIE_COS[i] * safeRx * scallop;
            float y = cy + COOKIE_SIN[i] * safeRy * scallop;
            if (i == 0) {
                out.moveTo(x, y);
            } else {
                out.lineTo(x, y);
            }
        }
        out.close();
    }

    /**
     * Builds an allocation-free morphed polar shape interpolating between two of the 6 M3E expressive
     * shapes (SoftBurst, Cookie9, Pentagon, Pill, Sunny, Flower).
     */
    public static void buildMorphShape(Path out, int shapeIndexA, int shapeIndexB, float t,
                                       float cx, float cy, float radius, float angleRad) {
        if (out == null) {
            return;
        }
        out.rewind();
        int idxA = ((shapeIndexA % SHAPE_COUNT) + SHAPE_COUNT) % SHAPE_COUNT;
        int idxB = ((shapeIndexB % SHAPE_COUNT) + SHAPE_COUNT) % SHAPE_COUNT;
        float u = clamp01(t);
        float safeR = Math.max(0.5f, radius);
        float[] rA = MORPH_R[idxA];
        float[] rB = MORPH_R[idxB];
        float cosRot = (float) Math.cos(angleRad);
        float sinRot = (float) Math.sin(angleRad);
        for (int i = 0; i <= MORPH_STEPS; i++) {
            float rr = safeR * (rA[i] + (rB[i] - rA[i]) * u);
            float ca = MORPH_COS[i];
            float sa = MORPH_SIN[i];
            float rx = ca * cosRot - sa * sinRot;
            float ry = sa * cosRot + ca * sinRot;
            float x = cx + rx * rr;
            float y = cy + ry * rr;
            if (i == 0) {
                out.moveTo(x, y);
            } else {
                out.lineTo(x, y);
            }
        }
        out.close();
    }

    // -- Expressive Loading Indicator View

    /** Attaches or updates an Expressive Loading Indicator inside holder (never returned to Python). */
    public static void attachLoader(ViewGroup holder, int color, int sizeDp) {
        if (holder == null) {
            return;
        }
        float dp = holder.getResources().getDisplayMetrics().density;
        int px = Math.max(1, Math.round((sizeDp > 0 ? sizeDp : 24) * dp));
        LoaderView view = findChild(holder, LoaderView.class);
        if (view == null) {
            removeStaleByName(holder, LoaderView.class.getName());
            view = new LoaderView(holder.getContext());
            holder.addView(view, makeLayoutParams(holder, px, px, Gravity.CENTER));
        } else {
            ViewGroup.LayoutParams lp = view.getLayoutParams();
            if (lp != null && (lp.width != px || lp.height != px)) {
                lp.width = px;
                lp.height = px;
                view.setLayoutParams(lp);
            }
        }
        view.setColor(color);
    }

    public static void setLoaderRunning(ViewGroup holder, boolean running) {
        LoaderView view = findChild(holder, LoaderView.class);
        if (view != null) {
            view.setRunning(running);
        }
    }

    public static void setLoaderColor(ViewGroup holder, int color) {
        LoaderView view = findChild(holder, LoaderView.class);
        if (view != null) {
            view.setColor(color);
        }
    }

    public static void releaseLoader(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        removeStaleByName(holder, LoaderView.class.getName());
    }

    // -- Instrumental Canvas View

    /**
     * Attaches or updates the M3E Instrumental canvas inside holder.
     * mode: 0 = M3E organic figure + pulsing dots, 1 = 3 pulsing wave dots.
     */
    public static void attachInstrumental(ViewGroup holder, int mode, int primaryColor, int containerColor,
                                          int accentColor, boolean playing) {
        if (holder == null) {
            return;
        }
        InstrumentalView view = findChild(holder, InstrumentalView.class);
        boolean fresh = false;
        if (view == null) {
            removeStaleByName(holder, InstrumentalView.class.getName());
            view = new InstrumentalView(holder.getContext());
            holder.addView(view, makeLayoutParams(holder, ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER));
            fresh = true;
        }
        view.setColors(primaryColor, containerColor, accentColor);
        view.setState(mode, playing, fresh);
    }

    public static void setInstrumentalState(ViewGroup holder, int mode, boolean playing) {
        InstrumentalView view = findChild(holder, InstrumentalView.class);
        if (view != null) {
            view.setState(mode, playing, false);
        }
    }

    public static void setInstrumentalColors(ViewGroup holder, int primaryColor, int containerColor, int accentColor) {
        InstrumentalView view = findChild(holder, InstrumentalView.class);
        if (view != null) {
            view.setColors(primaryColor, containerColor, accentColor);
        }
    }

    public static void releaseInstrumental(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        removeStaleByName(holder, InstrumentalView.class.getName());
    }

    // -- Helpers

    static ViewGroup.LayoutParams makeLayoutParams(ViewGroup holder, int width, int height, int gravity) {
        if (holder instanceof FrameLayout) {
            return new FrameLayout.LayoutParams(width, height, gravity);
        }
        if (holder instanceof LinearLayout) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(width, height);
            lp.gravity = gravity;
            return lp;
        }
        return new ViewGroup.LayoutParams(width, height);
    }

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

    private static int blendArgb(int c0, int c1, float t) {
        float u = clamp01(t);
        int a0 = (c0 >>> 24) & 0xff, r0 = (c0 >>> 16) & 0xff, g0 = (c0 >>> 8) & 0xff, b0 = c0 & 0xff;
        int a1 = (c1 >>> 24) & 0xff, r1 = (c1 >>> 16) & 0xff, g1 = (c1 >>> 8) & 0xff, b1 = c1 & 0xff;
        int a = Math.round(a0 + (a1 - a0) * u);
        int r = Math.round(r0 + (r1 - r0) * u);
        int g = Math.round(g0 + (g1 - g0) * u);
        int b = Math.round(b0 + (b1 - b0) * u);
        return (a << 24) | (r << 16) | (g << 8) | b;
    }

    // -- Internal Views

    static final class LoaderView extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path shapePath = new Path();
        private final Spring1D scaleSpring = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private boolean running;
        private float loaderPhase;
        private long lastMs;

        LoaderView(Context context) {
            super(context);
            paint.setStyle(Paint.Style.FILL);
            setWillNotDraw(false);
            setClickable(false);
            setFocusable(false);
        }

        void setColor(int color) {
            if (paint.getColor() != color) {
                paint.setColor(color);
                invalidate();
            }
        }

        void setRunning(boolean nextRunning) {
            if (running != nextRunning) {
                running = nextRunning;
                if (running) {
                    scaleSpring.value = 0.88f;
                    scaleSpring.setTarget(1f);
                } else {
                    scaleSpring.setTarget(1f);
                }
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            lastMs = 0;
            if (running || !scaleSpring.isSettled()) {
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
            if (visibility == VISIBLE && (running || !scaleSpring.isSettled())) {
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
            boolean animating = false;
            if (running && !cut) {
                loaderPhase = (loaderPhase + dt * 1.35f) % (SHAPE_COUNT * 100f);
                animating = true;
            }
            if (scaleSpring.step(dt)) {
                animating = true;
            }

            int idx = ((int) Math.floor(loaderPhase)) % SHAPE_COUNT;
            int nxt = (idx + 1) % SHAPE_COUNT;
            float frac = loaderPhase - (float) Math.floor(loaderPhase);
            float smooth = frac * frac * (3f - 2f * frac);
            float rot = loaderPhase * 0.9f;
            float scale = Math.max(0.06f, scaleSpring.value);
            float baseR = Math.min(w, h) * 0.34f * scale;

            buildMorphShape(shapePath, idx, nxt, smooth, w * 0.5f, h * 0.5f, baseR, rot);
            canvas.drawPath(shapePath, paint);

            if (animating && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }

    static final class InstrumentalView extends View {
        private final Paint shapePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path shapePath = new Path();
        private final Spring1D playSpring = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D shapeSpring = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D shapeOpacity = Spring1D.create(1f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        private final Spring1D popSpring = Spring1D.create(0.86f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);

        private int mode = INST_SHAPE;
        private boolean playing;
        private int primaryColor = 0xffffffff;
        private int containerColor = 0x33ffffff;
        private int accentColor;
        private float phase;
        private long lastMs;

        InstrumentalView(Context context) {
            super(context);
            shapePaint.setStyle(Paint.Style.FILL);
            dotPaint.setStyle(Paint.Style.FILL);
            popSpring.setTarget(1f);
            setWillNotDraw(false);
            setClickable(false);
            setFocusable(false);
        }

        void setColors(int primary, int container, int accent) {
            primaryColor = primary != 0 ? primary : (accent != 0 ? accent : 0xffffffff);
            containerColor = container;
            accentColor = accent;
            shapePaint.setColor(containerColor);
            invalidate();
        }

        void setState(int nextMode, boolean nextPlaying, boolean snap) {
            int clampedMode = nextMode == INST_DOTS ? INST_DOTS : INST_SHAPE;
            boolean changed = snap || clampedMode != mode || nextPlaying != playing;
            mode = clampedMode;
            playing = nextPlaying;
            float targetPlay = playing ? 1f : 0f;
            float targetShape = mode == INST_SHAPE ? 1f : 0f;
            if (snap) {
                playSpring.snap(targetPlay);
                shapeSpring.snap(targetShape);
                shapeOpacity.snap(targetShape);
            } else {
                playSpring.setTarget(targetPlay);
                shapeSpring.setTarget(targetShape);
                shapeOpacity.setTarget(targetShape);
            }
            if (changed) {
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            lastMs = 0;
            postInvalidateOnAnimation();
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            lastMs = 0;
        }

        @Override
        protected void onVisibilityChanged(View changedView, int visibility) {
            super.onVisibilityChanged(changedView, visibility);
            if (visibility == VISIBLE && shouldAnimate()) {
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        private boolean shouldAnimate() {
            return (playing && !Spring1D.motionCut())
                    || !playSpring.isSettled()
                    || !shapeSpring.isSettled()
                    || !shapeOpacity.isSettled()
                    || !popSpring.isSettled();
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
            boolean animating = false;
            if (playSpring.step(dt)) {
                animating = true;
            }
            if (shapeSpring.step(dt)) {
                animating = true;
            }
            if (shapeOpacity.step(dt)) {
                animating = true;
            }
            if (popSpring.step(dt)) {
                animating = true;
            }
            float playAmt = clamp01(playSpring.value);
            if ((playing || playAmt > 0.002f) && !cut) {
                phase = (phase + dt * 4.5f * Math.max(0.15f, playAmt)) % (float) (Math.PI * 200.0);
                if (playing) {
                    animating = true;
                }
            }

            float minDim = Math.min(w, h);
            float cx = w * 0.5f;
            float cy = h * 0.5f;
            float pop = Math.max(0.06f, popSpring.value);
            float breathe = 0.94f + playAmt * (0.06f + 0.06f * (float) Math.sin(phase * 0.5f));

            // Mode 0 organic 8-lobe M3E flower/cookie backdrop (springs smoothly in/out on mode change).
            float shapeAmt = Math.max(0f, shapeSpring.value);
            if (shapeAmt > 0.01f && containerColor != 0) {
                float baseR = minDim * 0.36f * breathe * Math.max(0.06f, shapeAmt) * pop;
                float angle = phase * 0.25f;
                float cosA = (float) Math.cos(angle);
                float sinA = (float) Math.sin(angle);
                shapePath.rewind();
                for (int i = 0; i <= INST_STEPS; i++) {
                    float cos8 = INST_COS8[i] * cosA - INST_SIN8[i] * sinA;
                    float rr = baseR * (1f + INST_DEPTH * cos8);
                    float x = cx + INST_COS[i] * rr;
                    float y = cy + INST_SIN[i] * rr;
                    if (i == 0) {
                        shapePath.moveTo(x, y);
                    } else {
                        shapePath.lineTo(x, y);
                    }
                }
                shapePath.close();
                int baseAlpha = (containerColor >>> 24) & 0xff;
                shapePaint.setColor(containerColor);
                shapePaint.setAlpha(Math.round(baseAlpha * clamp01(shapeOpacity.value)));
                canvas.drawPath(shapePath, shapePaint);
            }

            // 3 expressive pulsing dots (present in both modes; larger wave lift in Dots-only mode).
            float dotsOnly = 1f - clamp01(shapeAmt);
            float spacing = minDim * (0.118f + 0.028f * dotsOnly) * pop;
            float baseDotR = minDim * (0.0385f + 0.0115f * dotsOnly) * pop;
            float waveLift = minDim * 0.028f * dotsOnly * playAmt;
            boolean hasAccent = accentColor != 0 && accentColor != primaryColor;

            for (int k = -1; k <= 1; k++) {
                float wave = (float) Math.sin(phase * 0.9f - k * 0.9f);
                float dotScale = 0.90f + playAmt * (0.10f + 0.28f * wave);
                float r = Math.max(0.5f, baseDotR * Math.max(0.06f, dotScale));
                float dy = -wave * waveLift;
                if (hasAccent) {
                    float accentMix = clamp01((wave + 1f) * 0.5f) * 0.35f * playAmt;
                    dotPaint.setColor(blendArgb(primaryColor, accentColor, accentMix));
                } else {
                    dotPaint.setColor(primaryColor);
                }
                canvas.drawCircle(cx + k * spacing, cy + dy, r, dotPaint);
            }

            if (animating && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }
}
