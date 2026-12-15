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
 * GLASS a soft sheen and a light under the finger; METAL a brushed (anodized) sheet, its light a band across the
 * streaks; HOLO a foil whose colors swirl and turn with the lean, glitter flashing in it; GLOSS a lacquer that
 * reflects a softbox. The material lies under the card's text (a layer of its background); only a glare that sits
 * on top of everything (gloss, glass) is drawn over it.
 */
public final class Tilt {
    private static final float MAX_DEGREES = 9f;
    public static final int GLASS = 0, METAL = 1, HOLO = 2, GLOSS = 3;
    private static final java.util.WeakHashMap<View, Shine> SHINES = new java.util.WeakHashMap<>();
    /** The card's own background, before a finish was laid under its text. */
    private static final java.util.WeakHashMap<View, android.graphics.drawable.Drawable> PLAIN =
            new java.util.WeakHashMap<>();

    /** The card's finish, by number (GLASS..GLOSS); a card not attached is left as it is. */
    public static void setFinish(View card, int style) {
        Shine shine = SHINES.get(card);
        if (shine == null) {
            return;
        }
        shine.style = style;
        if (!PLAIN.containsKey(card)) {
            PLAIN.put(card, card.getBackground());
        }
        android.graphics.drawable.Drawable plain = PLAIN.get(card);
        int left = card.getPaddingLeft(), top = card.getPaddingTop();
        int right = card.getPaddingRight(), bottom = card.getPaddingBottom();
        card.setBackground(plain == null ? shine.under : new android.graphics.drawable.LayerDrawable(
                new android.graphics.drawable.Drawable[]{plain, shine.under}));
        card.setPadding(left, top, right, bottom);  // a new background may bring its own padding
        shine.words.clear();
        engrave(card, style == METAL, card.getResources().getDisplayMetrics().density, shine.words);
        // each part of the card drawn once into its own layer: under the finger the card is redrawn every frame, and
        // the words' glow must not be drawn again each time
        if (card instanceof android.view.ViewGroup) {
            android.view.ViewGroup group = (android.view.ViewGroup) card;
            for (int i = 0; i < group.getChildCount(); i++) {
                group.getChildAt(i).setLayerType(style == METAL ? View.LAYER_TYPE_HARDWARE : View.LAYER_TYPE_NONE, null);
            }
        }
        shine.refresh();
    }

