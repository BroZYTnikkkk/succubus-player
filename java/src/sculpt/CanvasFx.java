// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.RecordingCanvas;
import android.graphics.RenderEffect;
import android.graphics.RenderNode;
import android.graphics.Shader;
import android.os.Build;
import android.view.View;

import org.telegram.messenger.ImageReceiver;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.HashMap;

/**
 * The Spotify Canvas video under one of the plugin's tabs: drawn again, blurred and dimmed, over the sharp one the
 * player has just drawn, so the tab reads well and the video still moves behind it. Called from the layout's
 * onDraw, after the player's own background.
 */
public final class CanvasFx {
    private static Field slotsField;
    private static Field receiverField;
    private static Field thumbField;
    private static boolean broken;

    // Downscale Canvas video blur RenderNodes when the blur radius is large enough that bilinear upscaling is
    // visually lossless (cuts GPU fragment cost by up to 16x-64x). Set BLUR_DOWNSCALE = 1 to disable.
    private static final int BLUR_DOWNSCALE = 4;
    private static final float BLUR_DOWNSCALE_MIN_RADIUS = 16f;

    // one node per place: the whole player under a tab, and the cover's square. A node recorded twice in one frame
    // would draw its last recording at both places.
    private static final RenderNode[] nodes = new RenderNode[2];
    private static final float[] nodeRadius = {-1f, -1f};
    private static final long[] nodeFrameKey = {Long.MIN_VALUE, Long.MIN_VALUE};
    private static final int[] nodeW = {0, 0};
    private static final int[] nodeH = {0, 0};
    private static final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
    private static final Paint scrim = new Paint();
    private static final Rect src = new Rect();
    private static final RectF dst = new RectF();

    // the fallback without RenderEffect: the frame shrunk to a few dozen pixels and stretched back
    private static Bitmap small;
    private static Canvas smallCanvas;

    private CanvasFx() {
    }

    /**
     * background: the player's CanvasBackground (SpotifyCanvasBackground before 13.2). amount: 0..1, how far the blur has come in.
     * radius: the blur radius in pixels. scrimColor: drawn over the blur at dim (0..1) times amount.
     * Returns false when there was no frame to draw.
     */
    public static boolean blur(Object background, Canvas canvas, RectF rect, float amount, float radius,
                               int scrimColor, float dim) {
        return draw(0, background, canvas, rect, amount, radius, scrimColor, dim);
    }

    /** The blur in the big cover's square (its own node, drawn in the same frame as blur) by how solid the cover is over the video: the radius follows a curve instead of
     *  the blurred copy fading over the sharp one. Much weaker than under a tab (BroNik): BEHIND_FULL of that radius under
     *  a solid cover, hardly seen (BEHIND_LEAST) under a faint one; a cover taken away leaves none. shown: 0..1, how far the video is in. */
    private static final float BEHIND_FULL = 1f / 3f, BEHIND_LEAST = 0.07f;

    public static boolean blurBehind(Object background, Canvas canvas, RectF rect, float shown, float radius,
                                     int scrimColor, float dim, float coverAlpha) {
        float solid = Math.min(1f, Math.max(0f, coverAlpha));
        float strength = BEHIND_LEAST + (1f - BEHIND_LEAST) * (float) Math.pow(solid, 1.2);
        float in = solid > 0f ? 1f : 0f;
        if (Build.VERSION.SDK_INT < 31 || !canvas.isHardwareAccelerated()) {
            in *= strength;  // a fixed small picture there: only its alpha can change
        }
        // whole pixels: each new radius makes a new effect
        return draw(1, background, canvas, rect, shown * in, Math.max(1f, Math.round(radius * BEHIND_FULL * strength)), scrimColor, dim * strength);
    }

    private static boolean draw(int which, Object background, Canvas canvas, RectF rect, float amount, float radius,
                                int scrimColor, float dim) {
        if (amount <= 0f || rect.isEmpty() || background == null) {
            return false;
        }
        Bitmap frame = frame(background);
        if (frame == null || frame.isRecycled() || frame.getWidth() <= 0 || frame.getHeight() <= 0) {
            return false;
        }
        float w = rect.width();
        float h = rect.height();
        // centre crop, as the ImageReceiver draws the video
        float scale = Math.max(w / frame.getWidth(), h / frame.getHeight());
        int sw = Math.round(w / scale);
        int sh = Math.round(h / scale);
        int sx = (frame.getWidth() - sw) / 2;
        int sy = (frame.getHeight() - sh) / 2;
        src.set(sx, sy, sx + sw, sy + sh);
        canvas.save();
        canvas.clipRect(rect);
        if (Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated()) {
            RenderNode node = nodes[which];
            if (node == null) {
                node = nodes[which] = new RenderNode("sculptCanvasBlur" + which);
            }
            float downScale = (BLUR_DOWNSCALE > 1 && radius >= BLUR_DOWNSCALE_MIN_RADIUS * 2f)
                    ? (1f / BLUR_DOWNSCALE)
                    : (BLUR_DOWNSCALE > 1 && radius >= BLUR_DOWNSCALE_MIN_RADIUS ? 0.5f : 1f);
            int rw = Math.max(1, Math.round(w * downScale));
            int rh = Math.max(1, Math.round(h * downScale));
            float scaledRadius = radius * downScale;
            long frameKey = ((long) System.identityHashCode(frame) << 32) ^ frame.getGenerationId();
            if (nodeRadius[which] != scaledRadius) {
                nodeRadius[which] = scaledRadius;
                node.setRenderEffect(RenderEffect.createBlurEffect(scaledRadius, scaledRadius, Shader.TileMode.CLAMP));
            }
            if (!node.hasDisplayList() || nodeFrameKey[which] != frameKey || nodeW[which] != rw || nodeH[which] != rh) {
                node.setPosition(0, 0, rw, rh);
                RecordingCanvas recording = node.beginRecording();
                if (bandOn) {
                    spread(recording, frame, rect, rw, rh);
                } else {
                    dst.set(0, 0, rw, rh);
                    recording.drawBitmap(frame, src, dst, paint);
                }
                node.endRecording();
                nodeFrameKey[which] = frameKey;
                nodeW[which] = rw;
                nodeH[which] = rh;
            }
            node.setAlpha(Math.min(1f, amount));
            canvas.save();
            canvas.translate(rect.left, rect.top);
            if (rw != Math.round(w) || rh != Math.round(h)) {
                canvas.scale(w / rw, h / rh);
            }
            canvas.drawRenderNode(node);
            canvas.restore();
        } else {
            int tw = 36;
            int th = Math.max(1, Math.round(tw * h / w));
            if (small == null || small.getWidth() != tw || small.getHeight() != th) {
                small = Bitmap.createBitmap(tw, th, Bitmap.Config.ARGB_8888);
                smallCanvas = new Canvas(small);
            }
            paint.setAlpha(255);
            if (bandOn) {
                spread(smallCanvas, frame, rect, tw, th);
            } else {
                dst.set(0, 0, tw, th);
                smallCanvas.drawBitmap(frame, src, dst, paint);
            }
            paint.setAlpha(Math.round(255 * Math.min(1f, amount)));
            canvas.drawBitmap(small, null, rect, paint);
            paint.setAlpha(255);
        }
        scrim.setColor(scrimColor);
        scrim.setAlpha(Math.round(255 * Math.min(1f, amount) * dim));
        canvas.drawRect(rect, scrim);
        canvas.restore();
        return true;
    }

