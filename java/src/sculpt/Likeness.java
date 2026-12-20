// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.MediaMetadataRetriever;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Is a moving picture the song's own cover? Two looks at small copies of both. The drawing: the frame's middle square in
 * blocks, each compared with the cover on its own, so big soft spots alike (clouds, a dark scene) do not count and a title
 * over the picture spoils only its own blocks. The colors: one correlation over the whole, for pictures with little drawing.
 * Called from a background thread only. The limits come from 70 real videos of a phone's cache, each also compared with
 * every other song's cover (P-184).
 */
public final class Likeness {
    private Likeness() {
    }

    static final int W = 32;  // the width a video's frame is compared at
    static final int FRAMES = 4;
    // each the best frame, the second worst one
    static final float DRAWN_BEST = 0.70f, DRAWN_MOST = 0.60f;
    static final float COLOR_BEST = 0.92f, COLOR_MOST = 0.85f;
    static final float PICTURE = 0.68f, PICTURE_COLOR = 0.68f;  // an animated cover; a still one by its colors: COLOR_BEST

    static final int D = 48, BLOCK = 8, ACROSS = D / BLOCK;  // the middle square the drawing is compared at, its blocks
    static final float FLAT = 0.02f;  // a block with less contrast has no drawing
    static final int ENOUGH = 18, BLANK = 8;  // blocks with a drawing: to be sure; under this the frame says nothing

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

    // -- the drawing

    static float[] gray(float[] rgb) {
        float[] out = new float[rgb.length / 3];
        for (int i = 0; i < out.length; i++) {
            out[i] = 0.3f * rgb[3 * i] + 0.59f * rgb[3 * i + 1] + 0.11f * rgb[3 * i + 2];
        }
        return out;
    }

    /** A picture's middle square, gray, side x side. */
    static float[] drawing(int[] argb, int width, int height, int side) {
        int own = Math.min(width, height);
        return gray(shrink(square(argb, width, height), own, own, side, side));
    }

    /** The cover at every size it may have behind the frame's middle square. */
    static float[][] drawings(int[] cover, int width, int height) {
        int side = Math.min(width, height), last = Math.round(2.3f * D);
        int[] own = square(cover, width, height);
        float[][] out = new float[last + 1][];
        for (int s = Math.round(0.8f * D); s <= last; s = Math.max(s + 1, Math.round(s * 1.06f))) {
            out[s] = gray(shrink(own, side, side, s, s));
        }
        return out;
    }

    /** How alike one block of the frame and the cover under it are; x, y: the cover's corner in the frame. */
    private static float block(float[] frame, int bx, int by, double sum, double spread, float[] cover, int side, int x, int y) {
        int cx = bx - x, cy = by - y;
        if (cx < 0 || cy < 0 || cx + BLOCK > side || cy + BLOCK > side) {
            return 0f;
        }
        double sb = 0, bb = 0, ab = 0;
        for (int j = 0; j < BLOCK; j++) {
            int f = (by + j) * D + bx, c = (cy + j) * side + cx;
            for (int i = 0; i < BLOCK; i++) {
                double b = cover[c + i];
                sb += b;
                bb += b * b;
                ab += frame[f + i] * b;
            }
        }
        int n = BLOCK * BLOCK;
        bb -= sb * sb / n;
        return bb / n < FLAT * FLAT / 4 ? 0f : (float) Math.max(0, (ab - sum * sb / n) / Math.sqrt(spread * bb));
    }

    /** The share of the frame's drawing that is the cover's, 0..1; -1 for a blank frame. */
    static float drawn(float[] frame, float[][] covers) {
        int blocks = ACROSS * ACROSS, live = 0;
        double[] sum = new double[blocks], spread = new double[blocks];
        float[] weight = new float[blocks];
        float all = 0f;
        for (int k = 0; k < blocks; k++) {
            double q = 0;
            for (int j = 0; j < BLOCK; j++) {
                for (int i = 0; i < BLOCK; i++) {
                    double a = frame[(k / ACROSS * BLOCK + j) * D + k % ACROSS * BLOCK + i];
                    sum[k] += a;
                    q += a * a;
                }
            }
            spread[k] = Math.max(0, q - sum[k] * sum[k] / (BLOCK * BLOCK));
            double contrast = Math.sqrt(spread[k] / (BLOCK * BLOCK));
            if (contrast >= FLAT) {
                weight[k] = (float) Math.min(contrast, 0.12);
                all += weight[k];
                live++;
            }
        }
        if (live < BLANK) {
            return -1f;
        }
        int loose = D / 5, side = 0, left = 0, top = 0;
        float best = 0f;
        for (int s = 0; s < covers.length; s++) {
            if (covers[s] == null) {
                continue;
            }
            int middle = (D - s) / 2;
            for (int y = middle - loose; y <= middle + loose; y++) {
                for (int x = middle - loose; x <= middle + loose; x++) {
                    float found = 0f;
                    for (int k = 0; k < blocks; k++) {
                        if (weight[k] > 0f) {
                            found += weight[k] * block(frame, k % ACROSS * BLOCK, k / ACROSS * BLOCK, sum[k], spread[k], covers[s], s, x, y);
                        }
                    }
                    if (found > best) {
                        best = found;
                        side = s;
                        left = x;
                        top = y;
                    }
                }
            }
        }
        if (best == 0f) {
            return 0f;
        }
        float found = 0f;  // in motion a block may stand a little off its place
        for (int k = 0; k < blocks; k++) {
            float own = 0f;
            for (int d = 0; weight[k] > 0f && d < 25; d++) {
                own = Math.max(own, block(frame, k % ACROSS * BLOCK, k / ACROSS * BLOCK, sum[k], spread[k], covers[side], side,
                        left + d % 5 - 2, top + d / 5 - 2));
            }
            found += weight[k] * own;
        }
        return found / all * Math.min(1f, live / (float) ENOUGH);
    }

