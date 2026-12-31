// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BlurMaskFilter;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.SystemClock;
import android.util.Log;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.util.WeakHashMap;

import de.robv.android.xposed.XC_MethodHook;

/**
 * Material 3 Expressive spring-driven controls:
 * 1) Reactive Transport Button Group state & hooks for PlayerControlsView (Play/Prev/Next),
 * 2) Connected Button Group animator (corners + reactive width),
 * 3) Split Button animator (chevron rotation + inner corner morph),
 * 4) Custom M3E Slider (4x22dp vertical pill thumb + track gap, zero outlines),
 * 5) Standalone spring press/active corner morph helper for buttons, chips, and segmented rows.
 *
 * Public API is strictly static (unique method names, no sculpt.* return types) for Chaquopy.
 */
public final class M3eControls {
    private static final String TAG = "SculptPlayer";

    // Transport play shape modes.
    public static final int PLAY_SQUARE = 0;  // 20dp rounded square playing <-> 34dp pill paused
    public static final int PLAY_PILL = 1;    // 34dp pill in both states
    public static final int PLAY_COOKIE = 2;  // 12-lobe scalloped Cookie 12 playing <-> pill paused

    // Transport button identifiers for setTransportPress.
    public static final int BTN_NONE = 0;
    public static final int BTN_PREV = 1;
    public static final int BTN_PLAY = 2;
    public static final int BTN_NEXT = 3;

    // Transport design constants (dp, matched to preview_template.html).
    private static final float BASE_PLAY_W = 118f;
    private static final float BASE_SIDE_W = 104f;
    private static final float BASE_GAP = 8f;
    private static final float BASE_TOTAL_W = BASE_SIDE_W + BASE_GAP + BASE_PLAY_W + BASE_GAP + BASE_SIDE_W;
    private static final float PLAY_H_DP = 68f;
    private static final float SIDE_H_DP = 64f;
    private static final float PLAY_ICON_DP = 28f;
    private static final float PLAY_R_PLAYING = 20f;
    private static final float PLAY_R_PAUSED = 34f;
    private static final float PLAY_R_PRESSED = 14f;
    private static final float SIDE_R_REST = 32f;
    private static final float SIDE_R_PRESSED = 16f;
    private static final float PLAY_W_PRESS_FACTOR = 132f / BASE_PLAY_W;
    private static final float PLAY_W_YIELD_FACTOR = 104f / BASE_PLAY_W;
    private static final float SIDE_W_PRESS_FACTOR = 111f / BASE_SIDE_W;
    private static final float SIDE_W_YIELD_FACTOR = 97f / BASE_SIDE_W;

    // -- Transport state & springs (package-private for Frame.java / PlayLook.java)

    static volatile boolean transportEnabled;
    static volatile int transportPlayShape = PLAY_SQUARE;
    static volatile int transportPrimaryContainer;
    static volatile int transportOnPrimaryContainer;
    static volatile int transportSecondaryContainer;
    static volatile int transportOnSecondaryContainer;
    static volatile boolean transportPlaying;

    static final Spring1D playRadius = Spring1D.create(PLAY_R_PLAYING, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D playCookie = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D playWidthFactor = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D sideWidthFactor = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D sideRadius = Spring1D.create(SIDE_R_REST, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D prevRadius = Spring1D.create(SIDE_R_REST, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
    static final Spring1D nextRadius = Spring1D.create(SIDE_R_REST, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);

    static boolean prevPressed;
    static boolean playPressed;
    static boolean nextPressed;

    private static boolean clientPrevPressed;
    private static boolean clientPlayPressed;
    private static boolean clientNextPressed;
    private static float cookiePhase;
    private static long lastTransportMs;
    private static boolean transportMoving;
    private static boolean transportBroken;
    private static Field iconField;
    private static Field loadingField;
    private static Field spinnerField;
    private static Field playingField;
    private static Class<?> reflectedClass;

    private static final Paint TRANSPORT_PAINT = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Path TRANSPORT_PATH = new Path();
    private static final RectF TRANSPORT_RECT = new RectF();

    // -- View-keyed animator registries (WeakHashMap prevents leaks and avoids View.setTag collisions)

    private static final WeakHashMap<ViewGroup, ConnectedGroup> CONNECTED_GROUPS = new WeakHashMap<>();
    private static final WeakHashMap<View, SplitState> SPLIT_BUTTONS = new WeakHashMap<>();
    private static final WeakHashMap<View, PressMorph> PRESS_MORPHS = new WeakHashMap<>();

    static {
        TRANSPORT_PAINT.setStyle(Paint.Style.FILL);
    }

    private M3eControls() {
    }

    // =========================================================================
    // 1. Reactive Transport Button Group (for PlayerControlsView / Frame / PlayLook)
    // =========================================================================

    /**
     * Configures the M3E Reactive Transport Button Group.
     * playShapeMode: 0 = Square 20dp <-> Pill, 1 = Pill, 2 = Cookie 12.
     */
    public static void setTransportConfig(boolean enabled, int playShapeMode, int primaryContainer,
                                          int onPrimaryContainer, int secondaryContainer, int onSecondaryContainer) {
        transportEnabled = enabled;
        transportPlayShape = playShapeMode == PLAY_PILL ? PLAY_PILL
                : (playShapeMode == PLAY_COOKIE ? PLAY_COOKIE : PLAY_SQUARE);
        Tint.to("m3e play", transportPrimaryContainer, primaryContainer, color -> transportPrimaryContainer = color);
        Tint.to("m3e play icon", transportOnPrimaryContainer, onPrimaryContainer,
                color -> transportOnPrimaryContainer = color);
        Tint.to("m3e skip", transportSecondaryContainer, secondaryContainer,
                color -> transportSecondaryContainer = color);
        Tint.to("m3e skip icon", transportOnSecondaryContainer, onSecondaryContainer,
                color -> transportOnSecondaryContainer = color);
        if (enabled) {
            transportBroken = false;
        }
        updateTransportTargets(transportPlaying);
    }

    public static boolean transportEnabled() {
        return transportEnabled && !transportBroken;
    }

    public static void setTransportPlaying(boolean playing) {
        transportPlaying = playing;
        updateTransportTargets(playing);
    }

    /** Explicitly sets press state for BTN_PREV (1), BTN_PLAY (2), BTN_NEXT (3), or BTN_NONE (0) to clear all. */
    public static void setTransportPress(int button, boolean pressed) {
        if (button == BTN_NONE) {
            prevPressed = false;
            playPressed = false;
            nextPressed = false;
        } else if (button == BTN_PREV) {
            prevPressed = pressed;
        } else if (button == BTN_PLAY) {
            playPressed = pressed;
        } else if (button == BTN_NEXT) {
            nextPressed = pressed;
        }
        updateTransportTargets(transportPlaying);
    }

    /** Releases transient press state (e.g. on track change or cancelled touch) without disabling transport config. */
    public static void resetTransportPress() {
        prevPressed = false;
        playPressed = false;
        nextPressed = false;
        clientPrevPressed = false;
        clientPlayPressed = false;
        clientNextPressed = false;
        updateTransportTargets(transportPlaying);
    }

    /** Clears transient press/frame state and cached reflection fields (call on player detach). */
    public static void resetTransport() {
        prevPressed = playPressed = nextPressed = false;
        clientPrevPressed = clientPlayPressed = clientNextPressed = false;
        lastTransportMs = 0;
        transportMoving = false;
        transportBroken = false;
        iconField = loadingField = spinnerField = playingField = null;
        reflectedClass = null;
        playWidthFactor.snap(1f);
        sideWidthFactor.snap(1f);
        sideRadius.snap(SIDE_R_REST);
        prevRadius.snap(SIDE_R_REST);
        nextRadius.snap(SIDE_R_REST);
        playRadius.snap(targetPlayRadius(transportPlaying, false));
        playCookie.snap(transportPlayShape == PLAY_COOKIE && transportPlaying && Spring1D.morphOn() ? 1f : 0f);
    }

    static boolean isTransportActive() {
        return transportEnabled && !transportBroken;
    }

    private static float targetPlayRadius(boolean playing, boolean pressed) {
        boolean morph = Spring1D.morphOn();
        if (pressed && morph) {
            return PLAY_R_PRESSED;
        }
        if (!morph || transportPlayShape == PLAY_PILL) {
            return PLAY_R_PAUSED;
        }
        return playing ? PLAY_R_PLAYING : PLAY_R_PAUSED;
    }

    private static void updateTransportTargets(boolean playing) {
        boolean morph = Spring1D.morphOn();
        boolean pPlay = playPressed || clientPlayPressed;
        boolean pPrev = prevPressed || clientPrevPressed;
        boolean pNext = nextPressed || clientNextPressed;
        boolean anySide = pPrev || pNext;

        playRadius.setTarget(targetPlayRadius(playing, pPlay));
        playCookie.setTarget(transportPlayShape == PLAY_COOKIE && playing && morph ? 1f : 0f);

        if (morph && pPlay) {
            playWidthFactor.setTarget(PLAY_W_PRESS_FACTOR);
            sideWidthFactor.setTarget(SIDE_W_YIELD_FACTOR);
        } else if (morph && anySide) {
            playWidthFactor.setTarget(PLAY_W_YIELD_FACTOR);
            sideWidthFactor.setTarget(SIDE_W_PRESS_FACTOR);
        } else {
            playWidthFactor.setTarget(1f);
            sideWidthFactor.setTarget(1f);
        }

        sideRadius.setTarget(morph && anySide ? SIDE_R_PRESSED : SIDE_R_REST);
        prevRadius.setTarget(morph && pPrev ? SIDE_R_PRESSED : SIDE_R_REST);
        nextRadius.setTarget(morph && pNext ? SIDE_R_PRESSED : SIDE_R_REST);
    }

    private static boolean allTransportSpringsSettled() {
        return playRadius.isSettled()
                && playCookie.isSettled()
                && playWidthFactor.isSettled()
                && sideWidthFactor.isSettled()
                && sideRadius.isSettled()
                && prevRadius.isSettled()
                && nextRadius.isSettled();
    }

    /**
     * Advances transport springs at most once per animation frame (multiple hook calls within the same
     * frame share the stepped state). Returns true if the transport view should request another frame.
     */
    static boolean stepTransport(boolean playing) {
        transportPlaying = playing;
        updateTransportTargets(playing);
        boolean cookieSpin = transportPlayShape == PLAY_COOKIE && playing && !Spring1D.motionCut() && Spring1D.morphOn();
        long now = SystemClock.uptimeMillis();
        if (lastTransportMs == now) {
            return transportMoving || cookieSpin || !allTransportSpringsSettled();
        }
        float dt = lastTransportMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastTransportMs) / 1000f));
        lastTransportMs = now;

        boolean moving = false;
        if (playRadius.step(dt)) {
            moving = true;
        }
        if (playCookie.step(dt)) {
            moving = true;
        }
        if (playWidthFactor.step(dt)) {
            moving = true;
        }
        if (sideWidthFactor.step(dt)) {
            moving = true;
        }
        if (sideRadius.step(dt)) {
            moving = true;
        }
        if (prevRadius.step(dt)) {
            moving = true;
        }
        if (nextRadius.step(dt)) {
            moving = true;
        }
        if (cookieSpin) {
            cookiePhase = (cookiePhase + dt * 0.9f) % (float) (Math.PI * 200.0);
            moving = true;
        }
        if (!moving) {
            lastTransportMs = 0;
        }
        transportMoving = moving;
        return moving;
    }

