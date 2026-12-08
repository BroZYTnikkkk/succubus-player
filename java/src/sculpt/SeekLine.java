// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.os.SystemClock;
import android.view.View;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * The player's progress line in other looks than exteraGram's wave. The client's WavySeekBar keeps doing all the
 * work (touch, seeking, the time bubble, collapsing in the immersive mode); Python makes its own line and handle
 * invisible (setWaveStyle with no width) and this drawable, set as the bar's foreground, draws the line instead from
 * the bar's own state: progress, drag, buffer, colors, playing, loading, collapse. So it moves, fades and hides
 * with the bar, and needs nothing from Python per frame.
 *
 * Static calls only: Python cannot hold objects of this DEX.
 */
public final class SeekLine {
    public static final int THIN = 1;
    public static final int CAPSULE = 2;
    public static final int BEADS = 3;
    public static final int DASHES = 4;
    public static final int PULSE = 5;
    public static final int COMET = 6;
    public static final int COVER = 7;
    public static final int TIME = 8;
    public static final int BARS = 9;
    private static final int LAST = BARS;

    private static final String BAR = "com.exteragram.messenger.player.ui.WavySeekBar";
    private static final float CENTER_FROM_BOTTOM = 16f;  // WavySeekBar.LINE_CENTER_FROM_BOTTOM_DP
    private static final float EDGE = 2f;  // WavySeekBar.EDGE_DP

    private static Field progressField, dragField, dragProgressField, bufferField, playingField, loadingField,
            collapseField, waveField, trackField, bufferColorField, textColorField;
    private static boolean fieldsBroken;

    private static Method controllerInstance, playingMessage, durationMethod, audioInfo, coverMethod;
    private static boolean mediaBroken;

    // RhythmTap's band levels, as MiniViz reads them
    private static Method currentTap;
    private static Field analyzerField, bandField;
    private static boolean bandsBroken;

    private SeekLine() {
    }

    /**
     * Draws the line in style (THIN..BARS) over bar, or takes it away with style 0. False when this client's bar
     * is not the one this was written for: then the caller keeps the bar's own line.
     */
    public static boolean attach(View bar, int style) {
        if (bar == null) {
            return false;
        }
        Drawable current = bar.getForeground();
        boolean ours = current != null && current.getClass().getName().equals(Line.class.getName());
        if (style <= 0 || style > LAST || !fields(bar.getClass())) {
            if (ours) {
                bar.setForeground(null);
            }
            return false;
        }
        Line line = current instanceof Line ? (Line) current : new Line(bar);  // a reloaded DEX makes a new one
        line.style = style;
        line.lastFrame = 0;
        if (current != line) {
            bar.setForeground(line);
        }
        bar.invalidate();
        return true;
    }

