// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.SystemClock;
import android.view.View;

import java.lang.reflect.Method;

/**
 * A soft halo in the accent around the round play button of the Succubus design, breathing with the music's low
 * end (RhythmTap, as SeekLine reads it). It is the transport view's background, so it lies under the buttons; the
 * player's layout does not clip its children, so it may reach past the view's own height. It asks for frames only
 * while the music plays and the halo still moves: no call from Python per frame.
 */
public final class PlayHalo {
    private static Method controllerInstance, paused;
    private static boolean pausedBroken;

    private PlayHalo() {
    }

    /** Puts the halo under view's buttons in color, or takes it away with color 0. */
    public static void attach(View view, int color) {
        if (view == null) {
            return;
        }
        Drawable current = view.getBackground();
        boolean ours = current != null && current.getClass().getName().equals(Halo.class.getName());
        if (color == 0) {
            if (ours) {
                view.setBackground(null);
            }
            return;
        }
        if (current != null && !ours) {
            return;  // something else lives there: leave it
        }
        Halo halo = current instanceof Halo ? (Halo) current : new Halo(view);
        if (halo.color != color) {
            halo.color = color;
            halo.shader = null;
        }
        if (current != halo) {
            view.setBackground(halo);
        }
        view.invalidate();
    }

    static boolean paused() {
        if (pausedBroken) {
            return false;
        }
        try {
            if (controllerInstance == null) {
                Class<?> type = Class.forName("org.telegram.messenger.MediaController", false, PlayHalo.class.getClassLoader());
                controllerInstance = type.getMethod("getInstance");
                paused = type.getMethod("isMessagePaused");
            }
            return (Boolean) paused.invoke(controllerInstance.invoke(null));
        } catch (Throwable error) {
            pausedBroken = true;
            return false;
        }
    }

    static final class Halo extends Drawable {
        static final float INNER = 0.7f;  // where the button's edge falls on the unit gradient at rest
        final View view;
        final float dp;
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Matrix matrix = new Matrix();
        int color;
        RadialGradient shader;
        float level;
        long lastFrame;

        Halo(View view) {
            this.view = view;
            dp = view.getResources().getDisplayMetrics().density;
        }

        @Override
        public void draw(Canvas canvas) {
            int h = view.getHeight();
            if (h <= 0 || color == 0) {
                return;
            }
            long now = SystemClock.uptimeMillis();
            float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
            lastFrame = now;
            boolean playing = !paused();
            float beat = 0f;
            if (playing) {
                float[] bands = SeekLine.bands();
                if (bands != null && bands.length > 0) {
                    int n = Math.max(1, bands.length / 4);
                    for (int i = 0; i < n; i++) {
                        beat += bands[i];
                    }
                    beat = Math.max(0f, Math.min(1f, beat / n));
                }
            }
            level += (beat - level) * Math.min(1f, dt * (beat > level ? 16f : 4f));
            if (shader == null) {
                shader = new RadialGradient(0f, 0f, 1f,
                        new int[]{SeekLine.alpha(color, 0.5f), SeekLine.alpha(color, 0.5f), SeekLine.alpha(color, 0.16f),
                                SeekLine.alpha(color, 0f)},
                        new float[]{0f, INNER, 0.84f, 1f}, Shader.TileMode.CLAMP);
            }
            float cx = view.getWidth() / 2f;
            float cy = h / 2f;
            // at rest the halo reaches some 14 dp past a 64 dp button; the beat breathes it out by a third more
            float reach = h / 2f / INNER * (1f + 0.3f * level);
            matrix.reset();
            matrix.setScale(reach, reach);
            matrix.postTranslate(cx, cy);
            shader.setLocalMatrix(matrix);
            paint.setShader(shader);
            paint.setAlpha(Math.round(255 * (0.75f + 0.25f * level)));
            canvas.drawCircle(cx, cy, reach, paint);
            if (playing && view.isShown() && (beat > 0.001f || level > 0.01f)) {
                view.postInvalidateOnAnimation();
            } else {
                lastFrame = 0;
            }
        }

        @Override
        public void setAlpha(int alpha) {
        }

        @Override
        public void setColorFilter(ColorFilter filter) {
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }
}