    /** The frames' matches: is the best of them, and nearly every other one, good enough? */
    static boolean most(float[] found, float best, float rest) {
        float[] sorted = found.clone();
        Arrays.sort(sorted);
        return sorted.length >= 2 && sorted[sorted.length - 1] >= best && sorted[sorted.length > 2 ? 1 : 0] >= rest;
    }

    /** What is known of a cover, made once for all the frames compared with it. */
    static final class Cover {
        final int[] argb;
        final int width, height;
        final float[][] drawings;
        private float[][] colors;
        private int tall;

        Cover(int[] argb, int width, int height) {
            this.argb = argb;
            this.width = width;
            this.height = height;
            drawings = drawings(argb, width, height);
        }

        float drawn(int[] frame, int w, int h) {
            return Likeness.drawn(drawing(frame, w, h, D), drawings);
        }

        float colored(int[] frame, int w, int h) {
            int now = Math.round((float) W * h / w);
            if (colors == null || now != tall) {
                tall = now;
                colors = sizes(argb, width, height, tall);
            }
            return inFrame(shrink(frame, w, h, W, tall), tall, colors);
        }
    }

    /** The frames of a video (every one w x h) against a cover: "1 ..." or "0 ...", the matches of the frames that are not
     *  blank, then "/" and their colors where those were looked at. */
    static String judge(List<int[]> frames, int w, int h, Cover cover, boolean canvas) {
        float[] drawn = new float[frames.size()];
        int count = 0;
        int[][] kept = new int[frames.size()][];
        for (int k = 0; k < drawn.length; k++) {
            int[] frame = frames.get(k);
            float f = count > 0 && Arrays.equals(frame, kept[count - 1]) ? drawn[count - 1] : cover.drawn(frame, w, h);
            if (f >= 0f) {
                kept[count] = frame;
                drawn[count++] = f;
            }
        }
        drawn = Arrays.copyOf(drawn, count);
        StringBuilder out = new StringBuilder();
        for (float f : drawn) {
            out.append(String.format(Locale.US, " %.2f", f));
        }
        float best = 0f;
        for (float f : drawn) {
            best = Math.max(best, f);
        }
        if (canvas ? most(drawn, DRAWN_BEST, DRAWN_MOST) : best >= PICTURE) {
            return "1" + out;
        }
        float[] colored = new float[frames.size()];
        out.append(" /");
        best = 0f;
        for (int k = 0; k < colored.length; k++) {
            colored[k] = k > 0 && Arrays.equals(frames.get(k), frames.get(k - 1)) ? colored[k - 1] : cover.colored(frames.get(k), w, h);
            best = Math.max(best, colored[k]);
            out.append(String.format(Locale.US, " %.2f", colored[k]));
        }
        return (canvas ? most(colored, COLOR_BEST, COLOR_MOST) : best >= (colored.length > 1 ? PICTURE_COLOR : COLOR_BEST)) ? "1" + out : "0" + out;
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

    /** "1 ..." when the video is this cover in motion, "0 ..." when not (see judge), "" when the video cannot be read.
     *  canvas: the tall Spotify video, the cover looked for in its middle; else an animated cover. */
    public static String video(String path, Bitmap cover, boolean canvas) {
        MediaMetadataRetriever retriever = new MediaMetadataRetriever();
        try {
            retriever.setDataSource(path);
            String length = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
            long us = length == null ? 0 : Long.parseLong(length) * 1000;
            Cover own = new Cover(pixels(cover), cover.getWidth(), cover.getHeight());
            List<int[]> frames = new ArrayList<>();
            int w = 0, h = 0;
            boolean moved = false;
            for (int k = 0; k < FRAMES; k++) {
                // whole frames of the video's own (50-100 ms each); any other is decoded from the one before it, up to 3 s.
                // With only one such frame in it, the last look is inside the video: when the first one is the cover's, or blank
                boolean inside = k == FRAMES - 1 && !moved && frames.size() == k;
                if (inside) {
                    float first = own.drawn(frames.get(0), w, h);
                    inside = first < 0f || canvas && first >= DRAWN_MOST - 0.15f;
                }
                Bitmap frame = retriever.getScaledFrameAtTime((long) (us * (inside ? 0.6f : k + 0.1f) / (inside ? 1 : FRAMES)),
                        inside ? MediaMetadataRetriever.OPTION_CLOSEST : MediaMetadataRetriever.OPTION_CLOSEST_SYNC, 180, 320);
                if (frame == null) {
                    continue;
                }
                int[] argb = pixels(frame);
                if (frames.isEmpty()) {
                    w = frame.getWidth();
                    h = frame.getHeight();
                }
                if (argb.length == w * h) {
                    moved = moved || !frames.isEmpty() && !Arrays.equals(argb, frames.get(0));
                    frames.add(argb);
                }
                frame.recycle();
            }
            return frames.isEmpty() ? "" : judge(frames, w, h, own, canvas);
        } catch (Throwable t) {
            return "";
        } finally {
            try {
                retriever.release();
            } catch (Throwable ignored) {
            }
        }
    }

    /** The same for two pictures. */
    public static String picture(Bitmap a, Bitmap b) {
        int side = Math.min(a.getWidth(), a.getHeight());
        return judge(Collections.singletonList(square(pixels(a), a.getWidth(), a.getHeight())), side, side,
                new Cover(pixels(b), b.getWidth(), b.getHeight()), false);
    }
}