    private static Bitmap frame(Object background) {
        if (broken) {
            return null;
        }
        try {
            if (slotsField == null) {
                slotsField = background.getClass().getDeclaredField("slots");
                slotsField.setAccessible(true);
            }
            Object[] slots = (Object[]) slotsField.get(background);
            if (slots == null || slots.length < 2 || slots[1] == null) {
                return null;
            }
            Object slot = slots[1];
            if (receiverField == null) {
                receiverField = slot.getClass().getDeclaredField("receiver");
                receiverField.setAccessible(true);
                thumbField = slot.getClass().getDeclaredField("thumbReceiver");
                thumbField.setAccessible(true);
            }
            Bitmap bitmap = ((ImageReceiver) receiverField.get(slot)).getBitmap();
            if (bitmap == null) {
                bitmap = ((ImageReceiver) thumbField.get(slot)).getBitmap();
            }
            return bitmap;
        } catch (Throwable t) {
            broken = true;  // another build of the app: the tab simply shows the sharp video
            return null;
        }
    }

    // -- a swipe to another song: the video stays where it is and goes out of focus, the cover alone moves

    private static Field swSlots;
    private static Field swOutgoing;
    private static Field swDirection;
    private static Field swScrim;
    private static Field swReceiver;
    private static Field swThumb;
    private static Field swShownAt;
    private static java.lang.reflect.Method swHasFrame;
    private static java.lang.reflect.Method swCheckVideo;
    private static Field swProgress;
    private static Field swSpring;
    private static boolean swBroken;
    private static final RenderNode[] pages = new RenderNode[2];
    private static final int[] pageBlur = {-1, -1};  // in halves of a pixel
    private static final android.graphics.Path corners = new android.graphics.Path();
    private static final float[] radii = new float[8];
    private static final float PAGE_W = 720f;  // the videos are about this wide: a blur of more pixels shows nothing more

    /**
     * Draws the Canvas videos of the two songs a swipe is between, both standing still, instead of the player's own
     * ones, which move with the covers. Blurred the more the further the covers are from their places, at most halfway;
     * there one video turns into the other, or fades when the other song has none. All of it depends only on where the
     * covers are, not on which song is the current one: the moment the song changes under the moving covers shows nothing.
     *
     * offset, page: the cover view's. mode: the player's share against the lyrics. soft: the blur halfway, in pixels.
     * base: 0..1, how far the video is blurred anyway (a tab over it, "blur everywhere"), with heavy its blur, dim its scrim.
     * Returns how far a video shows, 0..1, or -1 when nothing can be drawn this way.
     */
    public static float swipe(Object sheet, Object background, Canvas canvas, RectF rect, float radius, float mode,
                              float offset, float page, float soft, float base, float heavy, int scrimColor, float dim) {
        if (swBroken || background == null || rect.isEmpty() || page <= 0f) {
            return -1f;
        }
        try {
            names(background, sheet);
            Object[] slots = (Object[]) swSlots.get(background);
            int side = offset > 0f ? -1 : 1;
            Object current = slots[1];
            Object other = swOutgoing.get(background);
            if (other == null || swDirection.getInt(background) != -side) {
                other = slots[1 + side];
            }
            float away = Math.min(1f, Math.abs(offset) / page);
            // the song on the left and the one on the right; passed: how far the swipe is from the left one to the right one
            Object left = side > 0 ? current : other;
            Object right = side > 0 ? other : current;
            float passed = side > 0 ? away : 1f - away;
            float leftIn = arrived(left);
            float rightIn = arrived(right);
            if (leftIn <= 0f && rightIn <= 0f) {
                return 0f;
            }
            if (arrived(current) > 0f && swProgress.getFloat(sheet) < 1f) {
                // the player would bring the new song's video in from nothing once more
                try {
                    Object spring = swSpring.get(sheet);
                    spring.getClass().getMethod("cancel").invoke(spring);
                } catch (Throwable ignored) {
                }
                swProgress.setFloat(sheet, 1f);
            }
            float turn = Math.max(0f, Math.min(1f, (passed - 0.3f) / 0.4f));
            turn = turn * turn * (3f - 2f * turn);
            float rightAlpha = turn * rightIn;
            // under a video that comes in the old one stays whole: two half clear ones would let the background through
            float leftAlpha = leftIn * (1f - turn * (1f - rightIn));
            float shown = Math.max(0f, Math.min(1f, 1f - (1f - leftAlpha) * (1f - rightAlpha)));
            float blur = Math.max(soft * focusLost(away), heavy * base);

            canvas.save();
            clipTop(canvas, rect, radius);
            if (leftAlpha > 0f && rightAlpha < 1f) {
                if (bandOn) {
                    bandPage(0, left, canvas, rect, leftAlpha * mode, blur);
                } else {
                    page(0, left, canvas, rect, leftAlpha * mode, blur);
                }
            }
            if (rightAlpha > 0f) {
                if (bandOn) {
                    bandPage(1, right, canvas, rect, rightAlpha * mode, blur);
                } else {
                    page(1, right, canvas, rect, rightAlpha * mode, blur);
                }
            }
            Paint shade = (Paint) swScrim.get(background);
            if (shade.getShader() != null) {
                // the blur behind a tab or everywhere covers the player's own shade (draw()): so here it gives way too
                shade.setAlpha(Math.round(255 * shown * mode * (1f - Math.min(1f, base))));
                canvas.drawRect(rect, shade);
            }
            if (base > 0f) {
                scrim.setColor(scrimColor);
                scrim.setAlpha(Math.round(255 * shown * mode * Math.min(1f, base) * dim));
                canvas.drawRect(rect, scrim);
            }
            canvas.restore();
            return shown;
        } catch (Throwable t) {
            why = "swipe: " + t;
            swBroken = true;  // another build of the app: the videos move with the covers as the player has it
            return -1f;
        }
    }

