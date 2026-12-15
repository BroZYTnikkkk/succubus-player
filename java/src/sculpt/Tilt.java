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
 *
 * The card's surface (its finish) is one of four (BroNik 2026-12-15, to choose from and to keep as card designs):
 * GLASS a soft sheen and a light under the finger; METAL brushed lines and a band of light across them that follows
 * the lean; HOLO a rainbow foil that shifts with the finger; GLOSS a sharp glare that runs over it.
 */
public final class Tilt {
    private static final float MAX_DEGREES = 9f;
    public static final int GLASS = 0, METAL = 1, HOLO = 2, GLOSS = 3;
    private static final java.util.WeakHashMap<View, Shine> SHINES = new java.util.WeakHashMap<>();
    private static android.graphics.Bitmap brushed;

    /** The card's finish, by number (GLASS..GLOSS); a card not attached is left as it is. */
    public static void setFinish(View card, int style) {
        Shine shine = SHINES.get(card);
        if (shine != null) {
            shine.style = style;
            shine.refresh();
        }
    }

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
        SHINES.put(card, shine);
        card.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> shine.refresh());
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

    /** Brushed metal: thin horizontal streaks, light and dark, made once. */
    private static android.graphics.Bitmap brushed() {
        if (brushed == null) {
            int w = 256, h = 96;
            int[] pixels = new int[w * h];
            java.util.Random random = new java.util.Random(11);
            for (int y = 0; y < h; y++) {
                int row = random.nextInt(34);
                boolean light = random.nextBoolean();
                for (int x = 0; x < w; x++) {
                    int a = Math.max(0, Math.min(255, row + random.nextInt(10) - 5));
                    pixels[y * w + x] = (a << 24) | (light ? 0xffffff : 0x000000);
                }
            }
            brushed = android.graphics.Bitmap.createBitmap(pixels, w, h, android.graphics.Bitmap.Config.ARGB_8888);
        }
        return brushed;
    }

    /** The card's finish, drawn over it: still when the card rests, moving with the finger while it is held. */
    private static final class Shine extends android.graphics.drawable.Drawable {
        private final View card;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint grain = new Paint(Paint.FILTER_BITMAP_FLAG);
        int style = GLASS;
        private float x = -1, y = -1, strength;
        private android.animation.ValueAnimator fader;

        Shine(View card) {
            this.card = card;
            grain.setShader(new android.graphics.BitmapShader(brushed(), Shader.TileMode.REPEAT, Shader.TileMode.REPEAT));
        }

        void refresh() {
            setBounds(0, 0, card.getWidth(), card.getHeight());
            invalidateSelf();
            card.invalidate();
        }

        void at(float x, float y, float strength) {
            if (fader != null) {
                fader.cancel();
                fader = null;
            }
            this.x = x;
            this.y = y;
            this.strength = strength;
            refresh();
        }

        /** Let go: the light dies down and slides back to where it rests. */
        void fade() {
            final float fromX = x, fromY = y, from = strength;
            fader = android.animation.ValueAnimator.ofFloat(1f, 0f);
            fader.setDuration(520);
            fader.setInterpolator(new android.view.animation.DecelerateInterpolator());
            fader.addUpdateListener(a -> {
                float t = (float) a.getAnimatedValue();
                strength = from * t;
                x = restX() + (fromX - restX()) * t;
                y = restY() + (fromY - restY()) * t;
                refresh();
            });
            fader.start();
        }

        private float restX() {
            return card.getWidth() * 0.28f;
        }

        private float restY() {
            return card.getHeight() * 0.22f;
        }

        @Override
        public void draw(Canvas canvas) {
            float w = card.getWidth(), h = card.getHeight();
            if (w <= 0 || h <= 0) {
                return;
            }
            if (x < 0) {
                x = restX();
                y = restY();
            }
            paint.setXfermode(null);
            switch (style) {
                case METAL: {
                    canvas.drawRect(0, 0, w, h, grain);
                    // a band of light across the streaks, where the finger is (at rest, a little to the left)
                    float half = w * 0.32f;
                    int a = (int) (34 + 60 * strength);
                    paint.setShader(new android.graphics.LinearGradient(x - half, 0, x + half, 0,
                            new int[]{0x00ffffff, (a << 24) | 0xffffff, 0x00ffffff}, null, Shader.TileMode.CLAMP));
                    canvas.drawRect(0, 0, w, h, paint);
                    break;
                }
                case HOLO: {
                    // a rainbow over the card, its colors shifting as the finger moves
                    int a = (int) (46 + 70 * strength);
                    int[] rainbow = {0xff4d6b, 0xffc94d, 0x6bff8f, 0x4dd8ff, 0x8a6bff, 0xff6bd6, 0xff4d6b};
                    int[] colors = new int[rainbow.length];
                    for (int i = 0; i < rainbow.length; i++) {
                        colors[i] = (a << 24) | rainbow[i];
                    }
                    float shift = (x / w + y / h) * w * 0.9f;
                    android.graphics.LinearGradient foil = new android.graphics.LinearGradient(0, 0, w * 0.9f, h * 0.9f,
                            colors, null, Shader.TileMode.MIRROR);
                    android.graphics.Matrix move = new android.graphics.Matrix();
                    move.setTranslate(shift, shift * 0.4f);
                    foil.setLocalMatrix(move);
                    paint.setShader(foil);
                    paint.setXfermode(new android.graphics.PorterDuffXfermode(android.graphics.PorterDuff.Mode.SCREEN));
                    canvas.drawRect(0, 0, w, h, paint);
                    paint.setXfermode(null);
                    if (strength > 0.01f) {
                        float radius = Math.max(w, h) * 0.45f;
                        paint.setShader(new RadialGradient(x, y, radius, ((int) (70 * strength) << 24) | 0xffffff,
                                0x00ffffff, Shader.TileMode.CLAMP));
                        canvas.drawRect(0, 0, w, h, paint);
                    }
                    break;
                }
                case GLOSS: {
                    // a sharp glare along the diagonal, sliding with the finger
                    float p = 0.12f + 0.76f * Math.max(0f, Math.min(1f, (x / w + y / h) / 2f));
                    int a = (int) (60 + 70 * strength);
                    paint.setShader(new android.graphics.LinearGradient(0, 0, w, h,
                            new int[]{0x0cffffff, 0x00ffffff, (a << 24) | 0xffffff, 0x00ffffff, 0x00ffffff},
                            new float[]{0f, Math.max(0.001f, p - 0.1f), p, Math.min(0.999f, p + 0.05f), 1f},
                            Shader.TileMode.CLAMP));
                    canvas.drawRect(0, 0, w, h, paint);
                    break;
                }
                default: {
                    // frosted glass: a soft sheen at the top, a light under the finger
                    paint.setShader(new android.graphics.LinearGradient(0, 0, 0, h * 0.5f, 0x22ffffff, 0x00ffffff,
                            Shader.TileMode.CLAMP));
                    canvas.drawRect(0, 0, w, h, paint);
                    if (strength > 0.01f) {
                        float radius = Math.max(w, h) * 0.7f;
                        paint.setShader(new RadialGradient(x, y, radius, ((int) (60 * strength) << 24) | 0xffffff,
                                0x00ffffff, Shader.TileMode.CLAMP));
                        canvas.drawRect(0, 0, w, h, paint);
                    }
                }
            }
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
