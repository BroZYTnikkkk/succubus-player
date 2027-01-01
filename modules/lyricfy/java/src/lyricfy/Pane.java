// LyricFy for Succubus Player. Cleanroom facade View delegating to Model, Layout, Renderer, and Touch.
package lyricfy;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.os.Looper;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.animation.AccelerateInterpolator;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.LinearInterpolator;
import android.widget.FrameLayout;

import com.exteragram.messenger.player.lyrics.Lyrics;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;

/**
 * External contract facade for succubus.py (Pane.SIGNATURES) and sculpt.Popup (fit).
 * Owns MediaController playback clock interpolation, leave/comingIn transitions, host color sync,
 * and strict lifecycle cleanup on detach/clear.
 */
public final class Pane extends View implements LyricsTouch.Host {

    // Re-exported P_* constants (0..63) + COUNT = 64 for full binary/source compatibility
    public static final int P_BRIGHTNESS = LyricsConfig.P_BRIGHTNESS;
    public static final int P_ANCHOR = LyricsConfig.P_ANCHOR;
    public static final int P_HOLD = LyricsConfig.P_HOLD;
    public static final int P_CURVE = LyricsConfig.P_CURVE;
    public static final int P_FADE_OUT_MS = LyricsConfig.P_FADE_OUT_MS;
    public static final int P_WORD_FADE = LyricsConfig.P_WORD_FADE;
    public static final int P_CHAR_RAMP = LyricsConfig.P_CHAR_RAMP;
    public static final int P_CHAR_RAMP_PCT = LyricsConfig.P_CHAR_RAMP_PCT;
    public static final int P_SCROLL = LyricsConfig.P_SCROLL;
    public static final int P_SLIDE_MS = LyricsConfig.P_SLIDE_MS;
    public static final int P_DECELERATE = LyricsConfig.P_DECELERATE;
    public static final int P_OFFSET = LyricsConfig.P_OFFSET;
    public static final int P_WHEEL = LyricsConfig.P_WHEEL;
    public static final int P_WHEEL_RADIUS = LyricsConfig.P_WHEEL_RADIUS;
    public static final int P_WHEEL_DRIFT = LyricsConfig.P_WHEEL_DRIFT;
    public static final int P_SWEEP_OUT = LyricsConfig.P_SWEEP_OUT;
    public static final int P_SWEEP_EARLY = LyricsConfig.P_SWEEP_EARLY;
    public static final int P_SWEEP_REVERSE = LyricsConfig.P_SWEEP_REVERSE;
    public static final int P_SWEEP_SOFT = LyricsConfig.P_SWEEP_SOFT;
    public static final int P_SWEEP_SOFT_DP = LyricsConfig.P_SWEEP_SOFT_DP;
    public static final int P_SWEEP_CURVE = LyricsConfig.P_SWEEP_CURVE;
    public static final int P_SWEEP_WORD_CURVE = LyricsConfig.P_SWEEP_WORD_CURVE;
    public static final int P_INACTIVE_SCALE = LyricsConfig.P_INACTIVE_SCALE;
    public static final int P_INACTIVE_ALPHA = LyricsConfig.P_INACTIVE_ALPHA;
    public static final int P_BLUR = LyricsConfig.P_BLUR;
    public static final int P_BLUR_DP = LyricsConfig.P_BLUR_DP;
    public static final int P_ALIGN = LyricsConfig.P_ALIGN;
    public static final int P_DUET = LyricsConfig.P_DUET;
    public static final int P_BACKING_ALPHA = LyricsConfig.P_BACKING_ALPHA;
    public static final int P_FOCUS = LyricsConfig.P_FOCUS;
    public static final int P_GAP_DP = LyricsConfig.P_GAP_DP;
    public static final int P_GLOW = LyricsConfig.P_GLOW;
    public static final int P_TEXT_SCALE = LyricsConfig.P_TEXT_SCALE;
    public static final int P_UNFILLED_ALPHA = LyricsConfig.P_UNFILLED_ALPHA;
    public static final int P_PREDICT = LyricsConfig.P_PREDICT;
    public static final int P_SOUNDS = LyricsConfig.P_SOUNDS;
    public static final int P_BACKING_SCALE = LyricsConfig.P_BACKING_SCALE;
    public static final int P_DOUBLE_SEEK = LyricsConfig.P_DOUBLE_SEEK;
    public static final int P_TAP_PAUSE = LyricsConfig.P_TAP_PAUSE;
    public static final int P_SWIPE = LyricsConfig.P_SWIPE;
    public static final int P_SCRUB = LyricsConfig.P_SCRUB;
    public static final int P_SCRUB_HOLD_MS = LyricsConfig.P_SCRUB_HOLD_MS;
    public static final int P_SCRUB_SPEED = LyricsConfig.P_SCRUB_SPEED;
    public static final int P_HAPTIC = LyricsConfig.P_HAPTIC;
    public static final int P_SCRUB_FLAT = LyricsConfig.P_SCRUB_FLAT;
    public static final int P_PILL_OUTLINE = LyricsConfig.P_PILL_OUTLINE;
    public static final int P_PILL_ALPHA = LyricsConfig.P_PILL_ALPHA;
    public static final int P_WIDE_TAP = LyricsConfig.P_WIDE_TAP;
    public static final int P_VIGNETTE = LyricsConfig.P_VIGNETTE;
    public static final int P_DIM = LyricsConfig.P_DIM;
    public static final int P_GRAIN = LyricsConfig.P_GRAIN;
    public static final int P_SHADOW = LyricsConfig.P_SHADOW;
    public static final int P_CAP_FIRST = LyricsConfig.P_CAP_FIRST;
    public static final int P_ALL_CAPS = LyricsConfig.P_ALL_CAPS;
    public static final int P_ALL_CAPS_NO_BG = LyricsConfig.P_ALL_CAPS_NO_BG;
    public static final int P_AUTO_PAUSE = LyricsConfig.P_AUTO_PAUSE;
    public static final int P_FREE_SCROLL_SEC = LyricsConfig.P_FREE_SCROLL_SEC;
    public static final int P_SCROLL_OFFSET = LyricsConfig.P_SCROLL_OFFSET;
    public static final int P_PAUSE_LIT_MS = LyricsConfig.P_PAUSE_LIT_MS;
    public static final int P_PAUSE_DIM_MS = LyricsConfig.P_PAUSE_DIM_MS;
    public static final int P_PAUSE_LIT_CURVE = LyricsConfig.P_PAUSE_LIT_CURVE;
    public static final int P_PAUSE_DIM_CURVE = LyricsConfig.P_PAUSE_DIM_CURVE;
    public static final int P_PILL_PAD_DP = LyricsConfig.P_PILL_PAD_DP;
    public static final int P_PILL_RADIUS_PCT = LyricsConfig.P_PILL_RADIUS_PCT;
    public static final int COUNT = LyricsConfig.COUNT;