    private static void names(Object background, Object sheet) throws Exception {
        if (swProgress != null) {
            return;
        }
        Class<?> type = background.getClass();
        swSlots = field(type, "slots");
        swOutgoing = field(type, "outgoing");
        swDirection = field(type, "outgoingDirection");
        swScrim = field(type, "scrimPaint");
        Class<?> slot = swSlots.getType().getComponentType();
        swReceiver = field(slot, "receiver");
        swThumb = field(slot, "thumbReceiver");
        swShownAt = field(slot, "shownAt");
        swHasFrame = slot.getDeclaredMethod("hasFrame");
        swHasFrame.setAccessible(true);
        swCheckVideo = slot.getDeclaredMethod("checkVideo");
        swCheckVideo.setAccessible(true);
        swSpring = field(sheet.getClass(), "canvasSpring");
        swProgress = field(sheet.getClass(), "canvasProgress");
    }

    /** 0..1: nothing with a cover in its place, the most halfway between two songs. */
    public static float focusLost(float away) {
        return (float) Math.sin(Math.PI * Math.max(0f, Math.min(1f, away)));
    }

    /** When a video had its first picture. The client's own note of it is moved on by slowIn, so it is kept here. */
    private static final class Began {
        long at, wrote;
    }

    private static final java.util.WeakHashMap<Object, Began> BEGAN = new java.util.WeakHashMap<>();

    private static Began began(Object slot) throws Exception {
        Began it = BEGAN.get(slot);
        if (it == null) {
            BEGAN.put(slot, it = new Began());
        }
        long shown = swShownAt.getLong(slot);
        if (shown != it.wrote) {
            it.at = it.wrote = shown;
        }
        return it;
    }

    /** Where the client draws the video itself: it comes in over 0.9 s instead of 0.3. */
    private static void slowIn(Object sheet) throws Exception {
        Object background = getCanvasBg(sheet);
        if (background == null) {
            return;
        }
        names(background, sheet);
        Object slot = ((Object[]) swSlots.get(background))[1];
        if (slot == null || swShownAt.getLong(slot) == 0) {
            return;
        }
        Began it = began(slot);
        long now = android.os.SystemClock.elapsedRealtime();
        float t = (now - it.at) / 900f;
        if (t < 1f) {
            it.wrote = now - (long) (300f * t * t * (1.5f - 0.5f * t));
            swShownAt.setLong(slot, it.wrote);
        }
    }

    private static float arrived(Object slot) throws Exception {
        if (slot == null || !(Boolean) swHasFrame.invoke(slot)) {
            return 0f;
        }
        long since = android.os.SystemClock.elapsedRealtime() - began(slot).at;
        float t = Math.min(1f, since / 900f);
        return Math.max(0.01f, t * t * (3f - 2f * t));
    }

    private static void page(int which, Object slot, Canvas canvas, RectF rect, float alpha, float blur) throws Exception {
        ImageReceiver thumb = (Boolean) swCheckVideo.invoke(slot) ? null : (ImageReceiver) swThumb.get(slot);
        ImageReceiver video = (ImageReceiver) swReceiver.get(slot);
        if (Build.VERSION.SDK_INT < 31 || !canvas.isHardwareAccelerated()) {
            picture(canvas, thumb, rect.left, rect.top, rect.width(), rect.height(), alpha);
            picture(canvas, video, rect.left, rect.top, rect.width(), rect.height(), alpha);
            return;
        }
        float scale = Math.min(1f, PAGE_W / rect.width());
        int w = Math.max(1, Math.round(rect.width() * scale));
        int h = Math.max(1, Math.round(rect.height() * scale));
        RenderNode node = pages[which];
        if (node == null) {
            node = pages[which] = new RenderNode("sculptCanvasPage" + which);
        }
        node.setPosition(0, 0, w, h);
        int steps = Math.round(blur * scale * 2f);
        if (pageBlur[which] != steps) {
            pageBlur[which] = steps;
            node.setRenderEffect(steps < 1 ? null
                    : RenderEffect.createBlurEffect(steps / 2f, steps / 2f, Shader.TileMode.CLAMP));
        }
        RecordingCanvas recording = node.beginRecording();
        try {
            picture(recording, thumb, 0, 0, w, h, 1f);
            picture(recording, video, 0, 0, w, h, 1f);
        } finally {
            node.endRecording();
        }
        node.setAlpha(Math.min(1f, alpha));
        canvas.save();
        canvas.translate(rect.left, rect.top);
        canvas.scale(rect.width() / w, rect.height() / h);
        canvas.drawRenderNode(node);
        canvas.restore();
    }

    private static void picture(Canvas canvas, ImageReceiver receiver, float x, float y, float w, float h, float alpha) {
        if (receiver == null) {
            return;
        }
        receiver.setRoundRadius(0);
        receiver.setImageCoords(x, y, w, h);
        receiver.setAlpha(alpha);
        receiver.draw(canvas);  // not its bitmap: drawing is what moves the video on
    }

    // -- the video between the header and the tab bar (setting canvas_size): less tall, so more of its width shows. Past
    // its edges the same frame goes on mirrored and blurred, and the sharp picture melts into that over bandFade.

    private static boolean bandOn;
    private static float bandTop;
    private static float bandBottom;
    private static float bandFade;
    private static boolean bandCheap;  // no blur effects now (power saving, low graphics): a tiny copy stretched
    private static final float BAND_BLUR_DP = 30f;
    private static final RectF band = new RectF();
    private static final RectF strip = new RectF();
    private static final RenderNode[] spreads = new RenderNode[2];
    private static final int[] spreadBlur = {-1, -1};
    private static final long[] spreadKey = {Long.MIN_VALUE, Long.MIN_VALUE};
    private static final Bitmap[] tiny = new Bitmap[2];
    private static final Paint fadeDown = new Paint();
    private static final Paint fadeUp = new Paint();

