// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.os.SystemClock;
import android.util.Log;

import org.telegram.messenger.ImageReceiver;

import java.util.HashMap;
import java.util.HashSet;

/**
 * Photosensitive epilepsy: a Canvas video or a live cover that flashes stops on a frame (P-234). Every new frame is made
 * tiny and counted (Flicker); the video stops on the third flash and stays so until the client ends. Every receiver is
 * followed by itself: which one holds the current song differs between the clients. UI thread.
 */
public final class Flashes {
    private static final HashMap<ImageReceiver, Flashes> followed = new HashMap<>();
    private static final HashSet<String> stopped = new HashSet<>();  // files
    private static boolean on = true, broken;
    private static Runnable told;

    private static Bitmap small;
    private static Canvas smallCanvas;
    private static final Rect all = new Rect(0, 0, Flicker.W, Flicker.H);
    private static final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private static final int[] pixels = new int[Flicker.W * Flicker.H];

    private final Flicker flicker = new Flicker();
    private String path;
    private boolean held;
    private long seen;  // the frame that was looked at

    private Flashes() {
    }

    /** onStop: a video was stopped for the first time (UI thread), or null. */
    public static void set(boolean guard, Runnable onStop) {
        told = onStop;
        on = guard;  // the next frame lets the stopped ones go on, or looks at them again
    }

    /** The player closed: its views are let go. */
    public static void release() {
        followed.clear();
    }

    public static void uninstall() {
        told = null;
        release();
    }

    /** Whether this video may not move. */
    static boolean stopped(String path) {
        return on && path != null && stopped.contains(path);
    }

    /** Before a frame of the player, for each of its videos. plays: it would move now if it did not flash. */
    static void look(String file, ImageReceiver receiver, boolean plays) {
        if (broken || receiver == null) {
            return;
        }
        Flashes one = followed.get(receiver);
        if (one == null) {
            if (file == null || !on) {
                return;
            }
            followed.put(receiver, one = new Flashes());
        }
        try {
            one.next(on ? file : null, receiver, plays);
        } catch (Throwable e) {
            broken = true;  // another build of the app
            Log.w("SculptPlayer", "flashes: " + e);
        }
    }

    private void next(String file, ImageReceiver receiver, boolean plays) {
        if (file == null ? path != null : !file.equals(path)) {
            path = file;
            flicker.reset();
            if (held) {  // another video came to the receiver, or the guard was switched off
                held = false;
                receiver.setAllowStartAnimation(true);
                if (plays) {
                    receiver.startAnimation();
                }
            }
        }
        Bitmap frame = file == null ? null : receiver.getBitmap();
        if (frame == null || frame.isRecycled()) {
            return;
        }
        if (stopped.contains(file)) {
            hold(receiver);
            return;
        }
        long key = ((long) System.identityHashCode(frame) << 32) ^ frame.getGenerationId();
        if (key == seen) {
            return;
        }
        seen = key;
        if (small == null) {
            small = Bitmap.createBitmap(Flicker.W, Flicker.H, Bitmap.Config.ARGB_8888);
            smallCanvas = new Canvas(small);
        }
        smallCanvas.drawBitmap(frame, null, all, paint);
        small.getPixels(pixels, 0, Flicker.W, 0, 0, Flicker.W, Flicker.H);
        if (flicker.add(SystemClock.uptimeMillis(), pixels)) {
            stopped.add(file);
            hold(receiver);
            Log.i("SculptPlayer", "flashes: a video is stopped");
            if (told != null) {
                told.run();
            }
        }
    }

    private void hold(ImageReceiver receiver) {
        if (!held || receiver.isAnimationRunning()) {
            held = true;
            receiver.setAllowStartAnimation(false);
            receiver.stopAnimation();
        }
    }
}