    private static final int TAG = 0x4c794679; // "LyFy"
    private static final float FULL_SP = 22f;
    private static final long SAMPLE_MS = 16L;
    private static final long WATCH_MS = 200L;
    private static final long UNFOCUSED_WATCH_MS = 350L;
    private static final long HOST_COLOR_MS = 250L;
    private static final long COME_IN_MS = 400L;
    private static final double RESTART_SEC = 3.0;

    private static final ArrayList<Pane> LIVE = new ArrayList<>();
    private static volatile float glowMultiplier = 1f;
    private static Typeface[] defaultCustomFonts;
    private static Typeface[] defaultInactiveFonts;
    private static String[] defaultActiveFontPaths;
    private static int[] defaultFontWeights;
    private static Field hostColorField;
    private static boolean hostColorLooked;
    private static Field audioPlayerField;
    private static boolean audioPlayerLooked;
    private static Class<?> audioPlayerPosClass;
    private static Method audioPlayerPosMethod;

    static float glowMultiplier() {
        return glowMultiplier;
    }

    // Subsystems
    private final LyricsModel model = new LyricsModel();
    private final FontMorph fontMorph = new FontMorph();
    private final LyricsLayout layout = new LyricsLayout();
    private final LyricsRenderer renderer = new LyricsRenderer();
    private final LyricsTouch touch;

    // Display metrics & fit() popup state
    private float density;
    private final float touchDensity;
    private float smallPx;
    private boolean smallExact;
    private int ownAlign = -1;
    private int pace;
    private boolean full;

    // Text styling state
    private Typeface face;
    private Typeface[] customFonts;
    private Typeface[] inactiveFonts;
    private String[] activeFontPaths;
    private int[] fontWeights;
    private float textPx;
    private int color = 0xFFFFFFFF;
    private long hostColorCheckedAt;

    // Playback clock interpolation
    private double clockBase = -1;
    private long clockAt;
    private long sampledAt;
    private long lastRawMs = -1L;
    private long lastRawAt;
    private String clockSrc = "none";
    private long clockLastStepMs;
    private long clockMaxStepMs;
    private long clockMaxDriftMs;
    private int clockStaleHits;
    private boolean forceNextSample;
    private long lastWakeMs = -1L;
    private boolean playing;
    private float speed = 1f;
    private MessageObject message;
    private long textSong = Long.MIN_VALUE;
    private double heldP = Double.NaN;

    // Leave / coming-in transition state
    private ValueAnimator leaving;
    private ValueAnimator comingIn;
    private float lift;
    private float textFade = 1f;

    // Fallback backdrop overlay (used only when full==true and BackdropView is not separately attached)
    private final Paint fallbackOverlayPaint = new Paint();
    private final Paint fallbackGrainPaint = new Paint();
    private int fallbackVignetteKey = -1;

    private final Runnable paced = new Runnable() {
        @Override
        public void run() {
            forceNextSample = true;
            invalidate();
        }
    };
    private final Runnable watch = new Runnable() {
        @Override
        public void run() {
            if (!isAttachedToWindow() || getVisibility() != VISIBLE || model.rows.isEmpty()) {
                return;
            }
            resetClock(false);
            invalidate();
        }
    };

    private Pane(Context context) {
        super(context);
        density = touchDensity = context.getResources().getDisplayMetrics().density;
        touch = new LyricsTouch(this, model, layout, renderer);
        layout.setFontMorph(fontMorph);
        renderer.setFontMorph(fontMorph);
        if (defaultCustomFonts != null) {
            customFonts = defaultCustomFonts.clone();
            layout.setCustomFonts(customFonts);
            renderer.setCustomFonts(customFonts);
        }
        if (defaultInactiveFonts != null) {
            inactiveFonts = defaultInactiveFonts.clone();
        }
        if (defaultActiveFontPaths != null) {
            activeFontPaths = defaultActiveFontPaths.clone();
        }
        if (defaultFontWeights != null) {
            fontWeights = defaultFontWeights.clone();
        }
        syncFontMorph();
    }

    // -- Static external contract (exact match with succubus.py Pane.SIGNATURES)

    private static Pane find(ViewGroup host) {
        if (host == null) {
            return null;
        }
        final Object tagged = host.getTag(TAG);
        if (tagged instanceof Pane) {
            return (Pane) tagged;
        }
        if (tagged instanceof View) {
            host.removeView((View) tagged);
        }
        if (tagged != null) {
            host.setTag(TAG, null);
        }
        return null;
    }