    /** top, bottom: the header's and the tab bar's edges in the player; fade: how long the picture takes to melt, across the edge. */
    public static void setBand(boolean on, float top, float bottom, float fade) {
        boolean good = on && fade > 0f && bottom - top > fade * 3f;
        if (good == bandOn && top == bandTop && bottom == bandBottom && fade == bandFade) {
            return;
        }
        bandOn = good;
        bandTop = top;
        bandBottom = bottom;
        bandFade = fade;
        forgetFrames();
        if (good) {
            android.graphics.PorterDuffXfermode keep = new android.graphics.PorterDuffXfermode(android.graphics.PorterDuff.Mode.DST_IN);
            fadeDown.setXfermode(keep);
            fadeUp.setXfermode(keep);
            // eased at both ends: a straight ramp shows where it begins
            int[] out = new int[9];
            int[] in = new int[9];
            for (int i = 0; i < 9; i++) {
                float t = i / 8f;
                int a = Math.round(255 * t * t * (3f - 2f * t));
                in[i] = a << 24;
                out[8 - i] = a << 24;
            }
            float up = top - fade / 2f;
            fadeDown.setShader(new android.graphics.LinearGradient(0, up, 0, up + fade, out, null, Shader.TileMode.CLAMP));
            float low = bottom + fade / 2f;
            fadeUp.setShader(new android.graphics.LinearGradient(0, low - fade, 0, low, in, null, Shader.TileMode.CLAMP));
        }
    }

    public static boolean banded() {
        return bandOn;
    }

    private static void forgetFrames() {
        for (int i = 0; i < 2; i++) {
            nodeFrameKey[i] = Long.MIN_VALUE;
            spreadKey[i] = Long.MIN_VALUE;
        }
    }

    /** Where the sharp picture stands in rect: its edges are the middles of the melting. */
    private static void bandIn(RectF rect) {
        band.set(rect.left, Math.max(rect.top, bandTop - bandFade / 2f), rect.right, Math.min(rect.bottom, bandBottom + bandFade / 2f));
    }

    /** The frame over the whole rect, drawn into w x h: in the band as the sharp one stands there, mirrored past its edges. */
    private static void spread(Canvas into, Bitmap frame, RectF rect, int w, int h) {
        bandIn(rect);
        float k = h / rect.height();
        float top = (band.top - rect.top) * k;
        float bottom = (band.bottom - rect.top) * k;
        float scale = Math.max(band.width() / frame.getWidth(), band.height() / frame.getHeight());
        int sw = Math.round(band.width() / scale);
        int sh = Math.round(band.height() / scale);
        int sx = (frame.getWidth() - sw) / 2;
        int sy = (frame.getHeight() - sh) / 2;
        src.set(sx, sy, sx + sw, sy + sh);
        dst.set(0, top, w, bottom);
        into.drawBitmap(frame, src, dst, paint);
        if (top > 0f) {
            into.save();
            into.scale(1f, -1f, 0f, top);
            into.drawBitmap(frame, src, dst, paint);
            into.restore();
        }
        if (bottom < h) {
            into.save();
            into.scale(1f, -1f, 0f, bottom);
            into.drawBitmap(frame, src, dst, paint);
            into.restore();
        }
    }

    /**
     * The current song's video in the band, instead of the player's own full-height one (its draw keeps only its books:
     * CanvasBackgroundHook). Called first in the frame, under everything else of the plugin's. A swipe draws its two
     * videos itself (swipe). cheap: no blur effects now. Throws when this build of the app has other names.
     */
    static void drawBand(Canvas canvas, Object sheet, View layout, boolean cheap) throws Exception {
        bandCheap = cheap;
        if (!bandOn) {
            slowIn(sheet);
            return;
        }
        float mode = clamp01(getFloat(sheet, "modeProgress"));
        float shown = clamp01(getFloat(sheet, "canvasProgress")) * (1f - mode);
        Object background = getCanvasBg(sheet);
        RectF rect = (RectF) getObj(layout, "backgroundRect");
        if (shown <= 0f || background == null || rect == null || rect.isEmpty()) {
            return;
        }
        names(background, sheet);
        Object slot = ((Object[]) swSlots.get(background))[1];
        float in = arrived(slot);
        if (in <= 0f) {
            return;
        }
        if (in < 1f) {
            layout.postInvalidateOnAnimation();
        }
        shown *= 1f - (1f - in) * (1f - in);
        canvas.save();
        clipTop(canvas, rect, callFloat(layout, "getTopRadius"));
        bandPage(0, slot, canvas, rect, shown, 0f);
        Paint shade = (Paint) swScrim.get(background);
        if (shade.getShader() != null) {
            shade.setAlpha(Math.round(255 * shown));
            canvas.drawRect(rect, shade);
        }
        canvas.restore();
    }

    private static void bandPage(int which, Object slot, Canvas canvas, RectF rect, float alpha, float blur) throws Exception {
        ImageReceiver thumb = (Boolean) swCheckVideo.invoke(slot) ? null : (ImageReceiver) swThumb.get(slot);
        ImageReceiver video = (ImageReceiver) swReceiver.get(slot);
        bandIn(rect);
        boolean layer = alpha < 0.996f;  // its parts lie over each other: they fade as one picture
        if (layer) {
            canvas.saveLayerAlpha(rect, Math.round(255 * Math.max(0f, alpha)));
        }
        if (blur >= 0.5f && Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated()) {
            strip.set(band);
            page(which, slot, canvas, strip, 1f, blur);
        } else {
            picture(canvas, thumb, band.left, band.top, band.width(), band.height(), 1f);
            picture(canvas, video, band.left, band.top, band.width(), band.height(), 1f);
        }
        Bitmap frame = video.getBitmap();
        if (frame == null && thumb != null) {
            frame = thumb.getBitmap();
        }
        if (frame != null && !frame.isRecycled() && frame.getWidth() > 0 && frame.getHeight() > 0) {
            // whole pixels: the solid part and the melting one meet without a seam
            float top = (float) Math.ceil(band.top);
            float topIn = (float) Math.ceil(band.top + bandFade);
            float low = (float) Math.floor(band.bottom);
            float lowIn = (float) Math.floor(band.bottom - bandFade);
            int key = readySpread(which, frame, rect, Math.max(blur, BAND_BLUR_DP * cfgDensity), canvas);
            piece(canvas, which, key, rect, rect.top, top, null);
            piece(canvas, which, key, rect, top, topIn, fadeDown);
            piece(canvas, which, key, rect, lowIn, low, fadeUp);
            piece(canvas, which, key, rect, low, rect.bottom, null);
        }
        if (layer) {
            canvas.restore();
        }
    }

