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
