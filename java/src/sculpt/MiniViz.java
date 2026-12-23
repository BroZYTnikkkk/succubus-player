// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Shader;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.FrameLayout;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * The mini player's visualizer, drawn the way the player's own bars are (sculpt.Bars and visualizer.py): the same
 * band levels (RhythmTap -> RhythmAnalyzer.bandLevel, spread over the height as Spectrum.poll does), three layers in
 * the cover's colors walking inside each bar (VIS_LAYERS), square or rounded tops, the player's bar count. The bars
 * stand on the view's bottom edge, or hang from its top, with flat feet. It paints itself on every frame while
 * music plays, with no call from Python per frame; paused, the bars fall and the view stops asking for frames.
 *
 * Static state only: Python cannot hold objects of this DEX. Python gives it a plain FrameLayout to live in
 * (attach) and its look (style); there is one mini player at a time.
 */
public final class MiniViz {
    private static final int BANDS = 24;
    private static final int PARAMS = 7;  // per layer: shift, rise, fall, gain, depth, speed, phase
    private static final float[] WIDTHS = {0.62f, 0.55f};  // share of a bar's slot, by style (VIS_WIDTHS)
    private static final float CORNER = 0.3f;  // VIS_CORNER

    private static Strip strip;
    private static volatile long frameMs;  // 0: every vsync; the graphics level sets more (graphics.py, Pace)
    private static final Pace PACE = new Pace();
    private static int barCount = 48;
    private static float fill = 1f;  // how much of the view's height the loudest bar takes
    private static int[] colors = {0xffffffff, 0xffcccccc, 0xff999999};  // the layers, front first
    private static int colorMode;  // 0 three layers, 1 a gradient across, 2 one color
    private static int style;  // 0 square, 1 rounded
    private static boolean fromTop;  // bars hang from the top edge instead of standing on the bottom one
    private static float[] layerParams = {0f, 28f, 12f, 0.8f, 0f, 0f, 0f};
    private static float cornerPx = 6f;

    private static Method current;
    private static Field analyzerField;
    private static Field bandField;
    private static Object media;
    private static Method paused;
    private static boolean broken;

    private MiniViz() {
    }

    /** Puts the bars into holder (taking them out of wherever they were). */
    public static void attach(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        if (strip == null || strip.getContext() != holder.getContext()) {
            strip = new Strip(holder.getContext());
        }
        ViewParent parent = strip.getParent();
        if (parent == holder) {
            strip.invalidate();
            return;
        }
        if (parent instanceof ViewGroup) {
            ((ViewGroup) parent).removeView(strip);
        }
        holder.addView(strip, new FrameLayout.LayoutParams(-1, -1));
    }

    /**
     * count: bars; fillAmount: 0..1 of the height; layers: ARGB front, middle, back (the player's vivid parts);
     * mode: the player's color mode; barStyle: 0 square, 1 rounded; alpha: 0..255 of the whole; top: hang from the
     * top edge; params: VIS_LAYERS flattened (7 per layer); corner: the square style's corner radius, px.
     */
    public static void style(int count, float fillAmount, int[] layers, int mode, int barStyle, int alpha, boolean top,
                             float[] params, float corner) {
        barCount = Math.max(4, Math.min(96, count));
        fill = Math.max(0.1f, Math.min(1f, fillAmount));
        if (layers != null && layers.length >= 3) {
            colors = layers.clone();
        }
        colorMode = mode;
        style = barStyle == 1 ? 1 : 0;
        fromTop = top;
        if (params != null && params.length >= PARAMS) {
            layerParams = params.clone();
        }
        cornerPx = corner;
        if (strip != null) {
            strip.setAlpha(Math.max(0, Math.min(255, alpha)) / 255f);  // the layers overlap: faded as one
            strip.shaderWidth = -1;
            strip.invalidate();
        }
    }

    /** The mini player is shown again or the song changed: draw now even if it was resting. */
    public static void frameMs(long ms) {
        frameMs = Math.max(0L, ms);
    }

    public static void wake() {
        if (strip != null) {
            strip.invalidate();
        }
    }

