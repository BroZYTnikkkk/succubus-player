// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
// The blur by distance follows Mornye's lyrics (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).
package sculpt;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.RenderEffect;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.animation.LinearInterpolator;
import android.view.animation.PathInterpolator;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.WeakHashMap;

/**
 * What the lyrics screen does every frame, kept out of Python: the lines' blur easing to a new focus,
 * the blurred cover behind them, and Material 3 Expressive progressive distance focus/blur, typography,
 * soft top/bottom fade masks, interactive thin progress bar, and spring animators for context menu,
 * auto-immersive chrome, and horizontal swipe track switching.
 *
 * Static calls only: Python cannot hold objects of this DEX across a reinstall.
 */
public final class LyricsFx {

    private static final float[] SIGMA = {0f, 2.4f, 3.6f, 4.8f};  // by distance from the current line, as in Mornye
    private static final int NEAR = 7;  // lines farther than this are off the screen: they blur at once
    private static final long EASE_MS = 420;
    private static final int BACKDROP_SIZE = 96;
    private static final int BACKDROP_RADIUS = 4;
    private static final int DOTS_WIDTH_DP = 43;  // three dots of 9 dp, 7 dp apart, at the largest they pulse to

    // M3E progressive distance focus tokens (matched to preview_template.html).
    private static final float[] M3E_UPCOMING_ALPHA = {1.0f, 0.64f, 0.44f, 0.28f};
    private static final float[] M3E_PAST_ALPHA = {1.0f, 0.38f, 0.26f, 0.18f};
    private static final float[] M3E_BLUR_DP = {0f, 0.45f, 1.25f, 2.0f};
    private static final float M3E_ACTIVE_SCALE = 1.035f;
    private static final float M3E_UNSYNCED_ALPHA = 0.88f;
    private static final float M3E_FADE_TOP_RATIO = 0.11f;
    private static final float M3E_FADE_BOTTOM_RATIO = 0.16f;
    private static final float M3E_LINE_MULT = 1.34f;

    // View tag keys (private IDs avoiding collisions with Android/Telegram/EdgeFade tags).
    private static final int TAG_ORIG_TYPO = 0x5c0f_3101;
    private static final int TAG_FADE_LISTENER = 0x5c0f_3102;
    private static final int TAG_ORIG_FADE = 0x5c0f_3103;
    private static final int TAG_FADE_KEY = 0x5c0f_3104;

    private static final WeakHashMap<View, float[]> STATE = new WeakHashMap<>();  // value, from, to
    private static final Paint PAINT = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
    private static final RectF RECT = new RectF();
    private static ValueAnimator animator;
    private static final long WAVE_MS = 800;
    private static final int WAVE_ROWS = 12;
    private static ValueAnimator waveAnimator;
    private static List<? extends View> waveLines;
    private static int waveCurrent = -1;

    // M3E lyrics options state.
    private static volatile boolean m3eActive = false;
    private static volatile boolean m3eBlurInactive = true;
    private static volatile boolean m3eWordSweep = true;
    private static volatile boolean m3eCentered = false;
    private static volatile boolean m3eEnd = false;
    private static volatile float m3eTextSp = 22f;
    private static volatile int m3ePrimaryColor = 0;
    private static volatile int m3eOnSurfaceColor = 0;
    private static volatile int m3eOnSurfaceVarColor = 0;
    private static volatile boolean m3eCutBlur = false;
    private static volatile boolean m3eCutMotion = false;

    // M3E line spring animation state.
    private static final WeakHashMap<View, LineFocus> M3E_LINES = new WeakHashMap<>();
    private static final ArrayList<LineFocus> M3E_MOVING = new ArrayList<>();
    private static WeakReference<View> m3eFocusHost;
    private static boolean m3eFocusScheduled;
    private static long m3eFocusLastMs;

    // M3E overlay spring animator registries (WeakHashMap prevents leaks across sheet lifecycles).
    private static final WeakHashMap<View, MenuAnim> MENU_ANIMS = new WeakHashMap<>();
    private static final WeakHashMap<View, ChromeAnim> CHROME_ANIMS = new WeakHashMap<>();
    private static final WeakHashMap<View, SwipeAnim> SWIPE_ANIMS = new WeakHashMap<>();
    private static final WeakHashMap<View, PopAnim> POP_ANIMS = new WeakHashMap<>();

    // Cached reflection lookups (guarded for 13.1.1 / 13.2.2 differences).
    private static final HashMap<String, Field> FIELD_CACHE = new HashMap<>();
    private static final HashMap<String, Method> METHOD_CACHE = new HashMap<>();

    private static final Runnable M3E_FOCUS_TICK = new Runnable() {
        @Override
        public void run() {
            m3eFocusScheduled = false;
            stepM3eFocus();
        }
    };

    private LyricsFx() {
    }

    // =========================================================================
    // Lifecycle & M3E Configuration
    // =========================================================================

    /** Stops active lyric animators and drops retained line-view references. */
    public static void release() {
        if (animator != null) {
            animator.cancel();
            animator = null;
        }
        if (waveAnimator != null) {
            waveAnimator.cancel();
            waveAnimator = null;
        }
        waveLines = null;
        waveCurrent = -1;
        stopM3eFocusLoop();
        M3E_LINES.clear();
        m3eActive = false;
        for (MenuAnim anim : new ArrayList<>(MENU_ANIMS.values())) {
            if (anim != null) {
                anim.stop();
            }
        }
        MENU_ANIMS.clear();
        for (ChromeAnim anim : new ArrayList<>(CHROME_ANIMS.values())) {
            if (anim != null) {
                anim.stop();
            }
        }
        CHROME_ANIMS.clear();
        for (SwipeAnim anim : new ArrayList<>(SWIPE_ANIMS.values())) {
            if (anim != null) {
                anim.stop();
            }
        }
        SWIPE_ANIMS.clear();
        for (PopAnim anim : new ArrayList<>(POP_ANIMS.values())) {
            if (anim != null) {
                anim.stop();
            }
        }
        POP_ANIMS.clear();
    }

    /**
     * Configures Material 3 Expressive progressive distance focus, blur, alignment, typography, and colors.
     * When active is false, LyricsFx runs its original non-M3E path with zero impact on other themes or LyricFy.
     */
    public static void setM3eOptions(boolean active, boolean blurInactive, boolean wordSweep, boolean centered,
                                     float textSp, int primaryColor, int onSurfaceColor, int onSurfaceVarColor) {
        boolean wasActive = m3eActive;
        m3eActive = active;
        m3eBlurInactive = blurInactive;
        m3eWordSweep = wordSweep;
        m3eCentered = centered;
        m3eTextSp = clamp(textSp, 18f, 28f);
        m3ePrimaryColor = primaryColor;
        m3eOnSurfaceColor = onSurfaceColor;
        m3eOnSurfaceVarColor = onSurfaceVarColor;
        if (wasActive && !active) {
            stopM3eFocusLoop();
            M3E_LINES.clear();
        }
    }

    /** A theme may put the lines at the end too (P-243): "centered" of setM3eOptions knows only the other two. */
    public static void setM3eEnd(boolean end) {
        m3eEnd = end;
    }

    /** Propagates graphics/power cuts so M3E blur & motion respect cut_blur / cut_motion even from Frame.java. */
    public static void setM3ePowerCuts(boolean cutBlur, boolean cutMotion) {
        m3eCutBlur = cutBlur;
        m3eCutMotion = cutMotion;
    }