    /** Records the blurred copy if the frame is new. 1: a RenderNode, 0: the tiny picture. */
    private static int readySpread(int which, Bitmap frame, RectF rect, float radius, Canvas canvas) {
        long key = ((long) System.identityHashCode(frame) << 32) ^ frame.getGenerationId();
        if (bandCheap || Build.VERSION.SDK_INT < 31 || !canvas.isHardwareAccelerated()) {
            int w = 24;
            int h = Math.max(1, Math.round(w * rect.height() / rect.width()));
            if (tiny[which] == null || tiny[which].getHeight() != h) {
                tiny[which] = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            }
            paint.setAlpha(255);
            spread(new Canvas(tiny[which]), frame, rect, w, h);
            bandIn(rect);
            return 0;
        }
        RenderNode node = spreads[which];
        if (node == null) {
            node = spreads[which] = new RenderNode("sculptCanvasSpread" + which);
            spreadBlur[which] = -1;
            spreadKey[which] = Long.MIN_VALUE;
        }
        int w = Math.max(1, Math.round(rect.width() / BLUR_DOWNSCALE));
        int h = Math.max(1, Math.round(rect.height() / BLUR_DOWNSCALE));
        int r = Math.max(1, Math.round(radius / BLUR_DOWNSCALE));
        if (spreadBlur[which] != r) {
            spreadBlur[which] = r;
            node.setRenderEffect(RenderEffect.createBlurEffect(r, r, Shader.TileMode.CLAMP));
        }
        if (!node.hasDisplayList() || spreadKey[which] != key || node.getWidth() != w || node.getHeight() != h) {
            node.setPosition(0, 0, w, h);
            RecordingCanvas recording = node.beginRecording();
            try {
                paint.setAlpha(255);
                spread(recording, frame, rect, w, h);
            } finally {
                node.endRecording();
            }
            spreadKey[which] = key;
        }
        bandIn(rect);
        return 1;
    }

    private static void piece(Canvas canvas, int which, int kind, RectF rect, float top, float bottom, Paint mask) {
        if (bottom <= top) {
            return;
        }
        int saved;
        if (mask != null) {
            saved = canvas.saveLayer(rect.left, top, rect.right, bottom, null);
        } else {
            saved = canvas.save();
            canvas.clipRect(rect.left, top, rect.right, bottom);
        }
        if (kind == 0) {
            canvas.drawBitmap(tiny[which], null, rect, paint);
        } else {
            canvas.save();
            canvas.translate(rect.left, rect.top);
            canvas.scale(rect.width() / spreads[which].getWidth(), rect.height() / spreads[which].getHeight());
            canvas.drawRenderNode(spreads[which]);
            canvas.restore();
        }
        if (mask != null) {
            canvas.drawRect(rect.left, top, rect.right, bottom, mask);
        }
        canvas.restoreToCount(saved);
    }

    private static void clipTop(Canvas canvas, RectF rect, float radius) {
        if (radius > 0f) {
            corners.rewind();
            radii[0] = radii[1] = radii[2] = radii[3] = radius;
            corners.addRoundRect(rect, radii, android.graphics.Path.Direction.CW);
            canvas.clipPath(corners);
        } else {
            canvas.clipRect(rect);
        }
    }

    // -- grain over the sharp video (setting canvas_grain): a Canvas video is often 720p or less and looks soft
    // stretched over the screen; fine noise hides that. More of it the more the video is stretched, grains of about
    // half a dp whatever the screen, a new pattern with every new frame of the video: it moves at the video's rate
    // and stands still with a paused video.

    private static final int GRAIN_TILE = 128;
    private static Bitmap grainTile;
    private static BitmapShader grainShader;
    private static final Paint grainPaint = new Paint();
    private static final Matrix grainMatrix = new Matrix();
    private static final java.util.Random grainRandom = new java.util.Random();
    private static long grainFrame = Long.MIN_VALUE;
    private static float grainX;
    private static float grainY;

    /**
     * background: the player's CanvasBackground; rect: where the video is drawn; amount: 0..1, how far the video has
     * come in; density: the screen's pixels per dp. Returns false when there was no frame.
     */
    public static boolean grain(Object background, Canvas canvas, RectF rect, float amount, float density) {
        if (amount <= 0.01f || rect.isEmpty() || background == null) {
            return false;
        }
        Bitmap frame = frame(background);
        if (frame == null || frame.isRecycled() || frame.getWidth() <= 0 || frame.getHeight() <= 0) {
            return false;
        }
        if (grainTile == null) {
            int[] pixels = new int[GRAIN_TILE * GRAIN_TILE];
            java.util.Random random = new java.util.Random(7);
            for (int i = 0; i < pixels.length; i++) {
                // light and dark grains, see-through by how far they are from nothing: they show on a dark video
                // too (OVERLAY over mid grey left the dark Canvas videos nearly untouched)
                double n = random.nextGaussian();
                int a = Math.min(255, (int) Math.round(Math.abs(n) * 90));
                pixels[i] = (a << 24) | (n > 0 ? 0xFFFFFF : 0);
            }
            grainTile = Bitmap.createBitmap(pixels, GRAIN_TILE, GRAIN_TILE, Bitmap.Config.ARGB_8888);
            grainShader = new BitmapShader(grainTile, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT);
            grainPaint.setShader(grainShader);
        }
        long key = ((long) System.identityHashCode(frame) << 32) ^ frame.getGenerationId();
        if (key != grainFrame) {
            grainFrame = key;
            grainX = grainRandom.nextInt(GRAIN_TILE);
            grainY = grainRandom.nextInt(GRAIN_TILE);
        }
        // how many screen pixels one pixel of the video covers
        float tall = bandOn ? bandBottom - bandTop + bandFade : rect.height();
        float stretch = Math.max(rect.width() / frame.getWidth(), tall / frame.getHeight());
        float strength = Math.max(0.07f, Math.min(0.22f, 0.07f + (stretch - 1f) * 0.06f));
        float cell = Math.max(1f, density * 0.5f);
        grainMatrix.setScale(cell, cell);
        grainMatrix.postTranslate(rect.left + grainX * cell, rect.top + grainY * cell);
        grainShader.setLocalMatrix(grainMatrix);
        float alpha = strength * Math.min(1f, amount);
        grainPaint.setAlpha(Math.round(255 * alpha));
        canvas.drawRect(rect, grainPaint);
        return true;
    }

    // -- the video inside the big cover instead of behind the whole player (setting canvas_place)

    private static Field sheetCanvas;
    private static Field sheetProgress;
    private static Field sheetMode;
    private static Field coverRadius;
    private static Field inCoverSlots;
    private static Field inCoverReceiver;
    private static Field inCoverThumb;
    private static java.lang.reflect.Method checkVideo;
    private static java.lang.reflect.Method coverRect;
    private static java.lang.reflect.Method pageOffset;
    private static boolean coverBroken;
    public static String why = "";  // the last answer of inCover, for the log
    private static final RectF square = new RectF();