    public static void release() {
        if (strip != null) {
            ViewParent parent = strip.getParent();
            if (parent instanceof ViewGroup) {
                ((ViewGroup) parent).removeView(strip);
            }
        }
        strip = null;
        current = null;
        analyzerField = null;
        bandField = null;
        media = null;
        paused = null;
        broken = false;
    }

    /** The analyzer's band levels now; null on a pause or without one. */
    static float[] bands() {
        if (broken) {
            return null;
        }
        try {
            if (current == null) {
                ClassLoader loader = MiniViz.class.getClassLoader();
                Class<?> tap = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap", false, loader);
                current = tap.getMethod("getCurrent");
                analyzerField = tap.getDeclaredField("analyzer");
                analyzerField.setAccessible(true);
                Class<?> controller = Class.forName("org.telegram.messenger.MediaController", false, loader);
                media = controller.getMethod("getInstance").invoke(null);
                paused = controller.getMethod("isMessagePaused");
            }
            if ((Boolean) paused.invoke(media)) {
                return null;
            }
            Object tap = current.invoke(null);
            if (tap == null) {
                return null;
            }
            Object analyzer = analyzerField.get(tap);
            if (analyzer == null) {
                return null;
            }
            if (bandField == null) {
                bandField = analyzer.getClass().getDeclaredField("bandLevel");
                bandField.setAccessible(true);
            }
            return (float[]) bandField.get(analyzer);
        } catch (Throwable error) {
            broken = true;  // this client has no such levels: the bars stay flat instead of failing every frame
            return null;
        }
    }

    static final class Strip extends View {
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final float[] peaks = new float[BANDS];
        final float[] levels = new float[BANDS];
        float[][] values = new float[3][0];
        float[] lines = new float[0];
        float[] tips = new float[0];
        float[] corners = new float[0];
        int shaderWidth = -1;
        long last;

        Strip(Context context) {
            super(context);
            paint.setStyle(Paint.Style.STROKE);
            java.util.Arrays.fill(peaks, 0.05f);
            setWillNotDraw(false);
        }

        /** As Spectrum.poll: each band against its own slowly falling peak, the top part spread over the height. */
        private boolean spread(float[] raw) {
            if (raw == null || raw.length < BANDS) {
                java.util.Arrays.fill(levels, 0f);
                return false;
            }
            for (int i = 0; i < BANDS; i++) {
                float level = raw[i];
                float peak = Math.max(level, Math.max(peaks[i] * 0.997f, 0.05f));
                peaks[i] = peak;
                float ratio = Math.max(0f, (level / peak - 0.55f) / 0.45f);
                levels[i] = ratio * ratio;
            }
            return true;
        }

        /** As Bars.advance / Visualizer._advance: every layer eases to the bands with its own shift and wobble. */
        private boolean advance(int count, int layers, float dt, double now) {
            boolean moving = false;
            float scale = (BANDS - 1) / (float) Math.max(1, count - 1);
            for (int layer = 0; layer < layers; layer++) {
                if (values[layer].length != count) {
                    values[layer] = new float[count];
                }
                int p = layer * PARAMS;
                if (layerParams.length < p + PARAMS) {
                    p = 0;
                }
                float shift = layerParams[p];
                float rise = Math.min(1f, dt * layerParams[p + 1]);
                float fall = Math.min(1f, dt * layerParams[p + 2]);
                float gain = layers == 1 ? 1f : layerParams[p + 3];
                float depth = layerParams[p + 4];
                float speed = layerParams[p + 5];
                float phase = layerParams[p + 6];
                float[] row = values[layer];
                for (int i = 0; i < count; i++) {
                    float at = Math.max(0f, Math.min(BANDS - 1, i * scale + shift));
                    int low = (int) at;
                    int high = Math.min(BANDS - 1, low + 1);
                    float target = (levels[low] + (levels[high] - levels[low]) * (at - low)) * gain;
                    if (depth != 0f) {
                        target *= 1f - depth + depth * (0.5f + 0.5f * (float) Math.sin(now * speed + i * phase));
                    }
                    float value = row[i];
                    value += (target - value) * (target > value ? rise : fall);
                    row[i] = value;
                    if (value > 0.005f) {
                        moving = true;
                    }
                }
            }
            return moving;
        }

