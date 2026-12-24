// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ComposeShader;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;
import android.view.View;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.HashMap;

/**
 * The visualizer's bars, moved out of Python: their heights follow the bands, cover palette and shader are computed
 * here, and they are laid out and painted in one call per frame. Python only pushes settings, layout bounds, and
 * color changes when they actually change.
 *
 * Static state only: Python cannot hold objects of this DEX across a reinstall. There is one player at a time.
 */
public final class Bars {

    private static final int LAYERS = 3;
    private static final int PARAMS = 7;  // shift, rise, fall, gain, depth, speed, phase
    private static final int BANDS = 24;
    private static final int QUEUE_CAP = 128;  // ring buffer matching Spectrum.queue
    private static final int QUEUE_MASK = QUEUE_CAP - 1;
    private static final float MARGIN_DP = 24f;
    private static final float LYRICS_SHIFT_DP = 62f;
    private static final float[] VIS_WIDTHS = {0.62f, 0.55f};
    private static final float VIS_CORNER = 0.3f;

    private static final int VIS_SAMPLE = 48;
    private static final int VIS_HUE_BINS = 36;
    private static final int VIS_FAR_BINS = 4;
    private static final float VIS_MIN_CHROMA = 0.09f;
    private static final float VIS_MIN_HUE = 0.07f;
    private static final float VIS_DARKER = 0.22f;
    private static final float VIS_MIN_SHARE = 0.03f;
    private static final float VIS_PALE_LIGHT = 0.88f;
    private static final int VIS_GRAY = 0xFF808080;
    private static final long COVER_CHECK_MS = 250L;

    private static float[][] values = new float[LAYERS][0];
    private static double lastTime;

    // what build() laid out, one batch per layer drawn, the back layer first
    private static final float[][] body = new float[LAYERS][0];
    private static final float[][] tips = new float[LAYERS][0];
    private static final float[][] corners = new float[LAYERS][0];
    private static final int[] bodyCount = new int[LAYERS];
    private static final int[] tipCount = new int[LAYERS];
    private static final int[] cornerCount = new int[LAYERS];
    private static final int[] batchColor = new int[LAYERS];
    private static final boolean[] batchColored = new boolean[LAYERS];
    private static final float[] batchWidth = new float[LAYERS];
    private static int batches;
    private static boolean square;
    private static float tipWidth;
    private static float cornerWidth;
    private static int alpha;
    private static boolean solidAccent;
    private static boolean moving;
    private static float centerX;
    private static float centerY;
    private static float coverRadius;  // px, the big cover's corners as drawn
    private static boolean strip;  // the low strip of the lyrics: no cover over the bars there
    private static final Path HOLE = new Path();
    private static final RectF HOLE_RECT = new RectF();

    // frame(): what the player's views say, read here by reflection with the lookups kept
    public static final int LYRICS = 1;  // the lyrics are opening or open: Python draws their backdrop
    public static final int VIDEO = 2;  // a Spotify Canvas video stands where the cover was: nothing over it
    public static final int BUILD = 4;  // Python needs to push config (e.g. cold start / hot reload)
    public static final int PALETTE = 16;  // a new cover palette was extracted (Python syncs visualizer.parts)
    public static final int OFFSET_CHECKED = 32;  // frame() read cover.getPageOffset() this frame
    public static final int OFFSET_NONZERO = 64;  // cover.getPageOffset() != 0 (peeks needs to draw)

    // the bars over a Spotify Canvas video too (setting vis_over_canvas); off: none while the video plays
    private static boolean overVideo = true;

    public static void frameMs(long ms) {
        barsFrameMs = Math.max(0L, ms);
    }

    public static void overVideo(boolean on) {
        overVideo = on;
    }

    // the shortest time between two frames of the bars, vsync to vsync (Pace): 10 = 60 fps on 60 and 120 Hz, 30 =
    // 30 fps, 0 = every vsync. The graphics level sets it (graphics.py)
    private static volatile long barsFrameMs = 10;
    private static final Pace PACE = new Pace();
    private static final HashMap<String, Field> FIELDS = new HashMap<>();
    private static final HashMap<String, Method> METHODS = new HashMap<>();
    private static Method paused;
    private static Object media;
    private static long builtAt;  // the frame they were laid out in (Pace.frame)
    private static float builtLeft = -1f;
    private static float builtSize = -1f;
    private static float builtTop = -1f;
    private static float builtMode = -1f;
    private static float builtScale = -1f;
    private static float lastMode;

    // configuration pushed from Python on change
    private static boolean configured;
    private static boolean cfgShowTop = true;
    private static boolean cfgShowBottom = true;
    private static int cfgCount = 48;
    private static int cfgColorMode;
    private static float cfgHeightDp = 64f;
    private static int cfgStyle;
    private static float cfgCoverRadiusDp = 8f;
    private static boolean cfgStripOnTop;
    private static float cfgDensity = 3f;
    private static float cfgBarRadiusPx = 9f;
    private static float[] cfgLayerParams = new float[LAYERS * PARAMS];
    private static boolean needBuild = true;

    // layout bounds pushed from Python when Player.geometry changes
    private static boolean cfgLandscape;
    private static float cfgPanelTop;
    private static float cfgStripH;
    private static float cfgBarsTop = -1f;
    private static float cfgBarsBottom = -1f;
    private static float cfgStripShiftDp = LYRICS_SHIFT_DP;  // the design's: how far under the title's top the strip stands
    private static float cfgPageTop;  // pageTop
    private static volatile float cfgStripTopPx;  // optional explicit Y anchor for top-edge lyrics visualizer strip

    /** Sets explicit top Y anchor (px) for the top-edge lyrics visualizer strip (0 = client headerBottom + 4dp). */
    public static void setStripTopOffset(float px) {
        float next = Math.max(0f, px);
        if (Math.abs(cfgStripTopPx - next) > 0.5f) {
            cfgStripTopPx = next;
            needBuild = true;
        }
    }

    private static volatile boolean cfgStripOff;   // no strip while the lyrics are open
    private static volatile float cfgStripBasePx;  // explicit base line (px) of the strip at the bottom, 0 = over the title
    private static volatile float cfgStripEndPx;   // and how much room (px) it leaves free at its right end

    /** Settings -> Lyrics: the bars are gone while the lyrics are open. */
    public static void stripOff(boolean off) {
        if (cfgStripOff != off) {
            cfgStripOff = off;
            needBuild = true;
        }
    }