    // Static configuration and per-frame state for drawFrame / coverSquareMoved.
    private static final HashMap<String, Field> FIELDS = new HashMap<>();
    private static final HashMap<String, Method> METHODS = new HashMap<>();
    private static float cfgBlurRadiusPx = 108f;
    private static float cfgDensity = 3f;
    private static float cfgCoverAlpha = 0.75f;
    private static int cfgBlurMode;
    private static int dockLeft;
    private static int dockTop;
    private static int dockRight;
    private static int dockBottom;
    private static final Paint panelShadePaint = new Paint();
    private static final android.graphics.Path coverClipPath = new android.graphics.Path();
    private static final RectF coverClipRect = new RectF();
    private static final float[] lastCoverSquare = new float[5];
    private static final float[] tmpCoverSquare = new float[5];
    private static boolean hasLastCoverSquare;
    private static Field cfgCanvasField;
    private static boolean cfgCanvasChecked;

    public static void configure(float blurRadiusPx, float density, float coverAlpha, int blurMode) {
        cfgBlurRadiusPx = blurRadiusPx;
        cfgDensity = density;
        cfgCoverAlpha = coverAlpha;
        cfgBlurMode = blurMode;
    }

    public static void setCoverAlpha(float coverAlpha) {
        cfgCoverAlpha = coverAlpha;
    }

    private static final NoCover NO_COVER = new NoCover();
    private static boolean noTiles;  // another client's cover view: the tile stays as solid as a cover

    /** How solid the big cover stands over a Canvas video: `chosen`, and nothing at all for a song without a cover: its
     *  grey tile hid the only picture there is (P-251). An animated cover is a cover too. The view's own `placeholders`
     *  is not enough: with an address to ask on the internet it says there is a cover, and none may ever come. */
    static float solid(Object cover, View layout, float chosen) {
        if (noTiles) {
            return chosen;
        }
        try {
            boolean[] tiles = (boolean[]) getObj(cover, "placeholders");
            String[] motion = (String[]) getObj(cover, "motionPaths");
            int here = getInt(cover, "current");
            int next = getInt(cover, "neighbor");
            float page = next < 0 ? 0f : callFloat(cover, "getPageWidth");
            float gone = page <= 0f ? 0f : clamp01(Math.abs(getFloat(cover, "offset")) / page);
            ImageReceiver[] pictures = (ImageReceiver[]) getObj(cover, "receivers");
            boolean empty = motion[here] == null && (tiles[here] || !pictures[here].hasBitmapImage());
            boolean nextEmpty = next >= 0 && motion[next] == null && (tiles[next] || !pictures[next].hasBitmapImage());
            float share = NO_COVER.at(here, empty, next, nextEmpty, gone, android.os.SystemClock.uptimeMillis());
            if (layout != null && NO_COVER.moves()) {
                layout.postInvalidateOnAnimation();  // the video may stand still: nothing else would draw the rest
            }
            return chosen * (1f - share);
        } catch (Throwable t) {
            noTiles = true;
            why = "no cover: " + t;
            return chosen;
        }
    }

    public static void setDockBox(int left, int top, int right, int bottom) {
        dockLeft = left;
        dockTop = top;
        dockRight = right;
        dockBottom = bottom;
    }

    /**
     * One frame of cover alpha + Canvas grain/blur/panel-shade/cover-blur in a single Java call.
     * flags: 1=videoCut, 2=inCover, 4=grain, 8=cutBlur, 16=wantShadePanel.
     */
    public static boolean drawFrame(Canvas canvas, Object sheet, Object layout, Object cover,
                                    float playerShift, float swipeShown, float swipeFocus, int flags) {
        try {
            boolean videoCut = (flags & 1) != 0;
            boolean inCover = (flags & 2) != 0;
            boolean wantGrain = (flags & 4) != 0;
            boolean cutBlur = (flags & 8) != 0;
            boolean wantShadePanel = (flags & 16) != 0;
            float mode = clamp01(getFloat(sheet, "modeProgress"));
            float canvasProgress = clamp01(getFloat(sheet, "canvasProgress"));
            float canvasAmount = videoCut ? 0f : (swipeShown >= 0f ? swipeShown : canvasProgress);
            float solid = videoCut || inCover || canvasAmount <= 0.01f ? cfgCoverAlpha : solid(cover, (View) layout, cfgCoverAlpha);
            if (mode <= 0f) {
                float targetAlpha = inCover ? 1f : (1f - canvasAmount * (1f - solid));
                View coverView = (View) cover;
                if (Math.abs(coverView.getAlpha() - targetAlpha) > 0.004f) {
                    coverView.setAlpha(targetAlpha);
                }
            }
            if (videoCut || canvasAmount <= 0.01f) {
                hasLastCoverSquare = false;
                return true;
            }
            if (inCover) {
                ((View) cover).invalidate();
                hasLastCoverSquare = false;
                return true;
            }
            float blur;
            if (cfgBlurMode == 2) {
                blur = 1f;
            } else if (callFloat(cover, "getTransitionAlpha") < 0.5f) {
                blur = 1f;
            } else {
                int w = ((View) layout).getWidth();
                blur = w > 0 ? Math.min(1f, Math.abs(playerShift) / (float) w) : 0f;
            }
            Object background = getCanvasBg(sheet);
            RectF rect = (RectF) getObj(layout, "backgroundRect");
            if (background == null || rect == null) {
                hasLastCoverSquare = false;
                return true;
            }
            if (blur < 1f && wantGrain) {
                grain(background, canvas, rect, canvasAmount * swipeFocus * (1f - mode), cfgDensity);
            }
            hasLastCoverSquare = false;
            if (!cutBlur) {
                int scrimColor = 0;
                boolean haveScrim = false;
                if (blur > 0f) {
                    if (swipeShown < 0f) {
                        scrimColor = getColorsBg(sheet);
                        haveScrim = true;
                        blur(background, canvas, rect, blur * canvasProgress * (1f - mode), cfgBlurRadiusPx, scrimColor, 0.35f);
                    }
                    if (wantShadePanel) {
                        float shadeAmt = blur * canvasAmount;
                        if (shadeAmt > 0.01f) {
                            if (!haveScrim) {
                                scrimColor = getColorsBg(sheet);
                                haveScrim = true;
                            }
                            panelShadePaint.setColor(scrimColor);
                            panelShadePaint.setAlpha((int) (255 * 0.78f * Math.min(1f, shadeAmt) * (1f - mode)));
                            canvas.drawRect(dockLeft, dockTop + Frame.plateSink(), dockRight, dockBottom, panelShadePaint);
                        }
                    }
                }
                if (cfgBlurMode == 1 && blur < 1f) {
                    if (computeCoverSquare(cover, lastCoverSquare)) {
                        hasLastCoverSquare = true;
                        coverClipPath.reset();
                        coverClipRect.set(lastCoverSquare[0], lastCoverSquare[1], lastCoverSquare[2], lastCoverSquare[3]);
                        coverClipPath.addRoundRect(coverClipRect, lastCoverSquare[4], lastCoverSquare[4], android.graphics.Path.Direction.CW);
                        canvas.save();
                        canvas.clipPath(coverClipPath);
                        if (!haveScrim) {
                            scrimColor = getColorsBg(sheet);
                        }
                        float there = swipeFocus * canvasProgress * (1f - mode);
                        names(background, sheet);
                        Paint shade = (Paint) swScrim.get(background);
                        boolean shaded = shade.getShader() != null;
                        // the copy lies over the player's shade and the grain: both again, or the square is brighter than the video around it
                        if (blurBehind(background, canvas, rect, there, cfgBlurRadiusPx, scrimColor, shaded ? 0f : 0.35f, solid)) {
                            if (shaded) {
                                shade.setAlpha(Math.round(255 * Math.min(1f, there)));
                                canvas.drawRect(rect, shade);
                            }
                            if (wantGrain) {
                                grain(background, canvas, rect, canvasAmount * swipeFocus * (1f - mode), cfgDensity);
                            }
                        }
                        canvas.restore();
                    }
                }
            }
            return true;
        } catch (Throwable t) {
            why = "drawFrame: " + t;
            hasLastCoverSquare = false;
            return false;
        }
    }

