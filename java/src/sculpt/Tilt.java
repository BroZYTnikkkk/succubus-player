// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.view.MotionEvent;
import android.view.View;
import android.view.animation.OvershootInterpolator;

/**
 * A card that leans under the finger (BroNik 2026-12-15, like Telegram's wallet card): pressed at a point, that point
 * goes in and the card turns towards it, a soft light follows the finger over it; let go, it springs back flat.
 * Every frame is here, in Java: Python only calls attach once with the card's view.
 */
public final class Tilt {
    private static final float MAX_DEGREES = 9f;

    private Tilt() {
    }

    /** card: the view that leans; it is wrapped in nothing, its parent keeps it. Returns nothing Python must hold. */
    public static void attach(final View card) {
        final float density = card.getResources().getDisplayMetrics().density;
        card.setCameraDistance(9000 * density);
        final Shine shine = new Shine(card);
        card.getOverlay().add(shine);
        card.setOnTouchListener((view, event) -> {
            int action = event.getActionMasked();
            float w = Math.max(1, view.getWidth());
            float h = Math.max(1, view.getHeight());
            if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_MOVE) {
                float nx = Math.max(-1f, Math.min(1f, (event.getX() / w - 0.5f) * 2f));
                float ny = Math.max(-1f, Math.min(1f, (event.getY() / h - 0.5f) * 2f));
                view.animate().cancel();
                long duration = action == MotionEvent.ACTION_DOWN ? 120 : 0;
                // the pressed side goes away from the eye
                view.animate().rotationY(-nx * MAX_DEGREES).rotationX(ny * MAX_DEGREES)
                        .scaleX(0.97f).scaleY(0.97f).setDuration(duration).setInterpolator(null).start();
                shine.at(event.getX(), event.getY(), 1f);
                return true;
            }
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                view.animate().rotationX(0).rotationY(0).scaleX(1f).scaleY(1f).setDuration(520)
                        .setInterpolator(new OvershootInterpolator(2.2f)).start();
                shine.fade();
                return true;
            }
            return true;
        });
    }

    /** The light under the finger: a white glow drawn over the card. */
    private static final class Shine extends android.graphics.drawable.Drawable {
        private final View card;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private float x, y, strength;
        private android.animation.ValueAnimator fader;

        Shine(View card) {
            this.card = card;
        }

        void at(float x, float y, float strength) {
            if (fader != null) {
                fader.cancel();
                fader = null;
            }
            this.x = x;
            this.y = y;
            this.strength = strength;
            setBounds(0, 0, card.getWidth(), card.getHeight());
            invalidateSelf();
            card.invalidate();
        }

        void fade() {
            fader = android.animation.ValueAnimator.ofFloat(strength, 0f);
            fader.setDuration(400);
            fader.addUpdateListener(a -> {
                strength = (float) a.getAnimatedValue();
                invalidateSelf();
                card.invalidate();
            });
            fader.start();
        }

        @Override
        public void draw(Canvas canvas) {
            if (strength <= 0.01f) {
                return;
            }
            float radius = Math.max(card.getWidth(), card.getHeight()) * 0.7f;
            int alpha = (int) (60 * strength);
            paint.setShader(new RadialGradient(x, y, radius, (alpha << 24) | 0xffffff, 0x00ffffff, Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, card.getWidth(), card.getHeight(), paint);
        }

        @Override
        public void setAlpha(int alpha) {
        }

        @Override
        public void setColorFilter(android.graphics.ColorFilter filter) {
        }

        @Override
        public int getOpacity() {
            return android.graphics.PixelFormat.TRANSLUCENT;
        }
    }
}