    /**
     * Applies or clears M3E typography (18..28sp), alignment (left/center), optional word-sweep flags,
     * and soft top/bottom fade masks (11% top, 16% bottom) on a client LyricsView.
     * All 13.2-only fields are guarded via reflection so AyuGram 13.1.1 never crashes.
     */
    public static void applyM3eLyricsView(View lyricsView) {
        if (lyricsView == null) {
            return;
        }
        try {
            @SuppressWarnings("unchecked")
            List<? extends View> lines = (List<? extends View>) getFieldValue(lyricsView, "lineViews");
            View credit = (View) getFieldValue(lyricsView, "creditView");
            View scroll = findScrollChild(lyricsView);
            if (!m3eActive) {
                clearFadeMask(scroll);
                if (lines != null) {
                    restoreM3eLines(lines);
                }
                return;
            }
            int mode = m3eCentered ? 1 : m3eEnd ? 2 : 0;
            int gravity = m3eCentered ? Gravity.CENTER_HORIZONTAL : m3eEnd ? Gravity.END : Gravity.START;
            if (lines != null) {
                align(lines, mode);
                for (int i = 0; i < lines.size(); i++) {
                    View line = lines.get(i);
                    if (line != null) {
                        applyLineTypography(line, gravity, m3eTextSp, m3eWordSweep);
                    }
                }
            }
            if (credit instanceof TextView) {
                ((TextView) credit).setGravity(gravity);
                if (m3eOnSurfaceVarColor != 0) {
                    ((TextView) credit).setTextColor(m3eOnSurfaceVarColor);
                }
            }
            applyFadeMask(scroll);
        } catch (Throwable ignored) {
        }
    }

    // =========================================================================
    // Line Focus, Progressive Blur & Wave Scroll
    // =========================================================================

    public static void focus(List<? extends View> lines, int current, boolean blur, float density) {
        if (lines == null) {
            return;
        }
        if (m3eActive) {
            focusM3e(lines, current, blur, density);
            return;
        }
        if (Build.VERSION.SDK_INT < 31) {
            return;
        }
        wave(lines, current, blur, density);
        if (animator != null) {
            animator.cancel();
            animator = null;
        }
        final List<View> moving = new ArrayList<>();
        for (int i = 0; i < lines.size(); i++) {
            View view = lines.get(i);
            int distance = current < 0 ? SIGMA.length - 1 : Math.abs(i - current);
            float target = blur ? SIGMA[Math.min(distance, SIGMA.length - 1)] * density : 0f;
            float[] state = STATE.get(view);
            if (state == null) {
                state = new float[3];
                STATE.put(view, state);
            }
            if (distance > NEAR) {
                state[0] = state[1] = state[2] = target;
                apply(view, target);
                continue;
            }
            state[1] = state[0];
            state[2] = target;
            if (state[1] != state[2]) {
                moving.add(view);
            }
        }
        if (moving.isEmpty()) {
            return;
        }
        ValueAnimator ease = ValueAnimator.ofFloat(0f, 1f);
        ease.setDuration(EASE_MS);
        ease.setInterpolator(new PathInterpolator(0.65f, 0f, 0.35f, 1f));
        ease.addUpdateListener(a -> {
            float t = (float) a.getAnimatedValue();
            for (View view : moving) {
                float[] state = STATE.get(view);
                if (state != null) {
                    state[0] = state[1] + (state[2] - state[1]) * t;
                    apply(view, state[0]);
                }
            }
        });
        animator = ease;
        ease.start();
    }

    /** M3E progressive distance focus (alpha, scale 1.035 active emphasis, and API 31+ progressive blur). */
    private static void focusM3e(List<? extends View> lines, int current, boolean blur, float density) {
        if (animator != null) {
            animator.cancel();
            animator = null;
        }
        boolean motionCut = m3eCutMotion || Spring1D.motionCut();
        if (!motionCut) {
            wave(lines, current, blur, density);
        } else if (waveAnimator != null) {
            waveAnimator.cancel();
            waveAnimator = null;
        }
        boolean allowBlur = blur && m3eBlurInactive && !m3eCutBlur && !motionCut && Build.VERSION.SDK_INT >= 31;
        stopM3eFocusLoop();
        M3E_MOVING.clear();

        View host = null;
        int count = lines.size();
        for (int i = 0; i < count; i++) {
            View view = lines.get(i);
            if (view == null) {
                continue;
            }
            if (host == null && view.isAttachedToWindow()) {
                host = view;
            }
            int w = view.getWidth();
            int h = view.getHeight();
            if (w > 0) {
                view.setPivotX(m3eCentered ? w * 0.5f : 0f);
            }
            if (h > 0) {
                view.setPivotY(h * 0.5f);
            }

            int rawDist;
            float targetAlpha;
            float targetScale;
            float targetBlur;
            boolean isActive = current >= 0 && i == current;
            if (current >= 0) {
                rawDist = Math.abs(i - current);
                int clampedDist = Math.min(3, rawDist);
                if (isActive) {
                    targetAlpha = 1.0f;
                    targetScale = M3E_ACTIVE_SCALE;
                    targetBlur = 0f;
                } else if (i > current) {
                    targetAlpha = M3E_UPCOMING_ALPHA[clampedDist];
                    targetScale = 1.0f;
                    targetBlur = allowBlur ? M3E_BLUR_DP[clampedDist] * density : 0f;
                } else {
                    targetAlpha = M3E_PAST_ALPHA[clampedDist];
                    targetScale = 1.0f;
                    targetBlur = allowBlur ? M3E_BLUR_DP[clampedDist] * density : 0f;
                }
            } else {
                rawDist = i + 1;
                if (blur) {
                    int clampedDist = Math.min(3, rawDist);
                    targetAlpha = M3E_UPCOMING_ALPHA[clampedDist];
                    targetScale = 1.0f;
                    targetBlur = allowBlur ? M3E_BLUR_DP[clampedDist] * density : 0f;
                } else {
                    targetAlpha = M3E_UNSYNCED_ALPHA;
                    targetScale = 1.0f;
                    targetBlur = 0f;
                }
            }

            if (view instanceof TextView && m3eOnSurfaceColor != 0 && m3eOnSurfaceVarColor != 0) {
                ((TextView) view).setTextColor(isActive ? m3eOnSurfaceColor : m3eOnSurfaceVarColor);
            }

            LineFocus lf = M3E_LINES.get(view);
            if (lf == null) {
                lf = new LineFocus(view, view.getAlpha(), view.getScaleX(), 0f);
                M3E_LINES.put(view, lf);
            }
            if (rawDist > NEAR || motionCut || !view.isAttachedToWindow()) {
                lf.snap(targetAlpha, targetScale, targetBlur);
                lf.apply(view);
            } else {
                lf.setTargets(targetAlpha, targetScale, targetBlur);
                if (!lf.isSettled()) {
                    M3E_MOVING.add(lf);
                } else {
                    lf.apply(view);
                }
            }
        }

        if (!M3E_MOVING.isEmpty() && host != null) {
            m3eFocusHost = new WeakReference<>(host);
            m3eFocusScheduled = true;
            m3eFocusLastMs = 0;
            host.postOnAnimation(M3E_FOCUS_TICK);
        } else if (!M3E_MOVING.isEmpty()) {
            for (int i = 0; i < M3E_MOVING.size(); i++) {
                LineFocus lf = M3E_MOVING.get(i);
                View v = lf.viewRef.get();
                lf.snapToTargets();
                if (v != null) {
                    lf.apply(v);
                }
            }
            M3E_MOVING.clear();
        }
    }

