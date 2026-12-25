// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

package sculpt;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextPaint;
import android.util.Log;
import android.view.MotionEvent;
import android.view.View;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Member;
import java.lang.reflect.Method;
import java.util.HashMap;
import java.util.List;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

/**
 * The player's frame without Python: PlayerLayout.onDraw, RhythmBackground.isVisible and LyricsView.setPosition are
 * hooked here, in Java, and draw from the state Python sends when it changes (sculpt/frame.py). A pause of Python (its
 * lock held by another thread, a garbage collection) then no longer stops the player's frames.
 *
 * What only Python can do is asked for with a request bit, posted to the main thread after the frame. Anything that
 * goes wrong turns the Java frame off and asks Python to put its own hooks back (REQ_FALLBACK).
 */
public final class Frame {
    private Frame() {
    }

    // what Python is asked to do, after the frame (takeRequests)
    public static final int REQ_RESYNC = 1;  // the bars lost their configuration: send it again
    public static final int REQ_PARTS = 2;  // the bars found a new palette: read Bars.parts
    public static final int REQ_BACKDROP_FAILED = 4;  // Backdrop.drawFrame failed: report Backdrop.why
    public static final int REQ_GLASS_FAILED = 8;  // the live glass failed: the plate without it, a new box
    public static final int REQ_PANE = 16;  // LyricFy's pane takes the lyrics it has not seen yet (paneView)
    public static final int REQ_FALLBACK = 32;  // the Java frame is off (why): Python's hooks again
    public static final int REQ_TITLES = 64;  // the names of the neighbors for a swipe's peeks
    public static final int REQ_GLASS_SHOWN = 128;
    public static final int REQ_GLASS_HIDDEN = 256;

    // the state, one bit each (flags)
    public static final int VIEWER = 1;  // LyricFy's full-screen viewer covers the player
    public static final int COVERED = 2;  // the library, a Mornye tab or the queue is over the player
    public static final int BACKDROP = 4;  // the player has a backdrop
    public static final int BACKDROP_FAILED = 8;
    public static final int COVER_SHADOW = 16;  // the design's style
    public static final int SHADE = 32;
    public static final int IN_COVER = 64;  // the Canvas video inside the cover
    public static final int VIDEO_CUT = 128;  // no Canvas video now (power saving, lying phone)
    public static final int PANEL_HIDDEN = 256;
    public static final int GLASS = 512;  // the live glass under the tab bar
    public static final int EFFECTS = 1024;  // the lyrics' effects (LyricsFx)
    public static final int LYRICS_BACKDROP = 2048;  // the design blurs the cover under the lyrics
    public static final int CUT_BLUR = 4096;
    public static final int GRAIN = 8192;
    public static final int PLATES = 16384;  // the backdrop's kind has a plate under the tab bar
    public static final int BARS = 32768;  // the visualizer draws in Java (Bars.frame)
    public static final int CUT_VIS = 65536;
    public static final int PEEKS = 1 << 17;
    public static final int LANDSCAPE = 1 << 18;
    public static final int LANDING = 1 << 19;
    public static final int CUT_GLOW = 1 << 20;
    public static final int GLOW_KIND = 1 << 21;  // the backdrop's kind is the client's glow
    public static final int OFF = 1 << 22;  // no visualizer: the player draws nothing over its background

    private static final String TAG = "SculptPlayer";
    private static final String GENERATION = "sculpt.frame.generation";
    private static final int STATE_READY = 3;  // LyricsView.STATE_READY
    private static final float SCRIM = 0.36f;  // lyrics_fx.SCRIM
    private static final String TAB_GLASS = "tabbar";  // backdrop.TAB_GLASS

    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    public static volatile String why = "";
    private static volatile boolean broken;
    private static String generation = "";
    private static XC_MethodHook.Unhook drawHook, visibleHook, positionHook;
    private static volatile Runnable callback;
    private static int requests;
    private static boolean posted;

    // the player's views, from attach
    private static WeakReference<View> layoutRef = new WeakReference<>(null);
    private static Object sheet;
    private static View cover;
    private static Paint barsPaint;
    private static TextPaint peekPaint;

    // the state Python sends
    private static volatile int flags;
    private static volatile int kind;
    private static volatile float strength, radius, density = 1f, shift;
    private static volatile boolean swipeOn;
    private static volatile float swipeShown = -1f, swipeFocus = 1f;
    private static volatile boolean plateValid;
    private static volatile float plateLeft, plateTop, plateRight, plateBottom, plateRadius;
    private static volatile boolean peekColor;
    private static volatile int peekText;
    private static volatile float peekMargin, peekGap, peekPad;
    private static volatile long titlesKey = Long.MIN_VALUE;
    private static volatile String nextTitle = "", prevTitle = "";
    private static volatile Method paneShowing;
    private static boolean peeking;
    private static long titlesAsked = Long.MIN_VALUE;

    // what the frames found
    private static boolean backdropFailed, glassFailed, passing, pendingPlate, glassShown;
    private static volatile boolean hasBitmap;
    private static int visFlags, rawFlags;
    private static Bitmap lyricsBackdrop;
    private static long backdropChecked;
    private static long coverKey = Long.MIN_VALUE;
    private static int paneTried;
    private static WeakReference<View> paneView = new WeakReference<>(null);
    private static boolean lastValid, lastBlur;
    private static int lastIndex, lastHash;

    // -- hooks

    /** A new start (the plugin loaded): drops the hooks of before, and those of an older copy of this class that a
     *  plugin update left behind step aside (generation). */
    public static void begin(Runnable onRequest) {
        uninstall();
        generation = Long.toString(SystemClock.elapsedRealtimeNanos());
        System.setProperty(GENERATION, generation);
        callback = onRequest;
        broken = false;
        why = "";
    }

    public static final int DRAW = 0, VISIBLE = 1, POSITION = 2, COVER_DRAW = 3, COVER_RECT = 4, NO_CANVAS = 5,
            PLAY = 6, SKIP = 7, MODE_SEGMENT = 8, SPEED_COLORS = 9, TRANSITIONS = 10, MODE_SEGMENTS = 11, COLORS = 12,
            SWITCHER = 13, PAUSE = 14, PAUSE_HANDOVER = 15, CONTROLS_TOUCH = 16, COVER_TOUCH = 17, CANVAS_DRAW = 18;
    private static final XC_MethodHook.Unhook[] HOOKS = new XC_MethodHook.Unhook[19];

    // M3E surface backdrop modes (0 = off / non-M3E, 1 = flat tonal surface, 2 = real-cover radial glow).
    public static final int M3E_SURFACE_OFF = 0;
    public static final int M3E_SURFACE_FLAT = 1;
    public static final int M3E_SURFACE_GLOW = 2;

    private static volatile int m3eSurfaceMode = M3E_SURFACE_OFF;
    private static volatile int m3eGlowColor = 0;
    private static volatile float m3ePauseScale = 0f;
    private static volatile float stylePauseScale = 0f;
    private static final Paint M3E_GLOW_PAINT = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static RadialGradient m3eGlowShader;
    private static int m3eGlowShaderColor;
    private static int m3eGlowShaderW;
    private static int m3eGlowShaderH;
    private static boolean bgRectBroken;

    // M3E cover carousel side peeks (updated in Java on cover swipe / crossfade, zero Python per frame).
    private static final float M3E_PEEK_ALPHA = 0.52f;
    private static final float M3E_SETTLE_MS = 60f;
    private static final float M3E_REVEAL_MS = 160f;
    private static WeakReference<View> m3eCarouselBoxRef = new WeakReference<>(null);
    private static WeakReference<View> m3eCarouselPrevRef = new WeakReference<>(null);
    private static WeakReference<View> m3eCarouselNextRef = new WeakReference<>(null);
    private static boolean m3eCarouselMoving;
    private static boolean m3eCoverDragging;
    private static float m3eCoverDownX;
    private static long m3eRevealStartMs;
    private static boolean coverTouchTried;

    // Reactive transport touch tracking (zero allocations per event).
    private static boolean controlsTouchTried;
    private static int transportTouchBtn = M3eControls.BTN_NONE;
    private static final RectF TOUCH_PLAY = new RectF();
    private static final RectF TOUCH_PREV = new RectF();
    private static final RectF TOUCH_NEXT = new RectF();