    public static void show(ViewGroup host, Object lyrics, String credit, Typeface face, float textPx, int color) {
        if (host == null) {
            return;
        }
        Pane pane = find(host);
        if (pane == null) {
            pane = new Pane(host.getContext());
            host.setTag(TAG, pane);
            host.addView(pane, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        pane.stopLeaving(true);
        final boolean comesIn = pane.getVisibility() != VISIBLE && host.isShown();
        pane.setVisibility(VISIBLE);

        // Stay above client's own lyrics, below clickable overlay buttons (full-screen button, etc.)
        final List<View> above = new ArrayList<>();
        for (int i = 0; i < host.getChildCount(); i++) {
            final View child = host.getChildAt(i);
            if (child != pane && child.isClickable()) {
                above.add(child);
            }
        }
        pane.bringToFront();
        for (int i = 0; i < above.size(); i++) {
            above.get(i).bringToFront();
        }

        pane.set((Lyrics) lyrics, credit, face, textPx, color);
        pane.ensureLayout(pane.getWidth());
        if (comesIn) {
            pane.setAlpha(0f);
            pane.animate().alpha(1f).setDuration(COME_IN_MS).start();
        }
    }

    public static void hide(ViewGroup host) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.stopLeaving(false);
            pane.animate().cancel();
            pane.setAlpha(1f);
            pane.setVisibility(GONE);
            pane.clear();
        }
    }