    private static void stopM3eFocusLoop() {
        View host = m3eFocusHost != null ? m3eFocusHost.get() : null;
        if (host != null) {
            host.removeCallbacks(M3E_FOCUS_TICK);
        }
        m3eFocusHost = null;
        m3eFocusScheduled = false;
        m3eFocusLastMs = 0;
        M3E_MOVING.clear();
    }

    private static void stepM3eFocus() {
        View host = m3eFocusHost != null ? m3eFocusHost.get() : null;
        if (!m3eActive || host == null || !host.isAttachedToWindow() || M3E_MOVING.isEmpty()) {
            m3eFocusLastMs = 0;
            M3E_MOVING.clear();
            return;
        }
        long now = SystemClock.uptimeMillis();
        float dt = m3eFocusLastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - m3eFocusLastMs) / 1000f));
        m3eFocusLastMs = now;

        boolean anyMoving = false;
        for (int i = M3E_MOVING.size() - 1; i >= 0; i--) {
            LineFocus lf = M3E_MOVING.get(i);
            View v = lf.viewRef.get();
            if (v == null || !v.isAttachedToWindow()) {
                M3E_MOVING.remove(i);
                continue;
            }
            boolean moving = lf.step(dt);
            lf.apply(v);
            if (moving) {
                anyMoving = true;
            } else {
                M3E_MOVING.remove(i);
            }
        }
        if (anyMoving && host.isShown()) {
            m3eFocusScheduled = true;
            host.postOnAnimation(M3E_FOCUS_TICK);
        } else {
            if (anyMoving) {
                for (int i = 0; i < M3E_MOVING.size(); i++) {
                    LineFocus lf = M3E_MOVING.get(i);
                    View v = lf.viewRef.get();
                    lf.snapToTargets();
                    if (v != null) {
                        lf.apply(v);
                    }
                }
            }
            M3E_MOVING.clear();
            m3eFocusLastMs = 0;
        }
    }

    private static final class LineFocus {
        final WeakReference<View> viewRef;
        final Spring1D alpha;
        final Spring1D scale;
        final Spring1D blur;
        float lastAlpha = -1f;
        float lastScale = -1f;
        float lastBlur = -1f;

        LineFocus(View view, float initAlpha, float initScale, float initBlur) {
            this.viewRef = new WeakReference<>(view);
            this.alpha = Spring1D.create(clamp01(initAlpha), Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
            this.scale = Spring1D.create(Math.max(0.5f, initScale), Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
            this.blur = Spring1D.create(Math.max(0f, initBlur), Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        }

        void setTargets(float a, float s, float b) {
            alpha.setTarget(a);
            scale.setTarget(s);
            blur.setTarget(b);
        }

        void snap(float a, float s, float b) {
            alpha.snap(a);
            scale.snap(s);
            blur.snap(b);
        }

        void snapToTargets() {
            alpha.snap(alpha.target);
            scale.snap(scale.target);
            blur.snap(blur.target);
        }

        boolean isSettled() {
            return alpha.isSettled() && scale.isSettled() && blur.isSettled();
        }

        boolean step(float dt) {
            boolean m = alpha.step(dt);
            if (scale.step(dt)) {
                m = true;
            }
            if (blur.step(dt)) {
                m = true;
            }
            return m;
        }

        void apply(View view) {
            float a = clamp01(alpha.value);
            if (Math.abs(a - lastAlpha) >= 0.002f) {
                lastAlpha = a;
                view.setAlpha(a);
            }
            float s = Math.max(0.5f, scale.value);
            if (Math.abs(s - lastScale) >= 0.001f) {
                lastScale = s;
                view.setScaleX(s);
                view.setScaleY(s);
            }
            if (Build.VERSION.SDK_INT >= 31) {
                float b = Math.max(0f, blur.value);
                if (Math.abs(b - lastBlur) >= 0.08f || (b == 0f && lastBlur > 0f)) {
                    lastBlur = b;
                    applyM3eBlur(view, b);
                }
            }
        }
    }

    /**
     * The liquid move, Mornye's LyricScrollMotion: the rows after the new line trail the scroll and catch up on a
     * spring, each 35 ms later than the one above it, so the list flows instead of sliding as one piece.
     */
    private static void wave(List<? extends View> lines, int current, boolean live, float density) {
        int previous = waveLines == lines ? waveCurrent : -1;
        waveLines = lines;
        waveCurrent = current;
        if (waveAnimator != null) {
            waveAnimator.cancel();
            waveAnimator = null;
        }
        final int size = lines.size();
        float moved = 0f;
        if (live && previous >= 0 && current >= 0 && current < size && previous < size && Math.abs(current - previous) <= 2) {
            float limit = 96f * density;
            moved = Math.max(-limit, Math.min(limit, lines.get(current).getTop() - lines.get(previous).getTop()));
        }
        final float distance = moved;
        final List<View> rows = new ArrayList<>();
        final List<Float> starts = new ArrayList<>();
        final List<Integer> after = new ArrayList<>();
        for (int i = 0; i < size; i++) {
            View view = lines.get(i);
            int below = current >= 0 ? i - current : 0;
            float start = view.getTranslationY();
            if (start != 0f || (distance != 0f && below > 0 && below <= WAVE_ROWS)) {
                rows.add(view);
                starts.add(start);
                after.add(below);
            }
        }
        if (rows.isEmpty()) {
            return;
        }
        ValueAnimator flow = ValueAnimator.ofFloat(0f, WAVE_MS / 1000f);
        flow.setDuration(WAVE_MS);
        flow.setInterpolator(new LinearInterpolator());
        flow.addUpdateListener(a -> {
            float t = (float) a.getAnimatedValue();
            float scroll = scrollCurve(t);
            boolean last = a.getAnimatedFraction() >= 1f;
            for (int n = 0; n < rows.size(); n++) {
                float offset = starts.get(n) * (1f - scroll);
                int below = after.get(n);
                if (below > 0 && below <= WAVE_ROWS && distance != 0f) {
                    float delay = Math.min(below, 6) * 0.035f;
                    offset += distance * (scroll - (t <= delay ? 0f : follow(t - delay)));
                }
                rows.get(n).setTranslationY(last ? 0f : offset);
            }
        });
        waveAnimator = flow;
        flow.start();
    }

    /** Critically damped, stiffness 196, reaching exactly 1 at 550 ms. */
    private static float scrollCurve(float t) {
        return Math.min(1f, critical(t) / critical(0.55f));
    }

    private static float critical(float t) {
        return 1f - (float) Math.exp(-14f * t) * (1f + 14f * t);
    }

    /** Stiffness 121, damping ratio 0.85: the small overshoot is the liquid part. */
    private static float follow(float t) {
        float decay = 0.85f * 11f;
        float wave = 11f * (float) Math.sqrt(1f - 0.85f * 0.85f);
        return 1f - (float) Math.exp(-decay * t) * ((float) Math.cos(wave * t) + decay / wave * (float) Math.sin(wave * t));
    }

    private static void apply(View view, float radius) {
        if (Build.VERSION.SDK_INT < 31) {
            return;
        }
        view.setRenderEffect(radius < 0.5f ? null : RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.DECAL));
    }

    private static void applyM3eBlur(View view, float radius) {
        if (Build.VERSION.SDK_INT < 31) {
            return;
        }
        if (radius < 0.2f) {
            view.setRenderEffect(null);
        } else {
            float safe = Math.max(0.25f, radius);
            view.setRenderEffect(RenderEffect.createBlurEffect(safe, safe, Shader.TileMode.DECAL));
        }
    }

    /** 0 left, 1 center, 2 right; the line's focus scale grows from the same side. */
    public static void align(List<? extends View> lines, final int mode) {
        if (lines == null) {
            return;
        }
        int gravity = mode == 1 ? Gravity.CENTER_HORIZONTAL : mode == 2 ? Gravity.END : Gravity.START;
        for (final View view : lines) {
            if (view == null) {
                continue;
            }
            if (view instanceof TextView) {
                ((TextView) view).setGravity(gravity);
            } else if (view instanceof ViewGroup) {
                ViewGroup group = (ViewGroup) view;
                for (int c = 0; c < group.getChildCount(); c++) {
                    View child = group.getChildAt(c);
                    if (child instanceof TextView) {
                        ((TextView) child).setGravity(gravity);
                    }
                }
            }
            view.post(() -> {
                view.setPivotX(mode == 0 ? 0f : mode == 2 ? view.getWidth() : view.getWidth() / 2f);
                if (view.getHeight() > 0) {
                    view.setPivotY(view.getHeight() / 2f);
                }
            });
        }
        // the three dots of a pause fill their row and draw from its left edge: only a row as wide as they are can move
        if (!lines.isEmpty() && lines.get(0) != null && lines.get(0).getParent() instanceof ViewGroup) {
            ViewGroup column = (ViewGroup) lines.get(0).getParent();
            for (int i = 0; i < column.getChildCount(); i++) {
                View child = column.getChildAt(i);
                if ("DotsView".equals(child.getClass().getSimpleName()) && child.getLayoutParams() instanceof LinearLayout.LayoutParams) {
                    LinearLayout.LayoutParams place = (LinearLayout.LayoutParams) child.getLayoutParams();
                    place.width = mode == 0 ? ViewGroup.LayoutParams.MATCH_PARENT : Math.round(DOTS_WIDTH_DP * child.getResources().getDisplayMetrics().density);
                    place.gravity = gravity;
                    child.setLayoutParams(place);
                }
            }
        }
    }

    // =========================================================================
    // M3E Typography & Soft Top/Bottom Fade Masks (11% top, 16% bottom)
    // =========================================================================

    private static void applyLineTypography(View line, int gravity, float textSp, boolean wordSweep) {
        if (line instanceof TextView) {
            TextView tv = (TextView) line;
            if (tv.getTag(TAG_ORIG_TYPO) == null) {
                tv.setTag(TAG_ORIG_TYPO, new float[]{tv.getTextSize(), tv.getLineSpacingExtra(), tv.getLineSpacingMultiplier()});
            }
            tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, textSp);
            tv.setLineSpacing(0f, M3E_LINE_MULT);
            tv.setGravity(gravity);
            return;
        }
        if (line instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) line;
            boolean mainDone = false;
            for (int i = 0; i < vg.getChildCount(); i++) {
                View child = vg.getChildAt(i);
                if (child instanceof TextView) {
                    TextView tv = (TextView) child;
                    if (tv.getTag(TAG_ORIG_TYPO) == null) {
                        tv.setTag(TAG_ORIG_TYPO, new float[]{tv.getTextSize(), tv.getLineSpacingExtra(), tv.getLineSpacingMultiplier()});
                    }
                    tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, mainDone ? Math.max(12f, textSp * 0.68f) : textSp);
                    tv.setLineSpacing(0f, M3E_LINE_MULT);
                    tv.setGravity(gravity);
                    mainDone = true;
                }
            }
        }
        // Guard optional 13.2 custom line view methods/fields (no-op on 13.1.1 or standard TextViews).
        invokeIfPresent(line, "setWordSweep", boolean.class, wordSweep);
    }

    private static void restoreM3eLines(List<? extends View> lines) {
        for (int i = 0; i < lines.size(); i++) {
            View line = lines.get(i);
            if (line == null) {
                continue;
            }
            line.setScaleX(1f);
            line.setScaleY(1f);
            line.setAlpha(1f);
            if (Build.VERSION.SDK_INT >= 31) {
                line.setRenderEffect(null);
            }
            restoreSingleText(line);
            if (line instanceof ViewGroup) {
                ViewGroup vg = (ViewGroup) line;
                for (int c = 0; c < vg.getChildCount(); c++) {
                    restoreSingleText(vg.getChildAt(c));
                }
            }
        }
    }

    private static void restoreSingleText(View view) {
        if (!(view instanceof TextView)) {
            return;
        }
        Object orig = view.getTag(TAG_ORIG_TYPO);
        if (orig instanceof float[]) {
            float[] vals = (float[]) orig;
            TextView tv = (TextView) view;
            tv.setTextSize(TypedValue.COMPLEX_UNIT_PX, vals[0]);
            tv.setLineSpacing(vals[1], vals[2]);
            view.setTag(TAG_ORIG_TYPO, null);
        }
    }

    private static View findScrollChild(View lyricsView) {
        Object reflected = getFieldValue(lyricsView, "scrollView");
        if (reflected instanceof View) {
            return (View) reflected;
        }
        if (lyricsView instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) lyricsView;
            for (int i = 0; i < vg.getChildCount(); i++) {
                View child = vg.getChildAt(i);
                if (child instanceof ScrollView) {
                    return child;
                }
            }
        }
        return null;
    }

    private static void applyFadeMask(View scroll) {
        if (scroll == null) {
            return;
        }
        if (scroll.getTag(TAG_ORIG_FADE) == null) {
            scroll.setTag(TAG_ORIG_FADE, new int[]{
                    scroll.isVerticalFadingEdgeEnabled() ? 1 : 0,
                    scroll.getVerticalFadingEdgeLength()
            });
        }
        if (scroll.getTag(TAG_FADE_LISTENER) instanceof View.OnLayoutChangeListener) {
            updateFadeMaskForHeight(scroll);
            return;
        }
        final View.OnLayoutChangeListener listener = (v, l, t, r, b, ol, ot, or, ob) -> {
            if ((b - t) != (ob - ot)) {
                updateFadeMaskForHeight(v);
            }
        };
        scroll.addOnLayoutChangeListener(listener);
        scroll.setTag(TAG_FADE_LISTENER, listener);
        updateFadeMaskForHeight(scroll);
    }

    private static void updateFadeMaskForHeight(View scroll) {
        int h = scroll.getHeight();
        if (h <= 0) {
            return;
        }
        int key = (h << 1) | (m3eCutBlur ? 1 : 0);
        Object last = scroll.getTag(TAG_FADE_KEY);
        if (last instanceof Integer && (Integer) last == key) {
            return;
        }
        scroll.setTag(TAG_FADE_KEY, key);
        if (Build.VERSION.SDK_INT >= 33 && !m3eCutBlur) {
            Api33Fade.apply(scroll, h, h * M3E_FADE_TOP_RATIO, h * M3E_FADE_BOTTOM_RATIO);
            scroll.setVerticalFadingEdgeEnabled(false);
        } else {
            if (Build.VERSION.SDK_INT >= 31) {
                scroll.setRenderEffect(null);
            }
            scroll.setVerticalFadingEdgeEnabled(true);
            scroll.setFadingEdgeLength(Math.max(1, Math.round(h * 0.135f)));
        }
    }

    private static void clearFadeMask(View scroll) {
        if (scroll == null) {
            return;
        }
        scroll.setTag(TAG_FADE_KEY, null);
        Object listener = scroll.getTag(TAG_FADE_LISTENER);
        if (listener instanceof View.OnLayoutChangeListener) {
            scroll.removeOnLayoutChangeListener((View.OnLayoutChangeListener) listener);
            scroll.setTag(TAG_FADE_LISTENER, null);
        }
        if (Build.VERSION.SDK_INT >= 31) {
            scroll.setRenderEffect(null);
        }
        Object orig = scroll.getTag(TAG_ORIG_FADE);
        if (orig instanceof int[]) {
            int[] state = (int[]) orig;
            scroll.setVerticalFadingEdgeEnabled(state[0] != 0);
            scroll.setFadingEdgeLength(state[1]);
            scroll.setTag(TAG_ORIG_FADE, null);
        }
    }

    /** Isolated API 33+ RuntimeShader helper so older Android runtimes never fail class verification. */
    private static final class Api33Fade {
        private static final String SHADER_SRC =
                "uniform shader content;\n"
                + "uniform float h;\n"
                + "uniform float top;\n"
                + "uniform float bottom;\n"
                + "half4 main(float2 p) {\n"
                + "  float a = smoothstep(0.0, top, p.y) * (1.0 - smoothstep(h - bottom, h, p.y));\n"
                + "  return content.eval(p) * a;\n"
                + "}\n";

        static void apply(View view, float h, float topPx, float bottomPx) {
            if (Build.VERSION.SDK_INT < 33 || h <= 0f) {
                return;
            }
            try {
                RuntimeShader shader = new RuntimeShader(SHADER_SRC);
                shader.setFloatUniform("h", h);
                shader.setFloatUniform("top", Math.max(1f, Math.min(topPx, h * 0.45f)));
                shader.setFloatUniform("bottom", Math.max(1f, Math.min(bottomPx, h * 0.45f)));
                view.setRenderEffect(RenderEffect.createRuntimeShaderEffect(shader, "content"));
            } catch (Throwable ignored) {
            }
        }
    }

    // =========================================================================
    // M3E Thin Interactive Progress Bar (4dp rest -> 6dp drag + primary dot)
    // =========================================================================

    /**
     * Attaches an allocation-free M3E thin interactive progress bar inside holder (never returned to Python).
     * onLive fires on down and meaningful drag movement; onDone fires on release/cancel.
     */
    public static void attachM3eProgress(ViewGroup holder, int primaryColor, int trackColor,
                                         Runnable onLive, Runnable onDone) {
        if (holder == null) {
            return;
        }
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        if (view == null) {
            removeStaleByName(holder, M3eProgressView.class.getName());
            view = new M3eProgressView(holder.getContext());
            holder.addView(view, M3eShapes.makeLayoutParams(holder, ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER));
        }
        view.configure(primaryColor, trackColor, onLive, onDone);
    }

    public static void setM3eProgress(ViewGroup holder, float fraction) {
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        if (view != null) {
            view.setExternalProgress(fraction);
        }
    }

    public static float getM3eProgress(ViewGroup holder) {
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        return view != null ? view.getFraction() : 0f;
    }

    public static boolean wasM3eProgressCommitted(ViewGroup holder) {
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        return view != null && view.wasCommitted();
    }

    public static boolean isM3eProgressDragging(ViewGroup holder) {
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        return view != null && view.isDragging();
    }

    public static void setM3eProgressColors(ViewGroup holder, int primaryColor, int trackColor) {
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        if (view != null) {
            view.setColors(primaryColor, trackColor);
        }
    }

    public static void releaseM3eProgress(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        M3eProgressView view = findChild(holder, M3eProgressView.class);
        if (view != null) {
            view.clearCallbacks();
        }
        removeStaleByName(holder, M3eProgressView.class.getName());
    }

    private static final class M3eProgressView extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF trackRect = new RectF();
        private final RectF fillRect = new RectF();
        private final Spring1D dragSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final float dp;

        private float fraction;
        private float externalFraction;
        private float lastLiveFraction = -1f;
        private boolean dragging;
        private boolean committed;
        private long lastMs;
        private Runnable onLive;
        private Runnable onDone;

        M3eProgressView(Context context) {
            super(context);
            dp = context.getResources().getDisplayMetrics().density;
            trackPaint.setStyle(Paint.Style.FILL);
            fillPaint.setStyle(Paint.Style.FILL);
            setWillNotDraw(false);
            setClickable(true);
        }

        void configure(int primaryColor, int trackColor, Runnable liveCb, Runnable doneCb) {
            onLive = liveCb;
            onDone = doneCb;
            setColors(primaryColor, trackColor);
        }

        void clearCallbacks() {
            onLive = null;
            onDone = null;
            dragging = false;
            lastMs = 0;
        }

        void setColors(int primaryColor, int trackColor) {
            boolean changed = fillPaint.getColor() != primaryColor || trackPaint.getColor() != trackColor;
            fillPaint.setColor(primaryColor);
            trackPaint.setColor(trackColor);
            if (changed) {
                invalidate();
            }
        }

        void setExternalProgress(float value) {
            float clamped = clamp01(value);
            externalFraction = clamped;
            if (!dragging && Math.abs(clamped - fraction) >= 0.0005f) {
                fraction = clamped;
                invalidate();
            }
        }

        float getFraction() {
            return fraction;
        }

        boolean wasCommitted() {
            return committed;
        }

        boolean isDragging() {
            return dragging;
        }

        private float fractionForX(float x) {
            float pad = 5f * dp;
            float span = Math.max(1f, getWidth() - 2f * pad);
            return clamp01((x - pad) / span);
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            if (!isEnabled()) {
                return false;
            }
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_DOWN) {
                ViewParent parent = getParent();
                if (parent != null) {
                    parent.requestDisallowInterceptTouchEvent(true);
                }
                dragging = true;
                committed = false;
                fraction = fractionForX(event.getX());
                lastLiveFraction = fraction;
                dragSpring.setTarget(1f);
                lastMs = 0;
                postInvalidateOnAnimation();
                if (onLive != null) {
                    onLive.run();
                }
                return true;
            }
            if (!dragging) {
                return false;
            }
            if (action == MotionEvent.ACTION_MOVE) {
                float next = fractionForX(event.getX());
                if (Math.abs(next - fraction) >= 0.0005f) {
                    fraction = next;
                    invalidate();
                }
                if (onLive != null && Math.abs(next - lastLiveFraction) >= 0.004f) {
                    lastLiveFraction = next;
                    onLive.run();
                }
                return true;
            }
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                boolean isCommit = action == MotionEvent.ACTION_UP;
                if (isCommit) {
                    fraction = fractionForX(event.getX());
                    externalFraction = fraction;
                } else {
                    fraction = externalFraction;
                }
                dragging = false;
                committed = isCommit;
                dragSpring.setTarget(0f);
                lastMs = 0;
                postInvalidateOnAnimation();
                if (onDone != null) {
                    onDone.run();
                }
                return true;
            }
            return true;
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            dragging = false;
            lastMs = 0;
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
            boolean moving = dragSpring.step(dt);

            float dragT = Math.max(0f, dragSpring.value);
            float pad = 5f * dp;
            float left = pad;
            float right = Math.max(left + 1f, w - pad);
            float midY = h * 0.5f;
            float trackH = (4f + 2f * Math.min(1.2f, dragT)) * dp;
            float radius = trackH * 0.5f;

            trackRect.set(left, midY - radius, right, midY + radius);
            canvas.drawRoundRect(trackRect, radius, radius, trackPaint);

            float fillRight = left + (right - left) * clamp01(fraction);
            if (fillRight > left + 0.5f) {
                fillRect.set(left, midY - radius, fillRight, midY + radius);
                canvas.drawRoundRect(fillRect, radius, radius, fillPaint);
            }

            // Interactive scrub dot (0 at rest -> 5dp radius / 10dp diameter while dragging).
            float dotR = 4f * dp * Math.min(1.25f, dragT * 1.25f);
            if (dotR > 0.5f) {
                canvas.drawCircle(fillRight, midY, dotR, fillPaint);
            }

            if (moving && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }

    // =========================================================================
    // M3E Spring Animators (Context Menu, Auto-Immersive Chrome, Swipe, Pop)
    // =========================================================================

    /** Spring-opens or spring-closes the M3E lyrics context menu (Fast Spatial scale/slide + Default Effects alpha). */
    public static void animateM3eMenu(View menuView, boolean open, Runnable onClosed) {
        if (menuView == null) {
            return;
        }
        MenuAnim anim = MENU_ANIMS.get(menuView);
        if (anim == null) {
            anim = new MenuAnim(menuView);
            MENU_ANIMS.put(menuView, anim);
        }
        anim.setOpen(open, onClosed);
    }

    public static void releaseM3eMenu(View menuView) {
        if (menuView == null) {
            return;
        }
        MenuAnim anim = MENU_ANIMS.remove(menuView);
        if (anim != null) {
            anim.stop();
        }
    }

    private static final class MenuAnim {
        private final WeakReference<View> viewRef;
        private final float dp;
        private final Spring1D spatial = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D alpha = Spring1D.create(0f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        private boolean open;
        private boolean scheduled;
        private long lastMs;
        private Runnable onClosed;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                step();
            }
        };

        MenuAnim(View view) {
            viewRef = new WeakReference<>(view);
            dp = view.getResources().getDisplayMetrics().density;
        }

        void setOpen(boolean wantOpen, Runnable closedCb) {
            open = wantOpen;
            onClosed = closedCb;
            View v = viewRef.get();
            if (v == null) {
                return;
            }
            if (open) {
                v.setVisibility(View.VISIBLE);
            }
            float target = open ? 1f : 0f;
            if (Spring1D.motionCut() || !v.isAttachedToWindow()) {
                spatial.snap(target);
                alpha.snap(target);
                apply(v);
                finishIfClosed(v);
                return;
            }
            spatial.setTarget(target);
            alpha.setTarget(target);
            if (!scheduled) {
                scheduled = true;
                lastMs = 0;
                v.postOnAnimation(tick);
            }
        }

        void stop() {
            View v = viewRef.get();
            if (v != null) {
                v.removeCallbacks(tick);
            }
            scheduled = false;
            lastMs = 0;
            onClosed = null;
        }

        private void step() {
            View v = viewRef.get();
            if (v == null || !v.isAttachedToWindow()) {
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = spatial.step(dt);
            if (alpha.step(dt)) {
                moving = true;
            }
            apply(v);
            if (moving && v.isShown()) {
                scheduled = true;
                v.postOnAnimation(tick);
            } else {
                if (moving) {
                    spatial.snap(spatial.target);
                    alpha.snap(alpha.target);
                    apply(v);
                }
                lastMs = 0;
                finishIfClosed(v);
            }
        }

        private void apply(View v) {
            int w = v.getWidth();
            if (w > 0) {
                v.setPivotX(w);
            }
            v.setPivotY(0f);
            float lm = Math.max(0f, spatial.value);
            float sc = Math.max(0.06f, 0.86f + 0.14f * lm);
            v.setScaleX(sc);
            v.setScaleY(sc);
            v.setTranslationY(-10f * dp * (1f - lm));
            v.setAlpha(clamp01(alpha.value));
        }

        private void finishIfClosed(View v) {
            if (!open && alpha.value <= 0.01f) {
                v.setVisibility(View.INVISIBLE);
                Runnable cb = onClosed;
                onClosed = null;
                if (cb != null) {
                    cb.run();
                }
            }
        }
    }

    /** Spring-fades & slides the M3E lyrics top bar and thin progress bar for Auto-Immersive mode. */
    public static void animateM3eChrome(View topBar, View progressWrap, boolean hidden) {
        if (topBar == null) {
            return;
        }
        ChromeAnim anim = CHROME_ANIMS.get(topBar);
        if (anim == null) {
            anim = new ChromeAnim(topBar, progressWrap);
            CHROME_ANIMS.put(topBar, anim);
        } else {
            anim.setProgressWrap(progressWrap);
        }
        anim.setHidden(hidden);
    }

    public static void releaseM3eChrome(View topBar) {
        if (topBar == null) {
            return;
        }
        ChromeAnim anim = CHROME_ANIMS.remove(topBar);
        if (anim != null) {
            anim.stop();
        }
    }

    private static final class ChromeAnim {
        private final WeakReference<View> topRef;
        private WeakReference<View> progRef;
        private final float dp;
        private final Spring1D spatial = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D alpha = Spring1D.create(0f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                step();
            }
        };

        ChromeAnim(View topBar, View progressWrap) {
            topRef = new WeakReference<>(topBar);
            progRef = new WeakReference<>(progressWrap);
            dp = topBar.getResources().getDisplayMetrics().density;
        }

        void setProgressWrap(View progressWrap) {
            progRef = new WeakReference<>(progressWrap);
        }

        void setHidden(boolean hidden) {
            View top = topRef.get();
            if (top == null) {
                return;
            }
            float target = hidden ? 1f : 0f;
            if (Spring1D.motionCut() || !top.isAttachedToWindow()) {
                spatial.snap(target);
                alpha.snap(target);
                apply(top, progRef.get());
                return;
            }
            spatial.setTarget(target);
            alpha.setTarget(target);
            if (!scheduled) {
                scheduled = true;
                lastMs = 0;
                top.postOnAnimation(tick);
            }
        }

        void stop() {
            View top = topRef.get();
            if (top != null) {
                top.removeCallbacks(tick);
            }
            scheduled = false;
            lastMs = 0;
        }

        private void step() {
            View top = topRef.get();
            if (top == null || !top.isAttachedToWindow()) {
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = spatial.step(dt);
            if (alpha.step(dt)) {
                moving = true;
            }
            apply(top, progRef.get());
            if (moving && top.isShown()) {
                scheduled = true;
                top.postOnAnimation(tick);
            } else {
                if (moving) {
                    spatial.snap(spatial.target);
                    alpha.snap(alpha.target);
                    apply(top, progRef.get());
                }
                lastMs = 0;
            }
        }

        private void apply(View top, View prog) {
            float imm = clamp(spatial.value, 0f, 1.15f);
            float vis = clamp01(1f - alpha.value);
            top.setTranslationY(-28f * dp * imm);
            top.setAlpha(vis);
            if (prog != null) {
                prog.setTranslationY(-20f * dp * imm);
                prog.setAlpha(vis);
            }
        }
    }

    /** Updates lyrics content transform and prev/next floating preview pills while dragging horizontally. */
    public static void dragM3eSwipe(View content, View pillPrev, View pillNext, float pullPx,
                                    boolean hasPrev, boolean hasNext) {
        if (content == null) {
            return;
        }
        SwipeAnim anim = SWIPE_ANIMS.get(content);
        if (anim != null) {
            anim.stop();
        }
        float dp = content.getResources().getDisplayMetrics().density;
        applySwipeVisuals(content, pillPrev, pillNext, pullPx, dp, hasPrev, hasNext, 1f);
    }

    /**
     * Springs horizontal lyrics swipe back to 0 (on cancel) or slides incoming track from startPx to 0 (on commit),
     * while smoothly fading out preview pills in Java DEX with zero Python callbacks.
     */
    public static void settleM3eSwipe(View content, View pillPrev, View pillNext, float startPx, boolean committed) {
        if (content == null) {
            return;
        }
        SwipeAnim anim = SWIPE_ANIMS.get(content);
        if (anim == null) {
            anim = new SwipeAnim(content);
            SWIPE_ANIMS.put(content, anim);
        }
        anim.settle(pillPrev, pillNext, committed ? startPx : content.getTranslationX());
    }

    public static void releaseM3eSwipe(View content) {
        if (content == null) {
            return;
        }
        SwipeAnim anim = SWIPE_ANIMS.remove(content);
        if (anim != null) {
            anim.stop();
        }
        content.setTranslationX(0f);
        content.setScaleX(1f);
        content.setScaleY(1f);
        content.setAlpha(1f);
    }

    private static void applySwipeContent(View content, float lx, float dp) {
        float ratio = clamp01(Math.abs(lx) / Math.max(1f, 180f * dp));
        if (Math.abs(lx) > 0.2f) {
            float sc = 1f - 0.04f * ratio;
            content.setTranslationX(lx);
            content.setScaleX(sc);
            content.setScaleY(sc);
            content.setAlpha(1f - 0.45f * ratio);
        } else {
            content.setTranslationX(0f);
            content.setScaleX(1f);
            content.setScaleY(1f);
            content.setAlpha(1f);
        }
    }

    private static void hidePill(View pill) {
        if (pill != null) {
            pill.setAlpha(0f);
            if (pill.getVisibility() != View.INVISIBLE) {
                pill.setVisibility(View.INVISIBLE);
            }
        }
    }

    private static void applySwipeVisuals(View content, View pillPrev, View pillNext, float lx, float dp,
                                          boolean hasPrev, boolean hasNext, float pillFade) {
        applySwipeContent(content, lx, dp);
        float threshold = 14f * dp;
        float span = Math.max(1f, 56f * dp);
        if (pillPrev != null) {
            float vis = (hasPrev && lx > threshold) ? clamp01((lx - threshold) / span) * pillFade : 0f;
            if (vis > 0.01f) {
                if (pillPrev.getVisibility() != View.VISIBLE) {
                    pillPrev.setVisibility(View.VISIBLE);
                }
                float sc = 0.9f + 0.1f * vis;
                pillPrev.setAlpha(vis);
                pillPrev.setTranslationX((-18f + 18f * vis) * dp);
                pillPrev.setScaleX(sc);
                pillPrev.setScaleY(sc);
            } else {
                hidePill(pillPrev);
            }
        }
        if (pillNext != null) {
            float vis = (hasNext && lx < -threshold) ? clamp01((-lx - threshold) / span) * pillFade : 0f;
            if (vis > 0.01f) {
                if (pillNext.getVisibility() != View.VISIBLE) {
                    pillNext.setVisibility(View.VISIBLE);
                }
                float sc = 0.9f + 0.1f * vis;
                pillNext.setAlpha(vis);
                pillNext.setTranslationX((18f - 18f * vis) * dp);
                pillNext.setScaleX(sc);
                pillNext.setScaleY(sc);
            } else {
                hidePill(pillNext);
            }
        }
    }

    private static final class SwipeAnim {
        private final WeakReference<View> contentRef;
        private WeakReference<View> prevRef;
        private WeakReference<View> nextRef;
        private final float dp;
        private final Spring1D offset = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        private final Spring1D pillFade = Spring1D.create(0f, Spring1D.FAST_EFFECTS_Z, Spring1D.FAST_EFFECTS_K);
        private float prevStartAlpha;
        private float nextStartAlpha;
        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                step();
            }
        };

        SwipeAnim(View content) {
            contentRef = new WeakReference<>(content);
            dp = content.getResources().getDisplayMetrics().density;
        }

        void settle(View pillPrev, View pillNext, float fromPx) {
            prevRef = new WeakReference<>(pillPrev);
            nextRef = new WeakReference<>(pillNext);
            View content = contentRef.get();
            if (content == null) {
                return;
            }
            if (Spring1D.motionCut() || !content.isAttachedToWindow()) {
                offset.snap(0f);
                pillFade.snap(0f);
                applySwipeContent(content, 0f, dp);
                hidePill(pillPrev);
                hidePill(pillNext);
                return;
            }
            offset.snap(fromPx);
            offset.setTarget(0f);
            prevStartAlpha = (pillPrev != null && pillPrev.getVisibility() == View.VISIBLE) ? pillPrev.getAlpha() : 0f;
            nextStartAlpha = (pillNext != null && pillNext.getVisibility() == View.VISIBLE) ? pillNext.getAlpha() : 0f;
            float startPill = (prevStartAlpha > 0.01f || nextStartAlpha > 0.01f) ? 1f : 0f;
            pillFade.snap(startPill);
            pillFade.setTarget(0f);
            if (!scheduled) {
                scheduled = true;
                lastMs = 0;
                content.postOnAnimation(tick);
            }
        }

        void stop() {
            View content = contentRef.get();
            if (content != null) {
                content.removeCallbacks(tick);
            }
            scheduled = false;
            lastMs = 0;
        }

        private void step() {
            View content = contentRef.get();
            if (content == null || !content.isAttachedToWindow()) {
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = offset.step(dt);
            if (pillFade.step(dt)) {
                moving = true;
            }
            View prev = prevRef != null ? prevRef.get() : null;
            View next = nextRef != null ? nextRef.get() : null;
            float fade = clamp01(pillFade.value);
            if (moving && content.isShown()) {
                applySwipeContent(content, offset.value, dp);
                if (prevStartAlpha > 0.01f && prev != null) {
                    float a = prevStartAlpha * fade;
                    if (a > 0.01f) {
                        prev.setAlpha(a);
                        float sc = 0.9f + 0.1f * a;
                        prev.setScaleX(sc);
                        prev.setScaleY(sc);
                    } else {
                        hidePill(prev);
                        prevStartAlpha = 0f;
                    }
                }
                if (nextStartAlpha > 0.01f && next != null) {
                    float a = nextStartAlpha * fade;
                    if (a > 0.01f) {
                        next.setAlpha(a);
                        float sc = 0.9f + 0.1f * a;
                        next.setScaleX(sc);
                        next.setScaleY(sc);
                    } else {
                        hidePill(next);
                        nextStartAlpha = 0f;
                    }
                }
                scheduled = true;
                content.postOnAnimation(tick);
            } else {
                offset.snap(0f);
                pillFade.snap(0f);
                applySwipeContent(content, 0f, dp);
                hidePill(prev);
                hidePill(next);
                lastMs = 0;
            }
        }
    }

    /** Spring pop-in animation (0.86 -> 1.0 scale, 0 -> 1 alpha) when Instrumental view appears. */
    public static void popM3eInstrumental(View instBox) {
        if (instBox == null) {
            return;
        }
        PopAnim anim = POP_ANIMS.get(instBox);
        if (anim == null) {
            anim = new PopAnim(instBox);
            POP_ANIMS.put(instBox, anim);
        }
        anim.start();
    }

    private static final class PopAnim {
        private final WeakReference<View> viewRef;
        private final Spring1D scale = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D alpha = Spring1D.create(1f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                step();
            }
        };

        PopAnim(View view) {
            viewRef = new WeakReference<>(view);
        }

        void start() {
            View v = viewRef.get();
            if (v == null) {
                return;
            }
            if (Spring1D.motionCut() || !v.isAttachedToWindow()) {
                scale.snap(1f);
                alpha.snap(1f);
                v.setScaleX(1f);
                v.setScaleY(1f);
                v.setAlpha(1f);
                return;
            }
            scale.snap(0.86f);
            scale.setTarget(1f);
            alpha.snap(0f);
            alpha.setTarget(1f);
            v.setScaleX(0.86f);
            v.setScaleY(0.86f);
            v.setAlpha(0f);
            if (!scheduled) {
                scheduled = true;
                lastMs = 0;
                v.postOnAnimation(tick);
            }
        }

        void stop() {
            View v = viewRef.get();
            if (v != null) {
                v.removeCallbacks(tick);
            }
            scheduled = false;
            lastMs = 0;
        }

        private void step() {
            View v = viewRef.get();
            if (v == null || !v.isAttachedToWindow()) {
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = scale.step(dt);
            if (alpha.step(dt)) {
                moving = true;
            }
            float sc = Math.max(0.5f, scale.value);
            v.setScaleX(sc);
            v.setScaleY(sc);
            v.setAlpha(clamp01(alpha.value));
            if (moving && v.isShown()) {
                scheduled = true;
                v.postOnAnimation(tick);
            } else {
                v.setScaleX(1f);
                v.setScaleY(1f);
                v.setAlpha(1f);
                lastMs = 0;
            }
        }
    }

    // =========================================================================
    // Blurred Cover Backdrop (unchanged)
    // =========================================================================

    /** The cover made tiny and box-blurred once: drawn large, it costs one bitmap per frame and no blur at all. */
    public static Bitmap backdrop(Bitmap source) {
        if (source == null || source.isRecycled()) {
            return null;
        }
        Bitmap software = source.getConfig() == Bitmap.Config.HARDWARE ? source.copy(Bitmap.Config.ARGB_8888, false) : source;
        if (software == null) {
            return null;
        }
        int size = BACKDROP_SIZE;
        Bitmap small = Bitmap.createScaledBitmap(software, size, size, true);
        int[] pixels = new int[size * size];
        small.getPixels(pixels, 0, size, 0, 0, size, size);
        int[] buffer = new int[pixels.length];
        for (int pass = 0; pass < 2; pass++) {
            box(pixels, buffer, size, 1, size);
            box(buffer, pixels, size, size, 1);
        }
        return Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888);
    }

    /** One direction of a box blur over a square; step walks along the line, next moves to the following line. */
    private static void box(int[] in, int[] out, int size, int step, int next) {
        int span = BACKDROP_RADIUS * 2 + 1;
        for (int line = 0; line < size; line++) {
            int start = line * next;
            int r = 0;
            int g = 0;
            int b = 0;
            for (int i = -BACKDROP_RADIUS; i <= BACKDROP_RADIUS; i++) {
                int c = in[start + clamp(i, size) * step];
                r += (c >> 16) & 255;
                g += (c >> 8) & 255;
                b += c & 255;
            }
            for (int i = 0; i < size; i++) {
                out[start + i * step] = 0xff000000 | ((r / span) << 16) | ((g / span) << 8) | (b / span);
                int gone = in[start + clamp(i - BACKDROP_RADIUS, size) * step];
                int come = in[start + clamp(i + BACKDROP_RADIUS + 1, size) * step];
                r += ((come >> 16) & 255) - ((gone >> 16) & 255);
                g += ((come >> 8) & 255) - ((gone >> 8) & 255);
                b += (come & 255) - (gone & 255);
            }
        }
    }

    private static int clamp(int value, int size) {
        return value < 0 ? 0 : Math.min(value, size - 1);
    }

    /** The blurred cover across the screen, darkened so the words read on a light cover. */
    public static void draw(Canvas canvas, Bitmap backdrop, int width, int height, float alpha, float scrim) {
        if (backdrop != null && !backdrop.isRecycled()) {
            float side = Math.max(width, height);
            RECT.set((width - side) / 2f, (height - side) / 2f, (width + side) / 2f, (height + side) / 2f);
            PAINT.setAlpha((int) (255 * alpha));
            canvas.drawBitmap(backdrop, null, RECT, PAINT);
        }
        canvas.drawColor(Color.argb((int) (255 * scrim * alpha), 0, 0, 0));
    }

    // =========================================================================
    // Private Reflection & Child Utilities
    // =========================================================================

    private static Object getFieldValue(Object obj, String name) {
        if (obj == null || name == null) {
            return null;
        }
        Class<?> cls = obj.getClass();
        String key = cls.getName() + "#" + name;
        Field f;
        if (FIELD_CACHE.containsKey(key)) {
            f = FIELD_CACHE.get(key);
        } else {
            f = findField(cls, name);
            FIELD_CACHE.put(key, f);
        }
        if (f == null) {
            return null;
        }
        try {
            return f.get(obj);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Field findField(Class<?> cls, String name) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {
            }
        }
        return null;
    }

    private static void invokeIfPresent(Object obj, String name, Class<?> argType, Object arg) {
        if (obj == null || name == null) {
            return;
        }
        Class<?> cls = obj.getClass();
        String key = cls.getName() + "#" + name + "(" + argType.getName() + ")";
        Method m;
        if (METHOD_CACHE.containsKey(key)) {
            m = METHOD_CACHE.get(key);
        } else {
            m = null;
            for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
                try {
                    m = c.getDeclaredMethod(name, argType);
                    m.setAccessible(true);
                    break;
                } catch (NoSuchMethodException ignored) {
                }
            }
            METHOD_CACHE.put(key, m);
        }
        if (m != null) {
            try {
                m.invoke(obj, arg);
            } catch (Throwable ignored) {
            }
        }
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

    private static float clamp(float v, float lo, float hi) {
        return v < lo ? lo : (v > hi ? hi : v);
    }

    private static float clamp01(float v) {
        return v < 0f ? 0f : (v > 1f ? 1f : v);
    }
}
