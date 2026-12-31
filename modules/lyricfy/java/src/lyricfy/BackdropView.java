// LyricFy for Succubus Player. Animated cover-derived ambient backdrop.
package lyricfy;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import java.util.ArrayList;
import java.util.Random;

public final class BackdropView extends View {
    private static final int TAG = 0x4c794264;
    private static final long CROSSFADE_MS = 700L;
    private static final int DISC_SIZE = 128;
    private static final int[] DEFAULT_PALETTE = {0xff101127, 0xff36305c, 0xff4b294f, 0xff174a50};
    private static final double[] PERIODS = {14.0, 19.0, 23.0, 29.0};
    private static final ArrayList<BackdropView> LIVE = new ArrayList<>();
    private static Bitmap grainTile;
    private static Bitmap radialMask;

    private final int[] prevPalette = DEFAULT_PALETTE.clone();
    private final int[] currPalette = DEFAULT_PALETTE.clone();
    private final int[] targetPalette = DEFAULT_PALETTE.clone();
    private final float[] hsv = new float[3];
    private final Paint blobPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint vignettePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint dimPaint = new Paint();
    private final Paint meshGrainPaint = new Paint();
    private final Matrix blobMatrix = new Matrix();
    private long fadeStart;
    private boolean fading;
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (!canAnimate()) return;
            updatePalette(SystemClock.uptimeMillis());
            invalidate();
            postDelayed(this, fading ? 16L : 33L);
        }
    };

    private BackdropView(Context context) {
        super(context);
        if (radialMask == null) radialMask = makeRadialMask();
        prepareOverlay();
    }

    private static BackdropView find(ViewGroup host) {
        if (host == null) return null;
        Object tagged = host.getTag(TAG);
        if (tagged instanceof BackdropView) return (BackdropView) tagged;
        if (tagged instanceof View) host.removeView((View) tagged);
        if (tagged != null) host.setTag(TAG, null);
        return null;
    }

    static boolean isAttached(ViewGroup host) { return find(host) != null; }

    public static void attach(ViewGroup host) {
        if (host == null) return;
        BackdropView view = find(host);
        if (view == null) {
            view = new BackdropView(host.getContext());
            host.setTag(TAG, view);
            host.addView(view, 0, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        view.setVisibility(VISIBLE);
        view.scheduleTick();
    }

    public static void setCover(ViewGroup host, Bitmap bmp) {
        if (host == null) return;
        attach(host);
        BackdropView view = find(host);
        if (view != null) view.transitionTo(bmp);
    }

    public static void configure(float[] fx) {
        LyricsConfig.configure(fx);
        invalidateAll();
    }

    public static void remove(ViewGroup host) {
        BackdropView view = find(host);
        if (view != null) {
            view.removeCallbacks(view.tick);
            host.removeView(view);
            host.setTag(TAG, null);
        }
    }

    static void invalidateAll() {
        for (BackdropView view : new ArrayList<>(LIVE)) {
            view.prepareOverlay();
            view.invalidate();
        }
    }

    private void transitionTo(Bitmap bmp) {
        long now = SystemClock.uptimeMillis();
        updatePalette(now);
        System.arraycopy(currPalette, 0, prevPalette, 0, 4);
        extractPalette(bmp);
        fadeStart = now;
        fading = true;
        invalidate();
        scheduleTick();
    }

    private void extractPalette(Bitmap source) {
        System.arraycopy(DEFAULT_PALETTE, 0, targetPalette, 0, 4);
        if (source == null || source.isRecycled()) return;
        try {
            Bitmap sample = source;
            // Software Canvas cannot draw hardware bitmaps; copy only when necessary.
            if (Build.VERSION.SDK_INT >= 26 && source.getConfig() == Bitmap.Config.HARDWARE) {
                sample = source.copy(Bitmap.Config.ARGB_8888, false);
                if (sample == null) return;
            }
            int width = sample.getWidth(), height = sample.getHeight();
            if (width <= 0 || height <= 0) return;
            float bestBase = -1f;
            float[] best = {-1f, -1f, -1f};
            float[] hues = {-1000f, -1000f, -1000f};
            for (int y = 0; y < 16; y++) {
                for (int x = 0; x < 16; x++) {
                    int color = sample.getPixel((int) ((x + 0.5f) * width / 16),
                            (int) ((y + 0.5f) * height / 16));
                    if (Color.alpha(color) < 128) continue;
                    Color.colorToHSV(color, hsv);
                    float baseScore = hsv[1] * 0.35f + (1f - hsv[2]) * 0.4f;
                    if (baseScore > bestBase && hsv[2] > 0.08f) {
                        bestBase = baseScore;
                        targetPalette[0] = tone(hsv[0], Math.max(0.3f, hsv[1]), 0.13f);
                    }
                    float score = hsv[1] * 0.7f + hsv[2] * 0.3f;
                    int slot = -1;
                    for (int i = 0; i < 3; i++) {
                        if (best[i] < 0f) continue;
                        float distance = Math.abs(hsv[0] - hues[i]);
                        distance = Math.min(distance, 360f - distance);
                        if (distance < 38f) { slot = i; break; }
                    }
                    if (slot < 0) {
                        for (int i = 0; i < 3; i++) {
                            if (slot < 0 || best[i] < best[slot]) slot = i;
                        }
                    }
                    if (score > best[slot]) {
                        best[slot] = score;
                        hues[slot] = hsv[0];
                        targetPalette[slot + 1] = tone(hsv[0],
                                Math.min(0.85f, Math.max(0.42f, hsv[1] * 1.15f)),
                                Math.min(0.38f, Math.max(0.25f, hsv[2] * 0.48f)));
                    }
                }
            }
        } catch (RuntimeException ignored) {
            System.arraycopy(DEFAULT_PALETTE, 0, targetPalette, 0, 4);
        }
    }

    private int tone(float hue, float saturation, float value) {
        // Do not mutate hsv while scanning a sample.
        float[] tone = {hue, saturation, value};
        return Color.HSVToColor(tone);
    }

    private void updatePalette(long now) {
        if (!fading) return;
        float t = Math.min(1f, Math.max(0f, (now - fadeStart) / (float) CROSSFADE_MS));
        t = t * t * (3f - 2f * t);
        for (int i = 0; i < 4; i++) {
            int a = prevPalette[i], b = targetPalette[i];
            int r = Math.round(Color.red(a) + (Color.red(b) - Color.red(a)) * t);
            int g = Math.round(Color.green(a) + (Color.green(b) - Color.green(a)) * t);
            int blue = Math.round(Color.blue(a) + (Color.blue(b) - Color.blue(a)) * t);
            currPalette[i] = Color.rgb(r, g, blue);
        }
        if (now - fadeStart >= CROSSFADE_MS) fading = false;
    }

    private boolean canAnimate() {
        return isAttachedToWindow() && isShown() && getWindowVisibility() == VISIBLE && hasWindowFocus();
    }

    private void scheduleTick() {
        removeCallbacks(tick);
        if (canAnimate()) post(tick);
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        if (!LIVE.contains(this)) LIVE.add(this);
        scheduleTick();
    }

    @Override protected void onDetachedFromWindow() {
        removeCallbacks(tick);
        LIVE.remove(this);
        super.onDetachedFromWindow();
    }

    @Override protected void onVisibilityChanged(View changed, int visibility) {
        super.onVisibilityChanged(changed, visibility);
        if (visibility != VISIBLE) removeCallbacks(tick); else scheduleTick();
    }

    @Override protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (visibility != VISIBLE) removeCallbacks(tick); else scheduleTick();
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused) removeCallbacks(tick); else scheduleTick();
    }

    @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        prepareOverlay();
    }

    private void prepareOverlay() {
        dimPaint.setColor(LyricsConfig.dim() << 24);
        float strength = LyricsConfig.vignette();
        int w = getWidth(), h = getHeight();
        if (w > 0 && h > 0 && strength > 0.5f) {
            float radius = (float) Math.hypot(w, h) * 0.5f;
            int edge = Math.min(200, Math.round(strength * 1.7f));
            vignettePaint.setShader(new RadialGradient(w * 0.5f, h * 0.5f, radius,
                    new int[]{0, 0, edge << 24}, new float[]{0f, 0.38f, 1f}, Shader.TileMode.CLAMP));
        } else {
            vignettePaint.setShader(null);
        }
        if (grainTile == null) grainTile = makeGrain(256);
        if (meshGrainPaint.getShader() == null) {
            meshGrainPaint.setShader(new BitmapShader(grainTile, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT));
        }
        meshGrainPaint.setAlpha(Math.round(255f * Math.min(0.45f, LyricsConfig.grain() / 100f * 0.45f)));
    }

    private static Bitmap makeRadialMask() {
        int[] pixels = new int[DISC_SIZE * DISC_SIZE];
        for (int y = 0; y < DISC_SIZE; y++) {
            for (int x = 0; x < DISC_SIZE; x++) {
                float dx = (x + 0.5f - DISC_SIZE * 0.5f) / (DISC_SIZE * 0.5f);
                float dy = (y + 0.5f - DISC_SIZE * 0.5f) / (DISC_SIZE * 0.5f);
                float d = Math.min(1f, (float) Math.sqrt(dx * dx + dy * dy));
                float falloff = 1f - d * d * (3f - 2f * d);
                pixels[y * DISC_SIZE + x] = Math.round(220f * falloff) << 24;
            }
        }
        Bitmap mask = Bitmap.createBitmap(DISC_SIZE, DISC_SIZE, Bitmap.Config.ALPHA_8);
        mask.setPixels(pixels, 0, DISC_SIZE, 0, 0, DISC_SIZE, DISC_SIZE);
        return mask;
    }

    @Override protected void onDraw(Canvas canvas) {
        int w = getWidth(), h = getHeight();
        if (w <= 0 || h <= 0) return;
        int base = currPalette[0];
        canvas.drawARGB(255, Color.red(base), Color.green(base), Color.blue(base));
        double time = SystemClock.uptimeMillis() / 1000.0;
        float extent = Math.max(w, h);
        for (int i = 0; i < 4; i++) {
            double phase = time * Math.PI * 2.0 / PERIODS[i] + i * 1.7;
            float cx = w * (0.5f + 0.30f * (float) Math.sin(phase));
            float cy = h * (0.5f + 0.32f * (float) Math.cos(phase * 0.73 + i));
            float size = extent * (0.90f + 0.28f * (0.5f + 0.5f * (float) Math.sin(phase * 0.61)));
            blobMatrix.setScale(size / DISC_SIZE, size / DISC_SIZE);
            blobMatrix.postTranslate(cx - size * 0.5f, cy - size * 0.5f);
            blobPaint.setColor(currPalette[i]);
            canvas.drawBitmap(radialMask, blobMatrix, blobPaint);
        }
        if (LyricsConfig.dim() > 0) canvas.drawRect(0, 0, w, h, dimPaint);
        if (vignettePaint.getShader() != null) canvas.drawRect(0, 0, w, h, vignettePaint);
        if (LyricsConfig.grain() > 0.5f) canvas.drawRect(0, 0, w, h, meshGrainPaint);
    }

    private static void updateVignetteShader(Paint overlayPaint, int h, int base, float strength) {
        final int edge = Math.min(245, base + Math.round(strength * 0.78f));
        final int center = Math.max(0, base - Math.round(strength * 0.22f));
        final int[] colors = new int[9];
        for (int k = 0; k < 9; k++) {
            final double t = Math.abs(k - 4) / 4.0;
            final int a = (int) Math.round(center + (edge - center) * (0.5 - 0.5 * Math.cos(Math.PI * t)));
            colors[k] = a << 24;
        }
        overlayPaint.setAlpha(255);
        overlayPaint.setShader(new LinearGradient(0f, 0f, 0f, h, colors, null, Shader.TileMode.CLAMP));
    }

    /** Shared dim + 9-stop cosine vignette + monochrome film grain pass. Returns updated vignette key. */
    static int drawOverlay(Canvas canvas, int w, int h, Paint overlayPaint, Paint grainPaint, int lastKey) {
        final int base = LyricsConfig.dim();
        final float strength = LyricsConfig.vignette();
        final int key = h * 1000003 + base * 1009 + Math.round(strength);
        int nextKey = lastKey;

        if (strength > 0.5f) {
            if (lastKey != key) {
                nextKey = key;
                updateVignetteShader(overlayPaint, h, base, strength);
            }
            canvas.drawRect(0f, 0f, w, h, overlayPaint);
        } else if (base > 0) {
            overlayPaint.setShader(null);
            overlayPaint.setColor(base << 24);
            nextKey = -1;
            canvas.drawRect(0f, 0f, w, h, overlayPaint);
        }

        final float grain = LyricsConfig.grain();
        if (grain > 0.5f) {
            if (grainTile == null) {
                grainTile = makeGrain(256);
            }
            if (grainPaint.getShader() == null) {
                grainPaint.setShader(new BitmapShader(grainTile, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT));
            }
            grainPaint.setAlpha(Math.round(255f * Math.min(0.45f, grain / 100f * 0.45f)));
            canvas.drawRect(0f, 0f, w, h, grainPaint);
        }
        return nextKey;
    }

    private static Bitmap makeGrain(int size) {
        final int[] pixels = new int[size * size];
        final Random random = new Random(0x4c794679L);
        for (int k = 0; k < pixels.length; k++) {
            final int a = random.nextInt(256);
            pixels[k] = (a << 24) | (random.nextBoolean() ? 0xFFFFFF : 0);
        }
        return Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888);
    }
}