    /** Sets an explicit base line (px) for the strip at the bottom of the lyrics (0 = over the title). */
    public static void setStripBase(float px, float endRoom) {
        float next = Math.max(0f, px);
        if (Math.abs(cfgStripBasePx - next) > 0.5f || Math.abs(cfgStripEndPx - endRoom) > 0.5f) {
            cfgStripBasePx = next;
            cfgStripEndPx = Math.max(0f, endRoom);
            needBuild = true;
        }
    }

    // player colors pushed from Python on change
    private static boolean hasColors;
    private static int accentColor = 0xFFFFFFFF;
    private static int glow0Color = 0xFF808080;

    // cover palette & shader cache
    private static long coverCheckedMs;
    private static int coverId;
    private static int coverGen;
    private static int[] palette;
    private static int[] vivid;
    private static boolean shaderDirty = true;
    private static int shaderLeft, shaderSize, shaderTop, shaderAbove, shaderBelow, shaderMode;
    private static int shaderC0, shaderC1, shaderC2;
    private static Shader cachedShader;
    private static final int[] PIXELS_BUF = new int[VIS_SAMPLE * VIS_SAMPLE];

    // RhythmTap spectrum state (mirrors Spectrum.poll in visualizer.py)
    private static Method tapCurrent;
    private static Field tapAnalyzerField, tapPosUsField, tapPosAtNsField;
    private static Field analyzerFrameField, analyzerTimeField, analyzerBandField;
    private static boolean tapBroken;
    private static int tapErrors;
    private static final long[] qTime = new long[QUEUE_CAP];
    private static final float[][] qBands = new float[QUEUE_CAP][BANDS];
    private static int qHead, qTail, qCount;
    private static long lastFrame = -1L;
    private static int tapId;
    private static long freshAtMs;
    private static final float[] peaks = new float[BANDS];
    private static final float[] currentBands = new float[BANDS];
    private static final float[] zeroBands = new float[BANDS];

    static {
        Arrays.fill(peaks, 0.05f);
    }

    private Bars() {
    }

    /** Pushes visualizer settings from Python when config or power saving changes. */
    public static void configure(boolean showTop, boolean showBottom, int count, int colorMode, float heightDp,
                                 int style, float coverRadiusDp, boolean stripOnTop, boolean overVid,
                                 float density, float barRadiusPx, float[] params) {
        cfgShowTop = showTop;
        cfgShowBottom = showBottom;
        cfgCount = Math.max(1, count);
        cfgColorMode = colorMode;
        cfgHeightDp = heightDp;
        cfgStyle = style;
        cfgCoverRadiusDp = coverRadiusDp;
        cfgStripOnTop = stripOnTop;
        overVideo = overVid;
        cfgDensity = density > 0f ? density : 1f;
        cfgBarRadiusPx = barRadiusPx;
        if (params != null && params.length >= LAYERS * PARAMS) {
            System.arraycopy(params, 0, cfgLayerParams, 0, LAYERS * PARAMS);
        }
        configured = true;
        shaderDirty = true;
        needBuild = true;
    }

    /** Pushes landscape / strip layout bounds from Python when Player.geometry changes. */
    public static void setLayout(boolean landscape, float panelTop, float stripH, float barsTop, float barsBottom) {
        if (cfgLandscape == landscape && cfgPanelTop == panelTop && cfgStripH == stripH
                && cfgBarsTop == barsTop && cfgBarsBottom == barsBottom) {
            return;
        }
        cfgLandscape = landscape;
        cfgPanelTop = panelTop;
        cfgStripH = stripH;
        cfgBarsTop = barsTop;
        cfgBarsBottom = barsBottom;
        needBuild = true;
    }

    /** The design's place for the lyrics' strip: this far under the title's top (Python's style.strip_shift). */
    public static void stripShift(float dp) {
        if (cfgStripShiftDp != dp) {
            cfgStripShiftDp = dp;
            needBuild = true;
        }
    }

    /** Where the first block under the cover begins, px: the bars there end over it. 0: at the title. */
    public static void pageTop(float px) {
        if (cfgPageTop != px) {
            cfgPageTop = px;
            needBuild = true;
        }
    }

    /** Pushes player colors as primitives when apply_colors runs; avoids rebuilding shader when cover palette holds. */
    public static void setColors(int accent, int glow0) {
        if (hasColors && accentColor == accent && glow0Color == glow0) {
            return;
        }
        hasColors = true;
        boolean accentChanged = accentColor != accent;
        boolean glowChanged = glow0Color != glow0;
        Tint.to("bars accent", accentColor, accent, color -> {
            accentColor = color;
            shaderDirty |= cfgColorMode == 2;
        });
        Tint.to("bars glow", glow0Color, glow0, color -> {
            glow0Color = color;
            shaderDirty |= palette == null;
        });
        if ((cfgColorMode == 2 && accentChanged) || (palette == null && glowChanged)) {
            shaderDirty = true;
        }
    }

    /** The current three vivid layer colors (front, middle, back), or null if none extracted yet. */
    public static int[] parts() {
        return vivid != null ? vivid.clone() : null;
    }

    /** Marks the layout/shader dirty so the next frame rebuilds. */
    public static void invalidate() {
        needBuild = true;
        shaderDirty = true;
    }

    private static float chroma(float l, float s) {
        return s * (1f - Math.abs(2f * l - 1f));
    }

    private static void rgbToHls(float r, float g, float b, float[] out) {
        float maxc = Math.max(r, Math.max(g, b));
        float minc = Math.min(r, Math.min(g, b));
        float sumc = maxc + minc;
        float l = sumc * 0.5f;
        if (minc == maxc) {
            out[0] = 0f;
            out[1] = l;
            out[2] = 0f;
            return;
        }
        float span = maxc - minc;
        float s = l <= 0.5f ? span / sumc : span / (2f - maxc - minc);
        float rc = (maxc - r) / span;
        float gc = (maxc - g) / span;
        float bc = (maxc - b) / span;
        float h;
        if (r == maxc) {
            h = bc - gc;
        } else if (g == maxc) {
            h = 2f + rc - bc;
        } else {
            h = 4f + gc - rc;
        }
        h = (h / 6f) % 1f;
        if (h < 0f) {
            h += 1f;
        }
        out[0] = h;
        out[1] = l;
        out[2] = s;
    }

    private static float hlsValue(float n1, float n2, float hue) {
        hue = hue % 1f;
        if (hue < 0f) {
            hue += 1f;
        }
        if (hue < 1f / 6f) {
            return n1 + (n2 - n1) * hue * 6f;
        }
        if (hue < 0.5f) {
            return n2;
        }
        if (hue < 2f / 3f) {
            return n1 + (n2 - n1) * (2f / 3f - hue) * 6f;
        }
        return n1;
    }

