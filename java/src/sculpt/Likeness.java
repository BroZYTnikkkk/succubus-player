// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.MediaMetadataRetriever;

import java.util.Arrays;
import java.util.Locale;

/**
 * Is a moving picture the song's own cover? Small copies of both are compared by color correlation (one mean per
 * channel, one common spread), so brightness and compression do not matter. Called from a background thread only.
 * The limits come from 70 real videos of a phone's cache (2026-12-18): the same cover 0.77-0.98 as a Canvas and
 * 0.80-0.98 as an animated cover, another picture under 0.65 and under 0.33.
 */
public final class Likeness {
    private Likeness() {
    }

    static final int W = 32;  // the width a video's frame is compared at
    static final int FRAMES = 4;
    static final float CANVAS_BEST = 0.76f, CANVAS_MOST = 0.66f;  // the best frame; the second worst one
    static final float PICTURE = 0.60f;

    /** The picture's pixels averaged down (or stretched up) to w x h, as r, g, b floats. */
    static float[] shrink(int[] argb, int width, int height, int w, int h) {
        float[] out = new float[w * h * 3];
        for (int y = 0; y < h; y++) {
            int y0 = y * height / h, y1 = Math.max(y0 + 1, (y + 1) * height / h);
            for (int x = 0; x < w; x++) {
                int x0 = x * width / w, x1 = Math.max(x0 + 1, (x + 1) * width / w);
                long r = 0, g = 0, b = 0;
                for (int j = y0; j < y1; j++) {
                    for (int i = x0; i < x1; i++) {
                        int c = argb[j * width + i];
                        r += c >> 16 & 255;
                        g += c >> 8 & 255;
                        b += c & 255;
                    }
                }
                float n = 255f * (y1 - y0) * (x1 - x0);
                int at = (y * w + x) * 3;
                out[at] = r / n;
                out[at + 1] = g / n;
                out[at + 2] = b / n;
            }
        }
        return out;
    }

    /** The middle square of a picture. */
    static int[] square(int[] argb, int width, int height) {
        int side = Math.min(width, height), left = (width - side) / 2, top = (height - side) / 2;
        int[] out = new int[side * side];
        for (int y = 0; y < side; y++) {
            System.arraycopy(argb, (top + y) * width + left, out, y * side, side);
        }
        return out;
    }

    /** How alike the frame (w x h) and the cover (side x side) laid at x, y are where they overlap, -1..1. */
    static float alike(float[] frame, int w, int h, float[] cover, int side, int x, int y) {
        int x0 = Math.max(0, x), y0 = Math.max(0, y), x1 = Math.min(w, x + side), y1 = Math.min(h, y + side);
        int n = (x1 - x0) * (y1 - y0);
        if (x1 <= x0 || y1 <= y0) {
            return 0f;
        }
        double ab = 0, aa = 0, bb = 0;
        for (int c = 0; c < 3; c++) {
            double sa = 0, sb = 0;
            for (int j = y0; j < y1; j++) {
                int fa = (j * w + x0) * 3 + c, ca = ((j - y) * side + x0 - x) * 3 + c;
                for (int i = x0; i < x1; i++, fa += 3, ca += 3) {
                    double a = frame[fa], b = cover[ca];
                    sa += a;
                    sb += b;
                    ab += a * b;
                    aa += a * a;
                    bb += b * b;
                }
            }
            ab -= sa * sb / n;
            aa -= sa * sa / n;
            bb -= sb * sb / n;
        }
        // a plain field of one color matches anything
        return aa / (3 * n) < 1e-4 || bb / (3 * n) < 1e-4 ? 0f : (float) (ab / Math.sqrt(aa * bb));
    }

    /** The covers of every size a Canvas frame may hold, made once for its four frames. */
    static float[][] sizes(int[] cover, int width, int height, int h) {
        int[] own = square(cover, width, height);
        int side = Math.min(width, height), first = Math.round(0.9f * W), last = Math.round((h > W ? 1.12f : 1.4f) * Math.max(W, h));
        float[][] out = new float[last + 1][];
        for (int s = first; s <= last; s += Math.max(1, s / 24)) {
            out[s] = shrink(own, side, side, s, s);
        }
        return out;
    }

