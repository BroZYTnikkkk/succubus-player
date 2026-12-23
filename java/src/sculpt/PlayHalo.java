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
import android.view.View;

import java.lang.reflect.Method;

/**
 * A soft halo in the accent around the round play button of the Succubus design, breathing with the music's hits
 * (sculpt.Beat). It is the transport view's background, so it lies under the buttons; the
 * player's layout does not clip its children, so it may reach past the view's own height. It asks for frames only
 * while the music plays and the halo still moves: no call from Python per frame.
 */
public final class PlayHalo {
    private static Method controllerInstance, paused;
    private static boolean pausedBroken;

    private PlayHalo() {
    }

    /**
     * Puts the halo under view's buttons in color, or takes it away with color 0. beat: it breathes with the music;
     * off, it stays at its resting size.
     */
    public static void attach(View view, int color, boolean beat) {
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
        halo.beat = beat;
        Tint.to("play halo", halo == current ? halo.color : color, color, now -> {
            halo.color = now;
            halo.shader = null;
            halo.invalidateSelf();
        });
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
        boolean beat = true;
        RadialGradient shader;
        float level;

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
            boolean playing = !paused();
            level = beat ? Beat.hit() : 0f;
            if (shader == null) {
                shader = new RadialGradient(0f, 0f, 1f,
                        new int[]{SeekLine.alpha(color, 0.5f), SeekLine.alpha(color, 0.5f), SeekLine.alpha(color, 0.16f),
                                SeekLine.alpha(color, 0f)},
                        new float[]{0f, INNER, 0.84f, 1f}, Shader.TileMode.CLAMP);
            }
            float cx = view.getWidth() / 2f;
            float cy = h / 2f;
            // at rest the halo reaches some 14 dp past a 64 dp button; the beat breathes it out by a third more
            float reach = h / 2f / INNER * (1f + 0.35f * level);
            matrix.reset();
            matrix.setScale(reach, reach);
            matrix.postTranslate(cx, cy);
            shader.setLocalMatrix(matrix);
            paint.setShader(shader);
            paint.setAlpha(Math.round(255 * (0.75f + 0.25f * level)));
            canvas.drawCircle(cx, cy, reach, paint);
            if (beat && view.isShown() && (playing || Beat.moving())) {
                view.postInvalidateOnAnimation();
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