    private static int hlsToArgb(float h, float l, float s) {
        h = h % 1f;
        if (h < 0f) {
            h += 1f;
        }
        if (s == 0f) {
            int v = Math.round(l * 255f);
            return 0xFF000000 | (v << 16) | (v << 8) | v;
        }
        float m2 = l <= 0.5f ? l * (1f + s) : l + s - l * s;
        float m1 = 2f * l - m2;
        int r = Math.round(hlsValue(m1, m2, h + 1f / 3f) * 255f);
        int g = Math.round(hlsValue(m1, m2, h) * 255f);
        int b = Math.round(hlsValue(m1, m2, h - 1f / 3f) * 255f);
        return 0xFF000000 | (r << 16) | (g << 8) | b;
    }

    /** Extracts the 1-2 dominant vivid cover colors from a bitmap (matches visualizer.cover_palette). */
    public static int[] coverPalette(Bitmap bitmap) {
        if (bitmap == null || bitmap.isRecycled()) {
            return new int[]{VIS_GRAY};
        }
        Bitmap src = bitmap;
        Bitmap copied = null;
        if (Build.VERSION.SDK_INT >= 26 && src.getConfig() == Bitmap.Config.HARDWARE) {
            copied = src.copy(Bitmap.Config.ARGB_8888, false);
            if (copied == null) {
                return new int[]{VIS_GRAY};
            }
            src = copied;
        }
        Bitmap small = Bitmap.createScaledBitmap(src, VIS_SAMPLE, VIS_SAMPLE, true);
        if (copied != null && copied != small) {
            copied.recycle();
        }
        final int total = VIS_SAMPLE * VIS_SAMPLE;
        small.getPixels(PIXELS_BUF, 0, VIS_SAMPLE, 0, 0, VIS_SAMPLE, VIS_SAMPLE);
        if (small != bitmap) {
            small.recycle();
        }
        int[] binCount = new int[VIS_HUE_BINS];
        float[] binR = new float[VIS_HUE_BINS];
        float[] binG = new float[VIS_HUE_BINS];
        float[] binB = new float[VIS_HUE_BINS];
        float[] binMass = new float[VIS_HUE_BINS];
        float[] hls = new float[3];
        for (int i = 0; i < total; i++) {
            int color = PIXELS_BUF[i];
            float r = ((color >> 16) & 255) / 255f;
            float g = ((color >> 8) & 255) / 255f;
            float b = (color & 255) / 255f;
            rgbToHls(r, g, b, hls);
            float c = chroma(hls[1], hls[2]);
            if (c < VIS_MIN_CHROMA) {
                continue;
            }
            int bin = ((int) (hls[0] * VIS_HUE_BINS)) % VIS_HUE_BINS;
            if (bin < 0) {
                bin += VIS_HUE_BINS;
            }
            binCount[bin]++;
            binR[bin] += r * c;
            binG[bin] += g * c;
            binB[bin] += b * c;
            binMass[bin] += c;
        }
        int[] weights = new int[VIS_HUE_BINS];
        Integer[] order = new Integer[VIS_HUE_BINS];
        for (int i = 0; i < VIS_HUE_BINS; i++) {
            int prev = (i - 1 + VIS_HUE_BINS) % VIS_HUE_BINS;
            int next = (i + 1) % VIS_HUE_BINS;
            weights[i] = binCount[prev] + binCount[i] + binCount[next];
            order[i] = i;
        }
        Arrays.sort(order, (a, b) -> Integer.compare(weights[b], weights[a]));
        int[] peaksIdx = new int[2];
        int peakCount = 0;
        float need = VIS_MIN_SHARE * total;
        for (int idx : order) {
            if (weights[idx] < need) {
                break;
            }
            boolean ok = true;
            for (int p = 0; p < peakCount; p++) {
                int d = Math.abs(idx - peaksIdx[p]) % VIS_HUE_BINS;
                if (Math.min(d, VIS_HUE_BINS - d) < VIS_FAR_BINS) {
                    ok = false;
                    break;
                }
            }
            if (ok) {
                peaksIdx[peakCount++] = idx;
                if (peakCount == 2) {
                    break;
                }
            }
        }
        if (peakCount == 0) {
            return new int[]{VIS_GRAY};
        }
        int[] found = new int[peakCount];
        for (int p = 0; p < peakCount; p++) {
            int idx = peaksIdx[p];
            int prev = (idx - 1 + VIS_HUE_BINS) % VIS_HUE_BINS;
            int next = (idx + 1) % VIS_HUE_BINS;
            float mass = binMass[prev] + binMass[idx] + binMass[next];
            if (mass == 0f) {
                mass = 1f;
            }
            float r = (binR[prev] + binR[idx] + binR[next]) / mass;
            float g = (binG[prev] + binG[idx] + binG[next]) / mass;
            float b = (binB[prev] + binB[idx] + binB[next]) / mass;
            found[p] = 0xFF000000 | (Math.round(r * 255f) << 16) | (Math.round(g * 255f) << 8) | Math.round(b * 255f);
        }
        return found;
    }

    /** Produces the three layer ARGB colors (front, middle, back) from extracted palette colors. */
    public static int[] vividParts(int[] found) {
        if (found == null || found.length == 0) {
            return new int[]{hlsToArgb(0f, 0.72f, 0f), hlsToArgb(0f, 0.55f, 0f), hlsToArgb(0f, 0.38f, 0f)};
        }
        float[][] lively = new float[found.length][3];
        int livelyCount = 0;
        float[] hls = new float[3];
        for (int c : found) {
            float r = ((c >> 16) & 255) / 255f;
            float g = ((c >> 8) & 255) / 255f;
            float b = (c & 255) / 255f;
            rgbToHls(r, g, b, hls);
            if (chroma(hls[1], hls[2]) >= VIS_MIN_CHROMA) {
                lively[livelyCount][0] = hls[0];
                lively[livelyCount][1] = hls[1];
                lively[livelyCount][2] = hls[2];
                livelyCount++;
            }
        }
        if (livelyCount == 0) {
            return new int[]{hlsToArgb(0f, 0.72f, 0f), hlsToArgb(0f, 0.55f, 0f), hlsToArgb(0f, 0.38f, 0f)};
        }
        float hue = lively[0][0];
        float light = Math.max(0.5f, Math.min(0.66f, lively[0][1]));
        float sat = Math.min(1f, lively[0][2] * 1.1f);
        float backH = hue;
        float backL = Math.max(0.3f, light - VIS_DARKER);
        float backS = sat;
        for (int i = 1; i < livelyCount; i++) {
            float diff = Math.abs(((lively[i][0] - hue + 0.5f) % 1f + 1f) % 1f - 0.5f);
            if (diff > VIS_MIN_HUE) {
                backH = lively[i][0];
                backL = Math.max(0.5f, Math.min(0.66f, lively[i][1]));
                backS = Math.min(1f, lively[i][2] * 1.1f);
                break;
            }
        }
        return new int[]{
                hlsToArgb(hue, (light + VIS_PALE_LIGHT) * 0.5f, sat * 0.5f),
                hlsToArgb(hue, light, sat),
                hlsToArgb(backH, backL, backS)
        };
    }