        @Override
        protected void onDraw(Canvas canvas) {
            int count = barCount;
            long nowMs = Pace.frame();
            float dt = last == 0 ? 0.016f : Math.min(0.1f, (nowMs - last) / 1000f);
            last = nowMs;
            boolean playing = spread(bands());
            int layers = colorMode == 0 ? 3 : 1;
            boolean moving = advance(count, layers, dt, nowMs / 1000.0);
            float width = getWidth();
            float height = getHeight();
            if (width > 0 && height > 0) {
                paint(canvas, count, layers, width, height);
            }
            if (moving || playing) {
                long delay = frameMs;
                if (delay <= 0) {
                    postInvalidateOnAnimation();
                } else {
                    PACE.next(this, nowMs, delay);  // the motion goes by dt: a slower level only draws fewer frames
                }
            } else {
                last = 0;
            }
        }

        private void paint(Canvas canvas, int count, int layers, float width, float height) {
            float step = width / count;
            float thick = Math.max(2f, step * WIDTHS[style]);
            float radius = Math.min(cornerPx, thick * CORNER);
            float tallest = height * fill;
            float base = fromTop ? 0f : height;
            float sign = fromTop ? 1f : -1f;
            if (colorMode == 0) {
                paint.setShader(null);
            } else if (shaderWidth != (int) width) {
                shaderWidth = (int) width;
                int[] across = colorMode == 1
                        ? new int[] {colors[2], colors[1], colors[0], colors[1], colors[2]}
                        : new int[] {colors[1], colors[1]};
                paint.setShader(new LinearGradient(0f, 0f, width, 0f, across, null, Shader.TileMode.CLAMP));
            }
            int needed = count * 4;
            if (lines.length < needed) {
                lines = new float[needed];
                tips = new float[needed];
                corners = new float[needed];
            }
            for (int layer = layers - 1; layer >= 0; layer--) {
                float[] row = values[layer];
                if (row.length < count) {
                    continue;
                }
                int nb = 0;
                int nt = 0;
                int nc = 0;
                for (int i = 0; i < count; i++) {
                    float value = row[i];
                    if (value <= 0.005f) {
                        continue;
                    }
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
                    float x = i * step + step / 2f;
                    float reach = Math.max(style == 0 ? 2f * radius : thick, value * tallest);
                    float tip = base + sign * reach;
                    if (style == 1) {
                        // a round cap on the tip only: the line ends half a width short of it, its foot on the edge
                        lines[nb++] = x;
                        lines[nb++] = base;
                        lines[nb++] = x;
                        lines[nb++] = tip - sign * thick / 2f;
                        float[] c = corners;
                        c[nc++] = x;
                        c[nc++] = tip - sign * thick / 2f;
                        continue;
                    }
                    float neck = tip - sign * radius;
                    lines[nb++] = x;
                    lines[nb++] = base;
                    lines[nb++] = x;
                    lines[nb++] = neck;
                    tips[nt++] = x;
                    tips[nt++] = neck - sign;
                    tips[nt++] = x;
                    tips[nt++] = tip;
                    float offset = thick / 2f - radius;
                    corners[nc++] = x - offset;
                    corners[nc++] = neck;
                    corners[nc++] = x + offset;
                    corners[nc++] = neck;
                }
                if (nb == 0) {
                    continue;
                }
                if (colorMode == 0) {
                    paint.setColor(colors[layer]);
                }
                paint.setStrokeCap(Paint.Cap.BUTT);
                paint.setStrokeWidth(thick);
                canvas.drawLines(lines, 0, nb, paint);
                paint.setStrokeCap(Paint.Cap.ROUND);
                if (style == 1) {
                    paint.setStrokeWidth(thick);
                    canvas.drawPoints(corners, 0, nc, paint);
                } else {
                    paint.setStrokeCap(Paint.Cap.BUTT);
                    paint.setStrokeWidth(thick - 2f * radius);
                    canvas.drawLines(tips, 0, nt, paint);
                    paint.setStrokeCap(Paint.Cap.ROUND);
                    paint.setStrokeWidth(2f * radius);
                    canvas.drawPoints(corners, 0, nc, paint);
                }
            }
        }
    }
}