    public static boolean coverSquareMoved(Object cover) {
        try {
            if (!computeCoverSquare(cover, tmpCoverSquare)) {
                return hasLastCoverSquare;
            }
            if (!hasLastCoverSquare) {
                return true;
            }
            for (int i = 0; i < 5; i++) {
                if (tmpCoverSquare[i] != lastCoverSquare[i]) {
                    return true;
                }
            }
            return false;
        } catch (Throwable t) {
            return false;
        }
    }

    private static boolean computeCoverSquare(Object cover, float[] out) throws Exception {
        View cv = (View) cover;
        if (cv.getAlpha() >= 0.995f || callFloat(cover, "getTransitionAlpha") < 0.5f) {
            return false;
        }
        RectF rect = (RectF) callObj(cover, "getCoverRect");
        if (rect == null || rect.width() <= 0f) {
            return false;
        }
        float compact = clamp01(getFloat(cover, "compact"));
        float pause = getFloat(cover, "pauseScale");
        float scale = pause + (1f - pause) * compact;
        float offset = getFloat(cover, "offset");
        float page = callFloat(cover, "getPageWidth");
        if (page > 0f) {
            float swipe = (1f - getFloat(cover, "pager")) * Math.min(1f, Math.abs(offset) / page);
            scale *= 1f - 0.14f * swipe;
        }
        float cx = rect.centerX() + offset + cv.getLeft() + cv.getTranslationX();
        float cy = rect.centerY() + cv.getTop() + cv.getTranslationY();
        float halfW = rect.width() * scale / 2f;
        float halfH = rect.height() * scale / 2f;
        float r = callFloat(cover, "getCoverRadius") * scale;
        out[0] = cx - halfW;
        out[1] = cy - halfH;
        out[2] = cx + halfW;
        out[3] = cy + halfH;
        out[4] = r;
        return true;
    }

    private static Object getCanvasBg(Object sheet) throws Exception {
        if (!cfgCanvasChecked) {
            cfgCanvasChecked = true;
            try {
                cfgCanvasField = field(sheet.getClass(), "canvasBackground");
            } catch (NoSuchFieldException e) {
                cfgCanvasField = field(sheet.getClass(), "spotifyCanvas");
            }
        }
        return cfgCanvasField.get(sheet);
    }

    private static int getColorsBg(Object sheet) throws Exception {
        Object colors = getObj(sheet, "colors");
        return getInt(colors, "background");
    }

    private static float clamp01(float v) {
        return v < 0f ? 0f : (v > 1f ? 1f : v);
    }

    private static Field cachedField(Object owner, String name) throws NoSuchFieldException {
        String key = owner.getClass().getName() + "#" + name;
        Field found = FIELDS.get(key);
        if (found == null) {
            for (Class<?> c = owner.getClass(); c != null && found == null; c = c.getSuperclass()) {
                try {
                    found = c.getDeclaredField(name);
                } catch (NoSuchFieldException ignored) {
                }
            }
            if (found == null) {
                throw new NoSuchFieldException(name);
            }
            found.setAccessible(true);
            FIELDS.put(key, found);
        }
        return found;
    }

    private static Method cachedMethod(Object owner, String name) throws NoSuchMethodException {
        String key = owner.getClass().getName() + "#" + name;
        Method found = METHODS.get(key);
        if (found == null) {
            for (Class<?> c = owner.getClass(); c != null && found == null; c = c.getSuperclass()) {
                try {
                    found = c.getDeclaredMethod(name);
                } catch (NoSuchMethodException ignored) {
                }
            }
            if (found == null) {
                throw new NoSuchMethodException(name);
            }
            found.setAccessible(true);
            METHODS.put(key, found);
        }
        return found;
    }

    private static float getFloat(Object owner, String name) throws Exception {
        return cachedField(owner, name).getFloat(owner);
    }

    private static int getInt(Object owner, String name) throws Exception {
        return cachedField(owner, name).getInt(owner);
    }

    private static Object getObj(Object owner, String name) throws Exception {
        return cachedField(owner, name).get(owner);
    }

    private static float callFloat(Object owner, String name) throws Exception {
        return ((Number) cachedMethod(owner, name).invoke(owner)).floatValue();
    }

    private static Object callObj(Object owner, String name) throws Exception {
        return cachedMethod(owner, name).invoke(owner);
    }