    private static float[] pollSpectrum(boolean playing) {
        if (tapBroken || !playing) {
            qHead = qTail = qCount = 0;
            return zeroBands;
        }
        Beat.wake();
        try {
            if (tapCurrent == null) {
                ClassLoader loader = Bars.class.getClassLoader();
                Class<?> tapCls = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap", false, loader);
                tapAnalyzerField = tapCls.getDeclaredField("analyzer");
                tapAnalyzerField.setAccessible(true);
                tapPosUsField = tapCls.getDeclaredField("positionUs");
                tapPosUsField.setAccessible(true);
                tapPosAtNsField = tapCls.getDeclaredField("positionAtNs");
                tapPosAtNsField.setAccessible(true);
                Class<?> anaCls = Class.forName("com.exteragram.messenger.player.rhythm.RhythmAnalyzer", false, loader);
                analyzerFrameField = anaCls.getDeclaredField("frame");
                analyzerFrameField.setAccessible(true);
                analyzerTimeField = anaCls.getDeclaredField("pendingTime");
                analyzerTimeField.setAccessible(true);
                analyzerBandField = anaCls.getDeclaredField("bandLevel");
                analyzerBandField.setAccessible(true);
                Method current = tapCls.getMethod("getCurrent");
                current.setAccessible(true);
                tapCurrent = current;  // last: set only once everything else was found
            }
            Object tap = tapCurrent.invoke(null);
            if (tap == null) {
                qHead = qTail = qCount = 0;
                return zeroBands;
            }
            int id = System.identityHashCode(tap);
            if (id != tapId) {
                tapId = id;
                qHead = qTail = qCount = 0;
                lastFrame = -1L;
                Arrays.fill(peaks, 0.05f);
            }
            Object analyzer = tapAnalyzerField.get(tap);
            if (analyzer == null) {
                return zeroBands;  // a song just starting: the next frame asks again
            }
            long frame = analyzerFrameField.getLong(analyzer);
            if (frame < lastFrame) {
                qHead = qTail = qCount = 0;
            }
            if (frame != lastFrame && frame > 0L) {
                lastFrame = frame;
                long[] times = (long[]) analyzerTimeField.get(analyzer);
                float[] raw = (float[]) analyzerBandField.get(analyzer);
                if (qCount == QUEUE_CAP) {
                    qHead = (qHead + 1) & QUEUE_MASK;
                    qCount--;
                }
                qTime[qTail] = times[(int) ((frame - 1L) % 64L)];
                System.arraycopy(raw, 0, qBands[qTail], 0, Math.min(BANDS, raw.length));
                qTail = (qTail + 1) & QUEUE_MASK;
                qCount++;
            }
            long position = tapPosUsField.getLong(tap);
            long elapsed = (SystemClock.elapsedRealtimeNanos() - tapPosAtNsField.getLong(tap)) / 1000L;
            position += 40000L + Math.min(120000L, Math.max(0L, elapsed));
            while (qCount > 0 && qTime[qHead] > position + 2000000L) {
                qHead = (qHead + 1) & QUEUE_MASK;
                qCount--;
            }
            float[] levels = null;
            while (qCount > 0 && qTime[qHead] <= position) {
                levels = qBands[qHead];
                qHead = (qHead + 1) & QUEUE_MASK;
                qCount--;
            }
            long nowMs = SystemClock.uptimeMillis();
            if (levels == null && nowMs - freshAtMs > 250L) {
                Arrays.fill(currentBands, 0f);
            }
            if (levels != null) {
                for (int i = 0; i < BANDS; i++) {
                    float level = levels[i];
                    float peak = Math.max(level, Math.max(peaks[i] * 0.997f, 0.05f));
                    peaks[i] = peak;
                    float ratio = Math.max(0f, (level / peak - 0.55f) / 0.45f);
                    currentBands[i] = ratio * ratio;
                }
                freshAtMs = nowMs;
            }
            return currentBands;
        } catch (Throwable error) {
            if (tapCurrent == null || ++tapErrors >= 20) {
                tapBroken = true;
                Log.w("SculptPlayer", "visualizer: no bands", error);
            }
            return zeroBands;
        }
    }

    private static void updateShader(Paint paint, float fullLeft, float fullSize, float fullTop, float above, float below) {
        if (!hasColors && vivid == null) {
            return;
        }
        float span = above + fullSize + below;
        if (cfgColorMode == 2 || span <= 0f) {
            solidAccent = true;
            if (cachedShader != null || shaderDirty) {
                cachedShader = null;
                paint.setShader(null);
                shaderDirty = false;
                shaderMode = 2;
            }
            return;
        }
        solidAccent = false;
        int[] parts = vivid != null ? vivid : vividParts(new int[]{glow0Color});
        if (cfgColorMode == 0) {
            if (cachedShader != null || shaderDirty || shaderMode != 0) {
                cachedShader = null;
                paint.setShader(null);
                shaderMode = 0;
                shaderDirty = false;
            }
            return;
        }
        int rl = Math.round(fullLeft);
        int rs = Math.round(fullSize);
        int rt = Math.round(fullTop);
        int ra = Math.round(above);
        int rb = Math.round(below);
        if (!shaderDirty && shaderMode == 1 && cachedShader != null && rl == shaderLeft && rs == shaderSize
                && rt == shaderTop && ra == shaderAbove && rb == shaderBelow
                && parts[0] == shaderC0 && parts[1] == shaderC1 && parts[2] == shaderC2) {
            paint.setShader(cachedShader);
            return;
        }
        shaderLeft = rl;
        shaderSize = rs;
        shaderTop = rt;
        shaderAbove = ra;
        shaderBelow = rb;
        shaderMode = 1;
        shaderC0 = parts[0];
        shaderC1 = parts[1];
        shaderC2 = parts[2];
        shaderDirty = false;
        float y0 = fullTop - above;
        float y1 = fullTop + fullSize + below;
        LinearGradient across = new LinearGradient(fullLeft, 0f, fullLeft + fullSize, 0f,
                new int[]{parts[2], parts[1], parts[0], parts[1], parts[2]}, null, Shader.TileMode.CLAMP);
        float[] marks = {
                0f, 0.75f * above / span, above / span, (above + fullSize) / span,
                (above + fullSize + 0.25f * below) / span, 1f
        };
        LinearGradient along = new LinearGradient(0f, y0, 0f, y1,
                new int[]{-1, 16777215, 16777215, 16777215, 16777215, -1}, marks, Shader.TileMode.CLAMP);
        cachedShader = new ComposeShader(across, along, PorterDuff.Mode.SRC_OVER);
        paint.setShader(cachedShader);
    }

