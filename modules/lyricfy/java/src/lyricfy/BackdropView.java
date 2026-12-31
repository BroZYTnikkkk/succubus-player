// LyricFy for Succubus Player. Lightweight full-screen cover backdrop with smooth crossfade, dim, vignette, and grain.
package lyricfy;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Shader;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;

import java.util.ArrayList;
import java.util.Random;

/**
 * Full-screen viewer backdrop placed behind Pane:
 * - Smooth 400 ms cover crossfade (NEVER recycles bitmaps per PIT-20)
 * - 106% subtle CENTER_CROP edge zoom via pre-allocated Matrices
 * - Dim (P_DIM), 9-stop cosine vignette (P_VIGNETTE), and cached tileable grain (P_GRAIN)
 * - Zero per-frame redraws once settled; cancels animator on detach (PIT-09 / PIT-15)
 */
public final class BackdropView extends View {

    private static final int TAG = 0x4c794264; // "LyBd"
    private static final long CROSSFADE_MS = 400L;
    private static final float EDGE_ZOOM = 1.06f;

    private static final ArrayList<BackdropView> LIVE = new ArrayList<>();
    private static Bitmap grainTile;

    private Bitmap prevCover;
    private Bitmap currCover;
    private float fadeProgress = 1f;
    private ValueAnimator fadeAnimator;

    private final Paint coverPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint overlayPaint = new Paint();
    private final Paint grainPaint = new Paint();
    private final Matrix prevMatrix = new Matrix();
    private final Matrix currMatrix = new Matrix();
    private int vignetteKey = -1;

    private BackdropView(Context context) {
        super(context);
    }

    private static BackdropView find(ViewGroup host) {
        if (host == null) {
            return null;
        }
        final Object tagged = host.getTag(TAG);
        if (tagged instanceof BackdropView) {
            return (BackdropView) tagged;
        }
        if (tagged instanceof View) {
            host.removeView((View) tagged);
        }
        if (tagged != null) {
            host.setTag(TAG, null);
        }
        return null;
    }

    static boolean isAttached(ViewGroup host) {
        return find(host) != null;
    }

    public static void attach(ViewGroup host) {
        if (host == null) {
            return;
        }
        BackdropView view = find(host);
        if (view == null) {
            view = new BackdropView(host.getContext());
            host.setTag(TAG, view);
            host.addView(view, 0, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        view.setVisibility(VISIBLE);
    }

    public static void setCover(ViewGroup host, Bitmap bitmap) {
        if (host == null) {
            return;
        }
        attach(host);
        final BackdropView view = find(host);
        if (view != null) {
            view.transitionTo(bitmap);
        }
    }

    public static void configure(float[] values) {
        LyricsConfig.configure(values);
        for (BackdropView view : new ArrayList<>(LIVE)) {
            view.vignetteKey = -1;
            view.invalidate();
        }
    }

    public static void remove(ViewGroup host) {
        final BackdropView view = find(host);
        if (view != null) {
            view.releaseTransient();
            host.removeView(view);
            host.setTag(TAG, null);
        }
    }

    static void invalidateAll() {
        for (BackdropView view : new ArrayList<>(LIVE)) {
            view.vignetteKey = -1;
            view.invalidate();
        }
    }

    private void transitionTo(Bitmap next) {
        if (next == currCover) {
            return;
        }
        cancelFade();
        // PIT-20: never call Bitmap.recycle(); drop references cleanly for GC
        prevCover = currCover;
        currCover = next;
        if (prevCover == null || !isAttachedToWindow()) {
            prevCover = null;
            fadeProgress = 1f;
            invalidate();
            return;
        }
        fadeProgress = 0f;
        final ValueAnimator anim = ValueAnimator.ofFloat(0f, 1f);
        anim.setDuration(CROSSFADE_MS);
        anim.setInterpolator(new DecelerateInterpolator());
        anim.addUpdateListener(a -> {
            if (fadeAnimator == a) {
                fadeProgress = (float) a.getAnimatedValue();
                invalidate();
            }
        });
        anim.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (fadeAnimator == animation) {
                    fadeAnimator = null;
                    prevCover = null;
                    fadeProgress = 1f;
                    invalidate();
                }
            }
        });
        fadeAnimator = anim;
        anim.start();
    }

    private void cancelFade() {
        final ValueAnimator anim = fadeAnimator;
        fadeAnimator = null;
        if (anim != null) {
            anim.cancel();
        }
    }

    private void releaseTransient() {
        cancelFade();
        prevCover = null;
        currCover = null;
        fadeProgress = 1f;
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        if (!LIVE.contains(this)) {
            LIVE.add(this);
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        super.onDetachedFromWindow();
        LIVE.remove(this);
        cancelFade();
        prevCover = null;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        final int w = getWidth();
        final int h = getHeight();
        if (w <= 0 || h <= 0) {
            return;
        }

        if (prevCover != null && !prevCover.isRecycled()) {
            computeCenterCrop(prevMatrix, prevCover.getWidth(), prevCover.getHeight(), w, h);
            final float prevAlpha = currCover == null
                    ? 1f - LyricsConfig.clamp(fadeProgress, 0f, 1f)
                    : 1f;
            coverPaint.setAlpha(Math.round(255f * prevAlpha));
            canvas.drawBitmap(prevCover, prevMatrix, coverPaint);
            coverPaint.setAlpha(255);
        }

        if (currCover != null && !currCover.isRecycled()) {
            computeCenterCrop(currMatrix, currCover.getWidth(), currCover.getHeight(), w, h);
            coverPaint.setAlpha(Math.round(255f * LyricsConfig.clamp(fadeProgress, 0f, 1f)));
            canvas.drawBitmap(currCover, currMatrix, coverPaint);
            coverPaint.setAlpha(255);
        }

        vignetteKey = drawOverlay(canvas, w, h, overlayPaint, grainPaint, vignetteKey);
    }

    private static void computeCenterCrop(Matrix out, int bw, int bh, int vw, int vh) {
        if (bw <= 0 || bh <= 0) {
            out.reset();
            return;
        }
        final float scale = Math.max(vw / (float) bw, vh / (float) bh) * EDGE_ZOOM;
        final float dx = (vw - bw * scale) * 0.5f;
        final float dy = (vh - bh * scale) * 0.5f;
        out.setScale(scale, scale);
        out.postTranslate(dx, dy);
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