    /**
     * Words on metal are pressed into the sheet (Shine.drawPressedWords); their ink stays clean (BroNik 2026-12-15: no
     * metal noise on the words). Off for the other finishes.
     */
    private static void engrave(View view, boolean on, float density, java.util.List<android.widget.TextView> words) {
        if (view instanceof android.widget.TextView) {
            android.widget.TextView text = (android.widget.TextView) view;
            int ink = text.getCurrentTextColor();
            boolean dark = android.graphics.Color.luminance(ink | 0xff000000) < 0.4f;
            if (on) {
                words.add(text);
            }
            // a faint glow of the ink round the letters: their edges were hard (BroNik 2026-12-15)
            int glowColor = (ink & 0x00ffffff) | 0x40000000;
            text.setShadowLayer(on ? 2.2f * density : 0, 0, 0, on ? glowColor : 0);
            text.getPaint().setShader(null);
            // a hair heavier on metal, to read through the inset (BroNik 2026-12-15)
            text.getPaint().setStyle(on ? Paint.Style.FILL_AND_STROKE : Paint.Style.FILL);
            text.getPaint().setStrokeWidth(on ? 0.35f * density : 0f);
            text.invalidate();
        } else if (view instanceof android.view.ViewGroup) {
            android.view.ViewGroup group = (android.view.ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                engrave(group.getChildAt(i), on, density, words);
            }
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
        // drawn flat into its own layer, and that picture is what leans: drawn in perspective, every letter had to be
        // made anew each frame (hundreds of glyph uploads, 80 ms frames under the finger, BroNik 2026-12-15)
        card.setLayerType(View.LAYER_TYPE_HARDWARE, null);
        final Shine shine = new Shine(card);
        shine.radius = radius;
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

    /**
     * The card's cover: drawn rounded by itself (an outline clip is lost when the card is drawn into a picture to
     * share, its corners came out square), and its colors spread soft into a glow that lights the metal round it.
     */
    public static void setCover(View card, android.widget.ImageView cover, android.graphics.Bitmap picture) {
        if (picture == null) {
            return;
        }
        float density = card.getResources().getDisplayMetrics().density;
        cover.setImageDrawable(new CoverDrawable(picture, 8 * density));
        Shine shine = SHINES.get(card);
        if (shine == null) {
            return;
        }
        // the glow: the cover at 40 x 40 in a 64 x 64 square, blurred; stretched over the cover and 30% round it
        android.graphics.Bitmap glow = android.graphics.Bitmap.createBitmap(64, 64,
                android.graphics.Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(glow);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        android.graphics.BitmapShader shader = new android.graphics.BitmapShader(picture, Shader.TileMode.CLAMP,
                Shader.TileMode.CLAMP);
        android.graphics.Matrix m = new android.graphics.Matrix();
        float side = Math.min(picture.getWidth(), picture.getHeight());
        m.setTranslate(-(picture.getWidth() - side) / 2f, -(picture.getHeight() - side) / 2f);
        m.postScale(40f / side, 40f / side);
        m.postTranslate(12, 12);
        shader.setLocalMatrix(m);
        paint.setShader(shader);
        paint.setMaskFilter(new android.graphics.BlurMaskFilter(7f, android.graphics.BlurMaskFilter.Blur.NORMAL));
        canvas.drawRoundRect(12, 12, 52, 52, 4, 4, paint);
        shine.glow = glow;
        shine.refresh();
    }

    /** A picture center-cropped into a rounded square, by itself (no outline needed). */
    private static final class CoverDrawable extends android.graphics.drawable.Drawable {
        private final android.graphics.Bitmap picture;
        private final float radius;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final android.graphics.Matrix matrix = new android.graphics.Matrix();

        CoverDrawable(android.graphics.Bitmap picture, float radius) {
            this.picture = picture;
            this.radius = radius;
            paint.setShader(new android.graphics.BitmapShader(picture, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP));
        }

        @Override
        protected void onBoundsChange(android.graphics.Rect bounds) {
            float scale = Math.max(bounds.width() / (float) picture.getWidth(),
                    bounds.height() / (float) picture.getHeight());
            matrix.setScale(scale, scale);
            matrix.postTranslate(bounds.left + (bounds.width() - picture.getWidth() * scale) / 2f,
                    bounds.top + (bounds.height() - picture.getHeight() * scale) / 2f);
            paint.getShader().setLocalMatrix(matrix);
        }

        @Override
        public void draw(Canvas canvas) {
            android.graphics.Rect b = getBounds();
            canvas.drawRoundRect(b.left, b.top, b.right, b.bottom, radius, radius, paint);
        }

        @Override
        public void setAlpha(int alpha) {
            paint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(android.graphics.ColorFilter filter) {
            paint.setColorFilter(filter);
        }

        @Override
        public int getOpacity() {
            return android.graphics.PixelFormat.TRANSLUCENT;
        }
    }

    /**
     * The card as a picture to share: flat, its corners round, on a backdrop of its own colors with a soft shadow
     * under it (a photo in Telegram has no transparency: round corners alone came out with square ones round them).
     */
    public static android.graphics.Bitmap snapshot(View card, int backTop, int backBottom) {
        int w = card.getWidth(), h = card.getHeight();
        if (w <= 0 || h <= 0) {
            return null;
        }
        float density = card.getResources().getDisplayMetrics().density;
        int margin = (int) (28 * density);
        Shine shine = SHINES.get(card);
        float radius = shine != null && shine.radius > 0 ? shine.radius : 10 * density;
        android.graphics.Bitmap out = android.graphics.Bitmap.createBitmap(w + 2 * margin, h + 2 * margin,
                android.graphics.Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(out);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setShader(new android.graphics.LinearGradient(0, 0, out.getWidth(), out.getHeight(), backTop,
                backBottom, Shader.TileMode.CLAMP));
        canvas.drawRect(0, 0, out.getWidth(), out.getHeight(), paint);
        paint.setShader(null);
        paint.setColor(0x73000000);
        paint.setMaskFilter(new android.graphics.BlurMaskFilter(12 * density, android.graphics.BlurMaskFilter.Blur.NORMAL));
        canvas.drawRoundRect(margin, margin + 6 * density, margin + w, margin + h + 6 * density, radius, radius, paint);
        canvas.save();
        canvas.translate(margin, margin);
        android.graphics.Path round = new android.graphics.Path();
        round.addRoundRect(0, 0, w, h, radius, radius, android.graphics.Path.Direction.CW);
        canvas.clipPath(round);
        card.draw(canvas);
        canvas.restore();
        return out;
    }

    // -- the finishes' own surfaces, made once per card size ---------------------------------------------------

    /** A box blur along each row, radius r, in place (wrapping at the ends, as a brushed sheet would). */
    private static void blurRows(float[] v, int w, int h, int r) {
        float[] row = new float[w];
        for (int y = 0; y < h; y++) {
            int o = y * w;
            float sum = 0;
            for (int i = -r; i <= r; i++) {
                sum += v[o + ((i % w) + w) % w];
            }
            for (int x = 0; x < w; x++) {
                row[x] = sum / (2 * r + 1);
                sum += v[o + (x + r + 1) % w] - v[o + ((x - r) % w + w) % w];
            }
            System.arraycopy(row, 0, v, o, w);
        }
    }

    private static void normalize(float[] v) {
        double mean = 0, square = 0;
        for (float f : v) {
            mean += f;
        }
        mean /= v.length;
        for (float f : v) {
            square += (f - mean) * (f - mean);
        }
        float sd = (float) Math.sqrt(square / v.length) + 1e-6f;
        for (int i = 0; i < v.length; i++) {
            v[i] = (float) ((v[i] - mean) / sd);
        }
    }

    /**
     * Brushed metal: white noise pulled out along the rows (long streaks of every width, as a sanding pad leaves),
     * a little fine grain on top, rows of slightly different tone. Light streaks white, dark ones black, both faint.
     */
    static android.graphics.Bitmap brushed(int w, int h) {
        java.util.Random random = new java.util.Random(23);
        float[] coarse = new float[w * h];
        for (int i = 0; i < coarse.length; i++) {
            coarse[i] = random.nextFloat() * 2 - 1;
        }
        float[] fine = coarse.clone();
        blurRows(coarse, w, h, Math.max(6, w / 10));
        blurRows(coarse, w, h, Math.max(3, w / 20));
        blurRows(fine, w, h, Math.max(2, w / 60));
        normalize(coarse);
        normalize(fine);
        float[] tone = new float[h];  // whole rows a touch lighter or darker: the pad's passes
        float drift = 0;
        for (int y = 0; y < h; y++) {
            drift = drift * 0.5f + (random.nextFloat() * 2 - 1) * 0.35f;
            tone[y] = drift;
        }
        int[] pixels = new int[w * h];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int i = y * w + x;
                float v = coarse[i] * 0.45f + fine[i] * 0.55f + tone[y] * 0.12f + (random.nextFloat() - 0.5f) * 0.08f;
                int a = (int) Math.min(255, Math.abs(v) * (v > 0 ? 21 : 13));  // BroNik 2026-12-15: quieter
                pixels[i] = (a << 24) | (v > 0 ? 0xffffff : 0x000000);
            }
        }
        return android.graphics.Bitmap.createBitmap(pixels, w, h, android.graphics.Bitmap.Config.ARGB_8888);
    }

    /** Smooth value noise in 0..1 over a w x h grid, `cells` cells across, two octaves. */
    private static float[] smoothNoise(int w, int h, int cells, long seed) {
        java.util.Random random = new java.util.Random(seed);
        int gw = cells + 2, gh = cells * h / Math.max(1, w) + 3;
        float[] grid = new float[gw * gh];
        for (int i = 0; i < grid.length; i++) {
            grid[i] = random.nextFloat();
        }
        float[] out = new float[w * h];
        float step = (float) w / cells;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                float gx = x / step, gy = y / step;
                int ix = (int) gx, iy = (int) gy;
                float fx = gx - ix, fy = gy - iy;
                fx = fx * fx * (3 - 2 * fx);
                fy = fy * fy * (3 - 2 * fy);
                float a = grid[iy * gw + ix], b = grid[iy * gw + ix + 1];
                float c = grid[(iy + 1) * gw + ix], d = grid[(iy + 1) * gw + ix + 1];
                out[y * w + x] = a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
            }
        }
        return out;
    }

    /**
     * Holographic foil, its colors: rainbow stripes running across the card at a slant, bent by two octaves of smooth
     * noise as real foil bends them. Turned by a hue rotation when drawn, they run through the colors.
     */
    static android.graphics.Bitmap foil(int w, int h) {
        float[] broad = smoothNoise(w, h, 3, 11);
        float[] fine = smoothNoise(w, h, 6, 12);
        int[] pixels = new int[w * h];
        float[] hsv = {0, 0.6f, 1f};
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int i = y * w + x;
                float phase = (x * 0.55f + y) / (h * 0.3f) + broad[i] * 0.5f + fine[i] * 0.25f;
                hsv[0] = ((phase * 360f) % 360f + 360f) % 360f;
                pixels[i] = android.graphics.Color.HSVToColor(hsv);
            }
        }
        return android.graphics.Bitmap.createBitmap(pixels, w, h, android.graphics.Bitmap.Config.ARGB_8888);
    }

    /** Glitter in the foil: small flakes, each its own pale color, some a cross of four points. */
    static android.graphics.Bitmap flakes(int w, int h, float density, long seed) {
        java.util.Random random = new java.util.Random(seed);
        int[] pixels = new int[w * h];
        int count = (int) (w * h / (320 * density * density));  // BroNik 2026-12-15: far too many before
        float[] hsv = {0, 0.3f, 1f};
        for (int n = 0; n < count; n++) {
            int cx = random.nextInt(w), cy = random.nextInt(h);
            hsv[0] = random.nextFloat() * 360f;
            int color = android.graphics.Color.HSVToColor(hsv) & 0xffffff;
            int peak = 150 + random.nextInt(106);
            int arm = random.nextFloat() < 0.15f ? Math.max(2, (int) (2.2f * density)) : Math.max(1, (int) (0.7f * density));
            for (int k = -arm; k <= arm; k++) {
                int a = peak * (arm + 1 - Math.abs(k)) / (arm + 1);
                plot(pixels, w, h, cx + k, cy, a, color);
                plot(pixels, w, h, cx, cy + k, a, color);
            }
        }
        return android.graphics.Bitmap.createBitmap(pixels, w, h, android.graphics.Bitmap.Config.ARGB_8888);
    }

    private static void plot(int[] pixels, int w, int h, int x, int y, int a, int color) {
        if (x < 0 || y < 0 || x >= w || y >= h) {
            return;
        }
        int old = pixels[y * w + x] >>> 24;
        if (a > old) {
            pixels[y * w + x] = (a << 24) | color;
        }
    }

    /** A hue rotation by degrees (the usual luminance-keeping matrix), alpha untouched. */
    static android.graphics.ColorMatrixColorFilter hueTurn(float degrees) {
        double r = Math.toRadians(degrees);
        float c = (float) Math.cos(r), s = (float) Math.sin(r);
        return new android.graphics.ColorMatrixColorFilter(new float[]{
                0.213f + c * 0.787f - s * 0.213f, 0.715f - c * 0.715f - s * 0.715f, 0.072f - c * 0.072f + s * 0.928f, 0, 0,
                0.213f - c * 0.213f + s * 0.143f, 0.715f + c * 0.285f + s * 0.140f, 0.072f - c * 0.072f - s * 0.283f, 0, 0,
                0.213f - c * 0.213f - s * 0.787f, 0.715f - c * 0.715f + s * 0.715f, 0.072f + c * 0.928f + s * 0.072f, 0, 0,
                0, 0, 0, 1, 0});
    }

    /** The card's finish: its material under the text (`under`), and the glare over everything (this). */
    private static final class Shine extends android.graphics.drawable.Drawable {
        private final View card;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final android.graphics.PorterDuffXfermode screen =
                new android.graphics.PorterDuffXfermode(android.graphics.PorterDuff.Mode.SCREEN);
        private final android.graphics.Matrix matrix = new android.graphics.Matrix();
        int style = GLASS;
        float radius;
        android.graphics.Bitmap glow;  // the cover's colors spread soft, to light the metal round it
        private float x = -1, y = -1, strength;
        private android.animation.ValueAnimator fader;
        private android.graphics.Bitmap sheet, colors, glitter;  // made on first need, for this size
        private int madeW, madeH;
        final java.util.ArrayList<android.widget.TextView> words = new java.util.ArrayList<>();
        private final android.graphics.Rect coverBox = new android.graphics.Rect();
        private final android.graphics.Path coverPath = new android.graphics.Path();
        /** The material, a layer of the card's background (under the text). */
        final android.graphics.drawable.Drawable under = new android.graphics.drawable.Drawable() {
            @Override
            public void draw(Canvas canvas) {
                drawUnder(canvas);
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
        };

        Shine(View card) {
            this.card = card;
        }

        void refresh() {
            setBounds(0, 0, card.getWidth(), card.getHeight());
            invalidateSelf();
            under.invalidateSelf();
            card.invalidate();
        }

        private android.animation.ValueAnimator riser;
        private float goalX, goalY, goal;

        /**
         * The light under the finger. On a touch it glides there and comes up over a quarter of a second, then
         * follows the finger directly (it jumped to the finger at full strength before).
         */
        void at(float x, float y, float strength) {
            if (fader != null) {
                fader.cancel();
                fader = null;
            }
            goalX = x;
            goalY = y;
            goal = strength;
            if (riser != null && riser.isRunning()) {
                return;  // the glide reads the goal as it goes
            }
            if (this.strength < strength - 0.05f) {
                place();
                final float fromX = this.x, fromY = this.y, from = this.strength;
                riser = android.animation.ValueAnimator.ofFloat(0f, 1f);
                riser.setDuration(260);
                riser.setInterpolator(new android.view.animation.DecelerateInterpolator(1.6f));
                riser.addUpdateListener(a -> {
                    float t = (float) a.getAnimatedValue();
                    this.x = fromX + (goalX - fromX) * t;
                    this.y = fromY + (goalY - fromY) * t;
                    this.strength = from + (goal - from) * t;
                    refresh();
                });
                riser.start();
                return;
            }
            this.x = x;
            this.y = y;
            this.strength = strength;
            refresh();
        }

        /** Let go: the light dies down and slides back to where it rests. */
        void fade() {
            if (riser != null) {
                riser.cancel();
                riser = null;
            }
            final float fromX = x, fromY = y, from = strength;
            fader = android.animation.ValueAnimator.ofFloat(1f, 0f);
            fader.setDuration(620);
            fader.setInterpolator(new android.view.animation.DecelerateInterpolator(1.4f));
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
            return card.getWidth() * 0.3f;
        }

        private float restY() {
            return card.getHeight() * 0.25f;
        }

        /**
         * Where the light comes from, a unit vector in the card's plane: from the card's middle toward the light,
         * leaning up (a room's light is above), so at rest it falls from the upper left.
         */
        private float[] lightFrom() {
            int w = Math.max(1, card.getWidth()), h = Math.max(1, card.getHeight());
            float px = x < 0 ? restX() : x, py = y < 0 ? restY() : y;
            float lx = px / w - 0.5f, ly = py / h - 0.5f - 0.3f;
            float length = (float) Math.hypot(lx, ly);
            return length < 1e-3f ? new float[]{0, -1} : new float[]{lx / length, ly / length};
        }

        /**
         * Words pressed into the metal (BroNik 2026-12-15), from the letters' own shapes, so any font works, square or
         * round: inside each letter a shade along the edge toward the light (the rim's shadow) and a glint along the
         * far edge (the lit wall), both soft, as a groove with a rounded floor. Each is the letters less the letters
         * moved a little: toward the light's opposite for the shade, toward the light for the glint.
         */
        private void drawPressedWords(Canvas canvas, int w, int h) {
            if (words.isEmpty() || !(card instanceof android.view.ViewGroup)) {
                return;
            }
            float density = card.getResources().getDisplayMetrics().density;
            float[] l = lightFrom();
            android.graphics.PorterDuffXfermode cutter = new android.graphics.PorterDuffXfermode(
                    android.graphics.PorterDuff.Mode.DST_OUT);
            // the layers only as big as the words; no blur: a blurred mask on text is drawn as paths every frame (it
            // lagged under the finger, BroNik 2026-12-15). The softness is two steps of the cut instead.
            wordsArea.setEmpty();
            for (android.widget.TextView text : words) {
                if (text.getWidth() > 0 && text.getVisibility() == View.VISIBLE) {
                    wordBox.set(0, 0, text.getWidth(), text.getHeight());
                    ((android.view.ViewGroup) card).offsetDescendantRectToMyCoords(text, wordBox);
                    wordsArea.union(wordBox);
                }
            }
            if (wordsArea.isEmpty()) {
                return;
            }
            int pad = (int) (3 * density);
            wordsArea.inset(-pad, -pad);
            for (int pass = 0; pass < 2; pass++) {
                boolean shade = pass == 0;
                int layer = canvas.saveLayer(wordsArea.left, wordsArea.top, wordsArea.right, wordsArea.bottom, null);
                for (android.widget.TextView text : words) {
                    // as deep as the letters are thick: small words got a rim wider than their strokes, washed out
                    float size = text.getTextSize();
                    float shift = Math.max(0.5f * density, Math.min(1.4f * density, size * 0.045f));
                    float dx = (shade ? -l[0] : l[0]) * shift, dy = (shade ? -l[1] : l[1]) * shift;
                    float weight = Math.min(1f, size / (30f * density));  // small words: a lighter touch
                    boolean darkInk = android.graphics.Color.luminance(text.getCurrentTextColor() | 0xff000000) < 0.4f;
                    // a dark shade shows on light letters, a glint on dark ones; each still a little on the other
                    int alpha = shade ? (darkInk ? 0x55 : 0xa6) : (darkInk ? 0x80 : 0x38);
                    alpha = (int) (alpha * (0.55f + 0.45f * weight));
                    glyphs(canvas, text, alpha << 24 | (shade ? 0x000000 : 0xffffff), 0, 0, null, null);
                    glyphs(canvas, text, 0x80000000, dx * 0.5f, dy * 0.5f, cutter, null);
                    glyphs(canvas, text, 0xff000000, dx, dy, cutter, null);
                }
                canvas.restoreToCount(layer);
            }
        }

        private final android.graphics.Rect wordBox = new android.graphics.Rect();
        private final android.graphics.Rect wordsArea = new android.graphics.Rect();

        /** Draws a word's letters (its own layout and paint) where it stands on the card, moved by dx, dy. */
        private void glyphs(Canvas canvas, android.widget.TextView text, int color, float dx, float dy,
                android.graphics.Xfermode mode, android.graphics.MaskFilter filter) {
            android.text.Layout layout = text.getLayout();
            if (layout == null || text.getVisibility() != View.VISIBLE || text.getWidth() <= 0) {
                return;
            }
            wordBox.set(0, 0, text.getWidth(), text.getHeight());
            ((android.view.ViewGroup) card).offsetDescendantRectToMyCoords(text, wordBox);
            int top = text.getExtendedPaddingTop();
            int gravity = text.getGravity() & android.view.Gravity.VERTICAL_GRAVITY_MASK;
            if (gravity != android.view.Gravity.TOP) {
                int box = text.getHeight() - top - text.getExtendedPaddingBottom();
                int room = box - layout.getHeight();
                if (room > 0) {
                    top += gravity == android.view.Gravity.BOTTOM ? room : room / 2;
                }
            }
            android.text.TextPaint ink = text.getPaint();
            float glowRadius = 0, glowDx = 0, glowDy = 0;
            int glowColor = 0;
            if (android.os.Build.VERSION.SDK_INT >= 29) {  // the letters' own shape, without their glow
                glowRadius = ink.getShadowLayerRadius();
                glowDx = ink.getShadowLayerDx();
                glowDy = ink.getShadowLayerDy();
                glowColor = ink.getShadowLayerColor();
                ink.clearShadowLayer();
            }
            int oldColor = ink.getColor();
            android.graphics.Xfermode oldMode = ink.getXfermode();
            android.graphics.MaskFilter oldFilter = ink.getMaskFilter();
            ink.setColor(color);
            ink.setXfermode(mode);
            ink.setMaskFilter(filter);
            canvas.save();
            canvas.translate(wordBox.left + text.getCompoundPaddingLeft() - text.getScrollX() + dx,
                    wordBox.top + top - text.getScrollY() + dy);
            layout.draw(canvas);
            canvas.restore();
            ink.setColor(oldColor);
            ink.setXfermode(oldMode);
            ink.setMaskFilter(oldFilter);
            if (glowRadius > 0) {
                ink.setShadowLayer(glowRadius, glowDx, glowDy, glowColor);
            }
        }

        /** The cover on the card: its first picture. */
        private View cover() {
            return ImageViewFinder.first(card);
        }

        /**
         * The cover set into the metal in a cove (BroNik 2026-12-15: a rounded hollow): along each side a soft shade or
         * glint that eases off as the rounded wall flattens into the floor, the shade on the sides toward the light
         * (the rim hides them), the glint on the far ones; round the mouth the rim's own lit lip on the light's side.
         */
        private void drawRecess(Canvas canvas) {
            View picture = cover();
            if (picture == null || !(card instanceof android.view.ViewGroup) || picture.getWidth() <= 0) {
                return;
            }
            coverBox.set(0, 0, picture.getWidth(), picture.getHeight());
            ((android.view.ViewGroup) card).offsetDescendantRectToMyCoords(picture, coverBox);
            float density = card.getResources().getDisplayMetrics().density;
            float radius = 8 * density, depth = 11 * density;
            float left = coverBox.left, top = coverBox.top, right = coverBox.right, bottom = coverBox.bottom;
            coverPath.reset();
            coverPath.addRoundRect(left, top, right, bottom, radius, radius, android.graphics.Path.Direction.CW);
            float[] l = lightFrom();
            canvas.save();
            canvas.clipPath(coverPath);
            edge(canvas, left, top, right, top + depth, 0, -1, l, true);
            edge(canvas, left, bottom - depth, right, bottom, 0, 1, l, true);
            edge(canvas, left, top, left + depth, bottom, -1, 0, l, false);
            edge(canvas, right - depth, top, right, bottom, 1, 0, l, false);
            canvas.restore();
            // the mouth: a fine dark cut on its edge. A bright lip round it read as a raised frame, the cover seemed to
            // stand out of the card (BroNik 2026-12-15)
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(density);
            paint.setShader(null);
            paint.setColor(0x38000000);
            canvas.drawRoundRect(left, top, right, bottom, radius, radius, paint);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(0xff000000);
        }

        /** The cover's glow on the metal round it (under the cover and the words), a little stronger under the finger. */
        private void drawCoverGlow(Canvas canvas) {
            View picture = cover();
            if (glow == null || picture == null || !(card instanceof android.view.ViewGroup) || picture.getWidth() <= 0) {
                return;
            }
            coverBox.set(0, 0, picture.getWidth(), picture.getHeight());
            ((android.view.ViewGroup) card).offsetDescendantRectToMyCoords(picture, coverBox);
            float grow = coverBox.width() * 12f / 40f;
            paint.setShader(null);
            paint.setXfermode(screen);
            paint.setAlpha((int) (150 + 60 * strength));
            canvas.drawBitmap(glow, null, new android.graphics.RectF(coverBox.left - grow, coverBox.top - grow,
                    coverBox.right + grow, coverBox.bottom + grow), paint);
            paint.setXfermode(null);
            paint.setAlpha(255);
        }

        /** One side of the cove: full at the rim, eased off (the wall's curve) to nothing at the floor. */
        private void edge(Canvas canvas, float l0, float t0, float r0, float b0, int nx, int ny, float[] light,
                boolean across) {
            // both the rim's shade and the far wall's light on every side, each growing smoothly with how much the
            // side faces the light: a side no longer flips from shade to light (BroNik 2026-12-15: the light came on
            // at once there)
            float facing = nx * light[0] + ny * light[1];
            int shadow = (int) (26 + 124 * smooth((facing + 0.35f) / 1.35f));
            int lit = (int) ((8 + 36 * strength) * smooth(-facing));
            float x0 = nx > 0 ? r0 : l0, y0 = ny > 0 ? b0 : t0;
            float x1 = nx > 0 ? l0 : nx < 0 ? r0 : l0, y1 = ny > 0 ? t0 : ny < 0 ? b0 : t0;
            if (across) {
                x1 = x0;
            } else {
                y1 = y0;
            }
            wall(canvas, l0, t0, r0, b0, x0, y0, x1, y1, shadow, 0x000000, 1f);
            if (lit > 0) {
                wall(canvas, l0, t0, r0, b0, x0, y0, x1, y1, lit, 0xffffff, 0.55f);
            }
        }

        private static float smooth(float t) {
            t = Math.max(0f, Math.min(1f, t));
            return t * t * (3 - 2 * t);
        }

        /** One wall of the cove: peak at the rim, eased off (the wall's curve) to nothing `reach` of the way in. */
        private void wall(Canvas canvas, float l0, float t0, float r0, float b0, float x0, float y0, float x1, float y1,
                int peak, int rgb, float reach) {
            int[] colors = new int[6];
            float[] at = new float[6];
            for (int i = 0; i < 6; i++) {
                float t = i / 5f;
                float r = Math.min(1f, t / reach);
                double ease = Math.pow(Math.cos(r * Math.PI / 2), 2.2);  // a quarter round: steep at the rim, flat below
                at[i] = t;
                colors[i] = ((int) (peak * ease) << 24) | rgb;
            }
            paint.setShader(new android.graphics.LinearGradient(x0, y0, x1, y1, colors, at, Shader.TileMode.CLAMP));
            canvas.drawRect(l0, t0, r0, b0, paint);
        }

        /** The light's place, 0..1 over the card; false while the card has no size. */
        private boolean place() {
            if (card.getWidth() <= 0 || card.getHeight() <= 0) {
                return false;
            }
            if (x < 0) {
                x = restX();
                y = restY();
            }
            return true;
        }

        /** The textures for this size: the brushed sheet, the foil's colors and its glitter. */
        private void make(int w, int h) {
            if (madeW != w || madeH != h) {
                sheet = colors = glitter = null;
                madeW = w;
                madeH = h;
            }
            float density = card.getResources().getDisplayMetrics().density;
            if (style == METAL && sheet == null) {
                sheet = brushed(Math.max(32, w), Math.max(32, h));
            }
            if (style == HOLO && colors == null) {
                colors = foil(Math.max(16, w / 4), Math.max(16, h / 4));
                glitter = flakes(w, h, density, 31);
            }
        }

        private android.graphics.BitmapShader stretched(android.graphics.Bitmap bitmap, int w, int h,
                Shader.TileMode mode) {
            android.graphics.BitmapShader shader = new android.graphics.BitmapShader(bitmap, mode, mode);
            android.graphics.Matrix m = new android.graphics.Matrix();
            m.setScale(w / (float) bitmap.getWidth(), h / (float) bitmap.getHeight());
            shader.setLocalMatrix(m);
            return shader;
        }

        private void fill(Canvas canvas, Shader shader, float w, float h) {
            paint.setShader(shader);
            canvas.drawRect(0, 0, w, h, paint);
        }

        private void reset() {
            paint.setXfermode(null);
            paint.setShader(null);
            paint.setColorFilter(null);
            paint.setAlpha(255);
        }

        void drawUnder(Canvas canvas) {
            if (!place()) {
                return;
            }
            int w = card.getWidth(), h = card.getHeight();
            float u = x / w, v = y / h;
            reset();
            if (style == METAL) {
                drawMetal(canvas, w, h, u);
                drawCoverGlow(canvas);
            } else if (style == HOLO) {
                drawHolo(canvas, w, h, u, v);
            } else if (style == GLOSS) {
                // a lacquer is deep: the color goes darker toward the bottom, a little lighter at the top
                fill(canvas, new android.graphics.LinearGradient(0, 0, 0, h, new int[]{0x14ffffff, 0x00000000,
                        0x30000000}, new float[]{0f, 0.35f, 1f}, Shader.TileMode.CLAMP), w, h);
            }
            reset();
        }

        @Override
        public void draw(Canvas canvas) {
            if (!place()) {
                return;
            }
            int w = card.getWidth(), h = card.getHeight();
            float u = x / w, v = y / h;
            reset();
            if (style == GLOSS) {
                drawGloss(canvas, w, h, u, v);
            } else if (style == GLASS) {
                drawGlass(canvas, w, h);
            } else if (android.os.Build.VERSION.SDK_INT >= 29) {
                printed(canvas, w, h, u, v);
            }
            if (style == METAL) {
                reset();
                drawRecess(canvas);
                reset();
                drawPressedWords(canvas, w, h);
            }
            reset();
        }

        /**
         * Metal and foil over what is on the card (BroNik 2026-12-15: the cover and the words looked stuck on): the
         * material's texture blended in by OVERLAY, which marks the middle tones (the cover) and leaves white and
         * dark letters nearly as they are, and the same light, weaker, so all of it catches the light together.
         */
        @android.annotation.TargetApi(29)
        private void printed(Canvas canvas, int w, int h, float u, float v) {
            if (style == METAL && sheet != null) {
                // only the sheen goes over the cover and the words, not the streaks (BroNik 2026-12-15)
                paint.setXfermode(screen);
                paint.setAlpha(255);
                fill(canvas, metalBand(w, u, 0.25f), w, h);
            } else if (style == HOLO && colors != null) {
                android.graphics.BitmapShader foil = stretched(colors, w, h, Shader.TileMode.CLAMP);
                Shader band = holoBand(w, h, u, v, 0.13f);
                float lift = 0.75f + 0.25f * strength;
                paint.setColorFilter(hueTurn(holoTurn(u, v)));
                paint.setBlendMode(android.graphics.BlendMode.OVERLAY);
                paint.setAlpha(15);
                fill(canvas, foil, w, h);
                paint.setAlpha((int) (77 * lift));
                fill(canvas, new android.graphics.ComposeShader(foil, band,
                        android.graphics.PorterDuff.Mode.DST_IN), w, h);
                paint.setBlendMode(null);
                paint.setColorFilter(null);
                paint.setXfermode(screen);
                android.graphics.BitmapShader flakes = stretched(glitter, w, h, Shader.TileMode.CLAMP);
                paint.setAlpha(38);
                fill(canvas, flakes, w, h);
                paint.setAlpha(217);
                fill(canvas, new android.graphics.ComposeShader(flakes, holoBand(w, h, u, v, 0.2f),
                        android.graphics.PorterDuff.Mode.DST_IN), w, h);
            }
        }

        private float holoTurn(float u, float v) {
            return (u * 0.9f + v * 0.6f) * 432f;
        }

        /** The band of light a brushed sheet throws back, across the streaks; scale: its strength. */
        private Shader metalBand(int w, float u, float scale) {
            float center = w * (0.15f + 0.7f * u);
            // BroNik 2026-12-15: it flared on a press; a brushed sheet's sheen is broad and only a little brighter
            float lift = (0.9f + 0.15f * strength) * scale;
            int core = (int) (62 * lift), mid = (int) (40 * lift), soft = (int) (16 * lift);
            return new android.graphics.LinearGradient(center - w * 0.5f, 0, center + w * 0.5f, 0,
                    new int[]{0x00ffffff, (soft << 24) | 0xffffff, (mid << 24) | 0xffffff, (core << 24) | 0xffffff,
                            (mid << 24) | 0xffffff, (soft << 24) | 0xffffff, 0x00ffffff},
                    new float[]{0f, 0.2f, 0.38f, 0.5f, 0.62f, 0.8f, 1f}, Shader.TileMode.CLAMP);
        }

        /**
         * Brushed metal, anodized in the card's own color: the sheet's streaks, then the light a brushed sheet throws
         * back, a band across the streaks, brighter in its core, a weaker one beside it, the streaks over the band
         * again so it breaks up along them; the sheet rolls away darker at the sides, a bright rim on top.
         */
        private void drawMetal(Canvas canvas, int w, int h, float u) {
            make(w, h);
            android.graphics.BitmapShader streaks = stretched(sheet, w, h, Shader.TileMode.REPEAT);
            // anodized: the cover's color stays (BroNik 2026-12-15, after the plain silver), only a little greyed, the
            // streaks quiet and fine so it does not read as wood
            if (android.os.Build.VERSION.SDK_INT >= 29) {
                paint.setBlendMode(android.graphics.BlendMode.SATURATION);
                paint.setColor(0xff808080);
                paint.setAlpha(70);
                canvas.drawRect(0, 0, w, h, paint);
                paint.setBlendMode(null);
                paint.setAlpha(255);
            }
            fill(canvas, new android.graphics.LinearGradient(0, 0, 0, h, 0x1cdfe4ea, 0x10101418,
                    Shader.TileMode.CLAMP), w, h);
            fill(canvas, streaks, w, h);
            float center = w * (0.15f + 0.7f * u);
            float lift = 0.9f + 0.15f * strength;
            paint.setXfermode(screen);
            fill(canvas, metalBand(w, u, 1f), w, h);
            float second = center + w * (u < 0.5f ? 0.38f : -0.38f);
            int faint = (int) (22 * lift);
            fill(canvas, new android.graphics.LinearGradient(second - w * 0.12f, 0, second + w * 0.12f, 0,
                    new int[]{0x00ffffff, (faint << 24) | 0xffffff, 0x00ffffff}, null, Shader.TileMode.CLAMP), w, h);
            paint.setXfermode(null);
            paint.setAlpha(110);
            fill(canvas, streaks, w, h);
            paint.setAlpha(255);
            fill(canvas, new android.graphics.LinearGradient(0, 0, w, 0,
                    new int[]{0x38000000, 0x00000000, 0x00000000, 0x38000000}, new float[]{0f, 0.18f, 0.82f, 1f},
                    Shader.TileMode.CLAMP), w, h);
            float rim = card.getResources().getDisplayMetrics().density * 1.5f;
            paint.setShader(new android.graphics.LinearGradient(0, 0, 0, rim, 0x70ffffff, 0x00ffffff,
                    Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, w, rim, paint);
        }

        /**
         * Holographic foil (BroNik 2026-12-15: a real holo card, not oil): the card mostly silver with a little of the
         * cover's color, the rainbow faint all over and bright in one slanted band of light that runs across the card
         * with the lean, the colors turning as it goes.
         */
        private void drawHolo(Canvas canvas, int w, int h, float u, float v) {
            make(w, h);
            if (android.os.Build.VERSION.SDK_INT >= 29) {
                paint.setBlendMode(android.graphics.BlendMode.SATURATION);
                paint.setColor(0xff808080);
                paint.setAlpha(140);
                canvas.drawRect(0, 0, w, h, paint);
                paint.setBlendMode(null);
                paint.setAlpha(255);
            }
            fill(canvas, new android.graphics.LinearGradient(0, 0, 0, h, 0x14ffffff, 0x08ffffff,
                    Shader.TileMode.CLAMP), w, h);
            android.graphics.BitmapShader foil = stretched(colors, w, h, Shader.TileMode.CLAMP);
            paint.setXfermode(screen);
            paint.setColorFilter(hueTurn(holoTurn(u, v)));
            paint.setAlpha(13);
            fill(canvas, foil, w, h);
            paint.setAlpha((int) (97 * (0.75f + 0.25f * strength)));
            fill(canvas, new android.graphics.ComposeShader(foil, holoBand(w, h, u, v, 0.13f),
                    android.graphics.PorterDuff.Mode.DST_IN), w, h);
            paint.setColorFilter(null);
            paint.setXfermode(null);
            paint.setAlpha(255);
            float rim = card.getResources().getDisplayMetrics().density * 1.5f;
            paint.setShader(new android.graphics.LinearGradient(0, 0, 0, rim, 0x60ffffff, 0x00ffffff,
                    Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, w, rim, paint);
        }

        /**
         * The band of light on foil: a soft slanted stripe (a bell across it, `width` of the card's diagonal to each
         * side), where the lean puts it.
         */
        private Shader holoBand(int w, int h, float u, float v, float width) {
            // d = (x / w * 0.55 + y / h) / 1.55 runs 0..1 over the card; the band is centred at d = c
            float c = 0.1f + 0.8f * (u * 0.4f + v * 0.6f);
            float gx = 0.55f / w / 1.55f, gy = 1f / h / 1.55f;
            float g2 = gx * gx + gy * gy;
            float from = c - 3 * width, to = c + 3 * width;
            int steps = 13;
            int[] colors = new int[steps];
            float[] at = new float[steps];
            for (int i = 0; i < steps; i++) {
                float k = -3f + 6f * i / (steps - 1);
                at[i] = (float) i / (steps - 1);
                colors[i] = ((int) (255 * Math.exp(-k * k)) << 24) | 0xffffff;
            }
            return new android.graphics.LinearGradient(gx * from / g2, gy * from / g2, gx * to / g2, gy * to / g2,
                    colors, at, Shader.TileMode.CLAMP);
        }

    /**
         * Gloss: a softbox reflected in clear lacquer. A band with crisp edges (brighter at its leading edge), a soft
         * bloom round it, a thin second strip behind; it runs over the card with the lean. A bright rim on top.
         */
        private void drawGloss(Canvas canvas, int w, int h, float u, float v) {
            float p = 0.18f + 0.64f * Math.max(0f, Math.min(1f, (u + v) / 2f));
            int lift = (int) (70 + 45 * strength);
            int bloom = lift / 5;
            float[] at = {0f, clamp(p - 0.30f), clamp(p - 0.10f), clamp(p - 0.088f), clamp(p + 0.07f),
                    clamp(p + 0.082f), clamp(p + 0.13f), clamp(p + 0.137f), clamp(p + 0.148f), clamp(p + 0.155f),
                    clamp(p + 0.32f), 1f};
            int[] colors = {0x00ffffff, 0x00ffffff, (bloom << 24) | 0xffffff, (lift << 24) | 0xffffff,
                    ((lift * 3 / 5) << 24) | 0xffffff, (bloom << 24) | 0xffffff, ((bloom / 2) << 24) | 0xffffff,
                    ((lift * 2 / 3) << 24) | 0xffffff, ((lift * 2 / 3) << 24) | 0xffffff, ((bloom / 2) << 24) | 0xffffff,
                    0x00ffffff, 0x00ffffff};
            paint.setXfermode(screen);
            fill(canvas, new android.graphics.LinearGradient(0, 0, w * 0.75f, h, colors, at, Shader.TileMode.CLAMP), w, h);
            paint.setXfermode(null);
            float rim = card.getResources().getDisplayMetrics().density * 2f;
            paint.setShader(new android.graphics.LinearGradient(0, 0, 0, rim, 0x8cffffff, 0x00ffffff,
                    Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, w, rim, paint);
        }

        private static float clamp(float f) {
            return Math.max(0.001f, Math.min(0.999f, f));
        }

        /** Frosted glass: a soft sheen at the top, a light under the finger. */
        private void drawGlass(Canvas canvas, int w, int h) {
            fill(canvas, new android.graphics.LinearGradient(0, 0, 0, h * 0.5f, 0x22ffffff, 0x00ffffff,
                    Shader.TileMode.CLAMP), w, h);
            if (strength > 0.01f) {
                float radius = Math.max(w, h) * 0.7f;
                fill(canvas, new RadialGradient(x, y, radius, ((int) (60 * strength) << 24) | 0xffffff, 0x00ffffff,
                        Shader.TileMode.CLAMP), w, h);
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

    /** Finds the first picture in a view tree. */
    private static final class ImageViewFinder {
        static View first(View view) {
            if (view instanceof android.widget.ImageView) {
                return view;
            }
            if (view instanceof android.view.ViewGroup) {
                android.view.ViewGroup group = (android.view.ViewGroup) view;
                for (int i = 0; i < group.getChildCount(); i++) {
                    View found = first(group.getChildAt(i));
                    if (found != null) {
                        return found;
                    }
                }
            }
            return null;
        }
    }
}