    /** Computes reactive Prev / Play / Next button rectangles with zero allocations. */
    static void layoutTransportRect(RectF outPlay, RectF outPrev, RectF outNext, int viewW, int viewH, float dp) {
        float cx = viewW * 0.5f;
        float cy = viewH * 0.5f;
        float availW = Math.max(1f, viewW - 16f * dp);
        float fit = Math.min(1f, availW / (BASE_TOTAL_W * dp));
        float pFactor = clamp(playWidthFactor.value, 0.72f, 1.28f);
        float sFactor = clamp(sideWidthFactor.value, 0.72f, 1.28f);

        float playW = BASE_PLAY_W * dp * fit * pFactor;
        float sideW = BASE_SIDE_W * dp * fit * sFactor;
        float gap = BASE_GAP * dp * fit;
        float playH = Math.min(viewH, PLAY_H_DP * dp);
        float sideH = Math.min(viewH, SIDE_H_DP * dp);

        if (outPlay != null) {
            outPlay.set(cx - playW * 0.5f, cy - playH * 0.5f, cx + playW * 0.5f, cy + playH * 0.5f);
        }
        float offset = playW * 0.5f + gap + sideW * 0.5f;
        if (outPrev != null) {
            float px = cx - offset;
            outPrev.set(px - sideW * 0.5f, cy - sideH * 0.5f, px + sideW * 0.5f, cy + sideH * 0.5f);
        }
        if (outNext != null) {
            float nx = cx + offset;
            outNext.set(nx - sideW * 0.5f, cy - sideH * 0.5f, nx + sideW * 0.5f, cy + sideH * 0.5f);
        }
    }

    /**
     * Package-private hook for PlayerControlsView.drawSkip: detects skip press, steps reactive
     * springs, and updates the skip RectF + corner radius with zero allocations.
     */
    static void placeTransportSkip(XC_MethodHook.MethodHookParam param, float dp) {
        if (!isTransportActive() || param == null || param.args == null || param.args.length < 5) {
            return;
        }
        if (!(param.thisObject instanceof View) || !(param.args[1] instanceof RectF)) {
            return;
        }
        View view = (View) param.thisObject;
        RectF rect = (RectF) param.args[1];
        boolean isNext = Boolean.TRUE.equals(param.args[4]);

        if (!view.isShown() || !view.isAttachedToWindow()) {
            prevPressed = playPressed = nextPressed = false;
            clientPrevPressed = clientPlayPressed = clientNextPressed = false;
        }
        clientPrevPressed = false;
        clientNextPressed = false;

        boolean moving = stepTransport(readPlaying(view));
        layoutTransportRect(null, isNext ? null : rect, isNext ? rect : null, view.getWidth(), view.getHeight(), dp);
        float rDp = isNext ? nextRadius.value : prevRadius.value;
        float maxR = Math.min(rect.width(), rect.height()) * 0.5f;
        float rPx = clamp(rDp * dp, 4f * dp, maxR);
        param.args[2] = rPx;

        if (moving && view.isShown()) {
            view.postInvalidateOnAnimation();
        }
    }

