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
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Random;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class BackdropView extends View {
    private static final int TAG = 0x4c794264;
    private static final long CROSSFADE_MS = 700L;
    private static final int[] DEFAULT_PALETTE = {0xff101127, 0xff36305c, 0xff4b294f, 0xff174a50};
    private static final int[] EMPTY_PALETTE = {0xff07080d, 0xff0d0e16, 0xff10111a, 0xff090a10};
    private static final ArrayList<BackdropView> LIVE = new ArrayList<>();
    private static final ExecutorService PALETTE_POOL = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "lyricfy-backdrop-palette");
        t.setDaemon(true);
        return t;
    });
    private static Bitmap grainTile;
    private static RuntimeShader sharedShader;
    private static boolean shaderInitialized;
    private static boolean audioInitialized;
    private static Method getCurrent;
    private static Field tapAnalyzer, tapPosition, tapPositionAt, analyzerFrame, analyzerTimes, analyzerBands;
    private static final String AGSL =
        "uniform float2 uSize; uniform float uPhase, uBass, uMid, uHigh, uKick, uDim, uVignette, uGrain;" +
        "uniform float3 c0, c1, c2, c3;" +
        "float hash(float2 p){return fract(sin(dot(p,float2(127.1,311.7)))*43758.5453);}" +
        "half4 main(float2 p){ float2 uv=p/uSize; float extent=max(uSize.x,uSize.y);" +
        "float3 sum=c0*0.9; float weight=0.9;" +
        "for(int i=0;i<4;i++){ float f=float(i); float t=uPhase/(1.0+f*0.31)+f*1.7;" +
        "float2 center=float2(0.5+0.30*sin(t)*(1.0+uMid*0.12),0.5+0.32*cos(t*0.73+f)*(1.0+uHigh*0.12))*uSize;" +
        "float2 d=(p-center)/extent; float r=0.48*(1.0+uBass*0.24+uKick*0.28);" +
        "float a=exp(-dot(d,d)/(r*r))*0.85; float3 c=i==0?c0:(i==1?c1:(i==2?c2:c3));" +
        "sum+=c*a*(1.0+min(0.26,uBass*0.10+uKick*0.16)); weight+=a;}" +
        "float3 col=sum/weight; float2 v=(uv-0.5)*2.0; float vig=smoothstep(0.25,1.35,length(v));" +
        "col*=1.0-uVignette*0.67*vig; col*=1.0-uDim;" +
        "float noise=hash(p)+hash(p+17.3)-1.0; col+=noise/255.0;" +
        "col+=(hash(p+uPhase*13.0)-0.5)*uGrain*0.06; return half4(half3(clamp(col,0.0,1.0)),1.0);}";


    private final int[] prevPalette = DEFAULT_PALETTE.clone();
    private final int[] currPalette = DEFAULT_PALETTE.clone();
    private final int[] targetPalette = DEFAULT_PALETTE.clone();
    private final float[] hsv = new float[3];
    private final Paint blobPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.DITHER_FLAG);
    private final Paint vignettePaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.DITHER_FLAG);
    private final Paint dimPaint = new Paint(Paint.DITHER_FLAG);
    private final Paint meshGrainPaint = new Paint();
    private final Matrix blobMatrix = new Matrix();
    private final Paint shaderPaint = new Paint(Paint.DITHER_FLAG);
    private final RadialGradient[] blobs = new RadialGradient[4];
    private RuntimeShader runtimeShader;
    private boolean shaderFailed;
    private final long[] qTime = new long[64];
    private final float[] qBass = new float[64], qMid = new float[64], qHigh = new float[64];
    private final float[] peaks = new float[24];
    private int head, count;
    private Object lastTap;
    private long lastFrame = -1, freshAt, lastTick;
    private float bass, mid, high, targetBass, targetMid, targetHigh, bassSlow, beatKick, animPhase;
    private long fadeStart;
    private boolean fading;
    private Bitmap lastCoverRef;
    private boolean hasCoverRef;
    private int paletteGen;
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (!canAnimate()) return;
            invalidate();
        }
    };

    private void stepAnimation() {
        if (!canAnimate()) return;
        long now = SystemClock.uptimeMillis();
        float dt = lastTick == 0 ? 0f : Math.min(0.1f, (now - lastTick) / 1000f);
        lastTick = now;
        boolean wasFading = fading;
        updatePalette(now);
        if (wasFading && runtimeShader == null) prepareBlobs();
        pollAudio(now, dt);
        animPhase += dt * (0.35f + bass * 2.4f + beatKick * 4.5f + mid * 0.7f);
    }

    private void scheduleNextFrame() {
        removeCallbacks(tick);
        if (!canAnimate()) return;
        if (fading || bass + mid + high + beatKick > 0.01f) {
            postInvalidateOnAnimation();
        } else {
            postDelayed(tick, 33L);
        }
    }

    private BackdropView(Context context) {
        super(context);
        initAudio();
        if (Build.VERSION.SDK_INT >= 33) {
            try { runtimeShader = getShader(); shaderPaint.setShader(runtimeShader); }
            catch (Throwable ignored) { shaderFailed = true; }
        }
        prepareBlobs();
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
        if (hasCoverRef && bmp == lastCoverRef) return;
        hasCoverRef = true;
        lastCoverRef = bmp;
        final int gen = ++paletteGen;
        if (bmp == null || bmp.isRecycled()) {
            applyTargetPalette(EMPTY_PALETTE);
            return;
        }
        PALETTE_POOL.execute(() -> {
            final int[] extracted = extractPaletteStatic(bmp);
            post(() -> {
                if (gen != paletteGen || !isAttachedToWindow()) return;
                applyTargetPalette(extracted);
            });
        });
    }

    private void applyTargetPalette(int[] next) {
        long now = SystemClock.uptimeMillis();
        updatePalette(now);
        System.arraycopy(currPalette, 0, prevPalette, 0, 4);
        System.arraycopy(next, 0, targetPalette, 0, 4);
        fadeStart = now;
        fading = true;
        if (runtimeShader == null) prepareBlobs();
        invalidate();
        scheduleTick();
    }

    private static int[] extractPaletteStatic(Bitmap source) {
        final int[] out = DEFAULT_PALETTE.clone();
        if (source == null || source.isRecycled()) return out;
        try {
            Bitmap sample = source;
            // Software Canvas/getPixel cannot read HARDWARE bitmaps; copy on worker thread only.
            if (Build.VERSION.SDK_INT >= 26 && source.getConfig() == Bitmap.Config.HARDWARE) {
                sample = source.copy(Bitmap.Config.ARGB_8888, false);
                if (sample == null) return out;
            }
            int width = sample.getWidth(), height = sample.getHeight();
            if (width <= 0 || height <= 0) return out;
            final float[] localHsv = new float[3];
            float bestBase = -1f;
            float[] best = {-1f, -1f, -1f};
            float[] hues = {-1000f, -1000f, -1000f};
            for (int y = 0; y < 16; y++) {
                for (int x = 0; x < 16; x++) {
                    int color = sample.getPixel((int) ((x + 0.5f) * width / 16),
                            (int) ((y + 0.5f) * height / 16));
                    if (Color.alpha(color) < 128) continue;
                    Color.colorToHSV(color, localHsv);
                    float baseScore = localHsv[1] * 0.35f + (1f - localHsv[2]) * 0.4f;
                    if (baseScore > bestBase && localHsv[2] > 0.08f) {
                        bestBase = baseScore;
                        out[0] = toneStatic(localHsv[0], Math.max(0.3f, localHsv[1]), 0.13f);
                    }
                    float score = localHsv[1] * 0.7f + localHsv[2] * 0.3f;
                    int slot = -1;
                    for (int i = 0; i < 3; i++) {
                        if (best[i] < 0f) continue;
                        float distance = Math.abs(localHsv[0] - hues[i]);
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
                        hues[slot] = localHsv[0];
                        out[slot + 1] = toneStatic(localHsv[0],
                                Math.min(0.85f, Math.max(0.42f, localHsv[1] * 1.15f)),
                                Math.min(0.38f, Math.max(0.25f, localHsv[2] * 0.48f)));
                    }
                }
            }
        } catch (RuntimeException ignored) {
            System.arraycopy(DEFAULT_PALETTE, 0, out, 0, 4);
        }
        return out;
    }

    private static int toneStatic(float hue, float saturation, float value) {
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
        lastTick = 0;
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

    private static synchronized RuntimeShader getShader() {
        if (!shaderInitialized) {
            shaderInitialized = true;
            sharedShader = new RuntimeShader(AGSL);
        }
        return sharedShader;
    }

    private static synchronized void initAudio() {
        if (audioInitialized) return;
        audioInitialized = true;
        try {
            Class<?> tap = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap");
            Class<?> analyzer = Class.forName("com.exteragram.messenger.player.rhythm.RhythmAnalyzer");
            getCurrent = tap.getDeclaredMethod("getCurrent"); getCurrent.setAccessible(true);
            tapAnalyzer = field(tap, "analyzer"); tapPosition = field(tap, "positionUs");
            tapPositionAt = field(tap, "positionAtNs"); analyzerFrame = field(analyzer, "frame");
            analyzerTimes = field(analyzer, "pendingTime"); analyzerBands = field(analyzer, "bandLevel");
        } catch (Throwable ignored) { getCurrent = null; }
    }

    private static Field field(Class<?> owner, String name) throws Exception {
        Field f = owner.getDeclaredField(name); f.setAccessible(true); return f;
    }

    private void pollAudio(long now, float dt) {
        try {
            Object tap = getCurrent == null ? null : getCurrent.invoke(null, (Object[]) null);
            if (tap != lastTap) {
                lastTap = tap; head = count = 0; lastFrame = -1; freshAt = 0;
                targetBass = targetMid = targetHigh = 0f;
                java.util.Arrays.fill(peaks, 0.05f);
            }
            if (tap != null) {
                Object analyzer = tapAnalyzer.get(tap);
                if (analyzer != null) {
                    long frame = analyzerFrame.getLong(analyzer);
                    if (frame < lastFrame) { head = count = 0; }
                    if (frame > 0 && frame != lastFrame) {
                        lastFrame = frame;
                        long[] times = (long[]) analyzerTimes.get(analyzer);
                        float[] levels = (float[]) analyzerBands.get(analyzer);
                        if (times != null && times.length >= 64 && levels != null && levels.length >= 24) {
                            float lo = 0, middle = 0, hi = 0;
                            for (int i = 0; i < 24; i++) {
                                float level = Math.max(0f, levels[i]);
                                peaks[i] = Math.max(0.04f, Math.max(level, peaks[i] * 0.994f));
                                float v = Math.max(0f, Math.min(1f, (level / peaks[i] - 0.55f) / 0.45f));
                                if (i < 6) lo += v * v; else if (i < 14) middle += v; else hi += v;
                            }
                            if (count == 64) { head = (head + 1) & 63; count--; }
                            int tail = (head + count) & 63;
                            qTime[tail] = times[(int) ((frame - 1) % 64)];
                            qBass[tail] = lo / 6f; qMid[tail] = middle / 8f; qHigh[tail] = hi / 10f; count++;
                        }
                    }
                    long elapsed = (SystemClock.elapsedRealtimeNanos() - tapPositionAt.getLong(tap)) / 1000L;
                    long position = tapPosition.getLong(tap) + 40000L + Math.max(0L, Math.min(120000L, elapsed));
                    while (count > 0 && qTime[head] > position + 2000000L) { head = (head + 1) & 63; count--; }
                    while (count > 0 && qTime[head] <= position) {
                        targetBass = qBass[head]; targetMid = qMid[head]; targetHigh = qHigh[head];
                        freshAt = now; head = (head + 1) & 63; count--;
                    }
                }
            }
        } catch (Throwable ignored) { head = count = 0; }
        if (freshAt == 0 || now - freshAt > 350L) targetBass = targetMid = targetHigh = 0f;
        float fast = 1f - (float) Math.exp(-dt / 0.04f);
        float slow = 1f - (float) Math.exp(-dt / 0.26f);
        bass += (targetBass - bass) * (targetBass > bass ? fast : slow);
        mid += (targetMid - mid) * (targetMid > mid ? fast : slow);
        high += (targetHigh - high) * (targetHigh > high ? fast : slow);
        bassSlow += (bass - bassSlow) * (1f - (float) Math.exp(-dt / 0.3f));
        float kick = Math.min(1f, Math.max(0f, bass - bassSlow) * 2.8f);
        beatKick += (kick - beatKick) * (kick > beatKick ? fast : slow);
    }

    private void prepareBlobs() {
        for (int i = 0; i < 4; i++) {
            int[] colors = new int[12]; float[] stops = new float[12];
            for (int k = 0; k < 12; k++) {
                float t = k / 11f; stops[k] = t;
                int alpha = Math.round(210f * (float) Math.exp(-4f * t * t) * (1f - t * t));
                colors[k] = (alpha << 24) | (currPalette[i] & 0xffffff);
            }
            blobs[i] = new RadialGradient(0f, 0f, 1f, colors, stops, Shader.TileMode.CLAMP);
        }
    }

    private void setColorUniform(String name, int color) {
        runtimeShader.setFloatUniform(name, Color.red(color) / 255f, Color.green(color) / 255f, Color.blue(color) / 255f);
    }

    @Override protected void onDraw(Canvas canvas) {
        int w = getWidth(), h = getHeight();
        if (w <= 0 || h <= 0) return;
        stepAnimation();
        if (runtimeShader != null && !shaderFailed) {
            try {
                runtimeShader.setFloatUniform("uSize", (float) w, (float) h);
                runtimeShader.setFloatUniform("uPhase", animPhase);
                runtimeShader.setFloatUniform("uBass", bass); runtimeShader.setFloatUniform("uMid", mid);
                runtimeShader.setFloatUniform("uHigh", high); runtimeShader.setFloatUniform("uKick", beatKick);
                runtimeShader.setFloatUniform("uDim", LyricsConfig.dim() / 255f);
                runtimeShader.setFloatUniform("uVignette", LyricsConfig.vignette() / 100f);
                runtimeShader.setFloatUniform("uGrain", LyricsConfig.grain() / 100f);
                setColorUniform("c0", currPalette[0]); setColorUniform("c1", currPalette[1]);
                setColorUniform("c2", currPalette[2]); setColorUniform("c3", currPalette[3]);
                canvas.drawRect(0, 0, w, h, shaderPaint);
                scheduleNextFrame();
                return;
            } catch (Throwable ignored) { shaderFailed = true; runtimeShader = null; }
        }
        int base = currPalette[0];
        canvas.drawARGB(255, Color.red(base), Color.green(base), Color.blue(base));
        float extent = Math.max(w, h);
        for (int i = 0; i < 4; i++) {
            float phase = animPhase / (1f + i * 0.31f) + i * 1.7f;
            float cx = w * (0.5f + 0.30f * (float) Math.sin(phase) * (1f + mid * 0.12f));
            float cy = h * (0.5f + 0.32f * (float) Math.cos(phase * 0.73f + i) * (1f + high * 0.12f));
            float radius = extent * 0.8f * (1f + bass * 0.24f + beatKick * 0.28f);
            blobMatrix.setScale(radius, radius); blobMatrix.postTranslate(cx, cy);
            blobs[i].setLocalMatrix(blobMatrix); blobPaint.setShader(blobs[i]);
            blobPaint.setAlpha(Math.min(255, Math.round(220f * (1f + bass * 0.10f + beatKick * 0.16f))));
            canvas.drawRect(0, 0, w, h, blobPaint);
        }
        if (LyricsConfig.dim() > 0) canvas.drawRect(0, 0, w, h, dimPaint);
        if (vignettePaint.getShader() != null) canvas.drawRect(0, 0, w, h, vignettePaint);
        if (LyricsConfig.grain() > 0.5f) canvas.drawRect(0, 0, w, h, meshGrainPaint);
        scheduleNextFrame();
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
            final int noise = random.nextInt(19) - random.nextInt(19);
            final int a = 6 + Math.abs(noise);
            pixels[k] = (a << 24) | (noise >= 0 ? 0xe9efff : 0x080c14);
        }
        return Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888);
    }
}
