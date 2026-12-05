// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.FrameLayout;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * The mini player's visualizer: a row of bars that reads exteraGram's band levels (RhythmTap -> RhythmAnalyzer
 * .bandLevel) and paints itself on every frame while music plays, with no call from Python per frame. Paused, the
 * bars fall to nothing and the view stops asking for frames.
 *
 * Static state only: Python cannot hold objects of this DEX across a reinstall. Python gives it a plain FrameLayout
 * to live in (attach) and its look (style); there is one mini player at a time.
 */
public final class MiniViz {

    private static Strip strip;
    private static int barCount = 28;
    private static float fill = 1f;  // how much of the view's height the loudest bar takes
    private static int color = 0xffffffff;
    private static boolean fromTop;  // bars hang from the top edge instead of standing on the bottom one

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

    /** count: bars; fill: 0..1 of the height; color: ARGB; top: hang from the top edge. */
    public static void style(int count, float fillAmount, int argb, boolean top) {
        barCount = Math.max(4, Math.min(64, count));
        fill = Math.max(0.1f, Math.min(1f, fillAmount));
        color = argb;
        fromTop = top;
        if (strip != null) {
            strip.paint.setColor(color);
            strip.invalidate();
        }
    }

    /** The mini player is shown again or the song changed: draw now even if it was resting. */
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

    private static float[] bands() {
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
        final RectF bar = new RectF();
        float[] shown = new float[0];
        float[] peaks = new float[0];
        long last;

        Strip(Context context) {
            super(context);
            paint.setColor(color);
            setWillNotDraw(false);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            int count = barCount;
            if (shown.length != count) {
                shown = new float[count];
                peaks = new float[count];
                java.util.Arrays.fill(peaks, 0.08f);
            }
            long now = SystemClock.uptimeMillis();
            float dt = last == 0 ? 0.016f : Math.min(0.1f, (now - last) / 1000f);
            last = now;
            float[] levels = bands();
            boolean moving = false;
            for (int i = 0; i < count; i++) {
                float target = 0f;
                if (levels != null && levels.length > 0) {
                    // the low bands are the first ones; each bar takes the band under its place
                    int band = Math.min(levels.length - 1, (int) ((i + 0.5f) * levels.length / count));
                    float level = Math.max(0f, levels[band]);
                    peaks[i] = Math.max(level, peaks[i] * (1f - 0.35f * dt));
                    target = Math.min(1f, level / Math.max(0.08f, peaks[i]));
                }
                float value = shown[i];
                value = target > value ? value + (target - value) * Math.min(1f, dt * 22f)
                        : Math.max(target, value - dt * 2.4f);
                shown[i] = value;
                if (value > 0.004f || target > 0.004f) {
                    moving = true;
                }
            }
            float width = getWidth();
            float height = getHeight();
            if (width <= 0 || height <= 0) {
                return;
            }
            float step = width / count;
            float thick = Math.max(2f, step * 0.56f);
            float radius = thick / 2f;
            float tallest = height * fill;
            for (int i = 0; i < count; i++) {
                float h = Math.max(thick, shown[i] * tallest);
                float x = i * step + (step - thick) / 2f;
                if (fromTop) {
                    bar.set(x, 0f, x + thick, h);
                } else {
                    bar.set(x, height - h, x + thick, height);
                }
                canvas.drawRoundRect(bar, radius, radius, paint);
            }
            if (moving || levels != null) {
                postInvalidateOnAnimation();
            } else {
                last = 0;
            }
        }
    }
}
