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
        attachRound(card, 0f);
    }

    /** radius: px of the rounded corners the card and its glow are cut to (0: the background's own outline). */
    public static void attachRound(final View card, final float radius) {
        if (radius > 0) {
            card.setOutlineProvider(new android.view.ViewOutlineProvider() {
                @Override
                public void getOutline(View view, android.graphics.Outline outline) {
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radius);
                }
            });
        }
        final float density = card.getResources().getDisplayMetrics().density;
        card.setCameraDistance(9000 * density);
        card.setClipToOutline(true);  // the glow stays inside the rounded corners (it showed square past them)
        final Shine shine = new Shine(card);
        card.getOverlay().add(shine);
        final float laid = card.getRotation();  // how it lies untouched: a finger straightens it, letting go lays it back
        final float[] origin = new float[2];  // the card's place on screen, flat, taken as the finger lands
        card.setOnTouchListener((view, event) -> {
            int action = event.getActionMasked();
            float w = Math.max(1, view.getWidth());
            float h = Math.max(1, view.getHeight());
            if (action == MotionEvent.ACTION_DOWN) {
                // the scroll or the sheet around would take the finger as soon as it moves: the card keeps it
                if (view.getParent() != null) {
                    view.getParent().requestDisallowInterceptTouchEvent(true);
                }
                view.animate().cancel();
                // the flat card's corner: the parent's place plus its box (the card's own place sees its turn)
                int[] at = new int[2];
                View parent = (View) view.getParent();
                parent.getLocationOnScreen(at);
                origin[0] = at[0] + view.getLeft() + view.getTranslationX();
                origin[1] = at[1] + view.getTop() + view.getTranslationY();
            }
            if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_MOVE) {
                // where the finger is on the flat card: the raw point, not getX, which turns with the card
                float x = event.getRawX() - origin[0];
                float y = event.getRawY() - origin[1];
                float nx = Math.max(-1f, Math.min(1f, (x / w - 0.5f) * 2f));
                float ny = Math.max(-1f, Math.min(1f, (y / h - 0.5f) * 2f));
                // the pressed side sinks away from the eye (BroNik 2026-12-15: it came toward the finger before)
                float rx = -ny * MAX_DEGREES;
                float ry = nx * MAX_DEGREES;
                if (action == MotionEvent.ACTION_DOWN) {
                    view.animate().rotation(0).rotationX(rx).rotationY(ry).scaleX(0.97f).scaleY(0.97f).setDuration(160)
                            .setInterpolator(new android.view.animation.DecelerateInterpolator()).start();
                } else {
                    view.animate().cancel();
                    view.setRotation(0);
                    view.setRotationX(rx);
                    view.setRotationY(ry);
                    view.setScaleX(0.97f);
                    view.setScaleY(0.97f);
                }
                shine.at(Math.max(0, Math.min(w, x)), Math.max(0, Math.min(h, y)), 1f);
                return true;
            }
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                view.animate().rotation(laid).rotationX(0).rotationY(0).scaleX(1f).scaleY(1f).setDuration(520)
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
