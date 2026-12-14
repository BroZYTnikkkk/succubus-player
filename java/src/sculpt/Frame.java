// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

package sculpt;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextPaint;
import android.util.Log;
import android.view.View;

import org.telegram.messenger.ImageReceiver;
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

    public static final int DRAW = 0, VISIBLE = 1, POSITION = 2;

    /** Hooks PlayerLayout.onDraw (DRAW), RhythmBackground.isVisible (VISIBLE) or LyricsView.setPosition (POSITION);
     *  "" when it went in, else why. */
    public static String hook(int which, Member target) {
        try {
            if (which == DRAW) {
                drawHook = XposedBridge.hookMethod(target, new XC_MethodHook() {
                    @Override
                    public void afterHookedMethod(MethodHookParam param) {
                        if (current()) {
                            draw(param.thisObject, (Canvas) param.args[0]);
                        }
                    }
                });
            } else if (which == VISIBLE) {
                visibleHook = XposedBridge.hookMethod(target, new XC_MethodHook() {
                    @Override
                    public void beforeHookedMethod(MethodHookParam param) {
                        if (current() && !glowVisible()) {
                            param.setResult(Boolean.FALSE);
                        }
                    }
                });
            } else {
                positionHook = XposedBridge.hookMethod(target, new XC_MethodHook() {
                    @Override
                    public void afterHookedMethod(MethodHookParam param) {
                        if (current()) {
                            position(param.thisObject);
                        }
                    }
                });
            }
            return "";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    public static String why() {
        return why;
    }

    public static void uninstall() {
        for (XC_MethodHook.Unhook hook : new XC_MethodHook.Unhook[]{drawHook, visibleHook, positionHook}) {
            if (hook != null) {
                try {
                    hook.unhook();
                } catch (Throwable ignored) {
                }
            }
        }
        drawHook = visibleHook = positionHook = null;
        callback = null;
    }

    public static boolean drawing() {
        return drawHook != null && !broken;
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
        layoutRef = new WeakReference<>(null);
        sheet = null;
        cover = null;
        barsPaint = null;
        peekPaint = null;
        lyricsBackdrop = null;
    }

    public static void state(int bits, int backdropKind, float backdropStrength, float coverRadius, float screenDensity,
                             float playerShift) {
        kind = backdropKind;
        strength = backdropStrength;
        radius = coverRadius;
        density = screenDensity;
        shift = playerShift;
        if ((bits & GLASS) == 0) {
            glassFailed = false;  // Python knows: the glass is off now, or it was made again
        }
        if ((bits & BACKDROP_FAILED) == 0 && (bits & BACKDROP) != 0 && (flags & BACKDROP) == 0) {
            backdropFailed = false;  // a new backdrop
        }
        flags = bits;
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
        if ((f & (VIEWER | OFF)) != 0) {
            return;  // LyricFy's full-screen viewer stands over the player: nothing here shows
        }
        try {
            boolean covered = (f & COVERED) != 0;
            boolean backdrop = (f & BACKDROP) != 0 && (f & BACKDROP_FAILED) == 0 && !backdropFailed;
            if (backdrop) {
                backdrop(canvas, layout, f);
            } else {
                passing = false;
                pendingPlate = false;
            }
            float progress = covered ? 0f : lyricsProgress(f);
            if (progress > 0.003f && (f & EFFECTS) != 0 && (f & LYRICS_BACKDROP) != 0 && (f & CUT_BLUR) == 0) {
                refreshLyricsBackdrop();
                LyricsFx.draw(canvas, lyricsBackdrop, layout.getWidth(), layout.getHeight(), Math.min(1f, progress), SCRIM);
            }
            if ((f & BACKDROP) != 0) {
                plate(canvas, f, backdrop);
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
                | (glass ? 64 : 0);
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
        int res = Backdrop.drawPlate(canvas, plateLeft, plateTop, plateRight, plateBottom, plateRadius, kind, strength,
                density, glass);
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

    /** RhythmBackground.isVisible: under a blurred backdrop the glow is covered, the player need not draw it. */
    private static boolean glowVisible() {
        int f = flags;
        if ((f & CUT_GLOW) != 0) {
            return false;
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

    // -- reflection, cached: one slot per name, no key strings built on a frame (garbage wakes the collector)

    private static final HashMap<String, Field[]> FIELD_SLOTS = new HashMap<>();
    private static final HashMap<String, Method[]> METHOD_SLOTS = new HashMap<>();

    private static Field field(Object owner, String name) throws NoSuchFieldException {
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

    private static Method method(Object owner, String name) throws NoSuchMethodException {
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
