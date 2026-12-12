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

import org.telegram.messenger.ImageReceiver;

import java.lang.reflect.Field;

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

    // one node per place: the whole player under a tab, and the cover's square. A node recorded twice in one frame
    // would draw its last recording at both places.
    private static final RenderNode[] nodes = new RenderNode[2];
    private static final float[] nodeRadius = {-1f, -1f};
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

    /** The same, for the blur in the big cover's square (its own node, drawn in the same frame as blur). */
    public static boolean blurCover(Object background, Canvas canvas, RectF rect, float amount, float radius,
                                    int scrimColor, float dim) {
        return draw(1, background, canvas, rect, amount, radius, scrimColor, dim);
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
            node.setPosition(0, 0, Math.round(w), Math.round(h));
            if (nodeRadius[which] != radius) {
                nodeRadius[which] = radius;
                node.setRenderEffect(RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.CLAMP));
            }
            RecordingCanvas recording = node.beginRecording();
            dst.set(0, 0, w, h);
            recording.drawBitmap(frame, src, dst, paint);
            node.endRecording();
            node.setAlpha(Math.min(1f, amount));
            canvas.translate(rect.left, rect.top);
            canvas.drawRenderNode(node);
            canvas.translate(-rect.left, -rect.top);
        } else {
            int tw = 36;
            int th = Math.max(1, Math.round(tw * h / w));
            if (small == null || small.getWidth() != tw || small.getHeight() != th) {
                small = Bitmap.createBitmap(tw, th, Bitmap.Config.ARGB_8888);
                smallCanvas = new Canvas(small);
            }
            dst.set(0, 0, tw, th);
            paint.setAlpha(255);
            smallCanvas.drawBitmap(frame, src, dst, paint);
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
            if (swProgress == null) {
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
            if (radius > 0f) {
                corners.rewind();
                radii[0] = radii[1] = radii[2] = radii[3] = radius;
                corners.addRoundRect(rect, radii, android.graphics.Path.Direction.CW);
                canvas.clipPath(corners);
            } else {
                canvas.clipRect(rect);
            }
            if (leftAlpha > 0f && rightAlpha < 1f) {
                page(0, left, canvas, rect, leftAlpha * mode, blur);
            }
            if (rightAlpha > 0f) {
                page(1, right, canvas, rect, rightAlpha * mode, blur);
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

    /** 0..1: nothing with a cover in its place, the most halfway between two songs. */
    public static float focusLost(float away) {
        return (float) Math.sin(Math.PI * Math.max(0f, Math.min(1f, away)));
    }

    private static float arrived(Object slot) throws Exception {
        if (slot == null || !(Boolean) swHasFrame.invoke(slot)) {
            return 0f;
        }
        long since = android.os.SystemClock.elapsedRealtime() - swShownAt.getLong(slot);
        return Math.max(0.01f, Math.min(1f, since / 300f));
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
        float stretch = Math.max(rect.width() / frame.getWidth(), rect.height() / frame.getHeight());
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
    private static java.lang.reflect.Method checkVideo;
    private static java.lang.reflect.Method coverRect;
    private static java.lang.reflect.Method pageOffset;
    private static boolean coverBroken;
    public static String why = "";  // the last answer of inCover, for the log
    private static final RectF square = new RectF();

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
            Field slotsOf = background.getClass().getDeclaredField("slots");
            slotsOf.setAccessible(true);
            Object[] slots = (Object[]) slotsOf.get(background);
            if (slots == null || slots.length < 2 || slots[1] == null) {
                why = "no slot";
                return false;
            }
            Object slot = slots[1];
            if (checkVideo == null) {
                checkVideo = slot.getClass().getDeclaredMethod("checkVideo");
                checkVideo.setAccessible(true);
            }
            boolean video = (Boolean) checkVideo.invoke(slot);
            Field which = slot.getClass().getDeclaredField(video ? "receiver" : "thumbReceiver");
            which.setAccessible(true);
            ImageReceiver receiver = (ImageReceiver) which.get(slot);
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
    private static boolean playBroken;

    /**
     * Pauses or plays every Canvas video the background holds (the current song's and the ones loaded around it).
     * A paused receiver may not start its video by itself either, so a song loaded during the pause waits too.
     * Returns false on a build of the app without these fields.
     */
    public static boolean play(Object background, boolean playing) {
        if (playBroken || background == null) {
            return false;
        }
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
                }
                ImageReceiver receiver = (ImageReceiver) playReceiver.get(slot);
                if (receiver == null) {
                    continue;
                }
                receiver.setAllowStartAnimation(playing);
                if (playing) {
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
        checkVideo = null;
        coverRect = null;
        pageOffset = null;
        coverBroken = false;
        poolField = null;
        playReceiver = null;
        playBroken = false;
        swProgress = null;
        swBroken = false;
        releaseBlur();
    }

    private static void releaseBlur() {
        for (int i = 0; i < nodes.length; i++) {
            if (nodes[i] != null) {
                nodes[i].discardDisplayList();
            }
            nodes[i] = null;
            nodeRadius[i] = -1f;
        }
        for (int i = 0; i < pages.length; i++) {
            if (pages[i] != null) {
                pages[i].discardDisplayList();
            }
            pages[i] = null;
            pageBlur[i] = -1;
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
