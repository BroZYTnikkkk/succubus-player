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
        shine.refresh();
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
                float v = coarse[i] * 0.4f + fine[i] * 0.6f + tone[y] * 0.15f + (random.nextFloat() - 0.5f) * 0.2f;
                int a = (int) Math.min(255, Math.abs(v) * (v > 0 ? 30 : 18));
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
     * Holographic foil, its colors: a rainbow laid along a swirl (two octaves of smooth noise plus a slow diagonal),
     * so the bands bend like real foil. Turned by a hue rotation when drawn, it runs through the colors.
     */
    static android.graphics.Bitmap foil(int w, int h) {
        float[] broad = smoothNoise(w, h, 3, 11);
        float[] fine = smoothNoise(w, h, 7, 12);
        int[] pixels = new int[w * h];
        float[] hsv = {0, 0.7f, 1f};
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int i = y * w + x;
                float phase = broad[i] * 2.4f + fine[i] * 0.6f + (x + y) / (float) (w + h) * 2.2f;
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
        int count = (int) (w * h / (95 * density * density));
        float[] hsv = {0, 0.3f, 1f};
        for (int n = 0; n < count; n++) {
            int cx = random.nextInt(w), cy = random.nextInt(h);
            hsv[0] = random.nextFloat() * 360f;
            int color = android.graphics.Color.HSVToColor(hsv) & 0xffffff;
            int peak = 150 + random.nextInt(106);
            int arm = random.nextFloat() < 0.12f ? Math.max(2, (int) (2.2f * density)) : Math.max(1, (int) (0.7f * density));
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
        private float x = -1, y = -1, strength;
        private android.animation.ValueAnimator fader;
        private android.graphics.Bitmap sheet, colors, glitterA, glitterB;  // made on first need, for this size
        private int madeW, madeH;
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
                sheet = colors = glitterA = glitterB = null;
                madeW = w;
                madeH = h;
            }
            float density = card.getResources().getDisplayMetrics().density;
            if (style == METAL && sheet == null) {
                sheet = brushed(Math.max(32, w), Math.max(32, h));
            }
            if (style == HOLO && colors == null) {
                colors = foil(Math.max(16, w / 4), Math.max(16, h / 4));
                glitterA = flakes(w, h, density, 31);
                glitterB = flakes(w, h, density, 47);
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
            } else if (strength > 0.01f) {  // metal and foil: only a faint warmth where the finger is
                fill(canvas, new RadialGradient(x, y, Math.max(w, h) * 0.5f,
                        ((int) (26 * strength) << 24) | 0xffffff, 0x00ffffff, Shader.TileMode.CLAMP), w, h);
            }
            reset();
        }

        /**
         * Brushed metal, anodized in the card's own color: the sheet's streaks, then the light a brushed sheet throws
         * back, a band across the streaks, brighter in its core, a weaker one beside it, the streaks over the band
         * again so it breaks up along them; the sheet rolls away darker at the sides, a bright rim on top.
         */
        private void drawMetal(Canvas canvas, int w, int h, float u) {
            make(w, h);
            android.graphics.BitmapShader streaks = stretched(sheet, w, h, Shader.TileMode.REPEAT);
            // metal is grey: the cover's color under the streaks read as wood (BroNik 2026-12-15)
            if (android.os.Build.VERSION.SDK_INT >= 29) {
                paint.setBlendMode(android.graphics.BlendMode.SATURATION);
                paint.setColor(0xff808080);
                paint.setAlpha(205);
                canvas.drawRect(0, 0, w, h, paint);
                paint.setBlendMode(null);
                paint.setAlpha(255);
            }
            fill(canvas, new android.graphics.LinearGradient(0, 0, 0, h, 0x30dfe4ea, 0x14101418,
                    Shader.TileMode.CLAMP), w, h);
            fill(canvas, streaks, w, h);
            float center = w * (0.15f + 0.7f * u);
            float lift = 0.75f + 0.5f * strength;
            int core = (int) (110 * lift), soft = (int) (48 * lift);
            paint.setXfermode(screen);
            fill(canvas, new android.graphics.LinearGradient(center - w * 0.42f, 0, center + w * 0.42f, 0,
                    new int[]{0x00ffffff, (soft << 24) | 0xffffff, (core << 24) | 0xffffff, (soft << 24) | 0xffffff,
                            0x00ffffff},
                    new float[]{0f, 0.32f, 0.5f, 0.68f, 1f}, Shader.TileMode.CLAMP), w, h);
            float second = center + w * (u < 0.5f ? 0.38f : -0.38f);
            int faint = (int) (40 * lift);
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
         * Holographic foil: its swirling colors faintly everywhere and strongly where the light falls, all turned
         * through the rainbow as the card leans; two sets of glitter that flash in turn as it moves.
         */
        private void drawHolo(Canvas canvas, int w, int h, float u, float v) {
            make(w, h);
            float turn = (u * 0.9f + v * 0.6f) * 300f;
            android.graphics.ColorMatrixColorFilter hue = hueTurn(turn);
            android.graphics.BitmapShader foil = stretched(colors, w, h, Shader.TileMode.CLAMP);
            float lightX = w * (0.1f + 0.8f * u), lightY = h * (0.1f + 0.8f * v);
            float reach = Math.max(w, h) * (0.55f + 0.2f * strength);
            RadialGradient patch = new RadialGradient(lightX, lightY, reach, new int[]{0xffffffff, 0x80ffffff,
                    0x00ffffff}, new float[]{0f, 0.45f, 1f}, Shader.TileMode.CLAMP);
            paint.setXfermode(screen);
            paint.setColorFilter(hue);
            paint.setAlpha(34);
            fill(canvas, foil, w, h);
            paint.setAlpha((int) (64 + 50 * strength));
            fill(canvas, new android.graphics.ComposeShader(foil, patch, android.graphics.PorterDuff.Mode.DST_IN), w, h);
            double flash = 0.5 + 0.5 * Math.sin((u * 1.3 + v * 0.7) * Math.PI * 2);
            paint.setAlpha((int) (50 + 205 * flash));
            fill(canvas, stretched(glitterA, w, h, Shader.TileMode.CLAMP), w, h);
            paint.setAlpha((int) (50 + 205 * (1 - flash)));
            fill(canvas, stretched(glitterB, w, h, Shader.TileMode.CLAMP), w, h);
            // a thin bright edge all round, as foil catches light at its cut
            paint.setColorFilter(null);
            paint.setXfermode(null);
            paint.setAlpha(255);
            float rim = card.getResources().getDisplayMetrics().density * 1.5f;
            paint.setShader(new android.graphics.LinearGradient(0, 0, 0, rim, 0x60ffffff, 0x00ffffff,
                    Shader.TileMode.CLAMP));
            canvas.drawRect(0, 0, w, rim, paint);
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
}