    /** Hooks one of the player's methods the frame takes over (DRAW: PlayerLayout.onDraw, VISIBLE:
     *  RhythmBackground.isVisible, POSITION: LyricsView.setPosition, COVER_DRAW: PlayerCoverView.onDraw, COVER_RECT:
     *  its setCoverRect, NO_CANVAS: its setCurrentCanvas, PLAY / SKIP: PlayerControlsView.drawPlay / drawSkip,
     *  MODE_SEGMENT: MusicPlayerSheet.applyModeSegment, SPEED_COLORS: its applySpeedColors, TRANSITIONS: its
     *  applyTransitions, MODE_SEGMENTS: PlayerLayout.layoutModeSegments, COLORS: the sheet's applyColors, SWITCHER:
     *  ClippingTextViewSwitcher.setText, PAUSE: PlayerCoverView.setPlaying, PAUSE_HANDOVER: its handOverPauseScale,
     *  CONTROLS_TOUCH: PlayerControlsView.onTouchEvent); "" when it went in, else why. */
    public static String hook(int which, Member target) {
        try {
            HOOKS[which] = XposedBridge.hookMethod(target, new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    if (current()) {
                        before(which, param);
                    }
                }

                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    if (current()) {
                        after(which, param);
                    }
                }
            });
            if (which == PLAY && target != null && HOOKS[CONTROLS_TOUCH] == null && !controlsTouchTried) {
                hookControlsTouch(target.getDeclaringClass());
            }
            if (which == COVER_DRAW && target != null && HOOKS[COVER_TOUCH] == null && !coverTouchTried) {
                hookCoverTouch(target.getDeclaringClass());
            }
            return "";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    /** Hooks PlayerControlsView.onTouchEvent once so M3E transport press morph reacts on ACTION_DOWN/UP/CANCEL. */
    private static void hookControlsTouch(Class<?> controlsCls) {
        if (controlsTouchTried || controlsCls == null || controlsCls == View.class) {
            return;
        }
        controlsTouchTried = true;
        for (Class<?> c = controlsCls; c != null && c != View.class; c = c.getSuperclass()) {
            try {
                Method onTouch = c.getDeclaredMethod("onTouchEvent", MotionEvent.class);
                onTouch.setAccessible(true);
                hook(CONTROLS_TOUCH, onTouch);
                return;
            } catch (NoSuchMethodException ignored) {
            } catch (Throwable e) {
                Log.w(TAG, "frame: controls touch hook: " + e);
                return;
            }
        }
    }

    /** Hooks PlayerCoverView.onTouchEvent once so M3E side peeks hide before the very first drag frame. */
    private static void hookCoverTouch(Class<?> coverCls) {
        if (coverTouchTried || coverCls == null || coverCls == View.class) {
            return;
        }
        coverTouchTried = true;
        for (Class<?> c = coverCls; c != null && c != View.class; c = c.getSuperclass()) {
            try {
                Method onTouch = c.getDeclaredMethod("onTouchEvent", MotionEvent.class);
                onTouch.setAccessible(true);
                hook(COVER_TOUCH, onTouch);
                return;
            } catch (NoSuchMethodException ignored) {
            } catch (Throwable e) {
                Log.w(TAG, "frame: cover touch hook: " + e);
                return;
            }
        }
    }

    private static void before(int which, XC_MethodHook.MethodHookParam param) {
        switch (which) {
            case VISIBLE:
                if (!glowVisible()) {
                    param.setResult(Boolean.FALSE);
                }
                break;
            case DRAW:
                ownBackground(param.thisObject);
                break;
            case COVER_DRAW:
                coverDrawBefore(param.thisObject);
                break;
            case COVER_RECT:
                coverRect(param);
                break;
            case NO_CANVAS:
                param.args[0] = 0f;  // the cover view never turns into the Canvas thumbnail (NoCanvasHook)
                break;
            case CANVAS_DRAW:
                canvasBefore(param);
                break;
            case PLAY:
                PlayLook.on(param.thisObject);
                // fall through
            case SKIP:
                if (PlayLook.look != PlayLook.DESIGN) {
                    // a look chosen in the settings: ours (or the client's own) over the design's
                    if (!attached()) {
                        break;
                    }
                    if (which == PLAY) {
                        PlayLook.drawPlay(param, density);
                        break;
                    }
                    PlayLook.placeSkip(param, density);
                    if ((flags2 & BIG_TRANSPORT) != 0) {
                        bigTransport(which, param);  // Apple Music's bare skips, on the places set above
                    }
                    break;
                }
                if (M3eControls.isTransportActive()) {
                    if (!attached()) {
                        break;
                    }
                    if (HOOKS[CONTROLS_TOUCH] == null && !controlsTouchTried && param.thisObject != null) {
                        hookControlsTouch(param.thisObject.getClass());
                    }
                    if (which == PLAY) {
                        PlayLook.drawPlay(param, density);
                    } else {
                        PlayLook.placeSkip(param, density);
                    }
                    break;
                }
                if ((flags2 & BIG_TRANSPORT) != 0) {
                    bigTransport(which, param);
                } else {
                    roundPlay(which, param);
                }
                break;
            case CONTROLS_TOUCH:
                controlsTouch(param);
                break;
            case COVER_TOUCH:
                coverTouchBefore(param);
                break;
            case MODE_SEGMENT:
                modeSegment(param);
                break;
            case TRANSITIONS:
                transitionsBefore(param.thisObject);
                break;
            case MODE_SEGMENTS:
                modeSegments(param);
                break;
            case COLORS:
                colorsBefore(param);
                break;
            case SWITCHER:
                switcherBefore(param.thisObject);
                break;
            default:
                break;
        }
    }

    private static void after(int which, XC_MethodHook.MethodHookParam param) {
        switch (which) {
            case DRAW:
                try {
                    draw(param.thisObject, (Canvas) param.args[0]);
                } finally {
                    sheetBackground();
                }
                break;
            case POSITION:
                position(param.thisObject);
                break;
            case CANVAS_DRAW:
                if (videoSwiping) {
                    videoSwiping = false;
                    drawVideoSwipe(param.thisObject, param.args);
                }
                break;
            case COVER_DRAW:
                coverDrawAfter(param.thisObject, (Canvas) param.args[0]);
                break;
            case SPEED_COLORS:
                speedColors(param);
                break;
            case TRANSITIONS:
                transitionsAfter(param.thisObject);
                break;
            case COLORS:
                colorsAfter(param);
                break;
            case SWITCHER:
                switcherAfter();
                break;
            case PAUSE:
                pauseDepth(param.thisObject, (Boolean) param.args[1]);
                break;
            case PAUSE_HANDOVER:
                pauseDepth(param.thisObject, true);
                break;
            case PLAY:
                if (playSaved > 0) {
                    ((Canvas) param.args[0]).restoreToCount(playSaved);
                    playSaved = 0;
                }
                break;
            case CONTROLS_TOUCH:
                controlsTouchAfter(param);
                break;
            default:
                break;
        }
    }

    // -- the Canvas video behind the player (CanvasBackground.draw, every frame; CanvasBackgroundHook in Python)

    private static volatile Runnable onVideoSwipe;
    private static boolean videoSwiping;  // this draw of the client's is one of a swipe that draws the two videos here
    private static float videoSoft, videoHeavy;
    private static boolean videoSharp;

    /** What hears that the videos of a swipe could not be drawn: from then on they move with the covers. */
    public static void attachVideo(Runnable onStuck) {
        onVideoSwipe = onStuck;
    }

    /** The blur of a swipe's videos halfway and under a tab, px; sharp: none at all (power saving). */
    public static void videoLook(float soft, float heavy, boolean sharp) {
        videoSoft = soft;
        videoHeavy = heavy;
        videoSharp = sharp;
    }

    /** {how far a swipe's videos show, their focus}, or null when no swipe draws them. */
    public static float[] swipeNow() {
        return swipeOn ? new float[]{swipeShown, swipeFocus} : null;
    }

    /** The Canvas videos of the two songs a swipe is between, standing still and out of focus the further the covers
     *  have gone; args: of the client's draw, which has just drawn no video. All of it here: a call of Python in every
     *  frame of the swipe stood for a quarter of the UI thread's waiting next to a busy plugin (P-246). */
    private static void drawVideoSwipe(Object background, Object[] args) {
        View layout = layoutRef.get();
        View covers = cover;
        Object owner = sheet;
        float shown = -1f;
        float offset = (Float) args[5];
        float page = (Float) args[6];
        if (layout != null && covers != null && owner != null) {
            try {
                Object colors = field(owner, "colors").get(owner);
                float base = videoSharp ? 0f : canvasBlurMode == 2 ? 1f : tabAmount(layout, covers);
                shown = CanvasFx.swipe(owner, background, (Canvas) args[0], (RectF) args[1], (Float) args[2], (Float) args[3],
                        offset, page, videoSharp ? 0f : videoSoft, base, videoHeavy, field(colors, "background").getInt(colors), 0.35f);
            } catch (Throwable e) {
                CanvasFx.why = "video swipe: " + e;
            }
        }
        if (shown < 0f) {
            flags2 |= SWIPE_STUCK;  // Python sends the same with its next state
            swipe(-1f, 1f);
            Runnable run = onVideoSwipe;
            if (run != null) {
                run.run();
            }
            return;
        }
        float away = Math.min(1f, Math.abs(offset) / Math.max(1f, page));
        swipe(shown, 1f - (float) Math.sin(Math.PI * away));
    }

    // draw(canvas, rect, radius, alpha, currentAlpha, offset, pageWidth, previousAlpha, nextAlpha)
    private static void canvasBefore(XC_MethodHook.MethodHookParam param) {
        videoSwiping = false;
        boolean cut = (flags & VIDEO_CUT) != 0;
        boolean pauses = (flags2 & VIDEO_PAUSE) != 0;
        if (cut || pauses || CanvasFx.still()) {
            CanvasFx.follow(param.thisObject, !cut && !(pauses && MediaController.getInstance().isMessagePaused()));
        }
        CanvasFx.guard(param.thisObject);
        Object[] args = param.args;
        boolean behind = !cut && (flags & IN_COVER) == 0;
        boolean swiping = behind && attached() && (flags2 & SWIPE_STUCK) == 0
                && (Float) args[5] != 0f && (Float) args[3] > 0f;
        if (swipeOn && !swiping) {
            swipe(-1f, 1f);
        }
        if (!behind) {
            param.setResult(Boolean.FALSE);
            return;
        }
        if (attached() && CanvasFx.banded()) {
            args[4] = 0f;  // the video stands between the header and the tab bar (CanvasFx.drawBand)
        }
        if (swiping) {
            args[4] = args[7] = args[8] = 0f;  // the client's draw only keeps its books
            videoSwiping = true;
        }
    }

    public static String why() {
        return why;
    }

    public static void uninstall() {
        for (int i = 0; i < HOOKS.length; i++) {
            if (HOOKS[i] != null) {
                try {
                    HOOKS[i].unhook();
                } catch (Throwable ignored) {
                }
                HOOKS[i] = null;
            }
        }
        callback = null;
        onVideoSwipe = null;
        videoSwiping = false;
        controlsTouchTried = false;
        coverTouchTried = false;
        m3eCoverDragging = false;
        transportTouchBtn = M3eControls.BTN_NONE;
        m3eSurfaceMode = M3E_SURFACE_OFF;
        m3ePauseScale = 0f;
        stylePauseScale = 0f;
        m3eGlowShader = null;
        setM3eCarousel(null, null, null);
    }

    public static boolean drawing() {
        return HOOKS[DRAW] != null && !broken;
    }

    public static boolean broken() {
        return broken;
    }

    /** False in the hooks of an older copy of this class, which a plugin update left behind: they step aside. */
    private static boolean current() {
        if (broken) {
            return false;
        }
        if (!generation.equals(System.getProperty(GENERATION, ""))) {
            broken = true;
            return false;
        }
        return true;
    }

    private static void fail(String where, Throwable e) {
        broken = true;
        why = where + ": " + e;
        Log.w(TAG, "frame: " + why, e);
        request(REQ_FALLBACK);
    }

    private static void request(int bits) {
        synchronized (Frame.class) {
            requests |= bits;
            if (posted) {
                return;
            }
            posted = true;
        }
        MAIN.post(() -> {
            synchronized (Frame.class) {
                posted = false;
            }
            Runnable run = callback;
            if (run != null) {
                try {
                    run.run();
                } catch (Throwable e) {
                    Log.w(TAG, "frame: request " + e);
                }
            }
        });
    }

    public static int takeRequests() {
        synchronized (Frame.class) {
            int taken = requests;
            requests = 0;
            return taken;
        }
    }

    // -- state from Python

    public static void attach(View layout, Object playerSheet, View coverView, Paint paint, TextPaint text) {
        layoutRef = new WeakReference<>(layout);
        sheet = playerSheet;
        cover = coverView;
        newCover = true;
        barsPaint = paint;
        peekPaint = text;
        backdropFailed = glassFailed = false;
        glassShown = false;
        lyricsBackdrop = null;
        coverKey = Long.MIN_VALUE;
        titlesKey = Long.MIN_VALUE;
        lastValid = false;
        paneTried = 0;
    }

    public static void detach() {
        modeLyrics = modeQueue = null;
        Tint.finish();
        colorsDue = false;
        layoutRef = new WeakReference<>(null);
        sheet = null;
        cover = null;
        barsPaint = null;
        peekPaint = null;
        lyricsBackdrop = null;
        transportTouchBtn = M3eControls.BTN_NONE;
        M3eControls.resetTransport();
        m3eSurfaceMode = M3E_SURFACE_OFF;
        m3ePauseScale = 0f;
        stylePauseScale = 0f;
        m3eGlowShader = null;
        setM3eCarousel(null, null, null);
    }

    /** Configures M3E surface mode: 0 = off (non-M3E), 1 = flat tonal surface, 2 = real-cover radial glow. */
    public static void setM3eSurface(int mode, int glowColor) {
        m3eSurfaceMode = mode == M3E_SURFACE_GLOW ? M3E_SURFACE_GLOW
                : (mode == M3E_SURFACE_FLAT ? M3E_SURFACE_FLAT : M3E_SURFACE_OFF);
        Tint.to("m3e glow", m3eGlowColor, glowColor, color -> m3eGlowColor = color);
        View layout = layoutRef.get();
        if (layout != null) {
            layout.postInvalidateOnAnimation();
        }
    }

    /** Overrides the paused cover scale for non-M3E styles (0f = use DEEP_PAUSE / client default). */
    public static void setStylePauseScale(float target) {
        boolean changed = Math.abs(stylePauseScale - target) > 0.001f;
        stylePauseScale = target;
        if (changed && cover != null) {
            MAIN.post(() -> pauseDepth(cover, true));
        }
    }

    /** Overrides the paused cover scale for M3E (0.92f on, 1.0f off, 0f = non-M3E default). */
    public static void setM3ePauseScale(float target) {
        boolean changed = Math.abs(m3ePauseScale - target) > 0.001f;
        m3ePauseScale = target;
        if (changed && cover != null) {
            MAIN.post(() -> pauseDepth(cover, true));
        }
    }

    /** Registers M3E side-peek views so cover swipes and crossfades fade/shift them without neighbor cloning. */
    public static void setM3eCarousel(View box, View prev, View next) {
        m3eCarouselBoxRef = new WeakReference<>(box);
        m3eCarouselPrevRef = new WeakReference<>(prev);
        m3eCarouselNextRef = new WeakReference<>(next);
        m3eCarouselMoving = false;
        m3eCoverDragging = false;
        m3eRevealStartMs = 0L;
    }

    public static void state(int bits, int backdropKind, float backdropStrength, float coverRadius, float screenDensity,
                             float playerShift) {
        kind = backdropKind;
        strength = backdropStrength;
        boolean newRadius = radius != coverRadius;
        radius = coverRadius;
        if (newRadius) {
            reapplyCoverRect();
        }
        density = screenDensity;
        shift = playerShift;
        if ((bits & GLASS) == 0) {
            glassFailed = false;  // Python knows: the glass is off now, or it was made again
        }
        if ((bits & BACKDROP_FAILED) == 0 && (bits & BACKDROP) != 0 && (flags & BACKDROP) == 0) {
            backdropFailed = false;  // a new backdrop
        }
        boolean turned = ((flags ^ bits) & COVERED) != 0;
        flags = bits;
        View layout = turned ? layoutRef.get() : null;
        if (layout != null) {
            // a tab came or went: the player may be drawn by now with the old answer, and paused it has no next frame
            layout.postInvalidateOnAnimation();
        }
    }

    /** The client hands the cover its corners only in applyTransitions (on a layout or a mode change): a radius that
     *  comes later (the player just opened, the slider moved, another design) would wait for the next layout. */
    private static void reapplyCoverRect() {
        MAIN.post(() -> {
            Object owner = sheet;
            if (owner == null || cover == null) {
                return;
            }
            try {
                method(owner, "applyTransitions").invoke(owner);
            } catch (Throwable e) {
                Log.w(TAG, "frame: cover corners " + e);
            }
        });
    }

    public static void shift(float playerShift) {
        shift = playerShift;
    }

    /** shown < 0: no swipe draws the Canvas video now. */
    public static void swipe(float shown, float focus) {
        swipeOn = shown >= 0f;
        swipeShown = shown;
        swipeFocus = focus;
    }

    public static void plate(boolean valid, float left, float top, float right, float bottom, float corner) {
        plateLeft = left;
        plateTop = top;
        plateRight = right;
        plateBottom = bottom;
        plateRadius = corner;
        plateValid = valid;
    }

    // the plate, or the shade over a video, goes down with its tabs and comes up with them (Player.sink_plate): px below
    private static float sinkFrom, sinkTo;
    private static long sinkAt, sinkMs;

    public static void sinkPlate(float to, long ms) {
        sinkFrom = plateSink();
        sinkTo = to;
        sinkAt = SystemClock.uptimeMillis();
        sinkMs = ms;
        View layout = layoutRef.get();
        if (layout != null) {
            layout.postInvalidateOnAnimation();
        }
    }

    static float plateSink() {
        float part = sinkMs <= 0 ? 1f : Math.min(1f, (SystemClock.uptimeMillis() - sinkAt) / (float) sinkMs);
        return sinkTo + (sinkFrom - sinkTo) * (float) Math.pow(1f - part, 3.2);  // the tabs' DecelerateInterpolator(1.6)
    }

    public static void peek(boolean hasColor, int textColor, float margin, float gap, float pad) {
        peekText = textColor;
        peekMargin = margin;
        peekGap = gap;
        peekPad = pad;
        peekColor = hasColor;
    }

    public static void titles(long key, String next, String prev) {
        nextTitle = next != null ? next : "";
        prevTitle = prev != null ? prev : "";
        titlesKey = key;
    }

    public static void pane(Method showing) {
        paneShowing = showing;
        paneTried = 0;
    }

    public static void paneOff() {
        paneShowing = null;
        paneTried = 0;
    }

    /** New lines (LyricsView.setLyrics): their blur is worked out again, the pane may take them. */
    public static void lyricsSet() {
        lastValid = false;
        paneTried = 0;
    }

    public static void glassHidden() {
        glassShown = false;
    }

    public static boolean hasBitmap() {
        return hasBitmap;
    }

    public static View paneView() {
        return paneView.get();
    }

    // -- the frame

    private static void draw(Object owner, Canvas canvas) {
        View layout = layoutRef.get();
        if (layout == null || owner != layout || cover == null) {
            return;
        }
        int f = flags;
        if ((f & (VIEWER | COVERED)) == 0) {
            syncM3eCarousel(layout, cover, false);
        }
        if ((f & (VIEWER | OFF)) != 0) {
            return;  // LyricFy's full-screen viewer stands over the player: nothing here shows
        }
        try {
            boolean covered = (f & COVERED) != 0;
            if (!covered) {
                shownAt = SystemClock.uptimeMillis();  // Beat.wake: the player itself is on screen
            }
            if (!swipeOn && (f & (VIDEO_CUT | IN_COVER)) == 0) {
                CanvasFx.drawBand(canvas, sheet, layout, (f & CUT_BLUR) != 0);  // first: it stands for the player's own background
            }
            boolean backdrop = (f & BACKDROP) != 0 && (f & BACKDROP_FAILED) == 0 && !backdropFailed;
            if (backdrop) {
                backdrop(canvas, layout, f);
            } else {
                passing = false;
                pendingPlate = false;
            }
            if (!covered && m3eSurfaceMode == M3E_SURFACE_GLOW && (f & GLOW_KIND) != 0 && (f & CUT_GLOW) == 0) {
                drawM3eGlow(canvas, layout);
            }
            float progress = covered ? 0f : lyricsProgress(f);
            if (progress > 0.003f && (f & EFFECTS) != 0 && (f & LYRICS_BACKDROP) != 0 && (f & CUT_BLUR) == 0) {
                refreshLyricsBackdrop();
                LyricsFx.draw(canvas, lyricsBackdrop, layout.getWidth(), layout.getHeight(), Math.min(1f, progress), SCRIM);
            }
            if ((f & BACKDROP) != 0) {
                plate(canvas, f, backdrop);
            }
            if (plateSink() != sinkTo) {
                layout.postInvalidateOnAnimation();
            }
            boolean plateShown = (f & PLATES) != 0 && backdrop;
            boolean glass = (f & GLASS) != 0 && !glassFailed;
            boolean wantShade = (f & BACKDROP) != 0 && (f & PANEL_HIDDEN) == 0 && !(glass && plateShown);
            int canvasFlags = ((f & VIDEO_CUT) != 0 ? 1 : 0) | ((f & IN_COVER) != 0 ? 2 : 0) | ((f & GRAIN) != 0 ? 4 : 0)
                    | ((f & CUT_BLUR) != 0 ? 8 : 0) | (wantShade ? 16 : 0);
            float playerShift = shift;
            if (!CanvasFx.drawFrame(canvas, sheet, layout, cover, playerShift, swipeOn ? swipeShown : -1f,
                    swipeOn ? swipeFocus : 1f, canvasFlags)) {
                fail("CanvasFx.drawFrame", new IllegalStateException(String.valueOf(CanvasFx.why())));
                return;
            }
            if (playerShift != 0f) {
                canvas.save();
                canvas.translate(playerShift, 0f);
            }
            rawFlags = 0;
            if (!covered && (f & CUT_VIS) == 0) {
                int bars = Bars.frame(canvas, barsPaint, sheet, layout, cover);
                visFlags = bars & 7;
                if ((bars & 8) != 0) {
                    fail("Bars.frame", new IllegalStateException("the Java visualizer failed"));
                } else {
                    if ((bars & Bars.BUILD) != 0) {
                        request(REQ_RESYNC);
                    }
                    rawFlags = bars;
                    if ((bars & Bars.PALETTE) != 0) {
                        request(REQ_PARTS);
                    }
                }
            }
            if ((f & PEEKS) != 0 && !covered && (rawFlags & 96) != 32) {
                peek(canvas, layout, f);
            }
            if (playerShift != 0f) {
                canvas.restore();
            }
        } catch (Throwable e) {
            fail("draw", e);
        }
    }

    private static void backdrop(Canvas canvas, View layout, int f) {
        pendingPlate = false;
        passing = false;
        if ((f & GLOW_KIND) != 0 && (f & COVER_SHADOW) == 0) {
            return;
        }
        boolean glass = (f & GLASS) != 0 && !glassFailed;
        int bits = ((f & COVER_SHADOW) != 0 ? 1 : 0) | ((f & SHADE) != 0 ? 2 : 0) | ((f & IN_COVER) != 0 ? 4 : 0)
                | ((f & VIDEO_CUT) != 0 ? 8 : 0) | ((f & PANEL_HIDDEN) != 0 ? 16 : 0) | (shift != 0f ? 32 : 0)
                | (glass ? 64 : 0) | ((f & CUT_GLOW) == 0 ? 128 : 0) | ((flags2 & PAUSE_SHADOW) != 0 ? 256 : 0);
        int res = Backdrop.drawFrame(canvas, sheet, layout, cover, kind, strength, radius, density, bits,
                swipeOn ? swipeShown : -1f);
        if (res < 0) {
            backdropFailed = true;  // one report, then the player goes on without it
            request(REQ_BACKDROP_FAILED);
            return;
        }
        if ((res & 1) != 0) {
            passing = true;
            return;
        }
        pendingPlate = (res & 2) != 0;
        hasBitmap = (res & 8) != 0;
    }

    private static void plate(Canvas canvas, int f, boolean backdrop) {
        boolean pending = pendingPlate;
        pendingPlate = false;
        if (!pending || !backdrop) {
            if (!passing) {
                hideGlass();
            }
            return;
        }
        if (!plateValid) {
            return;  // the box comes from Python once the player is laid out
        }
        boolean glass = (f & GLASS) != 0 && !glassFailed;
        float sink = plateSink();
        int res = Backdrop.drawPlate(canvas, plateLeft, plateTop + sink, plateRight, plateBottom + sink, plateRadius, kind,
                strength, density, glass);
        if (glass) {
            if (res < 0) {
                glassFailed = true;  // the picture-only plate from the next frame, in the box Python sends
                plateValid = false;
                request(REQ_GLASS_FAILED);
                return;
            }
            if (!glassShown) {
                glassShown = true;
                request(REQ_GLASS_SHOWN);
            }
        }
    }

    private static void hideGlass() {
        if (glassShown) {
            glassShown = false;
            Glass.hide(TAB_GLASS);
            request(REQ_GLASS_HIDDEN);
        }
    }

    private static float lyricsProgress(int f) {
        if ((f & CUT_VIS) == 0) {
            return (visFlags & Bars.LYRICS) != 0 ? Bars.mode() : 0f;
        }
        try {
            float mode = field(sheet, "modeProgress").getFloat(sheet);
            return mode < 0f ? 0f : Math.min(1f, mode);
        } catch (Exception e) {
            return 0f;
        }
    }

    /** The cover blurred for the lyrics: looked at four times a second, made again when the cover changed. */
    private static void refreshLyricsBackdrop() throws Exception {
        long now = SystemClock.uptimeMillis();
        if (lyricsBackdrop != null && now - backdropChecked < 250) {
            return;
        }
        backdropChecked = now;
        Object message = method(cover, "getMessageObject").invoke(cover);
        Object receiver = method(cover, "getImageReceiver").invoke(cover);
        Bitmap bitmap = receiver instanceof ImageReceiver ? ((ImageReceiver) receiver).getBitmap() : null;
        if (bitmap == null) {
            return;
        }
        long key = ((long) (message instanceof MessageObject ? ((MessageObject) message).getId() : 0) << 32)
                ^ (bitmap.hashCode() & 0xffffffffL);
        if (key == coverKey) {
            return;
        }
        lyricsBackdrop = LyricsFx.backdrop(bitmap);
        coverKey = key;
    }

    private static void peek(Canvas canvas, View layout, int f) throws Exception {
        float offset = (Float) method(cover, "getPageOffset").invoke(cover);
        if (offset == 0f) {
            peeking = false;
            return;
        }
        if (!peeking) {
            peeking = true;  // a new swipe: the queue may have changed since the last, its names are asked again
            titlesKey = Long.MIN_VALUE;
            titlesAsked = Long.MIN_VALUE;
        }
        if (!peekColor || peekPaint == null) {
            return;
        }
        Object playing = method(cover, "getMessageObject").invoke(cover);
        if (!(playing instanceof MessageObject)) {
            return;
        }
        MessageObject message = (MessageObject) playing;
        long key = message.getDialogId() * 31 + message.getId();
        if (key != titlesKey) {
            if (key != titlesAsked) {
                titlesAsked = key;
                request(REQ_TITLES);
            }
            return;
        }
        String title = offset < 0f ? nextTitle : prevTitle;  // dragging left brings the next song
        if (title.isEmpty()) {
            return;
        }
        Backdrop.drawPeek(canvas, sheet, layout, cover, peekPaint, title, peekText, (f & LANDSCAPE) != 0,
                (f & LANDING) != 0, peekMargin, peekGap, peekPad);
    }

    /** When the player was last drawn with no tab over it (uptime ms). */
    static volatile long shownAt;

    /** Draws a soft radial cover-tone glow over M3E's flat tonal surface using real cover pixels (zero per-frame allocations). */
    private static void drawM3eGlow(Canvas canvas, View layout) {
        int color = m3eGlowColor;
        if ((color >>> 24) == 0) {
            return;
        }
        int w = layout.getWidth();
        int h = layout.getHeight();
        if (w <= 0 || h <= 0) {
            return;
        }
        if (m3eGlowShader == null || m3eGlowShaderColor != color || m3eGlowShaderW != w || m3eGlowShaderH != h) {
            float glowRadius = Math.max(1f, Math.max(w, h) * 0.62f);
            m3eGlowShader = new RadialGradient(w * 0.5f, h * 0.24f, glowRadius,
                    new int[]{color, color & 0x00ffffff}, new float[]{0f, 1f}, Shader.TileMode.CLAMP);
            m3eGlowShaderColor = color;
            m3eGlowShaderW = w;
            m3eGlowShaderH = h;
            M3E_GLOW_PAINT.setShader(m3eGlowShader);
        }
        RectF clip = null;
        if (!bgRectBroken) {
            try {
                Object raw = field(layout, "backgroundRect").get(layout);
                if (raw instanceof RectF) {
                    clip = (RectF) raw;
                }
            } catch (Throwable ignored) {
                bgRectBroken = true;
            }
        }
        if (clip != null && clip.width() > 0f && clip.height() > 0f) {
            canvas.drawRect(clip, M3E_GLOW_PAINT);
        } else {
            canvas.drawRect(0f, 0f, w, h, M3E_GLOW_PAINT);
        }
    }

    /** RhythmBackground.isVisible: under a blurred backdrop the glow is covered, the player need not draw it. */
    private static boolean glowVisible() {
        int f = flags;
        if ((f & CUT_GLOW) != 0) {
            return false;
        }
        if (m3eSurfaceMode != M3E_SURFACE_OFF && (f & GLOW_KIND) != 0) {
            return false;  // M3E renders flat tonal surface or real-cover radial glow, never PlayerColors.glow
        }
        boolean coverGlow = (f & BACKDROP) != 0 && (f & GLOW_KIND) == 0 && (f & BACKDROP_FAILED) == 0
                && !backdropFailed && hasBitmap;
        if (!coverGlow) {
            return true;
        }
        if ((f & (IN_COVER | VIDEO_CUT)) != 0) {
            return false;
        }
        if (swipeOn) {
            return swipeShown > 0f;
        }
        try {
            Object owner = sheet;
            return owner == null || field(owner, "canvasProgress").getFloat(owner) > 0f;
        } catch (Throwable e) {
            fail("isVisible", e);
            return true;
        }
    }

    /** LyricsView.setPosition: the lines' blur moves only when the current line or the scrolling changed. */
    private static void position(Object owner) {
        int f = flags;
        if ((f & VIEWER) != 0 || (f & EFFECTS) == 0) {
            return;
        }
        try {
            View view = (View) owner;
            Object lyrics = field(view, "lyrics").get(view);
            Method showing = paneShowing;
            if (showing != null) {
                if (Boolean.TRUE.equals(showing.invoke(null, view))) {
                    return;  // the module's pane draws the lines; the client's are hidden under it
                }
                int key = lyrics != null ? lyrics.hashCode() : 0;
                if (key != 0 && key != paneTried && field(view, "state").getInt(view) == STATE_READY) {
                    paneTried = key;  // lyrics set before the player knew them: the pane takes them, once
                    paneView = new WeakReference<>(view);
                    request(REQ_PANE);
                }
            }
            boolean scrolls = field(view, "userScrollUntil").getLong(view) > SystemClock.elapsedRealtime();
            boolean blur = (f & CUT_BLUR) == 0 && lyrics != null && field(lyrics, "synced").getBoolean(lyrics) && !scrolls;
            int index = field(view, "currentIndex").getInt(view);
            int hash = lyrics != null ? lyrics.hashCode() : 0;
            if (lastValid && index == lastIndex && blur == lastBlur && hash == lastHash) {
                return;
            }
            lastValid = true;
            lastIndex = index;
            lastBlur = blur;
            lastHash = hash;
            @SuppressWarnings("unchecked")
            List<? extends View> lines = (List<? extends View>) field(view, "lineViews").get(view);
            LyricsFx.focus(lines, index, blur, density);
        } catch (Throwable e) {
            fail("setPosition", e);
        }
    }

    // -- the cover, the buttons, the mode change (state2, attachViews)

    public static final int ROUND_PLAY = 1;  // the design's round play with skips on fixed places (RoundPlayHook)
    public static final int CONTAINERS = 2;  // the design keeps the player's own toggle containers
    public static final int SPEED_DOT = 4;  // the playing song has its own speed or tone: a dot under the button
    public static final int DEEP_PAUSE = 8;  // the paused cover shrinks to 0.73, as Mornye has it (PAUSE hooks)
    public static final int BIG_TRANSPORT = 16;  // Apple Music: bare double-triangle skips and a larger play (bigTransport)
    public static final int PAUSE_SHADOW = 32;  // the cover's shadow fades as the paused cover sinks (Backdrop.SHADOW_PAUSE)
    public static final int VIDEO_PAUSE = 64;  // the Canvas video stands still while the song is paused
    public static final int SWIPE_STUCK = 128;  // Python could not draw the videos of a swipe: they move with the cover
    public static final int M3E_PARTS = 256;  // a theme of another design has Material 3's transport or the cover's glow (P-243)

    private static volatile int flags2;
    private static volatile int canvasBlurMode;
    private static volatile float canvasCoverAlpha = 0.75f, dp14 = 14f, dotDp = 15f;
    private static View titleView, artistView, profileButton;
    private static volatile Runnable follow;
    private static volatile int transitionsEpoch;
    private static long transitionsKey = Long.MIN_VALUE;
    private static float titleCanvas;
    private static boolean titleCanvasHeld;

    public static void state2(int bits, int blurMode, float coverAlpha, float dp14px, float dotDpValue) {
        canvasBlurMode = blurMode;
        canvasCoverAlpha = coverAlpha;
        dp14 = dp14px;
        dotDp = dotDpValue;
        boolean deeper = ((flags2 ^ bits) & DEEP_PAUSE) != 0;
        flags2 = bits;
        if ((bits & (CONTAINERS | M3E_PARTS)) == 0) {
            // Non-M3E style active: ensure M3E transport, surface, and pause overrides step aside cleanly.
            if (m3eSurfaceMode != M3E_SURFACE_OFF) {
                m3eSurfaceMode = M3E_SURFACE_OFF;
                m3eGlowShader = null;
            }
            if (m3ePauseScale > 0f) {
                m3ePauseScale = 0f;
                deeper = true;
            }
            if (M3eControls.isTransportActive()) {
                M3eControls.setTransportConfig(false, 0, 0, 0, 0, 0);
            }
        }
        if (newCover) {
            newCover = false;
            MAIN.post(() -> pauseDepth(cover, false));  // opened paused: the client set its size before the cover was known here
        } else if (deeper) {
            MAIN.post(() -> pauseDepth(cover, true));  // another design while paused: the cover goes to its size
        }
    }

    private static final float PAUSED = 0.94f, DEEP_PAUSED = 0.73f;  // PlayerCoverView.PAUSED_SCALE; Mornye's
    private static Method m3animate;
    private static volatile boolean newCover;  // attached, its paused size not checked yet
    private static boolean pauseBroken;  // the client's cover changed: its own 0.94 stays, the frame goes on

    /** After setPlaying / handOverPauseScale the paused cover springs toward the client's 0.94; in a design with
     *  DEEP_PAUSE the spring goes on to 0.73 instead. Everything that follows the cover reads pauseScale. */
    private static void pauseDepth(Object owner, boolean animated) {
        if (owner == null || owner != cover || pauseBroken) {
            return;
        }
        try {
            if (field(owner, "playing").getBoolean(owner)) {
                return;
            }
            float target = m3ePauseScale > 0f ? m3ePauseScale
                    : (stylePauseScale > 0f ? stylePauseScale : ((flags2 & DEEP_PAUSE) != 0 ? DEEP_PAUSED : PAUSED));
            Field scale = field(owner, "pauseScale");
            Object spring = field(owner, "pauseSpring").get(owner);
            View view = (View) owner;
            if (animated && view.isAttachedToWindow() && spring != null) {
                if (m3animate == null) {
                    ClassLoader loader = owner.getClass().getClassLoader();
                    Class<?> springClass = loader.loadClass("androidx.dynamicanimation.animation.SpringAnimation");
                    m3animate = loader.loadClass("com.exteragram.messenger.utils.ui.Material3Tokens")
                            .getMethod("animate", springClass, float.class, float.class);
                }
                m3animate.invoke(null, spring, scale.getFloat(owner), target);
            } else {
                if (spring != null) {
                    spring.getClass().getMethod("cancel").invoke(spring);
                }
                scale.setFloat(owner, target);
                view.invalidate();
            }
        } catch (Throwable e) {
            pauseBroken = true;
            Log.w(TAG, "frame: pause scale " + e, e);
        }
    }

    /** The views the mode change moves (TransitionsHook) and what Python does when they moved (follow). */
    public static void attachViews(View title, View artist, View profile, Runnable onTransitions) {
        titleView = title;
        artistView = artist;
        profileButton = profile;
        follow = onTransitions;
        transitionsKey = Long.MIN_VALUE;
    }

    /** Something the mode change's Python part depends on changed: it runs on the next applyTransitions. */
    public static void transitionsDirty() {
        transitionsEpoch++;
    }

    private static boolean attached() {
        return layoutRef.get() != null && cover != null;
    }

    private static final float MOTION_MS = 1000f, CLIENT_MOTION_MS = 400f;
    private static Field motionShown;
    private static boolean motionBroken;
    private static final long[] motionBegan = new long[8], motionWrote = new long[8];

    /** A live cover comes in over a second, not in the client's 0.4: its start is moved on as the second goes. */
    private static void slowMotion(View coverView) {
        if (motionBroken) {
            return;
        }
        try {
            if (motionShown == null) {
                motionShown = field(coverView, "motionShownAt");
            }
            long[] shown = (long[]) motionShown.get(coverView);
            long now = SystemClock.elapsedRealtime();
            for (int i = 0; i < Math.min(shown.length, motionBegan.length); i++) {
                if (shown[i] == 0) {
                    motionBegan[i] = motionWrote[i] = 0;
                    continue;
                }
                if (shown[i] != motionWrote[i]) {  // the client has just begun it, or the covers changed places
                    motionBegan[i] = now - shown[i] < 80 ? shown[i] : 0;
                }
                if (motionBegan[i] != 0) {
                    float t = Math.min(1f, (now - motionBegan[i]) / MOTION_MS);
                    // slow at first: the client's own easing is steep there
                    shown[i] = now - (long) Math.ceil(CLIENT_MOTION_MS * t * t * (1.5f - 0.5f * t));
                    if (t >= 1f) {
                        motionBegan[i] = 0;
                    }
                }
                motionWrote[i] = shown[i];
            }
        } catch (Throwable e) {
            motionBroken = true;
            Log.w("SculptPlayer", "live cover's fade: " + e);
        }
    }

    private static Field motionPaths, motionReceivers;
    private static boolean motionUnguarded;

    /** A live cover, and a Canvas video in the cover's place (smart_canvas): looked at for flashes (Flashes). */
    private static void guardMotion(View coverView) {
        if (motionUnguarded) {
            return;
        }
        try {
            if (motionPaths == null) {
                motionPaths = field(coverView, "motionPaths");
                motionReceivers = field(coverView, "motionReceivers");
            }
            String[] paths = (String[]) motionPaths.get(coverView);
            Object[] receivers = (Object[]) motionReceivers.get(coverView);
            for (int i = 0; i < receivers.length; i++) {
                if (receivers[i] != null) {
                    Flashes.look(paths[i], (org.telegram.messenger.ImageReceiver) receivers[i],
                            !MediaController.getInstance().isMessagePaused());
                }
            }
        } catch (Throwable e) {
            motionUnguarded = true;  // another build of the app
            Log.w("SculptPlayer", "flashes, live cover: " + e);
        }
    }

    private static boolean isCoverSwapping(View coverView) {
        try {
            boolean crossfade = field(coverView, "crossfade").getBoolean(coverView);
            int outgoing = field(coverView, "outgoing").getInt(coverView);
            if (crossfade && outgoing >= 0) {
                return true;
            }
        } catch (Throwable ignored) {
        }
        try {
            if (field(coverView, "awaitingDirection").getInt(coverView) != 0) {
                return true;
            }
        } catch (Throwable ignored) {
        }
        return (flags & LANDING) != 0;
    }

    private static void setM3ePeek(View view, float alpha, float tx) {
        if (view == null) {
            return;
        }
        if (Math.abs(view.getTranslationX() - tx) > 0.25f) {
            view.setTranslationX(tx);
        }
        if (Math.abs(view.getAlpha() - alpha) > 0.005f) {
            view.setAlpha(alpha);
        }
    }

    private static void coverTouchBefore(XC_MethodHook.MethodHookParam param) {
        if (param.thisObject != cover || param.args == null || param.args.length == 0
                || !(param.args[0] instanceof MotionEvent)) {
            return;
        }
        View box = m3eCarouselBoxRef.get();
        if (box == null || box.getVisibility() != 0) {
            m3eCoverDragging = false;
            return;
        }
        MotionEvent ev = (MotionEvent) param.args[0];
        int action = ev.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            m3eCoverDownX = ev.getRawX();
            return;
        }
        if (action == MotionEvent.ACTION_MOVE) {
            float d = density > 0f ? density : 1f;
            if (!m3eCoverDragging && Math.abs(ev.getRawX() - m3eCoverDownX) > 3f * d) {
                m3eCoverDragging = true;
                m3eCarouselMoving = true;
                m3eRevealStartMs = 0L;
                setM3ePeek(m3eCarouselPrevRef.get(), 0f, 0f);
                setM3ePeek(m3eCarouselNextRef.get(), 0f, 0f);
                box.invalidate();
                View layout = layoutRef.get();
                if (layout != null) {
                    layout.invalidate();
                }
            }
            return;
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            if (m3eCoverDragging) {
                m3eCoverDragging = false;
                m3eCarouselMoving = true;
                m3eRevealStartMs = 0L;
                View layout = layoutRef.get();
                if (layout != null) {
                    layout.postInvalidateOnAnimation();
                }
            }
        }
    }

    /** Hides M3E side-peek ImageViews completely whenever PlayerCoverView drags, springs, or crossfades covers. */
    private static boolean syncM3eCarousel(View layout, View coverView, boolean requestParentFrame) {
        View box = m3eCarouselBoxRef.get();
        View prev = m3eCarouselPrevRef.get();
        View next = m3eCarouselNextRef.get();
        if (box == null || coverView == null || (prev == null && next == null) || box.getVisibility() != 0) {
            m3eCarouselMoving = false;
            m3eCoverDragging = false;
            m3eRevealStartMs = 0L;
            return false;
        }
        float offset = 0f;
        try {
            Object offVal = method(coverView, "getPageOffset").invoke(coverView);
            if (offVal instanceof Number) {
                offset = ((Number) offVal).floatValue();
            }
        } catch (Throwable ignored) {
        }
        boolean moving = m3eCoverDragging || isCoverSwapping(coverView) || Math.abs(offset) > 0.05f;
        if (moving) {
            m3eCarouselMoving = true;
            m3eRevealStartMs = 0L;
            setM3ePeek(prev, 0f, 0f);
            setM3ePeek(next, 0f, 0f);
            if (requestParentFrame && layout != null) {
                layout.postInvalidateOnAnimation();
            }
            return true;
        }
        if (m3eCarouselMoving) {
            long now = SystemClock.uptimeMillis();
            if (m3eRevealStartMs == 0L) {
                m3eRevealStartMs = now;
            }
            float elapsed = (float) (now - m3eRevealStartMs) - M3E_SETTLE_MS;
            if (elapsed <= 0f) {
                setM3ePeek(prev, 0f, 0f);
                setM3ePeek(next, 0f, 0f);
                if (requestParentFrame && layout != null) {
                    layout.postInvalidateOnAnimation();
                }
                return true;
            }
            float t = Math.min(1f, elapsed / M3E_REVEAL_MS);
            float eased = 1f - (1f - t) * (1f - t);
            float a = M3E_PEEK_ALPHA * eased;
            setM3ePeek(prev, a, 0f);
            setM3ePeek(next, a, 0f);
            if (t < 1f) {
                if (requestParentFrame && layout != null) {
                    layout.postInvalidateOnAnimation();
                }
                return true;
            }
            m3eCarouselMoving = false;
            m3eRevealStartMs = 0L;
            return true;
        }
        return false;
    }

    private static void coverDrawBefore(Object owner) {
        View coverView = cover;
        View layout = layoutRef.get();
        if (owner != coverView || layout == null) {
            return;
        }
        if (syncM3eCarousel(layout, coverView, true)) {
            layout.invalidate();
        }
        slowMotion(coverView);
        guardMotion(coverView);
        try {
            int f = flags;
            // the cover's springs (pause shrink, swipes) redraw only the cover view: the player draws the shadow and
            // the blurred video in its square, so it draws again when they moved (CoverDrawHook)
            if ((f & BACKDROP) != 0 && (f & COVER_SHADOW) != 0 && Backdrop.shadowMoved(coverView)) {
                layout.invalidate();
                return;
            }
            if (canvasBlurMode != 1 || (f & IN_COVER) != 0) {
                return;
            }
            if (canvasAmount(f) > 0.01f && tabAmount(layout, coverView) < 1f && CanvasFx.coverSquareMoved(coverView)) {
                layout.invalidate();
            }
        } catch (Throwable e) {
            fail("cover onDraw", e);
        }
    }

    private static void coverDrawAfter(Object owner, Canvas canvas) {
        int f = flags;
        if ((f & IN_COVER) == 0 || (f & VIDEO_CUT) != 0 || owner != cover || !attached()) {
            return;
        }
        try {
            CanvasFx.inCover(sheet, cover, canvas);  // the Canvas video in the cover's square
        } catch (Throwable e) {
            fail("cover onDraw", e);
        }
    }

    private static float canvasAmount(int f) throws Exception {
        if ((f & VIDEO_CUT) != 0) {
            return 0f;
        }
        if (swipeOn) {
            return swipeShown;
        }
        Object owner = sheet;
        if (owner == null) {
            return 0f;
        }
        float amount = field(owner, "canvasProgress").getFloat(owner);
        return amount < 0f ? 0f : Math.min(1f, amount);
    }

    private static float tabAmount(View layout, View coverView) {
        if (coverView.getTransitionAlpha() < 0.5f) {
            return 1f;  // the player's views stepped aside for a tab
        }
        float width = layout.getWidth();
        return width > 0f ? Math.min(1f, Math.abs(shift) / width) : 0f;
    }

    /** PlayerCoverView.setCoverRect(left, top, size, radius, compact): the big cover's corners; toward the lyrics it
     *  grows and dissolves into the backdrop instead of shrinking away (CoverRectHook). */
    private static void coverRect(XC_MethodHook.MethodHookParam param) {
        try {
            View view = (View) param.thisObject;
            float compact = (Float) param.args[4];
            View layout = layoutRef.get();
            boolean attached = layout != null && cover != null;
            int f = flags;
            if (compact > 0f && attached && (f & EFFECTS) != 0) {
                float size = field(layout, "coverSize").getFloat(layout);
                float grown = size * (1f + 0.6f * compact);
                param.args[0] = field(layout, "coverLeft").getFloat(layout) - (grown - size) / 2f;
                param.args[1] = field(layout, "coverTop").getFloat(layout) - (grown - size) / 2f;
                param.args[2] = grown;
                param.args[3] = radius;
                param.args[4] = 0f;
                view.setAlpha(Math.max(0f, 1f - compact * 1.6f));
                return;
            }
            if (attached) {
                coverAlpha(f, compact);
            } else {
                view.setAlpha(1f);
            }
            param.args[3] = compact <= 0f ? radius : radius * (1f - compact) + dp14 * compact;
        } catch (Throwable e) {
            fail("setCoverRect", e);
        }
    }

    /** Over a Canvas video the big cover is see-through at the chosen alpha (Player.apply_cover_alpha). */
    private static void coverAlpha(int f, float mode) throws Exception {
        if (mode > 0f) {
            return;
        }
        float video = (f & IN_COVER) != 0 ? 0f : canvasAmount(f);
        float alpha = video <= 0.01f ? 1f : 1f - video * (1f - CanvasFx.solid(cover, layoutRef.get(), canvasCoverAlpha));
        if (Math.abs(cover.getAlpha() - alpha) > 0.004f) {
            cover.setAlpha(alpha);
        }
    }

    /** Clears reactive transport touch tracking and press springs (call on track switch / detach). */
    public static void resetTransportTouch() {
        transportTouchBtn = M3eControls.BTN_NONE;
        M3eControls.resetTransportPress();
    }

    /** Observes PlayerControlsView.onTouchEvent so M3E reactive transport width/corner springs start on ACTION_DOWN. */
    private static void controlsTouch(XC_MethodHook.MethodHookParam param) {
        touchMoved = false;
        if (PlayLook.look != PlayLook.DESIGN || !M3eControls.isTransportActive() || !attached()) {
            if (transportTouchBtn != M3eControls.BTN_NONE) {
                transportTouchBtn = M3eControls.BTN_NONE;
                M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
            }
            return;
        }
        if (!(param.thisObject instanceof View) || param.args == null || param.args.length < 1
                || !(param.args[0] instanceof MotionEvent)) {
            return;
        }
        View view = (View) param.thisObject;
        if (!view.isShown() || !view.isAttachedToWindow()) {
            if (transportTouchBtn != M3eControls.BTN_NONE) {
                transportTouchBtn = M3eControls.BTN_NONE;
                M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
            }
            return;
        }
        MotionEvent ev = (MotionEvent) param.args[0];
        int action = ev.getActionMasked();
        if (action == MotionEvent.ACTION_UP
                || action == MotionEvent.ACTION_CANCEL
                || action == MotionEvent.ACTION_OUTSIDE
                || (action == MotionEvent.ACTION_POINTER_UP && ev.getActionIndex() == 0)) {
            if (transportTouchBtn != M3eControls.BTN_NONE) {
                transportTouchBtn = M3eControls.BTN_NONE;
                M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
                view.invalidate();
            }
            return;
        }
        if (action != MotionEvent.ACTION_DOWN && action != MotionEvent.ACTION_MOVE) {
            return;
        }
        float dp = density;
        M3eControls.layoutTransportRect(TOUCH_PLAY, TOUCH_PREV, TOUCH_NEXT, view.getWidth(), view.getHeight(), dp);
        float x = ev.getX();
        float y = ev.getY();
        float slop = (action == MotionEvent.ACTION_DOWN ? 4f : 12f) * dp;
        int hit = hitTransportRect(x, y, slop);
        if (action == MotionEvent.ACTION_DOWN) {
            touchMapped = hit;
            if (hit != transportTouchBtn) {
                transportTouchBtn = hit;
                M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
                if (hit != M3eControls.BTN_NONE) {
                    M3eControls.setTransportPress(hit, true);
                }
                view.invalidate();
            }
        } else if (transportTouchBtn != M3eControls.BTN_NONE && hit != transportTouchBtn) {
            transportTouchBtn = M3eControls.BTN_NONE;
            M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
            view.invalidate();
        }
        // The client finds the button by its own narrower rects (56 dp skips next to a round play): the outer half of
        // these wide buttons did nothing. It sees the touch in the middle of its button instead, or far away from all.
        if (touchMapped != M3eControls.BTN_NONE) {
            touchX = x;
            touchY = y;
            touchMoved = true;
            boolean on = transportTouchBtn == touchMapped;
            float side = touchMapped == M3eControls.BTN_NEXT ? CLIENT_SKIP_DP
                    : touchMapped == M3eControls.BTN_PREV ? -CLIENT_SKIP_DP : 0f;
            ev.setLocation(on ? view.getWidth() * 0.5f + side * dp : -10000f, view.getHeight() * 0.5f);
        }
    }

    private static final float CLIENT_SKIP_DP = 84f;  // the client's skip buttons: their middle from the play's middle
    private static int touchMapped = M3eControls.BTN_NONE;  // the button the finger went down on
    private static boolean touchMoved;
    private static float touchX, touchY;

    /** Clears M3E press immediately if PlayerControlsView.onTouchEvent rejected ACTION_DOWN (no UP/CANCEL will arrive). */
    private static void controlsTouchAfter(XC_MethodHook.MethodHookParam param) {
        if (touchMoved && param != null && param.args != null && param.args[0] instanceof MotionEvent) {
            touchMoved = false;
            ((MotionEvent) param.args[0]).setLocation(touchX, touchY);
        }
        if (transportTouchBtn == M3eControls.BTN_NONE || param == null || param.args == null
                || param.args.length < 1 || !(param.args[0] instanceof MotionEvent)) {
            return;
        }
        MotionEvent ev = (MotionEvent) param.args[0];
        if (ev.getActionMasked() == MotionEvent.ACTION_DOWN && !Boolean.TRUE.equals(param.getResult())) {
            transportTouchBtn = M3eControls.BTN_NONE;
            M3eControls.setTransportPress(M3eControls.BTN_NONE, false);
            if (param.thisObject instanceof View) {
                ((View) param.thisObject).invalidate();
            }
        }
    }

    private static int hitTransportRect(float x, float y, float slop) {
        if (containsSlop(TOUCH_PLAY, x, y, slop)) {
            return M3eControls.BTN_PLAY;
        }
        if (containsSlop(TOUCH_PREV, x, y, slop)) {
            return M3eControls.BTN_PREV;
        }
        if (containsSlop(TOUCH_NEXT, x, y, slop)) {
            return M3eControls.BTN_NEXT;
        }
        return M3eControls.BTN_NONE;
    }

    private static boolean containsSlop(RectF r, float x, float y, float slop) {
        return x >= r.left - slop && x <= r.right + slop && y >= r.top - slop && y <= r.bottom + slop;
    }

    private static final float GAP = 14f, SKIP_BOX = 48f;  // dp: hooks.Remote

    /** drawPlay / drawSkip: the round play morphs, the skips stay on fixed places around it (hooks.Remote). */
    private static void roundPlay(int which, XC_MethodHook.MethodHookParam param) {
        if ((flags2 & ROUND_PLAY) == 0 || !attached()) {
            return;
        }
        View view = (View) param.thisObject;
        float dp = density;
        float cx = view.getWidth() / 2f, cy = view.getHeight() / 2f;
        android.graphics.RectF rect = (android.graphics.RectF) param.args[1];
        if (which == SKIP) {
            float reach = view.getHeight() / 2f + GAP * dp + SKIP_BOX * dp / 2f;
            float center = Boolean.TRUE.equals(param.args[4]) ? cx + reach : cx - reach;
            float half = SKIP_BOX * dp / 2f;
            rect.set(center - half, cy - half, center + half, cy + half);
            return;
        }
        // the client animates the radius (36 dp paused, 24 dp playing, down to 16 dp pressed): only the press counts
        float r = (Float) param.args[2];
        float press = r >= 24f * dp ? 1f : Math.max(0f, (r - 16f * dp) / (8f * dp));
        float size = view.getHeight() * (0.92f + 0.08f * press);
        rect.set(cx - size / 2f, cy - size / 2f, cx + size / 2f, cy + size / 2f);
        param.args[2] = size / 2f;
    }

    private static final float BIG_PLAY = 1.45f, BIG_SKIP = 34f;  // the play icon's scale, the skips' side in dp
    private static int playSaved;
    private static boolean bigBroken;
    private static android.graphics.drawable.Drawable forwardGlyph, rewindGlyph;
    private static int glyphColor;
    private static final Paint PRESS = new Paint(Paint.ANTI_ALIAS_FLAG);

    /** drawPlay / drawSkip in a design with BIG_TRANSPORT (Apple Music): no containers (the style takes their colors
     *  away), the skips drawn as two bare triangles at the client's own places (its touch stays), a faint circle and a
     *  slight shrink while pressed; the play / pause icon drawn larger (the canvas scaled until drawPlay's end). */
    private static void bigTransport(int which, XC_MethodHook.MethodHookParam param) {
        if (!attached() || (which == SKIP && bigBroken)) {
            return;
        }
        View view = (View) param.thisObject;
        Canvas canvas = (Canvas) param.args[0];
        android.graphics.RectF rect = (android.graphics.RectF) param.args[1];
        float r = (Float) param.args[2];
        float dp = density;
        float cx = rect.centerX(), cy = rect.centerY();
        if (which == PLAY) {
            // 36 dp paused, 24 dp playing, down to 16 dp pressed: only the press counts
            float press = r >= 24f * dp ? 0f : Math.min(1f, (24f * dp - r) / (8f * dp));
            float scale = BIG_PLAY * (1f - 0.1f * press);
            playSaved = canvas.save();
            canvas.scale(scale, scale, cx, cy);
            return;
        }
        try {
            int color = field(view, "onTonalColor").getInt(view);
            boolean next = Boolean.TRUE.equals(param.args[4]);
            if (forwardGlyph == null) {
                forwardGlyph = Glyph.create(Glyph.FORWARD, BIG_SKIP);
                rewindGlyph = Glyph.create(Glyph.REWIND, BIG_SKIP);
                glyphColor = 0;
            }
            if (color != glyphColor) {
                glyphColor = color;
                android.graphics.PorterDuffColorFilter filter = new android.graphics.PorterDuffColorFilter(color,
                        android.graphics.PorterDuff.Mode.SRC_IN);
                forwardGlyph.setColorFilter(filter);
                rewindGlyph.setColorFilter(filter);
            }
            // the client's skip is a 56 dp circle at rest, its corners go down to 12 dp pressed
            float rest = Math.min(rect.width(), rect.height()) / 2f;
            float press = Math.max(0f, Math.min(1f, (rest - r) / Math.max(1f, rest - 12f * dp)));
            if (press > 0.01f) {
                PRESS.setColor(color);
                PRESS.setAlpha(Math.round(((color >>> 24) & 0xff) * 0.14f * press));
                canvas.drawCircle(cx, cy, 28f * dp, PRESS);
            }
            int half = Math.round(BIG_SKIP * dp * (1f - 0.1f * press) / 2f);
            android.graphics.drawable.Drawable glyph = next ? forwardGlyph : rewindGlyph;
            glyph.setBounds(Math.round(cx) - half, Math.round(cy) - half, Math.round(cx) + half, Math.round(cy) + half);
            glyph.draw(canvas);
            param.setResult(null);
        } catch (Throwable e) {
            bigBroken = true;  // the client's own skips stay; the rest of the frame goes on
            Log.w(TAG, "frame: big skips " + e, e);
        }
    }

    private static volatile Object backdropColors;
    private static Object sheetColors;  // the sheet's own, while its layout draws with backdropColors

    /** The PlayerColors the player's background is drawn with when it does not take the cover's (theme_colors.source);
     *  null: the sheet's own. */
    public static void backdropColors(Object colors) {
        backdropColors = colors;
    }

    /** PlayerLayout.onDraw and what is drawn along with it read the sheet's colors: for that time they are these. */
    private static void ownBackground(Object owner) {
        Object own = Tint.colors() != null ? Tint.colors() : backdropColors;
        if (own == null || sheetColors != null || sheet == null || owner != layoutRef.get()) {
            return;
        }
        try {
            Field field = field(sheet, "colors");
            Object now = field.get(sheet);
            if (now != null && now != own) {
                field.set(sheet, own);
                sheetColors = now;
            }
        } catch (Throwable e) {
            backdropColors = null;
            fail("backdropColors", e);
        }
    }

    private static void sheetBackground() {
        Object was = sheetColors;
        if (was == null) {
            return;
        }
        sheetColors = null;
        try {
            field(sheet, "colors").set(sheet, was);
        } catch (Throwable e) {
            fail("backdropColors", e);
        }
    }

    private static volatile Object controlColors;

    /** The PlayerColors of the lyrics, queue and speed buttons when they do not take the cover's (theme_colors.source);
     *  null: the sheet's own. */
    public static void controlColors(Object colors) {
        controlColors = colors;
    }

    /** applyModeSegment(ImageView, ExpressiveStateDrawable, PlayerColors): plain icon, accent when selected. */
    private static void modeSegment(XC_MethodHook.MethodHookParam param) {
        Object own = controlColors;
        if (own != null) {
            param.args[2] = own;
        }
        if ((flags2 & CONTAINERS) != 0 && attached()) {
            return;  // the design keeps the player's own toggle containers
        }
        try {
            if (Backdrop.applyModeSegment((android.widget.ImageView) param.args[0], param.args[1], param.args[2])) {
                param.setResult(null);
            }
        } catch (Throwable e) {
            fail("applyModeSegment", e);
        }
    }

    /** applySpeedColors: a plain label like its neighbours, a dot under it for the song's own speed. */
    private static void speedColors(XC_MethodHook.MethodHookParam param) {
        Object own = controlColors;
        if (own != null) {
            param.args[0] = own;
        }
        int f2 = flags2;
        boolean clearOutline = !((f2 & CONTAINERS) != 0 && attached());
        try {
            if (!Backdrop.applySpeedColors(param.thisObject, param.args[0], (f2 & SPEED_DOT) != 0, dotDp, clearOutline)) {
                fail("applySpeedColors", new IllegalStateException("no fields"));
            }
        } catch (Throwable e) {
            fail("applySpeedColors", e);
        }
    }

    /** applyTransitions, every frame of a mode change: the title keeps its place over a Canvas (its share of the
     *  Canvas is 0 while it runs), then Python moves the album line, the heart and the title (TransitionsHook); on the
     *  cover, only when what they depend on changed. */
    private static void transitionsBefore(Object owner) {
        titleCanvasHeld = false;
        try {
            Field field = field(owner, "canvasTitleProgress");
            float value = field.getFloat(owner);
            if (value != 0f) {
                titleCanvas = value;
                titleCanvasHeld = true;
                field.setFloat(owner, 0f);
            }
        } catch (Throwable e) {
            fail("applyTransitions", e);
        }
    }

    private static void transitionsAfter(Object owner) {
        try {
            if (titleCanvasHeld) {
                titleCanvasHeld = false;
                field(owner, "canvasTitleProgress").setFloat(owner, titleCanvas);
            }
            Runnable run = follow;
            View layout = layoutRef.get();
            if (run == null || owner != sheet || layout == null) {
                return;
            }
            float mode = field(owner, "modeProgress").getFloat(owner);
            boolean keyboard = field(layout, "keyboardLayout").getBoolean(layout);
            boolean landscape = (flags & LANDSCAPE) != 0;
            long key = transitionsEpoch;
            key = key * 31 + Float.floatToIntBits(mode);
            key = key * 31 + (keyboard ? 1 : 0);
            key = key * 31 + (landscape ? 1 : 0);
            key = key * 31 + placeOf(titleView);
            key = key * 31 + placeOf(artistView);
            key = key * 31 + (profileButton != null ? Float.floatToIntBits(profileButton.getAlpha()) : 0);
            // Python's part is skipped only on the cover: there it changes nothing the client sets. Out of it, the client
            // has just set the title's place and the buttons' alpha again (the lyrics and Canvas springs call this with
            // the same modeProgress), and Python's moves on top of them must follow, or the title and buttons fall back
            // half-way (2026-12-14: the title over the lyrics, buttons blinking).
            if (key == transitionsKey && mode <= 0f && !keyboard && !landscape) {
                return;
            }
            transitionsKey = key;
            run.run();
        } catch (Throwable e) {
            fail("applyTransitions", e);
        }
    }

    /** Where a title switcher's label stands: it moves with the text's width. */
    private static long placeOf(View switcher) throws Exception {
        if (switcher == null) {
            return 0;
        }
        Object label = method(switcher, "getTextView").invoke(switcher);
        long place = switcher.getLeft() * 8191L + switcher.getWidth();
        if (label instanceof View) {
            View v = (View) label;
            place = place * 8191L + v.getLeft() * 127L + v.getWidth();
        }
        return place;
    }

    // -- the mode buttons and the colors (attachColors, modeSlot)


    private static volatile java.util.function.IntConsumer colorsWork;
    private static volatile Runnable modeButtons;
    private static Object colorsNow;
    private static boolean colorsGo, colorsDue, colorsMore, colorsOnce, noAnimator;
    private static View modeLyrics, modeQueue;
    private static int modeLeft, modeTop, modeRight, modeBottom;
    private static boolean modeFollows;
    private static float modeDx, modeDy;

    /** What Python does with new colors (ColorsHook) and with the mode buttons before it has sent their place
     *  (ModeSegmentsHook). */
    public static void attachColors(java.util.function.IntConsumer work, Runnable buttons) {
        colorsWork = work;
        modeButtons = buttons;
        modeLyrics = modeQueue = null;
    }

    /** The colors applyColors got, while Python's part of it runs. */
    public static Object colors() {
        return colorsNow;
    }

    /** Where the design put the lyrics button (the queue button is off the row), and, when it follows the mode
     *  change, how far it goes at the lyrics' end (dx, dy). */
    public static void modeSlot(View lyrics, View queue, int left, int top, int right, int bottom, boolean follows,
                                float dx, float dy) {
        modeLeft = left;
        modeTop = top;
        modeRight = right;
        modeBottom = bottom;
        modeFollows = follows;
        modeDx = dx;
        modeDy = dy;
        modeQueue = queue;
        modeLyrics = lyrics;
    }

    /** layoutModeSegments, every frame of a press or a selection of the lyrics or the queue button: the buttons go
     *  where Python put them last. In a layout pass, or before Python sent their place, Python places them. */
    private static void modeSegments(XC_MethodHook.MethodHookParam param) {
        View layout = layoutRef.get();
        if (layout == null || param.thisObject != layout) {
            return;
        }
        try {
            View lyrics = modeLyrics;
            if (lyrics == null || layout.isInLayout()) {
                Runnable run = modeButtons;
                if (run == null) {
                    return;
                }
                run.run();
            } else {
                if (lyrics.getLeft() != modeLeft || lyrics.getTop() != modeTop || lyrics.getRight() != modeRight
                        || lyrics.getBottom() != modeBottom) {
                    lyrics.layout(modeLeft, modeTop, modeRight, modeBottom);
                }
                View queue = modeQueue;
                if (queue != null && (queue.getRight() != 0 || queue.getBottom() != 0)) {
                    queue.layout(0, 0, 0, 0);
                }
                if (modeFollows) {
                    float progress = Math.max(0f, Math.min(1f, field(sheet, "modeProgress").getFloat(sheet)));
                    lyrics.setTranslationX(modeDx * progress);
                    lyrics.setTranslationY(modeDy * progress);
                }
            }
            param.setResult(null);
        } catch (Throwable e) {
            fail("layoutModeSegments", e);
        }
    }

    /** applyColors. The client calls it on each frame of a change of colors; the whole player with Python after it
     *  took 15 to 30 ms a time, right as a swiped cover lands. Its steps are left out: in the next frame everything is
     *  painted once in the new colors (COLORS_ONCE), and Tint leads what shows there from the old ones. */
    private static void colorsBefore(XC_MethodHook.MethodHookParam param) {
        colorsGo = false;
        Object owner = param.thisObject;
        if (owner != sheet || owner == null || colorsWork == null) {
            return;
        }
        boolean moving = false;
        if (!noAnimator) {
            try {
                moving = field(owner, "colorAnimator").get(owner) != null;
            } catch (Throwable e) {
                noAnimator = true;
                Log.w(TAG, "frame: no colorAnimator: " + e);
            }
        }
        if (moving) {
            param.setResult(null);
            if (!colorsDue) {
                colorsDue = true;
                android.view.Choreographer.getInstance().postFrameCallback(COLORS_ONCE);
            }
            return;
        }
        colorsDue = false;
        colorsMore &= colorsOnce;
        colorsGo = true;
    }

    private static final int COLORS_ALL = 0, COLORS_BEGIN = 1, COLORS_FIRST = 2, COLORS_NEXT = 3, COLORS_END = 4;  // frame.Colors

    private static final android.view.Choreographer.FrameCallback COLORS_ONCE = nanos -> {
        Object owner = sheet;
        View layout = layoutRef.get();
        java.util.function.IntConsumer work = colorsWork;
        boolean more = colorsMore;
        colorsMore = false;
        if (owner == null || layout == null || work == null) {
            colorsDue = false;
            return;
        }
        if (!colorsDue) {
            if (more) {  // the next part of Python's
                Tint.open(layout);
                try {
                    work.accept(COLORS_NEXT);
                } finally {
                    Tint.close();
                }
                if (colorsMore) {
                    android.view.Choreographer.getInstance().postFrameCallback(Frame.COLORS_ONCE);
                }
            }
            return;
        }
        colorsDue = false;
        try {
            android.animation.ValueAnimator way = (android.animation.ValueAnimator) field(owner, "colorAnimator").get(owner);
            if (way == null) {
                return;
            }
            Object was = drawnColors(owner);
            Tint.open(layout);
            colorsOnce = true;
            try {
                work.accept(COLORS_BEGIN);
                way.cancel();  // its end is one applyColors with the new colors
            } finally {
                colorsOnce = false;
                work.accept(COLORS_END);
                Tint.lead(was, backdropColors != null ? backdropColors : field(owner, "colors").get(owner));
                Tint.close();
                if (colorsMore) {
                    android.view.Choreographer.getInstance().postFrameCallback(Frame.COLORS_ONCE);
                }
            }
        } catch (Throwable e) {
            fail("colors", e);
        }
    };

    /** Python has parts of the change of colors left: the next one comes in the next frame. */
    public static void colorsMore() {
        colorsMore = true;
    }

    /** A copy of the PlayerColors the player's background shows now. */
    private static Object drawnColors(Object owner) throws Exception {
        Object own = Tint.colors() != null ? Tint.colors() : backdropColors != null ? backdropColors
                : field(owner, "colors").get(owner);
        return own == null ? null : own.getClass().getMethod("copy").invoke(own);
    }

    private static void colorsAfter(XC_MethodHook.MethodHookParam param) {
        if (!colorsGo) {
            return;
        }
        colorsGo = false;
        java.util.function.IntConsumer work = colorsWork;
        if (work == null) {
            return;
        }
        colorsNow = param.args[0];
        try {
            work.accept(colorsOnce ? COLORS_FIRST : COLORS_ALL);
        } catch (Throwable e) {
            fail("applyColors", e);
        } finally {
            colorsNow = null;
        }
    }

    // -- the title and the author: new words lay out their switcher alone (SWITCHER)

    private static View switcherHeld;

    /** A new song's title or author in its switcher. Its TextView asks for a layout (new words, bringToFront, GONE to
     *  VISIBLE), which would go up to the whole player: Python's layout, 15+ ms right in a song change. The switcher's
     *  size and place do not depend on its words (PlayerLayout measures it EXACTLY), so the player and the switcher are
     *  marked as asked already (a request stops at a parent that is), and afterwards the switcher alone is laid out
     *  again and the player's mark taken back (a layout() of the same bounds, with no measure, clears it). */
    private static void switcherBefore(Object owner) {
        switcherHeld = null;
        View layout = layoutRef.get();
        if (layout == null || (owner != titleView && owner != artistView)) {
            return;
        }
        View switcher = (View) owner;
        if (switcher.getParent() != layout || !(switcher instanceof android.view.ViewGroup)
                || ((android.view.ViewGroup) switcher).getChildCount() == 0) {
            return;
        }
        switcherHeld = Words.hold(((android.view.ViewGroup) switcher).getChildAt(0));
    }

    private static void switcherAfter() {
        View switcher = switcherHeld;
        if (switcher == null) {
            return;
        }
        switcherHeld = null;
        Words.release(switcher);
    }

    // -- reflection, cached: one slot per name, no key strings built on a frame (garbage wakes the collector)

    private static final HashMap<String, Field[]> FIELD_SLOTS = new HashMap<>();
    private static final HashMap<String, Method[]> METHOD_SLOTS = new HashMap<>();

    static Field field(Object owner, String name) throws NoSuchFieldException {
        Field[] slot = FIELD_SLOTS.get(name);
        if (slot == null) {
            slot = new Field[1];
            FIELD_SLOTS.put(name, slot);
        }
        Field found = slot[0];
        Class<?> cls = owner.getClass();
        if (found != null && found.getDeclaringClass().isAssignableFrom(cls)) {
            return found;
        }
        found = null;
        for (Class<?> c = cls; c != null && found == null; c = c.getSuperclass()) {
            try {
                found = c.getDeclaredField(name);
            } catch (NoSuchFieldException ignored) {
            }
        }
        if (found == null) {
            throw new NoSuchFieldException(name);
        }
        found.setAccessible(true);
        slot[0] = found;
        return found;
    }

    static Method method(Object owner, String name) throws NoSuchMethodException {
        Method[] slot = METHOD_SLOTS.get(name);
        if (slot == null) {
            slot = new Method[1];
            METHOD_SLOTS.put(name, slot);
        }
        Method found = slot[0];
        Class<?> cls = owner.getClass();
        if (found != null && found.getDeclaringClass().isAssignableFrom(cls)) {
            return found;
        }
        found = null;
        for (Class<?> c = cls; c != null && found == null; c = c.getSuperclass()) {
            try {
                found = c.getDeclaredMethod(name);
            } catch (NoSuchMethodException ignored) {
            }
        }
        if (found == null) {
            throw new NoSuchMethodException(name);
        }
        found.setAccessible(true);
        slot[0] = found;
        return found;
    }
}