    /**
     * Package-private hook for PlayerControlsView.drawPlay: draws the M3E Play button shape
     * (Square 20dp <-> Pill, Pill, or Cookie 12) + client Play/Pause icon with zero allocations.
     * Returns true if handled (param.setResult(null) applied); false to fall back to client drawPlay.
     */
    static boolean drawTransportPlay(XC_MethodHook.MethodHookParam param, float dp) {
        if (!isTransportActive() || param == null || param.args == null || param.args.length < 3) {
            return false;
        }
        if (!(param.thisObject instanceof View) || !(param.args[0] instanceof Canvas)) {
            return false;
        }
        try {
            View view = (View) param.thisObject;
            Canvas canvas = (Canvas) param.args[0];
            if (!view.isShown() || !view.isAttachedToWindow()) {
                prevPressed = playPressed = nextPressed = false;
            }
            clientPlayPressed = false;

            ensureTransportFields(view.getClass());
            boolean playing = readPlaying(view);
            boolean moving = stepTransport(playing);

            layoutTransportRect(TRANSPORT_RECT, null, null, view.getWidth(), view.getHeight(), dp);
            if (param.args[1] instanceof RectF) {
                ((RectF) param.args[1]).set(TRANSPORT_RECT);
            }

            boolean loading = loadingField != null && loadingField.getBoolean(view);
            Drawable icon = null;
            if (loading && spinnerField != null) {
                Object obj = spinnerField.get(view);
                if (obj instanceof Drawable) {
                    icon = (Drawable) obj;
                }
            }
            if (icon == null && iconField != null) {
                Object obj = iconField.get(view);
                if (obj instanceof Drawable) {
                    icon = (Drawable) obj;
                }
            }
            if (icon == null) {
                // Unknown client drawable layout: keep our reactive rect/radius and let client draw.
                float maxR = Math.min(TRANSPORT_RECT.width(), TRANSPORT_RECT.height()) * 0.5f;
                param.args[2] = clamp(playRadius.value * dp, 8f * dp, maxR);
                if (moving && view.isShown()) {
                    view.postInvalidateOnAnimation();
                }
                return false;
            }

            float cx = TRANSPORT_RECT.centerX();
            float cy = TRANSPORT_RECT.centerY();
            float playW = TRANSPORT_RECT.width();
            float playH = TRANSPORT_RECT.height();

            drawTransportGlow(view, canvas, TRANSPORT_RECT, dp);
            TRANSPORT_PAINT.setColor(transportPrimaryContainer);
            if (transportPlayShape == PLAY_COOKIE) {
                float morph01 = clamp01(playCookie.value);
                if (morph01 > 0.005f) {
                    M3eShapes.buildCookie12(TRANSPORT_PATH, cx, cy, playW * 0.46f, playH * 0.48f, morph01, cookiePhase);
                    canvas.drawPath(TRANSPORT_PATH, TRANSPORT_PAINT);
                } else {
                    float pillR = playH * 0.5f;
                    canvas.drawRoundRect(TRANSPORT_RECT, pillR, pillR, TRANSPORT_PAINT);
                }
            } else {
                float rPx = clamp(playRadius.value * dp, 8f * dp, playH * 0.5f);
                canvas.drawRoundRect(TRANSPORT_RECT, rPx, rPx, TRANSPORT_PAINT);
            }

            float pressScale = (playPressed || clientPlayPressed) ? 0.94f : 1f;
            int half = Math.max(1, Math.round((loading ? 26f : PLAY_ICON_DP * pressScale) * dp * 0.5f));
            int ix = Math.round(cx);
            int iy = Math.round(cy);
            icon.setBounds(ix - half, iy - half, ix + half, iy + half);
            int saved = canvas.saveLayer(ix - half - 2, iy - half - 2, ix + half + 2, iy + half + 2, null);
            icon.draw(canvas);
            canvas.drawColor(transportOnPrimaryContainer, PorterDuff.Mode.SRC_IN);
            canvas.restoreToCount(saved);

            param.setResult(null);
            if (moving && view.isShown()) {
                view.postInvalidateOnAnimation();
            }
            return true;
        } catch (Throwable e) {
            transportBroken = true;
            Log.w(TAG, "m3e transport: " + e, e);
            return false;
        }
    }

    private static final float GLOW_PAD_DP = 26f;
    private static final float GLOW_BLUR_DP = 20f;
    private static final Paint GLOW_PAINT = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private static int transportGlow;
    private static boolean transportGlowBeat;
    private static Bitmap glowBitmap;
    private static long glowKey;

    /** The glow under the Play button, in the button's own shape: 0 for none; beat: it breathes with the music. */
    public static void setTransportGlow(int color, boolean beat) {
        transportGlowBeat = beat;
        if (color == 0 || transportGlow == 0) {
            Tint.drop("m3e play glow");
            transportGlow = color;
        } else {
            Tint.to("m3e play glow", transportGlow, color, now -> transportGlow = now);
        }
        if (color == 0) {
            glowBitmap = null;
        }
    }

    private static void drawTransportGlow(View view, Canvas canvas, RectF box, float dp) {
        if (transportGlow == 0) {
            return;
        }
        float w = BASE_PLAY_W * dp;
        float h = box.height();
        boolean cookie = transportPlayShape == PLAY_COOKIE;
        float corner = cookie ? h * 0.5f : clamp(playRadius.value * dp, 8f * dp, h * 0.5f);
        int step = Math.round(corner / (4f * dp));  // the corner's morph in steps of 4 dp
        long key = ((long) Math.round(h) << 16) | (step << 1) | (cookie ? 1 : 0);
        if (glowBitmap == null || glowKey != key) {
            float pad = GLOW_PAD_DP * dp;
            Bitmap bitmap = Bitmap.createBitmap(Math.round(w + 2f * pad), Math.round(h + 2f * pad), Bitmap.Config.ALPHA_8);
            Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
            paint.setMaskFilter(new BlurMaskFilter(GLOW_BLUR_DP * dp, BlurMaskFilter.Blur.NORMAL));
            RectF shape = new RectF(pad, pad, pad + w, pad + h);
            if (cookie) {
                new Canvas(bitmap).drawOval(shape, paint);
            } else {
                new Canvas(bitmap).drawRoundRect(shape, step * 4f * dp, step * 4f * dp, paint);
            }
            glowBitmap = bitmap;
            glowKey = key;
        }
        float hit = transportGlowBeat ? Beat.hit() : 0f;
        float grow = 1f + 0.1f * hit;
        GLOW_PAINT.setColor(transportGlow);
        GLOW_PAINT.setAlpha(Math.round(255 * (0.6f + 0.35f * hit)));
        int saved = canvas.save();
        canvas.translate(box.centerX(), box.centerY());
        canvas.scale(grow * box.width() / w, grow);
        canvas.drawBitmap(glowBitmap, -glowBitmap.getWidth() / 2f, -glowBitmap.getHeight() / 2f, GLOW_PAINT);
        canvas.restoreToCount(saved);
        if (transportGlowBeat && view.isShown() && (!PlayHalo.paused() || Beat.moving())) {
            view.postInvalidateOnAnimation();
        }
    }

    private static void ensureTransportFields(Class<?> cls) {
        if (reflectedClass == cls) {
            return;
        }
        reflectedClass = cls;
        iconField = findField(cls, "playPauseDrawable");
        loadingField = findField(cls, "loading");
        spinnerField = findField(cls, "loadingDrawable");
        playingField = findField(cls, "playing");
    }

    private static boolean readPlaying(View view) {
        ensureTransportFields(view.getClass());
        if (playingField != null) {
            try {
                return playingField.getBoolean(view);
            } catch (Throwable ignored) {
            }
        }
        return transportPlaying;
    }

    // =========================================================================
    // 2. Connected Button Group Animator (Action Tray & 4-Tab Settings Group)
    // =========================================================================

    /**
     * Attaches M3E Connected Button Group corner & optional reactive-width spring physics to row.
     * Non-stealing touch listeners drive inner corner morph (innerRestDp -> 14dp pressed -> innerActiveDp)
     * and reactive LinearLayout weights via Fast Spatial springs.
     */
    public static void attachConnectedGroup(ViewGroup row, int outerRadiusDp, int innerRestDp, int innerActiveDp,
                                            int bgColor, int activeBgColor, int fgColor, int activeFgColor,
                                            boolean reactiveWidth) {
        if (row == null) {
            return;
        }
        ConnectedGroup group = CONNECTED_GROUPS.get(row);
        if (group == null) {
            group = new ConnectedGroup(row);
            CONNECTED_GROUPS.put(row, group);
        }
        group.configure(outerRadiusDp, innerRestDp, innerActiveDp, bgColor, activeBgColor, fgColor, activeFgColor,
                reactiveWidth, true);
    }

    /** Updates the active bitmask (bit i = child i active) and colors of a connected button group. */
    public static void updateConnectedGroup(ViewGroup row, int activeMask, int bgColor, int activeBgColor,
                                            int fgColor, int activeFgColor) {
        if (row == null) {
            return;
        }
        ConnectedGroup group = CONNECTED_GROUPS.get(row);
        if (group == null) {
            return;
        }
        group.update(activeMask, bgColor, activeBgColor, fgColor, activeFgColor);
    }

    public static void releaseConnectedGroup(ViewGroup row) {
        if (row == null) {
            return;
        }
        ConnectedGroup group = CONNECTED_GROUPS.remove(row);
        if (group != null) {
            group.release();
        }
    }

    /** The 24dp thumb scales about its center. Its left edge at rest is 8dp when off and 24dp when on. */
    public static void toggleSwitch(View track, View thumb, boolean on, boolean animate,
                                    int bg, int activeBg, int fg, int activeFg) {
        GradientDrawable rail = (GradientDrawable) track.getBackground();
        GradientDrawable handle = (GradientDrawable) thumb.getBackground();
        float dp = track.getResources().getDisplayMetrics().density;
        boolean rtl = track.getLayoutDirection() == View.LAYOUT_DIRECTION_RTL;
        M3eMotion.toggle(track, on, animate, (position, color) -> {
            float scale = (16f + 8f * position) / 24f;
            thumb.setTranslationX(dp * (4f + 20f * (rtl ? 1f - position : position)));
            thumb.setScaleX(scale);
            thumb.setScaleY(scale);
            rail.setColor(Tint.blend(bg, activeBg, color));
            handle.setColor(Tint.blend(fg, activeFg, color));
        });
    }