    private static boolean checkCover(Object cover, long nowMs) {
        if (coverId != 0 && nowMs - coverCheckedMs < COVER_CHECK_MS) {
            return false;
        }
        coverCheckedMs = nowMs;
        try {
            Object receiver = callObject(cover, "getImageReceiver");
            if (receiver == null) {
                return false;
            }
            Object bmpObj = callObject(receiver, "getBitmap");
            if (!(bmpObj instanceof Bitmap)) {
                return false;
            }
            Bitmap bmp = (Bitmap) bmpObj;
            if (bmp.isRecycled()) {
                return false;
            }
            int id = System.identityHashCode(bmp);
            int gen = bmp.getGenerationId();
            if (id == coverId && gen == coverGen) {
                return false;
            }
            coverId = id;
            coverGen = gen;
            palette = coverPalette(bmp);
            vivid = vividParts(palette);
            shaderDirty = true;
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void buildInternal(Paint paint, Object layout, float rawLeft, float rawSize, float rawTop,
                                      float mode, float scale, boolean playing, long nowMs) throws Exception {
        if (!cfgShowTop && !cfgShowBottom) {
            batches = 0;
            builtAt = nowMs;
            needBuild = false;
            return;
        }
        boolean strip = mode > 0.5f;
        Bars.strip = strip;
        float inset = rawSize * (1f - scale) * 0.5f;
        float left = rawLeft + inset;
        float size = rawSize * scale;
        float top = rawTop + inset;
        float fullLeft = rawLeft;
        float fullSize = rawSize;
        boolean showTop = cfgShowTop;
        boolean showBottom = cfgShowBottom;
        if (strip) {
            showTop = true;
            showBottom = false;
            inset = 0f;
            float marginPx = MARGIN_DP * cfgDensity;
            if (cfgLandscape) {
                fullLeft = left = getInt(layout, "stageLeft") + marginPx;
                fullSize = size = Math.max(0f, getInt(layout, "stageWidth") - 2f * marginPx);
                top = cfgStripBasePx > 0f && !cfgStripOnTop ? cfgStripBasePx : cfgPanelTop - 8f * cfgDensity;
            } else {
                fullLeft = left = getInt(layout, "paneLeft") + marginPx;
                fullSize = size = Math.max(0f, getInt(layout, "paneWidth") - 2f * marginPx);
                if (cfgStripBasePx > 0f && !cfgStripOnTop) {
                    fullSize = size = Math.max(0f, size - cfgStripEndPx);
                    top = cfgStripBasePx;
                } else {
                    top = getInt(layout, "titleTop") + (cfgStripShiftDp - 6f) * cfgDensity;
                }
            }
            if (cfgStripOnTop) {
                showTop = false;
                showBottom = true;
                float topBase = cfgStripTopPx > 0f
                        ? cfgStripTopPx
                        : (getInt(layout, "headerBottom") + 4f * cfgDensity);
                top = topBase - size;
            }
        }

        boolean layered = cfgColorMode == 0;
        int count = cfgCount;
        float[] bands = pollSpectrum(playing);
        advance(bands, cfgLayerParams, count, layered, System.nanoTime() / 1_000_000_000.0);

        float wanted = (strip ? 48f : cfgHeightDp) * cfgDensity;
        if (strip && showBottom && cfgStripOnTop && cfgStripTopPx > 0f) {
            wanted = 34f * cfgDensity;
        }
        if (strip && showTop && cfgLandscape && cfgStripH > 0f) {
            wanted = cfgStripH - 4f * cfgDensity;
        }
        float fullTop = top - inset;
        float ceiling = (cfgLandscape && !strip && cfgBarsTop >= 0f)
                ? cfgBarsTop : (getInt(layout, "headerBottom") + 4f * cfgDensity);
        float floor = (cfgLandscape && !strip && cfgBarsBottom >= 0f)
                ? cfgBarsBottom : ((cfgPageTop > 0f ? cfgPageTop : getInt(layout, "titleTop")) - 4f * cfgDensity);
        float above = showTop ? Math.max(0f, Math.min(wanted, fullTop - ceiling)) : 0f;
        float below = showBottom ? Math.max(0f, Math.min(wanted, floor - (fullTop + fullSize))) : 0f;
        updateShader(paint, fullLeft, fullSize, fullTop, above, below);

        float step = size / count;
        float half = step * 0.5f;
        int rows = 0;
        float r0Base = 0f, r0Sign = 0f, r0Height = 0f;
        float r1Base = 0f, r1Sign = 0f, r1Height = 0f;
        if (showTop) {
            r0Base = top;
            r0Sign = -1f;
            r0Height = Math.max(0f, Math.min(wanted, top - ceiling));
            rows = 1;
        }
        if (showBottom) {
            float bBase = top + size;
            float bHeight = Math.max(0f, Math.min(wanted, floor - bBase));
            if (rows == 0) {
                r0Base = bBase;
                r0Sign = 1f;
                r0Height = bHeight;
            } else {
                r1Base = bBase;
                r1Sign = 1f;
                r1Height = bHeight;
            }
            rows++;
        }

        float width = step * VIS_WIDTHS[cfgStyle == 1 ? 1 : 0];
        float inside = strip ? (cfgStyle == 0 ? 0f : -width * 0.5f) : (cfgCoverRadiusDp + 2f) * cfgDensity;
        float radius = Math.min(cfgBarRadiusPx, width * VIS_CORNER);
        float offset = width * 0.5f - radius;
        alpha = strip ? (int) (255f * 0.85f * Math.max(0f, 2f * mode - 1f))
                : (int) (255f * Math.max(0f, 1f - 2f * mode));
        centerX = left + size * 0.5f;
        centerY = strip ? r0Base : (top + size * 0.5f);
        builtLeft = rawLeft;
        builtSize = rawSize;
        builtTop = rawTop;
        builtMode = mode;
        builtScale = scale;
        coverRadius = cfgCoverRadiusDp * cfgDensity;
        builtAt = nowMs;
        needBuild = false;
        square = cfgStyle == 0;
        tipWidth = width - 2f * radius;
        cornerWidth = 2f * radius;

        int[] parts = vivid != null ? vivid : (hasColors ? vividParts(new int[]{glow0Color}) : null);
        batches = 0;
        int startLayer = layered ? 2 : 0;
        for (int layer = startLayer; layer >= 0; layer--) {
            float[] row = values[layer];
            if (row.length < count) {
                continue;
            }
            int b = batches;
            int needed = rows * count * 4;
            if (body[b].length < needed) {
                body[b] = new float[needed];
                tips[b] = new float[needed];
                corners[b] = new float[needed];
            }
            int nb = 0, nt = 0, nc = 0;
            for (int r = 0; r < rows; r++) {
                float base = r == 0 ? r0Base : r1Base;
                float sign = r == 0 ? r0Sign : r1Sign;
                float height = r == 0 ? r0Height : r1Height;
                float start = base - sign * inside;
                for (int i = 0; i < count; i++) {
                    float value = row[i];
                    if (value <= 0.005f) {
                        continue;
                    }
                    if (layered) {
                        boolean hidden = false;
                        for (int front = 0; front < layer; front++) {
                            if (values[front].length > i && values[front][i] >= value) {
                                hidden = true;
                                break;
                            }
                        }
                        if (hidden) {
                            continue;
                        }
                    }
                    float x = left + half + i * step;
                    float reach = height * value;
                    if (strip) {
                        reach = Math.max(reach, square ? 2f * radius : width);
                    }
                    float tip = base + sign * reach;
                    float[] lines = body[b];
                    if (!square) {
                        lines[nb++] = x;
                        lines[nb++] = start;
                        lines[nb++] = x;
                        lines[nb++] = tip;
                        continue;
                    }
                    float neck = tip - sign * radius;
                    lines[nb++] = x;
                    lines[nb++] = start;
                    lines[nb++] = x;
                    lines[nb++] = neck;
                    float[] t = tips[b];
                    t[nt++] = x;
                    t[nt++] = neck - sign;
                    t[nt++] = x;
                    t[nt++] = tip;
                    float[] c = corners[b];
                    c[nc++] = x - offset;
                    c[nc++] = neck;
                    c[nc++] = x + offset;
                    c[nc++] = neck;
                }
            }
            if (nb == 0) {
                continue;
            }
            bodyCount[b] = nb;
            tipCount[b] = nt;
            cornerCount[b] = nc;
            batchColored[b] = layered && parts != null;
            batchColor[b] = batchColored[b] ? parts[layer] : 0;
            batchWidth[b] = width;
            batches++;
        }
    }

    /** The heights ease towards the bands; true while any bar still shows. */
    public static boolean advance(float[] bands, float[] params, int count, boolean layered, double now) {
        double dt = lastTime > 0 ? Math.min(0.1, now - lastTime) : 0.016;
        lastTime = now;
        boolean moving = false;
        int last = bands.length - 1;
        float scale = last / (float) Math.max(1, count - 1);
        int layerCount = layered ? LAYERS : 1;
        for (int layer = 0; layer < layerCount; layer++) {
            if (values[layer].length != count) {
                values[layer] = new float[count];
            }
            float[] row = values[layer];
            int p = layer * PARAMS;
            float shift = params[p];
            float rise = (float) Math.min(1.0, dt * params[p + 1]);
            float fall = (float) Math.min(1.0, dt * params[p + 2]);
            float gain = layered ? params[p + 3] : 1f;
            float depth = params[p + 4];
            float speed = params[p + 5];
            float phase = params[p + 6];
            for (int i = 0; i < count; i++) {
                float at = Math.max(0f, Math.min((float) last, i * scale + shift));
                int low = (int) at;
                int high = Math.min(last, low + 1);
                float target = (bands[low] + (bands[high] - bands[low]) * (at - low)) * gain;
                if (depth != 0f) {
                    target *= (float) (1.0 - depth + depth * (0.5 + 0.5 * Math.sin(now * speed + i * phase)));
                }
                float value = row[i];
                value += (target - value) * (target > value ? rise : fall);
                row[i] = value;
                if (value > 0.005f) {
                    moving = true;
                }
            }
        }
        Bars.moving = moving;
        return moving;
    }

    /**
     * Lays the bars out. geometry: left, step, inside, width, radius, offset, then (base, sign, height) per row.
     * flags: layered, style, strip, alpha, row count, count. colors: one per layer, or null for the shader's.
     */
    public static void build(float[] geometry, int[] flags, int[] colors) {
        boolean layered = flags[0] != 0;
        int style = flags[1];
        boolean strip = flags[2] != 0;
        Bars.strip = strip;
        alpha = flags[3];
        int rows = flags[4];
        int count = flags[5];
        float left = geometry[0];
        float step = geometry[1];
        float inside = geometry[2];
        float width = geometry[3];
        float radius = geometry[4];
        float offset = geometry[5];
        float half = step / 2f;
        centerX = geometry[6 + rows * 3];
        centerY = geometry[7 + rows * 3];
        builtLeft = geometry[8 + rows * 3];
        builtSize = geometry[9 + rows * 3];
        builtTop = geometry[10 + rows * 3];
        builtMode = geometry[11 + rows * 3];
        builtScale = geometry[12 + rows * 3];
        coverRadius = geometry.length > 13 + rows * 3 ? geometry[13 + rows * 3] : 0f;
        builtAt = Pace.frame();
        solidAccent = false;
        square = style == 0;
        tipWidth = width - 2f * radius;
        cornerWidth = 2f * radius;
        batches = 0;
        int[] order = layered ? new int[] {2, 1, 0} : new int[] {0};
        for (int layer : order) {
            float[] row = values[layer];
            if (row.length < count) {
                continue;
            }
            int b = batches;
            int needed = rows * count * 4;
            if (body[b].length < needed) {
                body[b] = new float[needed];
                tips[b] = new float[needed];
                corners[b] = new float[needed];
            }
            int nb = 0;
            int nt = 0;
            int nc = 0;
            for (int r = 0; r < rows; r++) {
                float base = geometry[6 + r * 3];
                float sign = geometry[7 + r * 3];
                float height = geometry[8 + r * 3];
                float start = base - sign * inside;
                for (int i = 0; i < count; i++) {
                    float value = row[i];
                    if (value <= 0.005f) {
                        continue;
                    }
                    if (layered) {
                        boolean hidden = false;
                        for (int front = 0; front < layer; front++) {
                            if (values[front].length > i && values[front][i] >= value) {
                                hidden = true;  // what a layer in front covers is not drawn at all
                                break;
                            }
                        }
                        if (hidden) {
                            continue;
                        }
                    }
                    float x = left + half + i * step;
                    float reach = height * value;
                    if (strip) {
                        // a bar shorter than its own rounded top would poke through the line
                        reach = Math.max(reach, square ? 2f * radius : width);
                    }
                    float tip = base + sign * reach;
                    float[] lines = body[b];
                    if (!square) {
                        lines[nb++] = x;
                        lines[nb++] = start;
                        lines[nb++] = x;
                        lines[nb++] = tip;
                        continue;
                    }
                    float neck = tip - sign * radius;
                    lines[nb++] = x;
                    lines[nb++] = start;
                    lines[nb++] = x;
                    lines[nb++] = neck;
                    float[] t = tips[b];
                    t[nt++] = x;
                    t[nt++] = neck - sign;
                    t[nt++] = x;
                    t[nt++] = tip;
                    float[] c = corners[b];
                    c[nc++] = x - offset;
                    c[nc++] = neck;
                    c[nc++] = x + offset;
                    c[nc++] = neck;
                }
            }
            if (nb == 0) {
                continue;
            }
            bodyCount[b] = nb;
            tipCount[b] = nt;
            cornerCount[b] = nc;
            batchColored[b] = layered && colors != null;
            batchColor[b] = batchColored[b] ? colors[layer] : 0;
            batchWidth[b] = width;
            batches++;
        }
    }

    /** One frame of the bars as laid out; fade dims them while a finger swipes the cover. */
    public static void paint(Canvas canvas, Paint paint, float fade) {
        int faded = (int) (alpha * fade);
        for (int b = 0; b < batches; b++) {
            if (batchColored[b]) {
                int color = batchColor[b];
                paint.setARGB(faded, (color >> 16) & 255, (color >> 8) & 255, color & 255);
            } else if (solidAccent) {
                int a = (faded * ((accentColor >>> 24) & 255)) / 255;
                paint.setARGB(a, (accentColor >> 16) & 255, (accentColor >> 8) & 255, accentColor & 255);
            } else {
                paint.setAlpha(faded);
            }
            paint.setStrokeCap(square ? Paint.Cap.BUTT : Paint.Cap.ROUND);
            paint.setStrokeWidth(batchWidth[b]);
            canvas.drawLines(body[b], 0, bodyCount[b], paint);
            if (square) {
                // slightly rounded rectangles in three batches, far cheaper than a drawRoundRect call per bar
                paint.setStrokeWidth(tipWidth);
                canvas.drawLines(tips[b], 0, tipCount[b], paint);
                paint.setStrokeCap(Paint.Cap.ROUND);
                paint.setStrokeWidth(cornerWidth);
                canvas.drawPoints(corners[b], 0, cornerCount[b], paint);
            }
        }
    }

    /** Nothing to draw (both rows switched off): frames paint nothing until the next build. */
    public static void clear() {
        batches = 0;
        builtAt = Pace.frame();
        needBuild = true;
    }

    /** How far the lyrics are open, as the last frame read it. */
    public static float mode() {
        return lastMode;
    }

    /**
     * One frame of the visualizer, with one call from Python: reads the player's state, builds if needed, paints the
     * bars as laid out (following a finger that swipes the cover) and asks for the next frame while anything moves.
     * Returns LYRICS, VIDEO, BUILD (only when not yet configured) and PALETTE flags.
     */
    public static int frame(Canvas canvas, Paint paint, Object sheet, Object layout, Object cover) {
        try {
            float mode = Math.max(0f, Math.min(1f, getFloat(sheet, "modeProgress")));
            lastMode = mode;
            int flags = mode > 0.003f ? LYRICS : 0;
            // the sheet's own canvasProgress: the cover view never goes into its Canvas mode (NoCanvasHook)
            if (!overVideo && mode < 0.5f && getFloat(sheet, "canvasProgress") > 0.01f) {
                return flags | VIDEO;
            }
            if (!configured) {
                return flags | BUILD;
            }
            if (!cfgShowTop && !cfgShowBottom) {
                batches = 0;
                return flags;
            }
            if (cfgStripOff && mode > 0.5f) {
                batches = 0;
                needBuild = true;
                return flags;
            }
            float scale = getFloat(cover, "pauseScale");
            float left = getFloat(layout, "coverLeft");
            float size = getFloat(layout, "coverSize");
            float top = getFloat(layout, "coverTop");
            if (size <= 0f) {
                batches = 0;
                return flags;
            }
            long nowMs = Pace.frame();
            if (checkCover(cover, nowMs)) {
                flags |= PALETTE;
            }
            boolean pausedNow = isPaused();
            if (needBuild || shaderDirty || (nowMs != builtAt && Pace.due(nowMs, builtAt, barsFrameMs)) || left != builtLeft || size != builtSize
                    || top != builtTop || Math.abs(mode - builtMode) > 0.001f
                    || Math.abs(scale - builtScale) > 0.0005f) {
                buildInternal(paint, layout, left, size, top, mode, scale, !pausedNow, nowMs);
            }
            float offset = call(cover, "getPageOffset");
            flags |= OFFSET_CHECKED;
            if (offset != 0f) {
                flags |= OFFSET_NONZERO;
            }
            float fade = 1f;
            // over a Canvas video the cover is see-through at the chosen alpha: the bars are as see-through as it.
            // The lyrics move the bars off the cover into their own strip, and the cover fades out there: the bars
            // come back to full as the lyrics open, or they were gone with the cover
            if (getFloat(sheet, "canvasProgress") > 0.01f) {
                float coverFade = Math.max(0f, Math.min(1f, ((View) cover).getAlpha()));
                fade = coverFade + (1f - coverFade) * mode;
            }
            if (offset != 0f) {
                float page = call(cover, "getPageWidth");
                float pager = getFloat(cover, "pager");
                float amount = page > 0 ? (1f - pager) * Math.min(1f, Math.abs(offset) / page) : 0f;
                float shrink = 1f + (0.86f - 1f) * amount;
                fade *= 1f + (0.55f - 1f) * amount;
                canvas.save();
                canvas.translate(offset, 0f);
                canvas.scale(shrink, shrink, centerX, centerY);
            }
            // the bars start under the cover to fill its rounded corners: where it is see-through they would show
            // through it, so its shape is cut out of them
            // The client also makes the cover see-through on its own: a sliding cover fades to 55%, and a song
            // changed by a button cross-fades two covers shifted sideways
            boolean swapping = !strip && offset == 0f && crossfading(cover);
            boolean hole = !strip && size > 0f && (((View) cover).getAlpha() < 0.999f || offset != 0f || swapping);
            if (hole) {
                HOLE.reset();
                if (swapping) {
                    swapHoles(cover, left, size, top);
                } else {
                    addHole(left, size, top, 0f, scale);
                }
                canvas.save();
                canvas.clipOutPath(HOLE);
            }
            paint(canvas, paint, fade);
            if (hole) {
                canvas.restore();
            }
            if (offset != 0f) {
                canvas.restore();
            }
            // the cover redraws only itself while it slides: the layer under it is asked for each frame here
            if (offset != 0f || swapping || (scale > 0.941f && scale < 0.999f)) {
                ((View) layout).postInvalidateOnAnimation();
            } else if (!pausedNow || moving) {
                // not on every vsync: a 120 Hz screen would draw the whole player, and every plugin's draw hook on it,
                // twice as often as the bars change
                PACE.next((View) layout, nowMs, barsFrameMs);
            }
            return flags;
        } catch (Throwable error) {
            return BUILD | 8;  // 8: this way failed, Python draws by itself
        }
    }

    /** One cover's rounded square, shifted by dx and shrunk to scale around its center, added to HOLE. */
    private static void addHole(float left, float size, float top, float dx, float scale) {
        float small = size * scale;
        float x = left + dx + (size - small) / 2f;
        float y = top + (size - small) / 2f;
        float r = Math.min(coverRadius * scale, small / 2f);
        HOLE_RECT.set(x, y, x + small, y + small);
        HOLE.addRoundRect(HOLE_RECT, r, r, Path.Direction.CW);
    }

    private static boolean noSwapFields;  // a client whose cover view has no cross-fade fields

    /** True while the cover view cross-fades the old cover into the new one (PlayerCoverView.onDraw). */
    private static boolean crossfading(Object cover) {
        if (noSwapFields) {
            return false;
        }
        try {
            return field(cover, "crossfade").getBoolean(cover) && getInt(cover, "outgoing") >= 0;
        } catch (Throwable error) {
            noSwapFields = true;
            return false;
        }
    }

    /** Both cross-fading covers, laid out as PlayerCoverView.drawLayer places them (shift 28 dp, scale 0.94). */
    private static void swapHoles(Object cover, float left, float size, float top) {
        try {
            float swap = Math.max(0f, Math.min(1f, getFloat(cover, "swap")));
            float shift = 28f * cfgDensity * getFloat(cover, "swapShift");
            float direction = getInt(cover, "outgoingDirection");
            float compact = getFloat(cover, "compact");
            float pause = getFloat(cover, "pauseScale");
            float play = pause + (1f - pause) * compact;
            float[] slots = (float[]) field(cover, "slotScales").get(cover);
            int outgoing = getInt(cover, "outgoing");
            float out = slots != null && outgoing < slots.length ? slots[outgoing] : play;
            out = out + (1f - out) * compact;
            addHole(left, size, top, -direction * shift * swap, out);
            addHole(left, size, top, direction * shift * (1f - swap), play * (0.94f + 0.06f * swap));
        } catch (Throwable error) {
            addHole(left, size, top, 0f, 1f);
        }
    }

    private static Field field(Object owner, String name) throws NoSuchFieldException {
        String key = owner.getClass().getName() + "#" + name;
        Field found = FIELDS.get(key);
        if (found == null) {
            for (Class<?> c = owner.getClass(); c != null && found == null; c = c.getSuperclass()) {
                try {
                    found = c.getDeclaredField(name);
                } catch (NoSuchFieldException ignored) {
                    // a field of a superclass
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

    private static float getFloat(Object owner, String name) throws Exception {
        return field(owner, name).getFloat(owner);
    }

    private static int getInt(Object owner, String name) throws Exception {
        return field(owner, name).getInt(owner);
    }

    private static float call(Object owner, String name) throws Exception {
        String key = owner.getClass().getName() + "#" + name;
        Method found = METHODS.get(key);
        if (found == null) {
            found = owner.getClass().getMethod(name);
            METHODS.put(key, found);
        }
        Object value = found.invoke(owner);
        return value instanceof Number ? ((Number) value).floatValue() : 0f;
    }

    private static Object callObject(Object owner, String name) throws Exception {
        String key = owner.getClass().getName() + "#" + name;
        Method found = METHODS.get(key);
        if (found == null) {
            found = owner.getClass().getMethod(name);
            METHODS.put(key, found);
        }
        return found.invoke(owner);
    }

    private static boolean isPaused() throws Exception {
        if (paused == null) {
            Class<?> controller = Class.forName("org.telegram.messenger.MediaController", false, Bars.class.getClassLoader());
            media = controller.getMethod("getInstance").invoke(null);
            paused = controller.getMethod("isMessagePaused");
        }
        return (Boolean) paused.invoke(media);
    }

    /** The player closed: the bars start from nothing next time. */
    public static void reset() {
        for (int layer = 0; layer < LAYERS; layer++) {
            values[layer] = new float[0];
        }
        batches = 0;
        lastTime = 0;
        builtAt = 0;
        builtLeft = builtSize = builtTop = builtMode = builtScale = -1f;
        cfgPageTop = 0f;
        configured = false;
        needBuild = true;
        shaderDirty = true;
        cachedShader = null;
        solidAccent = false;
        coverCheckedMs = 0;
        coverId = 0;
        coverGen = 0;
        palette = null;
        vivid = null;
        hasColors = false;
        tapId = 0;
        tapErrors = 0;
        tapBroken = false;
        lastFrame = -1L;
        qHead = qTail = qCount = 0;
        freshAtMs = 0;
        Arrays.fill(peaks, 0.05f);
        Arrays.fill(currentBands, 0f);
    }
}