    /** The best match of a cover laid over the frame's middle: only there does a square cut from the video show it. */
    static float inFrame(float[] frame, int h, float[][] covers) {
        float best = 0f;
        int loose = Math.round(W * 0.2f);
        for (int s = 0; s < covers.length; s++) {
            if (covers[s] == null) {
                continue;
            }
            int cx = (W - s) / 2, cy = (h - s) / 2;
            for (int y = cy - loose; y <= cy + loose; y++) {
                for (int x = cx - loose; x <= cx + loose; x++) {
                    best = Math.max(best, alike(frame, W, h, covers[s], s, x, y));
                }
            }
        }
        return best;
    }

    /** The frames' matches, the worst first: the same cover in motion? */
    static boolean canvasSame(float[] found) {
        float[] sorted = found.clone();
        Arrays.sort(sorted);
        return sorted.length >= 3 && sorted[sorted.length - 1] >= CANVAS_BEST && sorted[1] >= CANVAS_MOST;
    }

    // -- on the phone

    private static int[] pixels(Bitmap bitmap) {
        Bitmap soft = bitmap.getConfig() == Bitmap.Config.HARDWARE ? bitmap.copy(Bitmap.Config.ARGB_8888, false) : bitmap;
        int[] out = new int[soft.getWidth() * soft.getHeight()];
        soft.getPixels(out, 0, soft.getWidth(), 0, 0, soft.getWidth(), soft.getHeight());
        return out;
    }

    /** A picture file brought down to a size cheap to compare; null when it cannot be read. */
    public static Bitmap read(String path) {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(path, options);
        int side = Math.min(options.outWidth, options.outHeight);
        if (side <= 0) {
            return null;
        }
        options.inJustDecodeBounds = false;
        options.inSampleSize = Math.max(1, Integer.highestOneBit(Math.max(1, side / 160)));
        return BitmapFactory.decodeFile(path, options);
    }

    /** "1 0.96 0.91 ..." when the video is this cover in motion, "0 ..." when not, "" when the video cannot be read.
     *  canvas: the tall Spotify video, the cover looked for in its middle; else an animated cover, maybe a closer crop of it. */
    public static String video(String path, Bitmap cover, boolean canvas) {
        MediaMetadataRetriever retriever = new MediaMetadataRetriever();
        try {
            retriever.setDataSource(path);
            String length = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
            long us = length == null ? 0 : Long.parseLong(length) * 1000;
            int[] own = pixels(cover);
            float[][] covers = null;
            int tall = 0;
            float[] found = new float[FRAMES];
            int count = 0;
            for (int k = 0; k < FRAMES; k++) {
                // whole frames of the video's own (50-100 ms each); any other is decoded from the one before it, up to 3 s
                // with only one such frame in it, the last look is a little into the video
                boolean still = canvas && k == FRAMES - 1 && count == k && found[0] >= CANVAS_MOST - 0.1f && found[0] == found[k - 1];
                Bitmap frame = retriever.getScaledFrameAtTime((long) (us * (still ? 0.7f : k + 0.1f) / FRAMES),
                        still ? MediaMetadataRetriever.OPTION_CLOSEST : MediaMetadataRetriever.OPTION_CLOSEST_SYNC, 180, 320);
                if (frame == null) {
                    continue;
                }
                int w = frame.getWidth(), h = frame.getHeight();
                if (covers == null) {
                    tall = Math.round((float) W * h / w);
                    covers = sizes(own, cover.getWidth(), cover.getHeight(), tall);
                }
                found[count++] = inFrame(shrink(pixels(frame), w, h, W, tall), tall, covers);
                frame.recycle();
            }
            if (count == 0) {
                return "";
            }
            found = Arrays.copyOf(found, count);
            float best = 0f;
            StringBuilder out = new StringBuilder();
            for (float f : found) {
                best = Math.max(best, f);
                out.append(String.format(Locale.US, " %.2f", f));
            }
            return (canvas ? canvasSame(found) : best >= PICTURE) ? "1" + out : "0" + out;
        } catch (Throwable t) {
            return "";
        } finally {
            try {
                retriever.release();
            } catch (Throwable ignored) {
            }
        }
    }

    static float[] middle(int[] argb, int width, int height) {
        int side = Math.min(width, height);
        return shrink(square(argb, width, height), side, side, W, W);
    }

    /** The same for two pictures. */
    public static String picture(Bitmap a, Bitmap b) {
        float f = inFrame(middle(pixels(a), a.getWidth(), a.getHeight()), W, sizes(pixels(b), b.getWidth(), b.getHeight(), W));
        return (f >= PICTURE ? "1" : "0") + String.format(Locale.US, " %.2f", f);
    }
}