    /**
     * Called after the cover view drew itself: the current song's Canvas video in the cover's square, rounded like
     * it, moved by a swipe like it. Returns true while a video was drawn.
     */
    public static boolean inCover(Object sheet, Object cover, Canvas canvas) {
        if (coverBroken) {
            return false;
        }
        try {
            if (sheetCanvas == null) {
                Class<?> type = sheet.getClass();
                try {
                    sheetCanvas = field(type, "canvasBackground"); // exteraGram 13.2+
                } catch (NoSuchFieldException e) {
                    sheetCanvas = field(type, "spotifyCanvas"); // 13.1 (AyuGram 13.1.1)
                }
                sheetProgress = field(type, "canvasProgress");
                sheetMode = field(type, "modeProgress");
                coverRadius = field(cover.getClass(), "radius");
                coverRect = cover.getClass().getMethod("getCoverRect");
                pageOffset = cover.getClass().getMethod("getPageOffset");
            }
            float shown = Math.max(0f, Math.min(1f, sheetProgress.getFloat(sheet)))
                    * (1f - Math.max(0f, Math.min(1f, sheetMode.getFloat(sheet))));
            if (shown <= 0.01f) {
                why = "no canvas shown";
                return false;
            }
            Object background = sheetCanvas.get(sheet);
            if (background == null) {
                why = "no background";
                return false;
            }
            if (inCoverSlots == null) {
                inCoverSlots = field(background.getClass(), "slots");
            }
            Object[] slots = (Object[]) inCoverSlots.get(background);
            if (slots == null || slots.length < 2 || slots[1] == null) {
                why = "no slot";
                return false;
            }
            Object slot = slots[1];
            if (checkVideo == null) {
                checkVideo = slot.getClass().getDeclaredMethod("checkVideo");
                checkVideo.setAccessible(true);
                inCoverReceiver = field(slot.getClass(), "receiver");
                inCoverThumb = field(slot.getClass(), "thumbReceiver");
            }
            boolean video = (Boolean) checkVideo.invoke(slot);
            ImageReceiver receiver = (ImageReceiver) (video ? inCoverReceiver : inCoverThumb).get(slot);
            if (receiver == null) {
                why = "no receiver, video " + video;
                return false;
            }
            RectF rect = (RectF) coverRect.invoke(cover);
            float offset = (Float) pageOffset.invoke(cover);
            square.set(rect);
            square.offset(offset, 0f);
            receiver.setRoundRadius(Math.round(coverRadius.getFloat(cover)));
            receiver.setImageCoords(square.left, square.top, square.width(), square.height());
            receiver.setAlpha(shown);
            receiver.draw(canvas);
            why = "drew video=" + video + " at " + square;
            return true;
        } catch (Throwable t) {
            why = "broken: " + t;
            coverBroken = true;  // another build of the app: the video stays behind the player as exteraGram has it
            return false;
        }
    }

    // -- the video stands still while the song is paused (setting canvas_pause)

    private static Field poolField;
    private static Field playReceiver;
    private static Field playPath;
    private static boolean playBroken;
    private static int playedOf;  // the background play was last given, and what it was told
    private static boolean played = true;

    /** Before every frame of the background: play, when the answer or the background is another one. */
    static void follow(Object background, boolean playing) {
        if (playing != played || background.hashCode() != playedOf) {
            play(background, playing);
        }
    }

    private static Field guardSlots, guardPath, guardReceiver;
    private static boolean guardBroken;

    /** Before every frame of the background: its videos are looked at for flashes (Flashes). */
    public static void guard(Object background) {
        if (guardBroken || background == null) {
            return;
        }
        try {
            if (guardSlots == null || guardSlots.getDeclaringClass() != background.getClass()) {
                guardSlots = field(background.getClass(), "slots");
                Class<?> slot = guardSlots.getType().getComponentType();
                guardPath = field(slot, "path");
                guardReceiver = field(slot, "receiver");
            }
            for (Object slot : (Object[]) guardSlots.get(background)) {
                if (slot != null) {
                    Flashes.look((String) guardPath.get(slot), (ImageReceiver) guardReceiver.get(slot), played);
                }
            }
        } catch (Throwable e) {
            guardBroken = true;  // another build of the app
            android.util.Log.w("SculptPlayer", "flashes, canvas: " + e);
        }
    }

    /** The videos were told to stand still. */
    public static boolean still() {
        return !played;
    }

    /**
     * Pauses or plays every Canvas video the background holds (the current song's and the ones loaded around it).
     * A paused receiver may not start its video by itself either, so a song loaded during the pause waits too.
     * Returns false on a build of the app without these fields.
     */
    public static boolean play(Object background, boolean playing) {
        if (playBroken || background == null) {
            return false;
        }
        playedOf = background.hashCode();
        played = playing;
        try {
            if (poolField == null) {
                try {
                    poolField = field(background.getClass(), "pool"); // exteraGram 13.2+: every slot, in use or not
                } catch (NoSuchFieldException e) {
                    poolField = field(background.getClass(), "slots");
                }
            }
            Object[] pool = (Object[]) poolField.get(background);
            if (pool == null) {
                return false;
            }
            for (Object slot : pool) {
                if (slot == null) {
                    continue;
                }
                if (playReceiver == null) {
                    playReceiver = field(slot.getClass(), "receiver");
                    playPath = field(slot.getClass(), "path");
                }
                ImageReceiver receiver = (ImageReceiver) playReceiver.get(slot);
                if (receiver == null) {
                    continue;
                }
                boolean go = playing && !Flashes.stopped((String) playPath.get(slot));
                receiver.setAllowStartAnimation(go);
                if (go) {
                    receiver.startAnimation();
                } else {
                    receiver.stopAnimation();
                }
            }
            return true;
        } catch (Throwable t) {
            playBroken = true;  // another build of the app: the video plays on as exteraGram has it
            return false;
        }
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        Field found = type.getDeclaredField(name);
        found.setAccessible(true);
        return found;
    }

    public static String why() {
        return why;
    }

    public static void release() {
        sheetCanvas = null;
        sheetProgress = null;
        sheetMode = null;
        coverRadius = null;
        inCoverSlots = null;
        inCoverReceiver = null;
        inCoverThumb = null;
        checkVideo = null;
        coverRect = null;
        pageOffset = null;
        coverBroken = false;
        poolField = null;
        playReceiver = null;
        playBroken = false;
        swProgress = null;
        swBroken = false;
        hasLastCoverSquare = false;
        cfgCanvasField = null;
        cfgCanvasChecked = false;
        FIELDS.clear();
        METHODS.clear();
        releaseBlur();
    }

    private static void releaseBlur() {
        for (int i = 0; i < nodes.length; i++) {
            if (nodes[i] != null) {
                nodes[i].discardDisplayList();
            }
            nodes[i] = null;
            nodeRadius[i] = -1f;
            nodeFrameKey[i] = Long.MIN_VALUE;
            nodeW[i] = 0;
            nodeH[i] = 0;
        }
        for (int i = 0; i < pages.length; i++) {
            if (pages[i] != null) {
                pages[i].discardDisplayList();
            }
            pages[i] = null;
            pageBlur[i] = -1;
            if (spreads[i] != null) {
                spreads[i].discardDisplayList();
            }
            spreads[i] = null;
            spreadBlur[i] = -1;
            spreadKey[i] = Long.MIN_VALUE;
            tiny[i] = null;
        }
        small = null;
        smallCanvas = null;
        grainTile = null;
        grainShader = null;
        grainPaint.setShader(null);
        grainFrame = Long.MIN_VALUE;
        broken = false;
        slotsField = null;
        receiverField = null;
        thumbField = null;
    }
}