    private static boolean fields(Class<?> type) {
        if (fieldsBroken) {
            return false;
        }
        if (progressField != null) {
            return progressField.getDeclaringClass().isAssignableFrom(type);
        }
        try {
            Class<?> bar = type;
            while (bar != null && !bar.getName().equals(BAR)) {
                bar = bar.getSuperclass();
            }
            if (bar == null) {
                return false;  // another client's bar: not broken, just not ours to draw over
            }
            progressField = field(bar, "progress");
            dragField = field(bar, "dragging");
            dragProgressField = field(bar, "dragProgress");
            bufferField = field(bar, "bufferedProgress");
            playingField = field(bar, "playing");
            loadingField = field(bar, "loading");
            collapseField = field(bar, "collapse");
            waveField = field(bar, "waveColor");
            trackField = field(bar, "trackColor");
            bufferColorField = field(bar, "bufferColor");
            textColorField = field(bar, "bubbleTextColor");
            return true;
        } catch (Throwable error) {
            fieldsBroken = true;
            progressField = null;
            return false;
        }
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    private static Object controller() throws Exception {
        if (controllerInstance == null) {
            ClassLoader loader = SeekLine.class.getClassLoader();
            Class<?> type = Class.forName("org.telegram.messenger.MediaController", false, loader);
            controllerInstance = type.getMethod("getInstance");
            playingMessage = type.getMethod("getPlayingMessageObject");
        }
        return controllerInstance.invoke(null);
    }

    /** The playing song's length in seconds, 0 when unknown. */
    static double duration() {
        if (mediaBroken) {
            return 0;
        }
        try {
            Object message = playingMessage(controller());
            if (message == null) {
                return 0;
            }
            if (durationMethod == null) {
                durationMethod = message.getClass().getMethod("getDuration");
            }
            return ((Number) durationMethod.invoke(message)).doubleValue();
        } catch (Throwable error) {
            mediaBroken = true;
            return 0;
        }
    }

    private static Object playingMessage(Object controller) throws Exception {
        return playingMessage.invoke(controller);
    }

    /** The playing song's cover as the client read it from the file, or null. */
    static Bitmap cover() {
        try {
            Object controller = controller();
            if (audioInfo == null) {
                audioInfo = controller.getClass().getMethod("getAudioInfo");
            }
            Object info = audioInfo.invoke(controller);
            if (info == null) {
                return null;
            }
            if (coverMethod == null) {
                coverMethod = info.getClass().getMethod("getCover");
            }
            Bitmap bitmap = (Bitmap) coverMethod.invoke(info);
            return bitmap != null && !bitmap.isRecycled() ? bitmap : null;
        } catch (Throwable error) {
            return null;
        }
    }

    /** RhythmTap's band levels (0..1, low to high), or null when silent, paused or unknown. */
    static float[] bands() {
        if (bandsBroken) {
            return null;
        }
        try {
            if (currentTap == null) {
                ClassLoader loader = SeekLine.class.getClassLoader();
                Class<?> tap = Class.forName("com.exteragram.messenger.player.rhythm.RhythmTap", false, loader);
                currentTap = tap.getMethod("getCurrent");
                analyzerField = tap.getDeclaredField("analyzer");
                analyzerField.setAccessible(true);
            }
            Object tap = currentTap.invoke(null);
            if (tap == null) {
                return null;
            }
            Object analyzer = analyzerField.get(tap);
            if (analyzer == null) {
                return null;
            }
            if (bandField == null) {
                bandField = analyzer.getClass().getDeclaredField("bandLevel");
                bandField.setAccessible(true);
            }
            return (float[]) bandField.get(analyzer);
        } catch (Throwable error) {
            bandsBroken = true;
            return null;
        }
    }

    static String clock(double seconds) {
        int s = Math.max(0, (int) seconds);
        int h = s / 3600;
        int m = (s / 60) % 60;
        s %= 60;
        return h > 0 ? String.format("%d:%02d:%02d", h, m, s) : String.format("%d:%02d", m, s);
    }

    static int alpha(int color, float share) {
        int a = Math.round(((color >>> 24) & 0xff) * Math.max(0f, Math.min(1f, share)));
        return (color & 0x00ffffff) | (a << 24);
    }

    static final class Line extends Drawable {
        final View bar;
        final float dp;
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
        final RectF rect = new RectF();
        final Matrix matrix = new Matrix();
        int style;
        long lastFrame;
        float level;  // the beat, eased
        float grab;  // 0..1, how much the handle is held
        float turn;  // the cover thumb's angle, degrees
        float[] heights = new float[0];  // BARS: each bar's eased level
        Bitmap shaderBitmap;
        BitmapShader coverShader;
        int gradientColor;
        float gradientFrom, gradientTo;
        LinearGradient gradient;
        RadialGradient halo;
        int haloColor;

        Line(View bar) {
            this.bar = bar;
            dp = bar.getResources().getDisplayMetrics().density;
            paint.setStrokeCap(Paint.Cap.ROUND);
            text.setTypeface(Typeface.create(Typeface.DEFAULT, Typeface.BOLD));
            text.setTextAlign(Paint.Align.CENTER);
            text.setTextSize(11f * bar.getResources().getDisplayMetrics().scaledDensity);
        }

        @Override
        public void draw(Canvas canvas) {
            int width = bar.getWidth();
            int height = bar.getHeight();
            if (width <= 0 || height <= 0) {
                return;
            }
            float progress, buffer, collapse;
            boolean dragging, playing, loading;
            int wave, track, bufferColor, onWave;
            try {
                dragging = dragField.getBoolean(bar);
                progress = dragging ? dragProgressField.getFloat(bar) : progressField.getFloat(bar);
                buffer = bufferField.getFloat(bar);
                playing = playingField.getBoolean(bar);
                loading = loadingField.getBoolean(bar);
                collapse = collapseField.getFloat(bar);
                wave = waveField.getInt(bar);
                track = trackField.getInt(bar);
                bufferColor = bufferColorField.getInt(bar);
                onWave = textColorField.getInt(bar);
            } catch (Throwable error) {
                return;
            }
            float fade = 1f - Math.max(0f, Math.min(1f, collapse));
            if (fade <= 0.01f) {
                lastFrame = 0;
                return;  // the immersive mode's thin line is the bar's own again
            }
            progress = Math.max(0f, Math.min(1f, progress));
            long now = SystemClock.uptimeMillis();
            float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
            lastFrame = now;
            grab += ((dragging ? 1f : 0f) - grab) * Math.min(1f, dt * 14f);

            float cy = height - CENTER_FROM_BOTTOM * dp;
            float x0 = EDGE * dp;
            float x1 = width - EDGE * dp;
            float hx = x0 + (x1 - x0) * progress;
            float bx = x0 + (x1 - x0) * Math.max(progress, Math.min(1f, buffer));
            int save = canvas.save();
            if (fade < 1f) {
                canvas.saveLayerAlpha(0, 0, width, height, Math.round(fade * 255));
            }
            boolean moving = grab > 0.01f && grab < 0.99f;
            if (loading) {
                drawLoading(canvas, x0, x1, cy, track, wave, now);
                moving = true;
            } else {
                float beat = playing ? beat() : 0f;
                level += (beat - level) * Math.min(1f, dt * (beat > level ? 18f : 5f));
                moving |= drawStyle(canvas, x0, x1, cy, hx, bx, wave, track, bufferColor, onWave, playing, dt, progress);
            }
            canvas.restoreToCount(save);
            if (moving && bar.isShown()) {
                bar.postInvalidateOnAnimation();
            } else if (!moving) {
                lastFrame = 0;
            }
        }

        /** How loud the low end is now, 0..1. */
        float beat() {
            float[] b = bands();
            if (b == null || b.length == 0) {
                return 0f;
            }
            int n = Math.max(1, b.length / 4);
            float sum = 0f;
            for (int i = 0; i < n; i++) {
                sum += b[i];
            }
            return Math.max(0f, Math.min(1f, sum / n));
        }

        void line(Canvas canvas, float from, float to, float cy, float thick, int color) {
            if (to - from < 0.5f) {
                return;
            }
            paint.setShader(null);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(thick);
            paint.setColor(color);
            canvas.drawLine(from + thick / 2f, cy, Math.max(from + thick / 2f, to - thick / 2f), cy, paint);
        }

        void dot(Canvas canvas, float x, float cy, float radius, int color) {
            paint.setShader(null);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(color);
            canvas.drawCircle(x, cy, radius, paint);
        }

        /** The unplayed part: the buffered stretch a little brighter, then the track. */
        void rest(Canvas canvas, float hx, float bx, float x1, float cy, float thick, int track, int buffer) {
            line(canvas, hx, x1, cy, thick, track);
            if (bx > hx + 1f) {
                line(canvas, hx, bx, cy, thick, buffer);
            }
        }

        /** Draws the style; true while it moves on its own and wants the next frame. */
        boolean drawStyle(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track,
                          int buffer, int onWave, boolean playing, float dt, float progress) {
            float d = dp;
            switch (style) {
                case THIN: {
                    rest(canvas, hx, bx, x1, cy, 2f * d, track, buffer);
                    line(canvas, x0, hx, cy, 2.5f * d, wave);
                    dot(canvas, hx, cy, (5f + 2.5f * grab) * d, wave);
                    return false;
                }
                case CAPSULE: {
                    float thick = (8f + 4f * grab) * d;
                    rest(canvas, x0, bx, x1, cy, thick, track, buffer);
                    line(canvas, x0, Math.max(hx, x0 + thick), cy, thick, wave);
                    return false;
                }
                case BEADS: {
                    float step = 7f * d;
                    int count = Math.max(2, (int) ((x1 - x0) / step));
                    float gap = (x1 - x0) / count;
                    paint.setShader(null);
                    paint.setStyle(Paint.Style.FILL);
                    for (int i = 0; i <= count; i++) {
                        float x = x0 + i * gap;
                        boolean played = x <= hx;
                        paint.setColor(played ? wave : x <= bx ? buffer : track);
                        canvas.drawCircle(x, cy, (played ? 2.2f : 1.6f) * d, paint);
                    }
                    dot(canvas, hx, cy, (5f + 2.5f * grab) * d, wave);
                    return false;
                }
                case DASHES: {
                    float dash = 6f * d;
                    float gap = 3.5f * d;
                    float thick = 3f * d;
                    paint.setShader(null);
                    paint.setStyle(Paint.Style.STROKE);
                    paint.setStrokeWidth(thick);
                    for (float x = x0; x < x1; x += dash + gap) {
                        float end = Math.min(x1, x + dash);
                        float mid = (x + end) / 2f;
                        paint.setColor(mid <= hx ? wave : mid <= bx ? buffer : track);
                        canvas.drawLine(x + thick / 2f, cy, Math.max(x + thick / 2f, end - thick / 2f), cy, paint);
                    }
                    float w = (3f + grab) * d;
                    float h = (16f + 4f * grab) * d;
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(wave);
                    rect.set(hx - w / 2f, cy - h / 2f, hx + w / 2f, cy + h / 2f);
                    canvas.drawRoundRect(rect, w / 2f, w / 2f, paint);
                    return false;
                }
                case PULSE: {
                    rest(canvas, hx, bx, x1, cy, 2.5f * d, track, buffer);
                    line(canvas, x0, hx, cy, (3f + 5f * level) * d, wave);
                    dot(canvas, hx, cy, (5f + 4f * level + 2.5f * grab) * d, wave);
                    return playing || level > 0.01f;
                }
                case COMET: {
                    rest(canvas, hx, bx, x1, cy, 2f * d, alpha(track, 0.8f), buffer);
                    if (hx - x0 > 1f) {
                        if (gradient == null || gradientColor != wave || gradientFrom != x0 || gradientTo != hx) {
                            gradient = new LinearGradient(x0, 0, hx, 0, new int[]{alpha(wave, 0.08f), alpha(wave, 0.45f),
                                    wave}, new float[]{0f, 0.6f, 1f}, Shader.TileMode.CLAMP);
                            gradientColor = wave;
                            gradientFrom = x0;
                            gradientTo = hx;
                        }
                        paint.setShader(gradient);
                        paint.setStyle(Paint.Style.STROKE);
                        paint.setStrokeWidth(3.5f * d);
                        canvas.drawLine(x0 + 1.75f * d, cy, Math.max(x0 + 1.75f * d, hx), cy, paint);
                        paint.setShader(null);
                    }
                    if (halo == null || haloColor != wave) {
                        // one unit circle per color, scaled to the beat: no shader made per frame
                        halo = new RadialGradient(0f, 0f, 1f, new int[]{alpha(wave, 0.8f), alpha(wave, 0.22f),
                                alpha(wave, 0f)}, new float[]{0f, 0.45f, 1f}, Shader.TileMode.CLAMP);
                        haloColor = wave;
                    }
                    float reach = (10f + 4f * level + 2f * grab) * d;  // 16 dp at most: the line is 16 dp above the bar's bottom
                    matrix.reset();
                    matrix.setScale(reach, reach);
                    matrix.postTranslate(hx, cy);
                    halo.setLocalMatrix(matrix);
                    glow.setShader(halo);
                    glow.setAlpha(Math.round(255 * (0.7f + 0.3f * level)));
                    canvas.drawCircle(hx, cy, reach, glow);
                    dot(canvas, hx, cy, (4.5f + 1.5f * level + 2f * grab) * d, wave);
                    return playing || level > 0.01f;
                }
                case COVER: {
                    rest(canvas, hx, bx, x1, cy, 3f * d, track, buffer);
                    line(canvas, x0, hx, cy, 3f * d, wave);
                    float radius = (11f + 2f * grab) * d;
                    Bitmap bitmap = cover();
                    if (bitmap == null) {
                        dot(canvas, hx, cy, radius * 0.6f, wave);
                        return false;
                    }
                    if (bitmap != shaderBitmap) {
                        shaderBitmap = bitmap;
                        coverShader = new BitmapShader(bitmap, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                    }
                    if (playing) {
                        turn = (turn + dt * 45f) % 360f;  // one turn in 8 s, like a record
                    }
                    float size = Math.min(bitmap.getWidth(), bitmap.getHeight());
                    float scale = radius * 2f / size;
                    matrix.reset();
                    matrix.setTranslate(-bitmap.getWidth() / 2f, -bitmap.getHeight() / 2f);
                    matrix.postScale(scale, scale);
                    matrix.postRotate(turn);
                    matrix.postTranslate(hx, cy);
                    coverShader.setLocalMatrix(matrix);
                    dot(canvas, hx, cy, radius + 1.5f * d, wave);
                    paint.setShader(coverShader);
                    paint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(hx, cy, radius, paint);
                    paint.setShader(null);
                    return playing;
                }
                case TIME: {
                    rest(canvas, hx, bx, x1, cy, 3f * d, track, buffer);
                    String label = clock(duration() * progress);
                    float w = text.measureText(label) + 14f * d;
                    float h = (18f + 2f * grab) * d;
                    float left = Math.max(0f, Math.min(bar.getWidth() - w, hx - w / 2f));
                    line(canvas, x0, left + h / 2f, cy, 3f * d, wave);
                    paint.setShader(null);
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(wave);
                    rect.set(left, cy - h / 2f, left + w, cy + h / 2f);
                    canvas.drawRoundRect(rect, h / 2f, h / 2f, paint);
                    text.setColor(onWave | 0xff000000);
                    Paint.FontMetrics m = text.getFontMetrics();
                    canvas.drawText(label, left + w / 2f, cy - (m.ascent + m.descent) / 2f, text);
                    return false;
                }
                case BARS: {
                    float step = 4.5f * d;
                    int count = Math.max(4, (int) ((x1 - x0) / step));
                    float gap = (x1 - x0) / count;
                    if (heights.length != count + 1) {
                        heights = new float[count + 1];
                    }
                    float[] b = playing ? bands() : null;
                    boolean alive = false;
                    paint.setShader(null);
                    paint.setStyle(Paint.Style.STROKE);
                    paint.setStrokeWidth(2.2f * d);
                    for (int i = 0; i <= count; i++) {
                        float target = 0f;
                        if (b != null && b.length > 0) {
                            // the line is the spectrum laid out from low to high, mirrored around the middle
                            float at = Math.abs(i / (float) count * 2f - 1f);
                            target = b[Math.min(b.length - 1, (int) ((1f - at) * (b.length - 1)))];
                        }
                        float eased = heights[i] + (target - heights[i]) * Math.min(1f, dt * (target > heights[i] ? 20f : 6f));
                        heights[i] = eased;
                        alive |= eased > 0.01f;
                        float x = x0 + i * gap;
                        float half = (1.4f + 9f * Math.max(0f, Math.min(1f, eased))) * d;
                        paint.setColor(x <= hx ? wave : x <= bx ? buffer : track);
                        canvas.drawLine(x, cy - half, x, cy + half, paint);
                    }
                    float w = (3f + grab) * d;
                    float h = (22f + 2f * grab) * d;
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(wave);
                    rect.set(hx - w / 2f, cy - h / 2f, hx + w / 2f, cy + h / 2f);
                    canvas.drawRoundRect(rect, w / 2f, w / 2f, paint);
                    return playing || alive;
                }
                default:
                    return false;
            }
        }

        void drawLoading(Canvas canvas, float x0, float x1, float cy, int track, int wave, long now) {
            line(canvas, x0, x1, cy, 3f * dp, track);
            float span = (x1 - x0) * 0.25f;
            float t = (now % 1400) / 1400f;
            float from = x0 - span + (x1 - x0 + span) * t;
            line(canvas, Math.max(x0, from), Math.min(x1, from + span), cy, 3f * dp, wave);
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