    private static final class ConnectedGroup {
        private static final float PRESS_INNER_DP = 14f;
        private static final float ACTIVE_WEIGHT = 1.18f;
        private static final float SIBLING_WEIGHT = 0.94f;

        private final WeakReference<ViewGroup> rowRef;
        private final float dp;
        private float outerPx;
        private float innerRestPx;
        private float innerPressPx;
        private float innerActivePx;
        private int bgColor;
        private int activeBgColor;
        private int fgColor;
        private int activeFgColor;
        private boolean reactiveWidth;
        private int activeMask;

        private Spring1D[] innerRadii = new Spring1D[0];
        private Spring1D[] weights = new Spring1D[0];
        private Spring1D[] selection = new Spring1D[0];
        private boolean[] pressed = new boolean[0];
        private GradientDrawable[] drawables = new GradientDrawable[0];
        private float[][] radiiBuf = new float[0][0];

        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                stepFrame();
            }
        };

        ConnectedGroup(ViewGroup row) {
            this.rowRef = new WeakReference<>(row);
            this.dp = row.getResources().getDisplayMetrics().density;
            this.innerPressPx = PRESS_INNER_DP * dp;
        }

        void configure(int outerDp, int restDp, int activeDp, int bg, int actBg, int fg, int actFg,
                       boolean reactive, boolean snap) {
            outerPx = Math.max(0f, outerDp * dp);
            innerRestPx = Math.max(0f, restDp * dp);
            innerActivePx = Math.max(0f, activeDp * dp);
            bgColor = bg;
            activeBgColor = actBg;
            fgColor = fg;
            activeFgColor = actFg;
            reactiveWidth = reactive;
            syncChildren(snap);
            updateTargets(snap);
            applyColors();
            applyVisuals(true);
            if (!snap) {
                wake();
            }
        }

        void update(int mask, int bg, int actBg, int fg, int actFg) {
            activeMask = mask;
            bgColor = bg;
            activeBgColor = actBg;
            fgColor = fg;
            activeFgColor = actFg;
            ViewGroup row = rowRef.get();
            boolean offscreen = row == null || !row.isAttachedToWindow() || !row.isShown() || M3eMotion.reduced();
            syncChildren(offscreen);
            updateTargets(offscreen);
            applyColors();
            applyVisuals(true);
            if (!offscreen) {
                wake();
            }
        }

        void release() {
            ViewGroup row = rowRef.get();
            if (row != null) {
                row.removeCallbacks(tick);
                row.removeOnAttachStateChangeListener(attachListener);
                for (int i = 0; i < row.getChildCount(); i++) {
                    View child = row.getChildAt(i);
                    if (child != null) {
                        child.setOnTouchListener(null);
                        child.setScaleX(1f);
                        child.setScaleY(1f);
                    }
                }
            }
            scheduled = false;
            lastMs = 0;
        }

        private final View.OnAttachStateChangeListener attachListener = new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View v) {
                clearAllPressed(true);
            }

            @Override
            public void onViewDetachedFromWindow(View v) {
                clearAllPressed(true);
            }
        };

        private boolean attachBound;
        private int touchBoundCount = -1;

        private void clearAllPressed(boolean snap) {
            boolean any = false;
            for (int i = 0; i < pressed.length; i++) {
                if (pressed[i]) {
                    pressed[i] = false;
                    any = true;
                }
            }
            if (snap) {
                ViewGroup row = rowRef.get();
                if (row != null) {
                    row.removeCallbacks(tick);
                }
                scheduled = false;
                lastMs = 0;
            }
            if (any || snap) {
                updateTargets(snap);
                if (snap) {
                    applyColors();
                }
                applyVisuals(false);
            }
        }

        private void syncChildren(boolean snap) {
            ViewGroup row = rowRef.get();
            if (row == null) {
                return;
            }
            if (!attachBound) {
                attachBound = true;
                row.addOnAttachStateChangeListener(attachListener);
            }
            int count = row.getChildCount();
            boolean resized = count != innerRadii.length;
            if (resized) {
                Spring1D[] nextR = new Spring1D[count];
                Spring1D[] nextW = new Spring1D[count];
                Spring1D[] nextS = new Spring1D[count];
                boolean[] nextP = new boolean[count];
                GradientDrawable[] nextD = new GradientDrawable[count];
                float[][] nextBuf = new float[count][8];
                for (int i = 0; i < count; i++) {
                    if (i < innerRadii.length) {
                        nextR[i] = innerRadii[i];
                        nextW[i] = weights[i];
                        nextS[i] = selection[i];
                        nextP[i] = pressed[i];
                        nextD[i] = drawables[i];
                        nextBuf[i] = radiiBuf[i];
                    } else {
                        nextR[i] = Spring1D.create(innerRestPx, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
                        nextW[i] = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
                        nextS[i] = Spring1D.create(0f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
                        nextD[i] = makeSolidDrawable(bgColor);
                    }
                }
                innerRadii = nextR;
                weights = nextW;
                selection = nextS;
                pressed = nextP;
                drawables = nextD;
                radiiBuf = nextBuf;
            }
            boolean bindTouch = resized || touchBoundCount != count;
            final float slop = 12f * dp;
            for (int i = 0; i < count; i++) {
                View child = row.getChildAt(i);
                if (child == null) {
                    continue;
                }
                if (child.getBackground() != drawables[i]) {
                    child.setBackground(drawables[i]);
                }
                if (bindTouch) {
                    final int idx = i;
                    child.setOnTouchListener((v, ev) -> {
                        int action = ev.getActionMasked();
                        if (action == MotionEvent.ACTION_DOWN) {
                            setChildPressed(idx, true);
                        } else if (action == MotionEvent.ACTION_MOVE) {
                            float x = ev.getX();
                            float y = ev.getY();
                            if (x < -slop || x > v.getWidth() + slop || y < -slop || y > v.getHeight() + slop) {
                                setChildPressed(idx, false);
                            }
                        } else if (action == MotionEvent.ACTION_UP
                                || action == MotionEvent.ACTION_CANCEL
                                || action == MotionEvent.ACTION_POINTER_UP
                                || action == MotionEvent.ACTION_OUTSIDE) {
                            setChildPressed(idx, false);
                        }
                        return false;
                    });
                }
                if (snap) {
                    pressed[i] = false;
                }
            }
            touchBoundCount = count;
        }

        private void setChildPressed(int idx, boolean isDown) {
            if (idx < 0 || idx >= pressed.length || pressed[idx] == isDown) {
                return;
            }
            pressed[idx] = isDown;
            updateTargets(false);
            wake();
        }

        private void applyColors() {
            ViewGroup row = rowRef.get();
            if (row == null) {
                return;
            }
            int count = Math.min(row.getChildCount(), drawables.length);
            for (int i = 0; i < count; i++) {
                paintChild(row, i);
            }
        }

        private void paintChild(ViewGroup row, int i) {
            float t = selection[i].value;
            drawables[i].setColor(Tint.blend(bgColor, activeBgColor, t));
            // The player's tray only supplies plates. Its icons belong to the client.
            if (fgColor != 0 || activeFgColor != 0) {
                tintView(row.getChildAt(i), Tint.blend(fgColor, activeFgColor, t), 0);
            }
        }

        private void updateTargets(boolean snap) {
            ViewGroup row = rowRef.get();
            if (row == null) {
                return;
            }
            int count = Math.min(row.getChildCount(), innerRadii.length);
            boolean morph = Spring1D.morphOn();
            for (int i = 0; i < count; i++) {
                boolean active = (activeMask & (1 << i)) != 0;
                float targetR;
                if (!morph) {
                    targetR = innerRestPx;
                } else if (pressed[i]) {
                    targetR = innerPressPx;
                } else if (active) {
                    targetR = innerActivePx;
                } else {
                    targetR = innerRestPx;
                }
                float targetScale = (morph && pressed[i]) ? 0.94f : 1f;
                if (snap) {
                    innerRadii[i].snap(targetR);
                    weights[i].snap(targetScale);
                    selection[i].snap(active ? 1f : 0f);
                } else {
                    innerRadii[i].setTarget(targetR);
                    weights[i].setTarget(targetScale);
                    selection[i].setTarget(active ? 1f : 0f);
                }
            }
        }

        private void wake() {
            ViewGroup row = rowRef.get();
            if (row == null || scheduled) {
                return;
            }
            scheduled = true;
            lastMs = 0;
            row.postOnAnimation(tick);
        }

        private void stepFrame() {
            ViewGroup row = rowRef.get();
            if (row == null || !row.isAttachedToWindow()) {
                clearAllPressed(true);
                lastMs = 0;
                return;
            }
            if (!row.isShown()) {
                clearAllPressed(true);
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;

            int count = Math.min(row.getChildCount(), innerRadii.length);
            boolean moving = false;
            for (int i = 0; i < count; i++) {
                if (innerRadii[i].step(dt)) {
                    moving = true;
                }
                if (weights[i].step(dt)) {
                    moving = true;
                }
                if (!selection[i].isSettled()) {
                    moving |= selection[i].step(dt);
                    paintChild(row, i);
                }
            }
            applyVisuals(false);
            if (moving && row.isShown()) {
                scheduled = true;
                row.postOnAnimation(tick);
            } else {
                if (moving) {
                    clearAllPressed(true);
                }
                lastMs = 0;
            }
        }

        private void applyVisuals(boolean forceLayout) {
            ViewGroup row = rowRef.get();
            if (row == null) {
                return;
            }
            int count = Math.min(row.getChildCount(), innerRadii.length);
            int firstVis = -1;
            int lastVis = -1;
            for (int i = 0; i < count; i++) {
                View c = row.getChildAt(i);
                if (c != null && c.getVisibility() != View.GONE) {
                    if (firstVis < 0) {
                        firstVis = i;
                    }
                    lastVis = i;
                }
            }
            boolean isHorizLinear = row instanceof LinearLayout
                    && ((LinearLayout) row).getOrientation() == LinearLayout.HORIZONTAL;
            boolean needLayout = false;
            for (int i = 0; i < count; i++) {
                View c = row.getChildAt(i);
                if (c == null) {
                    continue;
                }
                float rIn = clamp(innerRadii[i].value, 0f, outerPx > 0f ? outerPx : Float.MAX_VALUE);
                float rL = (i == firstVis) ? outerPx : rIn;
                float rR = (i == lastVis) ? outerPx : rIn;
                float[] buf = radiiBuf[i];
                buf[0] = rL;
                buf[1] = rL;
                buf[2] = rR;
                buf[3] = rR;
                buf[4] = rR;
                buf[5] = rR;
                buf[6] = rL;
                buf[7] = rL;
                drawables[i].setCornerRadii(buf);

                float sc = clamp(weights[i].value, 0.85f, 1.05f);
                c.setScaleX(sc);
                c.setScaleY(sc);

                // Never mutate layout weights or call requestLayout() during animation frames:
                // keep equal static weights on configure only so PlayerLayout never stalls.
                if (forceLayout && reactiveWidth && isHorizLinear
                        && c.getLayoutParams() instanceof LinearLayout.LayoutParams) {
                    LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) c.getLayoutParams();
                    if (lp.width != 0 || Math.abs(lp.weight - 1f) > 0.002f) {
                        lp.width = 0;
                        lp.weight = 1f;
                        needLayout = true;
                    }
                }
            }
            if (needLayout) {
                row.requestLayout();
            }
        }
    }

    // =========================================================================
    // 3. Split Button Animator (Chevron 0 <-> 180 deg + Inner Corners 4 <-> 10dp)
    // =========================================================================

    /** Attaches M3E Split Button corner morph and chevron rotation springs to mainBtn + dropBtn. */
    public static void attachSplitButton(View mainBtn, View dropBtn, View chevronView, int bgColor, int fgColor) {
        if (dropBtn == null) {
            return;
        }
        SplitState state = SPLIT_BUTTONS.get(dropBtn);
        if (state == null) {
            state = new SplitState(mainBtn, dropBtn, chevronView);
            SPLIT_BUTTONS.put(dropBtn, state);
        } else {
            state.rebind(mainBtn, chevronView);
        }
        state.setColors(bgColor, fgColor);
        state.applyVisuals();
    }

    /** Springs chevron rotation 0 <-> 180 deg and inner corners 4dp <-> 10dp for the split button. */
    public static void setSplitOpen(View dropBtn, boolean open) {
        if (dropBtn == null) {
            return;
        }
        SplitState state = SPLIT_BUTTONS.get(dropBtn);
        if (state != null) {
            state.setOpen(open);
        }
    }

    public static void setSplitColors(View dropBtn, int bgColor, int fgColor) {
        if (dropBtn == null) {
            return;
        }
        SplitState state = SPLIT_BUTTONS.get(dropBtn);
        if (state != null) {
            state.setColors(bgColor, fgColor);
        }
    }

    public static void releaseSplitButton(View dropBtn) {
        if (dropBtn == null) {
            return;
        }
        SplitState state = SPLIT_BUTTONS.remove(dropBtn);
        if (state != null) {
            state.release();
        }
    }

    private static final class SplitState {
        private static final float OUTER_DP = 22f;
        private static final float INNER_REST_DP = 4f;
        private static final float INNER_PRESS_DP = 8f;
        private static final float INNER_OPEN_DP = 10f;

        private WeakReference<View> mainRef;
        private final WeakReference<View> dropRef;
        private WeakReference<View> chevronRef;
        private final float dp;

        private final GradientDrawable mainBg = makeSolidDrawable(0);
        private final GradientDrawable dropBg = makeSolidDrawable(0);
        private final float[] mainRadii = new float[8];
        private final float[] dropRadii = new float[8];

        private final Spring1D rotSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D innerSpring;

        private boolean open;
        private boolean mainPressed;
        private boolean dropPressed;
        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                stepFrame();
            }
        };

        private final View.OnAttachStateChangeListener attachListener = new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View v) {
                clearPressed(true);
            }

            @Override
            public void onViewDetachedFromWindow(View v) {
                clearPressed(true);
            }
        };

        private void clearPressed(boolean snap) {
            if (mainPressed || dropPressed || snap) {
                mainPressed = false;
                dropPressed = false;
                updateTargets(snap);
                applyVisuals();
            }
        }

        SplitState(View mainBtn, View dropBtn, View chevronView) {
            this.dropRef = new WeakReference<>(dropBtn);
            this.dp = dropBtn.getResources().getDisplayMetrics().density;
            this.innerSpring = Spring1D.create(INNER_REST_DP * dp, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
            rebind(mainBtn, chevronView);
            bindDrop(dropBtn);
            dropBtn.addOnAttachStateChangeListener(attachListener);
        }

        void rebind(View mainBtn, View chevronView) {
            mainRef = new WeakReference<>(mainBtn);
            chevronRef = new WeakReference<>(chevronView);
            final float slop = 12f * dp;
            if (mainBtn != null) {
                if (mainBtn.getBackground() != mainBg) {
                    mainBtn.setBackground(mainBg);
                }
                mainBtn.setOnTouchListener((v, ev) -> {
                    int a = ev.getActionMasked();
                    if (a == MotionEvent.ACTION_DOWN) {
                        mainPressed = true;
                        updateTargets(false);
                        wake();
                    } else if (a == MotionEvent.ACTION_MOVE) {
                        float x = ev.getX();
                        float y = ev.getY();
                        if (mainPressed && (x < -slop || x > v.getWidth() + slop || y < -slop || y > v.getHeight() + slop)) {
                            mainPressed = false;
                            updateTargets(false);
                            wake();
                        }
                    } else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL) {
                        mainPressed = false;
                        updateTargets(false);
                        wake();
                    }
                    return false;
                });
            }
        }

        private void bindDrop(View dropBtn) {
            final float slop = 12f * dp;
            if (dropBtn.getBackground() != dropBg) {
                dropBtn.setBackground(dropBg);
            }
            dropBtn.setOnTouchListener((v, ev) -> {
                int a = ev.getActionMasked();
                if (a == MotionEvent.ACTION_DOWN) {
                    dropPressed = true;
                    updateTargets(false);
                    wake();
                } else if (a == MotionEvent.ACTION_MOVE) {
                    float x = ev.getX();
                    float y = ev.getY();
                    if (dropPressed && (x < -slop || x > v.getWidth() + slop || y < -slop || y > v.getHeight() + slop)) {
                        dropPressed = false;
                        updateTargets(false);
                        wake();
                    }
                } else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL) {
                    dropPressed = false;
                    updateTargets(false);
                    wake();
                }
                return false;
            });
        }

        void setColors(int bgColor, int fgColor) {
            mainBg.setColor(bgColor);
            dropBg.setColor(bgColor);
            if (fgColor != 0) {
                View m = mainRef.get();
                View d = dropRef.get();
                View c = chevronRef.get();
                if (m != null) {
                    tintView(m, fgColor, 0);
                }
                if (d != null) {
                    tintView(d, fgColor, 0);
                }
                if (c != null) {
                    tintView(c, fgColor, 0);
                }
            }
        }

        void setOpen(boolean nextOpen) {
            if (open == nextOpen) {
                return;
            }
            open = nextOpen;
            View d = dropRef.get();
            boolean offscreen = d == null || !d.isAttachedToWindow() || !d.isShown();
            updateTargets(offscreen);
            if (offscreen) {
                applyVisuals();
            } else {
                wake();
            }
        }

        void release() {
            View d = dropRef.get();
            if (d != null) {
                d.removeCallbacks(tick);
                d.removeOnAttachStateChangeListener(attachListener);
                d.setOnTouchListener(null);
            }
            View m = mainRef.get();
            if (m != null) {
                m.setOnTouchListener(null);
            }
            scheduled = false;
            lastMs = 0;
        }

        private void updateTargets(boolean snap) {
            float rotTarget = open ? 180f : 0f;
            float innerDp;
            if (!Spring1D.morphOn()) {
                innerDp = INNER_REST_DP;
            } else if (open) {
                innerDp = INNER_OPEN_DP;
            } else if (mainPressed || dropPressed) {
                innerDp = INNER_PRESS_DP;
            } else {
                innerDp = INNER_REST_DP;
            }
            if (snap) {
                rotSpring.snap(rotTarget);
                innerSpring.snap(innerDp * dp);
            } else {
                rotSpring.setTarget(rotTarget);
                innerSpring.setTarget(innerDp * dp);
            }
        }

        private void wake() {
            View d = dropRef.get();
            if (d == null || scheduled) {
                return;
            }
            scheduled = true;
            lastMs = 0;
            d.postOnAnimation(tick);
        }

        private void stepFrame() {
            View d = dropRef.get();
            if (d == null || !d.isAttachedToWindow() || !d.isShown()) {
                clearPressed(true);
                lastMs = 0;
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = false;
            if (rotSpring.step(dt)) {
                moving = true;
            }
            if (innerSpring.step(dt)) {
                moving = true;
            }
            applyVisuals();
            if (moving && d.isShown()) {
                scheduled = true;
                d.postOnAnimation(tick);
            } else {
                if (moving) {
                    clearPressed(true);
                }
                lastMs = 0;
            }
        }

        void applyVisuals() {
            View d = dropRef.get();
            View m = mainRef.get();
            float h = d != null && d.getHeight() > 0 ? d.getHeight()
                    : (m != null && m.getHeight() > 0 ? m.getHeight() : OUTER_DP * 2f * dp);
            float outer = Math.max(OUTER_DP * dp, h * 0.5f);
            float in = clamp(innerSpring.value, 0f, outer);

            mainRadii[0] = outer;
            mainRadii[1] = outer;
            mainRadii[2] = in;
            mainRadii[3] = in;
            mainRadii[4] = in;
            mainRadii[5] = in;
            mainRadii[6] = outer;
            mainRadii[7] = outer;
            mainBg.setCornerRadii(mainRadii);

            dropRadii[0] = in;
            dropRadii[1] = in;
            dropRadii[2] = outer;
            dropRadii[3] = outer;
            dropRadii[4] = outer;
            dropRadii[5] = outer;
            dropRadii[6] = in;
            dropRadii[7] = in;
            dropBg.setCornerRadii(dropRadii);

            View c = chevronRef.get();
            if (c != null) {
                c.setRotation(rotSpring.value);
            }
        }
    }

    // =========================================================================
    // 4. M3E Custom Slider (4x22dp Vertical Pill Thumb + Track Gap, Zero Outlines)
    // =========================================================================

    /**
     * Attaches a Material 3 Expressive slider inside holder.
     * Read current value via getSliderValue(holder) inside onLive / onDone Runnables.
     */
    public static void attachSlider(ViewGroup holder, float min, float max, float step, float value,
                                    int activeColor, int trackColor, int surfaceColor,
                                    Runnable onLive, Runnable onDone) {
        if (holder == null) {
            return;
        }
        M3eSliderView view = findSlider(holder);
        if (view == null) {
            removeStaleSlider(holder);
            view = new M3eSliderView(holder.getContext(), holder);
            float dp = holder.getResources().getDisplayMetrics().density;
            int hPx = Math.max(1, Math.round(36f * dp));
            holder.addView(view, M3eShapes.makeLayoutParams(holder, ViewGroup.LayoutParams.MATCH_PARENT, hPx,
                    Gravity.CENTER_VERTICAL));
        }
        view.configure(min, max, step, value, activeColor, trackColor, surfaceColor, onLive, onDone);
    }

    public static void setSliderValue(ViewGroup holder, float value) {
        M3eSliderView view = findSlider(holder);
        if (view != null) {
            view.setExternalValue(value);
        }
    }

    public static float getSliderValue(ViewGroup holder) {
        M3eSliderView view = findSlider(holder);
        if (view != null) {
            return view.getValue();
        }
        if (holder != null && holder.getTag() instanceof Float) {
            return (Float) holder.getTag();
        }
        return 0f;
    }

    public static void setSliderColors(ViewGroup holder, int activeColor, int trackColor, int surfaceColor) {
        M3eSliderView view = findSlider(holder);
        if (view != null) {
            view.setColors(activeColor, trackColor, surfaceColor);
        }
    }

    public static void releaseSlider(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        removeStaleSlider(holder);
    }

    private static M3eSliderView findSlider(ViewGroup holder) {
        if (holder == null) {
            return null;
        }
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof M3eSliderView) {
                return (M3eSliderView) child;
            }
        }
        return null;
    }

    private static void removeStaleSlider(ViewGroup holder) {
        String name = M3eSliderView.class.getName();
        for (int i = holder.getChildCount() - 1; i >= 0; i--) {
            View child = holder.getChildAt(i);
            if (child != null && name.equals(child.getClass().getName())) {
                holder.removeViewAt(i);
            }
        }
    }

    static final class M3eSliderView extends View {
        private final WeakReference<ViewGroup> holderRef;
        private final float dp;
        private final Paint activePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint thumbPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path activePath = new Path();
        private final Path trackPath = new Path();
        private final RectF segRect = new RectF();
        private final float[] activeRadii = new float[8];
        private final float[] trackRadii = new float[8];

        private final Spring1D dragSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D posSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);

        private float minVal;
        private float maxVal = 1f;
        private float stepVal;
        private float currentVal;
        private boolean dragging;
        private Runnable onLive;
        private Runnable onDone;
        private long lastMs;

        M3eSliderView(Context context, ViewGroup holder) {
            super(context);
            this.holderRef = new WeakReference<>(holder);
            this.dp = context.getResources().getDisplayMetrics().density;
            activePaint.setStyle(Paint.Style.FILL);
            trackPaint.setStyle(Paint.Style.FILL);
            thumbPaint.setStyle(Paint.Style.FILL);
            setWillNotDraw(false);
            setClickable(true);
        }

        void configure(float min, float max, float step, float value, int activeColor, int trackColor,
                       int surfaceColor, Runnable live, Runnable done) {
            minVal = min;
            maxVal = max > min ? max : min + 1f;
            stepVal = Math.max(0f, step);
            onLive = live;
            onDone = done;
            setColors(activeColor, trackColor, surfaceColor);
            currentVal = snapValue(value);
            syncHolderTag();
            posSpring.snap(toNorm(currentVal));
            dragSpring.snap(0f);
            invalidate();
        }

        void setColors(int activeColor, int trackColor, int surfaceColor) {
            activePaint.setColor(activeColor);
            thumbPaint.setColor(activeColor);
            trackPaint.setColor(trackColor);
            invalidate();
        }

        void setExternalValue(float value) {
            if (dragging) {
                return;
            }
            float next = snapValue(value);
            if (Math.abs(next - currentVal) > 1e-6f) {
                currentVal = next;
                syncHolderTag();
                posSpring.setTarget(toNorm(currentVal));
                lastMs = 0;
                postInvalidateOnAnimation();
            }
        }

        float getValue() {
            return currentVal;
        }

        private float toNorm(float val) {
            float span = maxVal - minVal;
            return span > 0f ? clamp01((val - minVal) / span) : 0f;
        }

        private float snapValue(float raw) {
            float c = clamp(raw, minVal, maxVal);
            if (stepVal > 0f) {
                int idx = Math.round((c - minVal) / stepVal);
                c = clamp(minVal + idx * stepVal, minVal, maxVal);
            }
            return c;
        }

        private void syncHolderTag() {
            ViewGroup holder = holderRef.get();
            if (holder != null) {
                Object tag = holder.getTag();
                if (tag == null || tag instanceof Float) {
                    holder.setTag(Float.valueOf(currentVal));
                }
            }
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            if (!isEnabled()) {
                return false;
            }
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_DOWN) {
                dragging = true;
                ViewParent parent = getParent();
                if (parent != null) {
                    parent.requestDisallowInterceptTouchEvent(true);
                }
                dragSpring.setTarget(1f);
                updateFromTouch(event.getX(), true);
                lastMs = 0;
                postInvalidateOnAnimation();
                return true;
            }
            if (action == MotionEvent.ACTION_MOVE && dragging) {
                updateFromTouch(event.getX(), false);
                return true;
            }
            if ((action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) && dragging) {
                dragging = false;
                ViewParent parent = getParent();
                if (parent != null) {
                    parent.requestDisallowInterceptTouchEvent(false);
                }
                dragSpring.setTarget(0f);
                posSpring.setTarget(toNorm(currentVal));
                lastMs = 0;
                postInvalidateOnAnimation();
                Runnable done = onDone;
                if (done != null) {
                    try {
                        done.run();
                    } catch (Throwable e) {
                        Log.w(TAG, "m3e slider done: " + e);
                    }
                }
                return true;
            }
            return super.onTouchEvent(event);
        }

        private void updateFromTouch(float x, boolean forceNotify) {
            int w = getWidth();
            float pad = 6f * dp;
            float usable = Math.max(1f, w - pad * 2f);
            float norm = clamp01((x - pad) / usable);
            float next = snapValue(minVal + norm * (maxVal - minVal));
            boolean changed = Math.abs(next - currentVal) > 1e-6f;
            currentVal = next;
            syncHolderTag();
            if (stepVal > 0f) {
                posSpring.setTarget(toNorm(currentVal));
            } else {
                posSpring.snap(norm);
            }
            if (changed || forceNotify) {
                Runnable live = onLive;
                if (live != null) {
                    try {
                        live.run();
                    } catch (Throwable e) {
                        Log.w(TAG, "m3e slider live: " + e);
                    }
                }
            }
            postInvalidateOnAnimation();
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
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

            boolean moving = false;
            if (dragSpring.step(dt)) {
                moving = true;
            }
            if (posSpring.step(dt)) {
                moving = true;
            }

            float dragT = clamp01(dragSpring.value);
            float posT = clamp01(posSpring.value);
            float pad = 6f * dp;
            float left = pad;
            float right = Math.max(left + 1f, w - pad);
            float midY = h * 0.5f;
            float thumbX = left + posT * (right - left);

            float trackH = 8f * dp;
            float outerR = trackH * 0.5f;
            float innerR = 2f * dp;
            float thumbW = (4f + 2f * dragT) * dp;
            float thumbH = (22f + 4f * dragT) * dp;
            float gap = thumbW * 0.5f + 4f * dp;

            // Active (left) track segment: rounded outer left, 2dp near thumb gap.
            float actRight = thumbX - gap;
            if (actRight > left + 1f) {
                segRect.set(left, midY - outerR, actRight, midY + outerR);
                activeRadii[0] = outerR;
                activeRadii[1] = outerR;
                activeRadii[2] = innerR;
                activeRadii[3] = innerR;
                activeRadii[4] = innerR;
                activeRadii[5] = innerR;
                activeRadii[6] = outerR;
                activeRadii[7] = outerR;
                activePath.rewind();
                activePath.addRoundRect(segRect, activeRadii, Path.Direction.CW);
                canvas.drawPath(activePath, activePaint);
            }

            // Inactive (right) track segment: 2dp near thumb gap, rounded outer right.
            float inactLeft = thumbX + gap;
            if (right > inactLeft + 1f) {
                segRect.set(inactLeft, midY - outerR, right, midY + outerR);
                trackRadii[0] = innerR;
                trackRadii[1] = innerR;
                trackRadii[2] = outerR;
                trackRadii[3] = outerR;
                trackRadii[4] = outerR;
                trackRadii[5] = outerR;
                trackRadii[6] = innerR;
                trackRadii[7] = innerR;
                trackPath.rewind();
                trackPath.addRoundRect(segRect, trackRadii, Path.Direction.CW);
                canvas.drawPath(trackPath, trackPaint);

                // Official M3E stop indicator dot at end of inactive track.
                float stopCx = right - outerR;
                if (stopCx > inactLeft + 3f * dp) {
                    canvas.drawCircle(stopCx, midY, 2f * dp, activePaint);
                }
            }

            // Vertical M3E pill thumb (4x22dp resting -> 6x26dp dragging).
            float thumbR = thumbW * 0.5f;
            segRect.set(thumbX - thumbR, midY - thumbH * 0.5f, thumbX + thumbR, midY + thumbH * 0.5f);
            canvas.drawRoundRect(segRect, thumbR, thumbR, thumbPaint);

            if (moving && isShown()) {
                postInvalidateOnAnimation();
            } else {
                lastMs = 0;
            }
        }
    }

    // =========================================================================
    // 5. Standalone Spring Press / Active Corner Morph Helper
    // =========================================================================

    /**
     * Attaches Fast Spatial corner-radius & press-scale spring morphing to a standalone button or chip.
     */
    public static void attachPressMorph(View view, int restRadiusDp, int pressRadiusDp, int activeRadiusDp,
                                        int bgColor, int activeBgColor, boolean active) {
        attachRowMorph(view, restRadiusDp, restRadiusDp, pressRadiusDp, activeRadiusDp, bgColor, activeBgColor, active);
    }

    /**
     * Variant for M3E segmented grouped list rows with distinct top and bottom resting corner radii
     * (e.g., [20, 4], [4, 4], [4, 20] -> 16dp pressed -> 20dp active).
     */
    public static void attachRowMorph(View view, int topRestDp, int bottomRestDp, int pressRadiusDp,
                                      int activeRadiusDp, int bgColor, int activeBgColor, boolean active) {
        if (view == null) {
            return;
        }
        PressMorph morph = PRESS_MORPHS.get(view);
        if (morph == null) {
            morph = new PressMorph(view);
            PRESS_MORPHS.put(view, morph);
        }
        morph.configure(topRestDp, bottomRestDp, pressRadiusDp, activeRadiusDp, bgColor, activeBgColor, active);
    }

    public static void setPressMorphState(View view, int bgColor, int activeBgColor, boolean active) {
        if (view == null) {
            return;
        }
        PressMorph morph = PRESS_MORPHS.get(view);
        if (morph != null) {
            morph.setState(bgColor, activeBgColor, active);
        }
    }

    /** Snaps any active press state on a single view back to its resting corner/scale immediately. */
    public static void resetPressMorph(View view) {
        if (view == null) {
            return;
        }
        PressMorph morph = PRESS_MORPHS.get(view);
        if (morph != null) {
            morph.resetPressSnap();
        }
    }

    /** Recursively snaps any active PressMorph and ConnectedGroup press states inside a view tree. */
    public static void resetTreePressMorph(View view) {
        resetTreePressMorph(view, 0);
    }

    private static void resetTreePressMorph(View view, int depth) {
        if (view == null || depth > 24) {
            return;
        }
        PressMorph morph = PRESS_MORPHS.get(view);
        if (morph != null) {
            morph.resetPressSnap();
        }
        if (view instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) view;
            ConnectedGroup group = CONNECTED_GROUPS.get(vg);
            if (group != null) {
                group.clearAllPressed(true);
            }
            for (int i = 0; i < vg.getChildCount(); i++) {
                resetTreePressMorph(vg.getChildAt(i), depth + 1);
            }
        }
    }

    public static void releasePressMorph(View view) {
        if (view == null) {
            return;
        }
        PressMorph morph = PRESS_MORPHS.remove(view);
        if (morph != null) {
            morph.release();
        }
    }

    private static final class PressMorph {
        private final WeakReference<View> viewRef;
        private final float dp;
        private final GradientDrawable bg = makeSolidDrawable(0);
        private final float[] radiiBuf = new float[8];

        private final Spring1D topSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D botSpring = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
        private final Spring1D scaleSpring = Spring1D.create(1f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);

        private float topRestPx;
        private float botRestPx;
        private float pressPx;
        private float activePx;
        private int bgColor;
        private int activeBgColor;
        private boolean active;
        private boolean pressed;
        private boolean sawViewPressed;
        private boolean scheduled;
        private long lastMs;

        private final Runnable tick = new Runnable() {
            @Override
            public void run() {
                scheduled = false;
                stepFrame();
            }
        };

        private final View.OnAttachStateChangeListener attachListener = new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View v) {
                resetPressSnap();
            }

            @Override
            public void onViewDetachedFromWindow(View v) {
                resetPressSnap();
            }
        };

        void resetPressSnap() {
            View v = viewRef.get();
            if (v != null) {
                v.removeCallbacks(tick);
            }
            pressed = false;
            sawViewPressed = false;
            scheduled = false;
            lastMs = 0;
            updateTargets(true);
            applyVisuals();
        }

        PressMorph(View view) {
            this.viewRef = new WeakReference<>(view);
            this.dp = view.getResources().getDisplayMetrics().density;
            bind(view);
        }

        private void bind(View view) {
            if (view.getBackground() != bg) {
                view.setBackground(bg);
            }
            view.addOnAttachStateChangeListener(attachListener);
            final float slop = 12f * dp;
            view.setOnTouchListener((v, ev) -> {
                int a = ev.getActionMasked();
                if (a == MotionEvent.ACTION_DOWN) {
                    if (!pressed) {
                        pressed = true;
                        sawViewPressed = v.isPressed();
                        updateTargets(false);
                        wake();
                    }
                } else if (a == MotionEvent.ACTION_MOVE) {
                    float x = ev.getX();
                    float y = ev.getY();
                    if (pressed && (x < -slop || x > v.getWidth() + slop || y < -slop || y > v.getHeight() + slop)) {
                        pressed = false;
                        sawViewPressed = false;
                        updateTargets(false);
                        wake();
                    }
                } else if (a == MotionEvent.ACTION_UP
                        || a == MotionEvent.ACTION_CANCEL
                        || a == MotionEvent.ACTION_POINTER_UP
                        || a == MotionEvent.ACTION_OUTSIDE) {
                    if (pressed) {
                        pressed = false;
                        sawViewPressed = false;
                        updateTargets(false);
                        wake();
                    }
                }
                return false;
            });
        }

        void configure(int topDp, int botDp, int pressDp, int actDp, int bgCol, int actBgCol, boolean isActive) {
            topRestPx = Math.max(0f, topDp * dp);
            botRestPx = Math.max(0f, botDp * dp);
            pressPx = Math.max(0f, pressDp * dp);
            activePx = Math.max(0f, actDp * dp);
            bgColor = bgCol;
            activeBgColor = actBgCol;
            active = isActive;
            pressed = false;
            View v = viewRef.get();
            if (v != null && v.getBackground() != bg) {
                v.setBackground(bg);
            }
            bg.setColor(active ? activeBgColor : bgColor);
            updateTargets(true);
            applyVisuals();
        }

        void setState(int bgCol, int actBgCol, boolean isActive) {
            bgColor = bgCol;
            activeBgColor = actBgCol;
            active = isActive;
            bg.setColor(active ? activeBgColor : bgColor);
            View v = viewRef.get();
            boolean offscreen = v == null || !v.isAttachedToWindow() || !v.isShown();
            if (offscreen) {
                pressed = false;
            }
            updateTargets(offscreen);
            if (offscreen) {
                applyVisuals();
            } else {
                wake();
            }
        }

        void release() {
            View v = viewRef.get();
            if (v != null) {
                v.removeCallbacks(tick);
                v.removeOnAttachStateChangeListener(attachListener);
                v.setOnTouchListener(null);
                v.setScaleX(1f);
                v.setScaleY(1f);
            }
            pressed = false;
            scheduled = false;
            lastMs = 0;
        }

        private void updateTargets(boolean snap) {
            boolean morph = Spring1D.morphOn();
            float tTop;
            float tBot;
            if (!morph) {
                tTop = topRestPx;
                tBot = botRestPx;
            } else if (pressed) {
                tTop = pressPx;
                tBot = pressPx;
            } else if (active) {
                tTop = activePx;
                tBot = activePx;
            } else {
                tTop = topRestPx;
                tBot = botRestPx;
            }
            View v = viewRef.get();
            boolean wideRow = v != null && v.getWidth() > 200f * dp;
            float tScale = (pressed && morph) ? (wideRow ? 0.985f : 0.95f) : 1f;
            if (snap) {
                topSpring.snap(tTop);
                botSpring.snap(tBot);
                scaleSpring.snap(tScale);
            } else {
                topSpring.setTarget(tTop);
                botSpring.setTarget(tBot);
                scaleSpring.setTarget(tScale);
            }
        }

        private void wake() {
            View v = viewRef.get();
            if (v == null || scheduled) {
                return;
            }
            scheduled = true;
            lastMs = 0;
            v.postOnAnimation(tick);
        }

        private void stepFrame() {
            View v = viewRef.get();
            if (v == null || !v.isAttachedToWindow() || !v.isShown()) {
                resetPressSnap();
                return;
            }
            if (pressed) {
                if (v.isPressed()) {
                    sawViewPressed = true;
                } else if (sawViewPressed && v.isClickable()) {
                    pressed = false;
                    sawViewPressed = false;
                    updateTargets(false);
                }
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastMs == 0 ? 0.016f : Math.min(0.05f, Math.max(0f, (now - lastMs) / 1000f));
            lastMs = now;
            boolean moving = false;
            if (topSpring.step(dt)) {
                moving = true;
            }
            if (botSpring.step(dt)) {
                moving = true;
            }
            if (scaleSpring.step(dt)) {
                moving = true;
            }
            applyVisuals();
            if (moving && v.isShown()) {
                scheduled = true;
                v.postOnAnimation(tick);
            } else {
                if (moving) {
                    resetPressSnap();
                }
                lastMs = 0;
            }
        }

        private void applyVisuals() {
            float top = Math.max(0f, topSpring.value);
            float bot = Math.max(0f, botSpring.value);
            radiiBuf[0] = top;
            radiiBuf[1] = top;
            radiiBuf[2] = top;
            radiiBuf[3] = top;
            radiiBuf[4] = bot;
            radiiBuf[5] = bot;
            radiiBuf[6] = bot;
            radiiBuf[7] = bot;
            bg.setCornerRadii(radiiBuf);

            View v = viewRef.get();
            if (v != null) {
                float sc = Math.max(0.06f, scaleSpring.value);
                v.setScaleX(sc);
                v.setScaleY(sc);
            }
        }
    }

    // -- Shared private utilities

    private static GradientDrawable makeSolidDrawable(int color) {
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.RECTANGLE);
        d.setColor(color);
        return d;
    }

    private static void tintView(View view, int color, int depth) {
        if (view == null || depth > 4) {
            return;
        }
        if (view instanceof TextView) {
            ((TextView) view).setTextColor(color);
        } else if (view instanceof ImageView) {
            ((ImageView) view).setColorFilter(color, PorterDuff.Mode.SRC_IN);
        } else if (view instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) view;
            for (int i = 0; i < vg.getChildCount(); i++) {
                tintView(vg.getChildAt(i), color, depth + 1);
            }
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

    private static float clamp(float v, float lo, float hi) {
        return v < lo ? lo : (v > hi ? hi : v);
    }

    private static float clamp01(float v) {
        return v < 0f ? 0f : (v > 1f ? 1f : v);
    }
}