    public static void remove(ViewGroup host) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.clear();
            host.removeView(pane);
            host.setTag(TAG, null);
        }
    }

    public static boolean showing(ViewGroup host) {
        final Pane pane = find(host);
        return pane != null && pane.getVisibility() == VISIBLE && !pane.model.rows.isEmpty();
    }

    public static void color(ViewGroup host, int color) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.recolor(color);
        }
    }

    public static void configure(float[] values) {
        LyricsConfig.configure(values);
        if (values == null) {
            glowMultiplier = 1f;
        } else if (values.length > P_GLOW && Float.isFinite(values[P_GLOW])) {
            glowMultiplier = LyricsConfig.clamp(values[P_GLOW], 0f, 3f);
        }
        BackdropView.invalidateAll();
        for (Pane pane : new ArrayList<>(LIVE)) {
            pane.fallbackVignetteKey = -1;
            pane.renderer.invalidateBlurCache();
            pane.renderer.prepareShaders(pane.color, LyricsConfig.unfilledAlpha());
            pane.renderer.prepareBlurEffects(LyricsConfig.blurDp() * pane.density);
            pane.renderer.prepareGlow(glowMultiplier, pane.density);
            pane.renderer.prepareShadow(LyricsConfig.shadowDp(), pane.density);
            pane.rebuild(null, 0, false);
            pane.ensureLayout(pane.getWidth());
        }
    }

    public static void inset(ViewGroup host, int top, int bottom) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.setPadding(0, top, 0, bottom);
            pane.full = true;
            pane.ensureLayout(pane.getWidth());
            pane.invalidate();
        }
    }

    public static String describe(ViewGroup host, int limit) {
        final Pane pane = find(host);
        if (pane == null) {
            return "no pane";
        }
        final long now = SystemClock.elapsedRealtime();
        final long curSong = songId(MediaController.getInstance());
        final String state = String.format(java.util.Locale.ROOT,
                "\nstate: playing=%s speed=%.2f p=%.3f heldP=%.3f songMatch=%s wakeMs=%d focus=%s fade=%.2f clk=[src=%s step=%d/%dms maxDrift=%dms stale=%d] touch=[%s]",
                pane.playing, pane.speed, pane.clockBase >= 0 ? pane.clockPosition() : -1.0,
                Double.isNaN(pane.heldP) ? -1.0 : pane.heldP,
                curSong == pane.textSong, pane.lastWakeMs, pane.hasWindowFocus(), pane.textFade,
                pane.clockSrc, pane.clockLastStepMs, pane.clockMaxStepMs, pane.clockMaxDriftMs, pane.clockStaleHits,
                pane.touch.describeState(now));
        return pane.model.describe(limit, pane.full) + state;
    }

    public static void syllables(String text, int[] spans) {
        Predict.give(text, spans);
    }

    public static void extras(Object lyrics, String json) {
        LyricsModel.putExtras(lyrics, json);
        if (json != null && Looper.myLooper() == Looper.getMainLooper()) {
            for (Pane pane : new ArrayList<>(LIVE)) {
                if (pane.model.lyrics == lyrics && !pane.model.rows.isEmpty()) {
                    pane.refreshExtras();
                }
            }
        }
    }

    public static void credit(ViewGroup host, String own, String past) {
        final Pane pane = find(host);
        if (pane == null) {
            return;
        }
        pane.layout.linked = LyricsLayout.parseHtml(own);
        pane.layout.pastLinked = LyricsLayout.parseHtml(past);
        if (pane.layout.laidWidth > 0 && !pane.model.rows.isEmpty()) {
            final int inner = Math.max(1, pane.layout.laidWidth - pane.pad() * 2);
            pane.layout.layoutCredits(pane.model, inner, pane.align(), pane.color, pane.density);
        }
        pane.invalidate();
    }

    public static String texts(Object lyrics) {
        return LyricsModel.textsJson(lyrics);
    }

    public static boolean dividerGone(ViewGroup host) {
        final Pane pane = find(host);
        if (pane == null) {
            return false;
        }
        final ArrayList<LyricsModel.Row> rows = pane.model.rows;
        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (row.divider) {
                return row.y + row.effHeight * row.scale - pane.renderer.scrollPx <= 0f;
            }
        }
        return false;
    }

    public static void leave(ViewGroup host, int ms, float rise) {
        final Pane pane = find(host);
        if (pane == null || pane.getVisibility() != VISIBLE || pane.leaving != null) {
            return;
        }
        pane.cancelComingIn();
        final float way = host.getHeight() * rise;
        final ValueAnimator animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(ms);
        animator.setInterpolator(ms < 8000 ? new AccelerateInterpolator(1.5f) : new LinearInterpolator());
        animator.addUpdateListener(a -> {
            final float f = (float) a.getAnimatedValue();
            pane.lift = way * f;
            pane.textFade = 1f - f * f;
            pane.invalidate();
        });
        animator.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (pane.leaving == animation) {
                    pane.leaving = null;
                    pane.lift = 0f;
                    pane.textFade = 0f;
                    pane.invalidate();
                }
            }
        });
        pane.leaving = animator;
        animator.start();
    }

    public static void quiet(ViewGroup host) {
        final Pane pane = find(host);
        if (pane == null || pane.leaving != null) {
            return;
        }
        pane.lift = 0f;
        pane.textFade = 0f;
        pane.invalidate();
    }

    public static void past(ViewGroup host, boolean on) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.touch.setPast(on);
        }
    }

    public static boolean goOn(ViewGroup host, Object lyrics) {
        final Pane pane = find(host);
        if (pane == null || pane.getVisibility() != VISIBLE || pane.leaving != null || pane.textFade < 0.999f
                || pane.model.rows.isEmpty() || pane.layout.laidWidth <= 0) {
            return false;
        }
        final Lyrics next = (Lyrics) lyrics;
        if (next == pane.model.lyrics) {
            return true;
        }
        if (next == null || next.lines == null || next.synced != pane.model.synced
                || (!pane.model.sameLines(next.lines, pane.renderer.active)
                && pane.model.droppedAbove(next.lines, pane.renderer.active) <= 0)) {
            return false;
        }
        pane.set(next, pane.layout.plainCredit, pane.face, pane.textPx, pane.color);
        return true;
    }

    public static boolean busy(ViewGroup host) {
        final Pane pane = find(host);
        return pane != null && pane.touch.isBusy();
    }

    public static void fonts(ViewGroup host, Typeface[] faces) {
        if (host == null) {
            defaultCustomFonts = copyFonts(faces);
            for (Pane pane : new ArrayList<>(LIVE)) {
                pane.setCustomFonts(defaultCustomFonts);
            }
            return;
        }
        final Pane pane = find(host);
        if (pane != null) {
            pane.setCustomFonts(faces);
        }
    }

    public static void fontMorph(ViewGroup host, Typeface[] inactiveFaces, String[] activePaths, int[] weights) {
        if (host == null) {
            defaultInactiveFonts = copyFonts(inactiveFaces);
            defaultActiveFontPaths = copyPaths(activePaths);
            defaultFontWeights = copyWeights(weights);
            for (Pane pane : new ArrayList<>(LIVE)) {
                pane.setFontMorph(defaultInactiveFonts, defaultActiveFontPaths, defaultFontWeights);
            }
            return;
        }
        final Pane pane = find(host);
        if (pane != null) {
            pane.setFontMorph(inactiveFaces, activePaths, weights);
        }
    }

    private static Typeface[] copyFonts(Typeface[] faces) {
        if (faces == null || faces.length == 0) {
            return null;
        }
        final Typeface[] copy = new Typeface[LyricsMath.SCRIPT_COUNT];
        boolean any = false;
        final int n = Math.min(faces.length, LyricsMath.SCRIPT_COUNT);
        for (int i = 0; i < n; i++) {
            copy[i] = faces[i];
            if (faces[i] != null) {
                any = true;
            }
        }
        return any ? copy : null;
    }

    private static String[] copyPaths(String[] paths) {
        if (paths == null || paths.length == 0) {
            return null;
        }
        final String[] copy = new String[LyricsMath.SCRIPT_COUNT];
        boolean any = false;
        final int n = Math.min(paths.length, LyricsMath.SCRIPT_COUNT);
        for (int i = 0; i < n; i++) {
            final String p = paths[i];
            if (p != null && !p.isEmpty()) {
                copy[i] = p;
                any = true;
            }
        }
        return any ? copy : null;
    }

    private static int[] copyWeights(int[] weights) {
        if (weights == null || weights.length == 0) {
            return null;
        }
        final int[] copy = new int[5];
        final int n = Math.min(weights.length, 5);
        System.arraycopy(weights, 0, copy, 0, n);
        return copy;
    }

    private void syncFontMorph() {
        final int mainMinW = fontWeights != null && fontWeights.length > 0 ? fontWeights[0] : 0;
        final int mainMaxW = fontWeights != null && fontWeights.length > 1 ? fontWeights[1] : 0;
        final int bgMinW = fontWeights != null && fontWeights.length > 2 ? fontWeights[2] : 0;
        final int bgMaxW = fontWeights != null && fontWeights.length > 3 ? fontWeights[3] : 0;
        final boolean vectorMorphOn = fontWeights != null && fontWeights.length > 4 && fontWeights[4] != 0;
        fontMorph.configure(face, customFonts, inactiveFonts, activeFontPaths,
                mainMinW, mainMaxW, bgMinW, bgMaxW, vectorMorphOn);
    }

    private void setCustomFonts(Typeface[] faces) {
        customFonts = copyFonts(faces);
        layout.setCustomFonts(customFonts);
        renderer.setCustomFonts(customFonts);
        syncFontMorph();
        renderer.releaseRenderNodes();
        model.markUnrecorded();
        layout.laidWidth = -1;
        ensureLayout(getWidth());
        invalidate();
    }

    private void setFontMorph(Typeface[] inactiveFaces, String[] activePaths, int[] weights) {
        inactiveFonts = copyFonts(inactiveFaces);
        activeFontPaths = copyPaths(activePaths);
        fontWeights = copyWeights(weights);
        syncFontMorph();
        renderer.releaseRenderNodes();
        model.markUnrecorded();
        layout.invalidateLayout();
        ensureLayout(getWidth());
        invalidate();
    }

    // -- Popup card instance contract (sculpt.Popup invokes by reflection)

    public void fit(float px, boolean exact, int align, int pace) {
        this.pace = pace;
        if (exact) {
            px = LyricsConfig.clamp(px / (1.18f + LyricsConfig.gapDp() / FULL_SP),
                    8f * touchDensity, 34f * touchDensity);
        }
        if (px != smallPx || exact != smallExact || align != ownAlign) {
            smallPx = px;
            smallExact = exact;
            ownAlign = align;
            density = px / FULL_SP;
            layout.invalidateLayout();
            renderer.placed = false;
            renderer.invalidateBlurCache();
            renderer.prepareBlurEffects(LyricsConfig.blurDp() * density);
            renderer.prepareGlow(glowMultiplier, density);
            renderer.prepareShadow(LyricsConfig.shadowDp(), density);
        }
        ensureLayout(getWidth());
        invalidate();
    }

    // -- Lifecycle

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        if (!LIVE.contains(this)) {
            LIVE.add(this);
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        super.onDetachedFromWindow();
        LIVE.remove(this);
        stopTransient(true);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        super.onSizeChanged(w, h, oldW, oldH);
        if (w != oldW) {
            layout.invalidateLayout();
        }
        ensureLayout(w);
        if (smallPx > 0f && !touch.dragging && !touch.isFreeScrolling(SystemClock.elapsedRealtime())) {
            renderer.placed = false;
        }
    }

    @Override
    protected void onVisibilityChanged(View changedView, int visibility) {
        super.onVisibilityChanged(changedView, visibility);
        if (visibility != VISIBLE) {
            if (renderer != null) renderer.releaseRenderNodes();
            removeCallbacks(watch);
            removeCallbacks(paced);
            if (touch != null) touch.detach();
        } else if (!model.rows.isEmpty()) {
            resetClock(false);
            invalidate();
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasWindowFocus) {
        super.onWindowFocusChanged(hasWindowFocus);
        if (!hasWindowFocus) {
            if (!playing) {
                removeCallbacks(watch);
            }
        } else if (getVisibility() == VISIBLE && !model.rows.isEmpty()) {
            resetClock(false);
            invalidate();
        }
    }

    private void stopTransient(boolean releaseNodes) {
        final ValueAnimator was = leaving;
        leaving = null;
        if (was != null) {
            was.cancel();
        }
        cancelComingIn();
        animate().cancel();
        removeCallbacks(watch);
        removeCallbacks(paced);
        touch.detach();
        if (releaseNodes) {
            renderer.releaseRenderNodes();
            model.discardAll();
            fontMorph.clearCache();
            if (fontMorph.isVectorEnabled()) {
                layout.invalidateLayout();
            }
        }
    }

    private void clear() {
        stopTransient(true);
        model.clear();
        layout.invalidateLayout();
        layout.clearCredits();
        renderer.resetForNewSong(false);
        message = null;
        resetClock(true);
        textSong = Long.MIN_VALUE;
        heldP = Double.NaN;
        lastWakeMs = -1L;
        lift = 0f;
        textFade = 1f;
    }

    private void cancelComingIn() {
        final ValueAnimator anim = comingIn;
        comingIn = null;
        if (anim != null) {
            anim.cancel();
        }
    }

    private void stopLeaving(boolean soft) {
        final ValueAnimator was = leaving;
        leaving = null;
        if (was != null) {
            was.cancel();
        }
        cancelComingIn();
        if (textFade >= 0.999f && lift == 0f) {
            return;
        }
        if (!soft) {
            lift = 0f;
            textFade = 1f;
            return;
        }
        final float liftFrom = lift;
        final float fadeFrom = textFade;
        final ValueAnimator in = ValueAnimator.ofFloat(0f, 1f);
        in.setDuration(COME_IN_MS);
        in.setInterpolator(new DecelerateInterpolator());
        in.addUpdateListener(a -> {
            if (leaving == null && comingIn == a) {
                final float f = (float) a.getAnimatedValue();
                lift = liftFrom * (1f - f);
                textFade = fadeFrom + (1f - fadeFrom) * f;
                invalidate();
            }
        });
        in.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (comingIn == animation) {
                    comingIn = null;
                }
            }
        });
        comingIn = in;
        in.start();
    }

    // -- Loading & endless reconciliation

    private void set(Lyrics nextLyrics, String credit, Typeface face, float textPx, int color) {
        final boolean same = nextLyrics == model.lyrics;
        float dropped = 0f;
        int shift = 0;
        boolean retimed = false;
        if (!same && nextLyrics != null && nextLyrics.lines != null && layout.laidWidth > 0) {
            retimed = model.sameLines(nextLyrics.lines, renderer.active);
            if (!retimed) {
                shift = model.droppedAbove(nextLyrics.lines, renderer.active);
                if (shift > 0 && shift < model.rows.size()) {
                    dropped = model.rows.get(shift).laidY;
                }
            }
        }
        final boolean endless = shift > 0 || retimed;
        final int activeRaw = renderer.active >= 0 && renderer.active < model.rows.size()
                ? model.countRawBefore(renderer.active) : -1;
        final boolean activeWasSynth = renderer.active >= 0 && renderer.active < model.rows.size()
                && model.rows.get(renderer.active).synthetic;
        final int droppedRaw = shift > 0 ? model.countRawBefore(shift) : 0;
        final long keptUserUntil = touch.userUntil;
        final boolean keptLook = layout.laidWidth > 0 && this.face == face && this.textPx == textPx && this.color == color;
        final float creditAt = endless && !Float.isNaN(layout.creditTop)
                ? layout.creditTop + renderer.scrollPx - dropped : Float.NaN;
        final boolean swapSameSong = !endless && !same && renderer.placed && layout.laidWidth > 0
                && !model.rows.isEmpty() && nextLyrics != null
                && textSong != Long.MIN_VALUE && textSong == songId(MediaController.getInstance());

        this.layout.plainCredit = credit;
        this.face = face;
        this.textPx = textPx;
        this.color = color;
        this.hostColorCheckedAt = 0L;
        syncFontMorph();
        renderer.prepareShaders(color, LyricsConfig.unfilledAlpha());
        renderer.prepareBlurEffects(LyricsConfig.blurDp() * density);
        renderer.prepareGlow(glowMultiplier, density);
        renderer.prepareShadow(LyricsConfig.shadowDp(), density);

        if (!same) {
            final boolean shouldFadeIn = !endless && !swapSameSong
                    && nextLyrics != null && nextLyrics.lines != null && !nextLyrics.lines.isEmpty();
            renderer.resetForNewSong(false, shouldFadeIn);
            if (!endless) {
                touch.resetForNewSong();
            } else {
                touch.userUntil = 0L;
            }
            resetClock(true);
            heldP = Double.NaN;
            textSong = songId(MediaController.getInstance());
        } else if (textSong == Long.MIN_VALUE) {
            textSong = songId(MediaController.getInstance());
            heldP = Double.NaN;
            forceNextSample = true;
        }

        final ArrayList<LyricsModel.Row> carry = endless ? new ArrayList<>(model.rows) : null;
        model.lyrics = nextLyrics;
        rebuild(carry, shift, keptLook);

        if (endless) {
            final int newActive = activeRaw >= droppedRaw
                    ? model.rowIndexForRaw(activeRaw - droppedRaw, activeWasSynth) : -1;
            renderer.onEndlessShift(dropped, newActive);
            touch.userUntil = keptUserUntil;
            if (dropped != 0f) {
                touch.stopFling();
            }
            layout.creditFrom = creditAt;
            layout.creditMoveAt = Float.isNaN(creditAt) ? 0L : SystemClock.elapsedRealtime();
        } else if (swapSameSong) {
            renderer.placed = true;
        }
    }

    private void refreshExtras() {
        final float keptScroll = renderer.scrollPx;
        final float keptSlack = renderer.topSlack;
        final boolean keptPlaced = renderer.placed;
        final int activeRaw = renderer.active >= 0 && renderer.active < model.rows.size()
                ? model.countRawBefore(renderer.active) : -1;
        final boolean activeWasSynth = renderer.active >= 0 && renderer.active < model.rows.size()
                && model.rows.get(renderer.active).synthetic;
        final ArrayList<LyricsModel.Row> carry = new ArrayList<>(model.rows);
        rebuild(carry, 0, layout.laidWidth > 0);
        renderer.scrollPx = keptScroll;
        renderer.prevScrollPx = keptScroll;
        renderer.topSlack = keptSlack;
        renderer.placed = keptPlaced;
        renderer.active = activeRaw >= 0 ? model.rowIndexForRaw(activeRaw, activeWasSynth) : -1;
        invalidate();
    }

    private void rebuild(ArrayList<LyricsModel.Row> carryFrom, int carryShift, boolean carryLook) {
        final int prevWidth = layout.laidWidth;
        renderer.releaseRenderNodes();
        layout.invalidateLayout();
        model.build(model.lyrics, carryFrom, carryShift, carryLook);
        if (carryFrom == null || prevWidth <= 0) {
            requestLayout();
        }
        ensureLayout(getWidth());
        invalidate();
    }

    private void ensureLayout(int width) {
        if (width > 0 && layout.laidWidth != width) {
            layout.layout(model, width, pad(), letters(), face, color, align(), density, smallExact);
        }
    }

    // -- Drawing & clock

    @Override
    protected void onDraw(Canvas canvas) {
        final int w = getWidth();
        final int h = getHeight();
        if (w <= 0 || h <= 0) {
            return;
        }

        // Fallback dim/vignette/grain if full-screen viewer hasn't attached BackdropView separately
        if (full && !(getParent() instanceof ViewGroup && BackdropView.isAttached((ViewGroup) getParent()))) {
            fallbackVignetteKey = BackdropView.drawOverlay(
                    canvas, w, h, fallbackOverlayPaint, fallbackGrainPaint, fallbackVignetteKey);
        }

        if (model.rows.isEmpty() || textFade <= 0.004f) {
            return;
        }

        final long now = SystemClock.elapsedRealtime();
        followHost(now);

        if (layout.laidWidth <= 0) ensureLayout(w);

        final double p = position();
        final double dur = message != null ? message.getDuration() : 0.0;
        final float areaHeight = getAreaHeight();

        final int savedLayer;
        if (textFade < 0.999f) {
            savedLayer = canvas.saveLayerAlpha(0f, 0f, w, h, Math.round(255f * textFade));
        } else {
            savedLayer = -1;
            canvas.save();
        }

        canvas.translate(0f, getPaddingTop() - lift);

        final long nextWakeMs = renderer.render(
                canvas, model, layout, touch, p, dur, playing, speed, now,
                w, areaHeight, density, color, pad(), smallPx > 0f);
        lastWakeMs = nextWakeMs;

        if (savedLayer >= 0) {
            canvas.restoreToCount(savedLayer);
        } else {
            canvas.restore();
        }

        // Exact-timing wake scheduling: VSync during motion/near-boundary, exact ms to next lyric event
        removeCallbacks(paced);
        removeCallbacks(watch);
        if (nextWakeMs == 0L) {
            if (pace > 0) {
                postDelayed(paced, pace);
            } else {
                postInvalidateOnAnimation();
            }
        } else if (nextWakeMs > 0L) {
            postDelayed(paced, pace > 0 ? Math.max(pace, nextWakeMs) : nextWakeMs);
        } else if (isAttachedToWindow() && getVisibility() == VISIBLE) {
            postDelayed(watch, hasWindowFocus() ? WATCH_MS : UNFOCUSED_WATCH_MS);
        }
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        return touch.onTouchEvent(event);
    }

    private float letters() {
        return smallPx <= 0f
                ? textPx * LyricsConfig.textScale()
                : smallPx * (model.synced ? 1f : LyricsLayout.PLAIN_RATIO)
                        * (smallExact ? 1f : LyricsConfig.textScale());
    }

    private int pad() {
        return Math.round(smallPx > 0f ? Math.min(24f * density, 12f * touchDensity) : 24f * density);
    }

    private int align() {
        return ownAlign >= 0 ? ownAlign : LyricsConfig.align();
    }

    private void followHost(long now) {
        if (hostColorCheckedAt != 0L && now - hostColorCheckedAt < HOST_COLOR_MS) {
            return;
        }
        hostColorCheckedAt = now;
        final ViewParent parent = getParent();
        if (parent == null) {
            return;
        }
        try {
            if (!hostColorLooked) {
                hostColorLooked = true;
                final Field f = Class.forName("com.exteragram.messenger.player.ui.LyricsView",
                        false, parent.getClass().getClassLoader()).getDeclaredField("textColor");
                f.setAccessible(true);
                hostColorField = f;
            }
            if (hostColorField != null && hostColorField.getDeclaringClass().isInstance(parent)) {
                recolor(hostColorField.getInt(parent));
            }
        } catch (Throwable ignored) {
            hostColorField = null;
        }
    }

    private void recolor(int value) {
        if (value == color) {
            return;
        }
        color = value;
        layout.updateColors(value);
        renderer.prepareShaders(value, LyricsConfig.unfilledAlpha());
        model.markUnrecorded();
        invalidate();
    }

    private static long songId(MediaController controller) {
        final MessageObject playing = controller != null ? controller.getPlayingMessageObject() : null;
        return playing != null ? playing.getDialogId() * 31L + playing.getId() : Long.MIN_VALUE;
    }

    private double position() {
        final double p = clockPosition();
        final long curSong = songId(MediaController.getInstance());
        if (textSong != Long.MIN_VALUE && curSong != Long.MIN_VALUE && curSong != textSong) {
            if ((leaving != null || touch.past) && !Double.isNaN(heldP)) {
                return heldP;
            }
            // MediaController switched tracks slightly after show(): resync instead of freezing on heldP
            textSong = curSong;
            resetClock(true);
            heldP = p;
            return p;
        }
        heldP = p;
        return p;
    }

    private void resetClock(boolean clearStats) {
        clockBase = -1;
        lastRawMs = -1L;
        lastRawAt = 0L;
        forceNextSample = true;
        if (clearStats) {
            clockSrc = "none";
            clockLastStepMs = 0L;
            clockMaxStepMs = 0L;
            clockMaxDriftMs = 0L;
            clockStaleHits = 0;
        }
    }

    private static long readPlayerPositionMs(MediaController controller, long durMs) {
        if (controller == null) {
            return -1L;
        }
        try {
            if (!audioPlayerLooked) {
                audioPlayerLooked = true;
                final Field f = controller.getClass().getDeclaredField("audioPlayer");
                f.setAccessible(true);
                audioPlayerField = f;
            }
            if (audioPlayerField == null) {
                return -1L;
            }
            final Object player = audioPlayerField.get(controller);
            if (player == null) {
                return -1L;
            }
            final Class<?> cls = player.getClass();
            if (audioPlayerPosClass != cls) {
                audioPlayerPosClass = cls;
                audioPlayerPosMethod = cls.getMethod("getCurrentPosition");
            }
            if (audioPlayerPosMethod == null) {
                return -1L;
            }
            final Object res = audioPlayerPosMethod.invoke(player);
            if (!(res instanceof Number)) {
                return -1L;
            }
            final long pos = ((Number) res).longValue();
            if (pos >= 0L && (durMs <= 0L || pos <= durMs + 5000L)) {
                return pos;
            }
        } catch (Throwable ignored) {
        }
        return -1L;
    }

    private double clockPosition() {
        final long now = SystemClock.elapsedRealtime();
        if (clockBase < 0 || forceNextSample || now - sampledAt >= SAMPLE_MS) {
            forceNextSample = false;
            sampledAt = now;
            final MediaController controller = MediaController.getInstance();
            final MessageObject playingMessage = controller != null ? controller.getPlayingMessageObject() : null;
            message = playingMessage;
            if (playingMessage != null) {
                final double durSec = playingMessage.getDuration();
                final long durMs = durSec > 0.0 ? Math.round(durSec * 1000.0) : 0L;
                long ms = readPlayerPositionMs(controller, durMs);
                if (ms >= 0L) {
                    clockSrc = "player";
                } else {
                    ms = controller.getProgressMs(playingMessage);
                    if (ms >= 0L) {
                        clockSrc = "progressMs";
                    } else if (playingMessage.audioProgressMs > 0) {
                        ms = playingMessage.audioProgressMs;
                        clockSrc = "msgMs";
                    } else {
                        ms = (long) (playingMessage.audioProgress * durSec * 1000.0);
                        clockSrc = "frac";
                    }
                }
                final boolean nowPlaying = !controller.isMessagePaused();
                final float newSpeed = controller.getPlaybackSpeed(true);
                final double predicted = clockBase < 0 ? -1.0 : clockBase + (playing ? (now - clockAt) * speed : 0.0);
                final boolean ticked = lastRawMs < 0L || ms != lastRawMs;
                if (!nowPlaying || !playing || Math.abs(newSpeed - speed) > 1e-3f) {
                    clockBase = ms;
                    lastRawMs = ms;
                    lastRawAt = now;
                } else {
                    final double prevRaw = lastRawMs >= 0L ? (double) lastRawMs : Double.NaN;
                    final double staleWallMs = lastRawMs >= 0L ? (double) Math.max(0L, now - lastRawAt) : 0.0;
                    clockBase = LyricsMath.computeAdaptiveClock(
                            predicted, ms, prevRaw, staleWallMs, newSpeed, playing, nowPlaying);
                    if (ticked) {
                        if (lastRawMs >= 0L && ms > lastRawMs) {
                            final long stepMs = now - lastRawAt;
                            if (stepMs > 0L && stepMs < 5000L) {
                                clockLastStepMs = stepMs;
                                if (stepMs > clockMaxStepMs) {
                                    clockMaxStepMs = stepMs;
                                }
                            }
                            if (predicted >= 0.0) {
                                final long driftAbs = Math.round(Math.abs(ms - predicted));
                                if (driftAbs < 5000L && driftAbs > clockMaxDriftMs) {
                                    clockMaxDriftMs = driftAbs;
                                }
                            }
                        }
                        lastRawMs = ms;
                        lastRawAt = now;
                    } else {
                        clockStaleHits++;
                    }
                }
                speed = newSpeed;
                clockAt = now;
                playing = nowPlaying;
            }
        }
        double ms = clockBase < 0 ? 0.0 : clockBase + (playing ? (now - clockAt) * speed : 0.0);
        if (playing && lastRawMs == 0L && clockBase <= 0.0) {
            ms = 0.0;
        } else if (playing && lastRawMs > 0L) {
            final double effSpeed = Math.max(0.1, Double.isFinite(speed) ? speed : 1.0);
            final double maxMs = lastRawMs + LyricsMath.MAX_STALE_EXTRAPOLATION_MS * effSpeed;
            if (ms > maxMs) {
                ms = maxMs;
            }
        }
        return ms / 1000.0 + LyricsConfig.offsetSec();
    }

    // -- LyricsTouch.Host implementation

    @Override
    public void requestRedraw() {
        invalidate();
    }

    @Override
    public void onSeekRow(int rowIndex) {
        if (message == null || rowIndex < 0 || rowIndex >= model.rows.size()) {
            return;
        }
        final double duration = message.getDuration();
        final LyricsModel.Row row = model.rows.get(rowIndex);
        if (duration <= 0.0 || !LyricsModel.isSeekable(row)) {
            return;
        }
        final float progress = (float) Math.max(0.0, Math.min(1.0, row.start / duration));
        MediaController.getInstance().seekToProgress(message, progress);
        final long now = SystemClock.elapsedRealtime();
        clockBase = row.start * 1000.0 + 1.0;
        clockAt = now;
        lastRawMs = -1L;
        lastRawAt = 0L;
        sampledAt = now + 120L;
        forceNextSample = false;
        touch.userUntil = 0L;
        invalidate();
    }

    @Override
    public void onTogglePlay() {
        final MediaController controller = MediaController.getInstance();
        final MessageObject playingMsg = controller != null ? controller.getPlayingMessageObject() : null;
        if (playingMsg == null) {
            return;
        }
        if (controller.isMessagePaused()) {
            controller.playMessage(playingMsg);
        } else {
            controller.pauseMessage(playingMsg);
        }
        resetClock(false);
        invalidate();
    }

    @Override
    public void onSwipeTrack(boolean next) {
        final MediaController controller = MediaController.getInstance();
        if (controller == null) {
            return;
        }
        if (next) {
            controller.playNextMessage();
        } else if (position() - LyricsConfig.offsetSec() <= RESTART_SEC) {
            controller.playPreviousMessage();
        } else if (message != null) {
            controller.seekToProgress(message, 0f);
            resetClock(false);
        }
        invalidate();
    }

    @Override
    public void onStopLeaving() {
        stopLeaving(true);
    }

    @Override
    public double currentPosition() {
        return position();
    }

    @Override
    public MessageObject currentMessage() {
        return message;
    }

    @Override
    public int getViewWidth() {
        return getWidth();
    }

    @Override
    public float getAreaHeight() {
        return Math.max(1f, getHeight() - getPaddingTop() - getPaddingBottom());
    }

    @Override
    public int getTopPadding() {
        return getPaddingTop();
    }

    @Override
    public float getDensity() {
        return density;
    }

    @Override
    public float getTouchDensity() {
        return touchDensity;
    }

    @Override
    public void postDelayedTask(Runnable task, long delayMs) {
        if (delayMs <= 0L) {
            post(task);
        } else {
            postDelayed(task, delayMs);
        }
    }

    @Override
    public void removeTask(Runnable task) {
        removeCallbacks(task);
    }

    @Override
    public void triggerHaptic(int feedbackConstant) {
        performHapticFeedback(feedbackConstant);
    }

    @Override
    public ViewParent getHostParent() {
        return getParent();
    }

    @Override
    public Context getHostContext() {
        return getContext();
    }
}
