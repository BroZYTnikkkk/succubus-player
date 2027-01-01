// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.os.Handler;
import android.os.Looper;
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
    public static final int ONE_UI = 10;
    public static final int APPLE = 11;  // Apple Music: a thin capsule in the text's color, no handle, thicker while held
    public static final int M3E_WAVE = 12;  // Material 3 Expressive: smooth sine wave playing, flattens via spring on pause
    private static final int LAST = M3E_WAVE;
    /** The ONE_UI style's versions, as Samsung drew its media line. */
    public static final int ONE_UI_6 = 0, ONE_UI_7 = 1, ONE_UI_85 = 2, ONE_UI_9 = 3;

    private static final String BAR = "com.exteragram.messenger.player.ui.WavySeekBar";
    private static final float CENTER_FROM_BOTTOM = 16f;  // WavySeekBar.LINE_CENTER_FROM_BOTTOM_DP
    private static final float EDGE = 2f;  // WavySeekBar.EDGE_DP

    private static Field progressField, dragField, dragProgressField, bufferField, playingField, loadingField,
            collapseField, waveField, trackField, bufferColorField, textColorField, speedField, bubbleField;
    private static boolean fieldsBroken;

    private static Method controllerInstance, playingMessage, durationMethod, audioInfo, coverMethod;
    private static boolean mediaBroken;

    private static boolean beats = true;  // the pulse and the comet swell with the music (Beat)
    private static int oneUi = ONE_UI_9;  // which One UI's line the ONE_UI style draws

    private SeekLine() {
    }

    /** Whether the pulse and the comet styles follow the music's hits; off, they rest at their quiet size. */
    public static void beats(boolean on) {
        beats = on;
    }

    /** Which One UI's media line the ONE_UI style draws: ONE_UI_6 .. ONE_UI_9. */
    public static void oneUi(int version) {
        oneUi = Math.max(ONE_UI_6, Math.min(ONE_UI_9, version));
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
        if (line.style != style && style == M3E_WAVE) {
            boolean playingNow = false;
            try {
                playingNow = playingField != null && playingField.getBoolean(bar);
            } catch (Throwable ignored) {
            }
            line.waveMotion.amplitude.snap(playingNow ? 3.5f : 0f);
        }
        line.style = style;
        Line.pulseShown = style == PULSE;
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
            speedField = field(bar, "playbackSpeed");
            try {
                bubbleField = field(bar, "bubbleColor");  // the player's text color (APPLE); a client without it: the wave's
            } catch (Throwable ignored) {
                bubbleField = null;
            }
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
        boolean free;  // no client's bar under it: the popup player gives everything to drawFree
        float freeSpeed = 1f;
        float rim;  // 0..1, free: the line stands on the card's very edge, what is under it is cut off by the card
        // this line's length against the player's: a short line's motion crosses it in the same time, not at the
        // same speed (BroNik 2026-12-18: the popup's pulse ran far too fast)
        float pace = 1f;
        final float full;  // px, the player's line on this phone standing
        static float swings = 1f;  // the spring's pace: a short line gets slower, so wider, swings
        static long playerAt;  // uptime ms the player's own line was drawn last; with both on screen it sets the spring
        Bitmap freeCover;
        float lifted, liftSpeed;  // 0..1, free: how far the drop of TIME and COVER has left the line
        boolean lifting;
        long lastFrame;
        float shown = -1f;  // the progress drawn, gliding (glide)
        float[] grown = new float[0];  // BARS: each bar's drawn height, easing to its heard one
        float level;  // Beat.hit() of this frame
        float grab;  // 0..1, how much the handle is held
        float turn;  // the cover thumb's angle, degrees
        final Path path = new Path();
        // M3E_WAVE: smooth sine wave that flattens to a straight line on pause via Default Spatial spring.
        private final WaveMotion waveMotion = new WaveMotion();
        private float m3ePhase = 0f;
        private float m3eCollapse = 0f;
        float swing;  // ONE_UI: the hills' height now, 0..1, eased in and out with the playback
        static final int MOUNDS = 5;  // ONE_UI: four in the cover's colors, a white one in front
        static final float[] DRIFT = {0.35f, 0.5f, 0.27f, 0.43f, 0.6f};
        static final float[] PUFF = {1.1f, 1.6f, 1.3f, 1.9f, 1.4f};
        final float[] drift = {0f, 2f, 4f, 1f, 3f};  // ONE_UI: where each hill wanders, radians
        final float[] puff = {0f, 1f, 2.5f, 4f, 5.5f};  // ONE_UI: each hill's rising and sinking, radians
        final int[] tones = new int[MOUNDS];
        final LinearGradient[] fills = new LinearGradient[MOUNDS];
        Bitmap toneSource;
        int toneWave;
        float toneLine = -1f;
        boolean toned;
        Bitmap shaderBitmap;
        BitmapShader coverShader;
        int gradientColor;
        float gradientFrom, gradientTo;
        LinearGradient gradient;
        RadialGradient halo;
        int haloColor;
        // PULSE: a trace of the music, as a monitor draws it (BroNik 2026-12-16: "реально по битам", slower, the dot
        // riding it a little). The line is a spring that each hit of the music kicks, harder for a stronger hit: it
        // swings and settles, so no two beats look alike. Its height is sampled every TRACE_STEP dp of the run and the
        // samples go back along the played line. BroNik 2026-12-17: the trace goes on with the player closed (one
        // trace for the app, stepped by TICK while no line draws it), and on a pause it keeps running, unkicked, until
        // the line is flat; only then does it stop.
        static final int TRACE_KEPT = 640;
        static final float[] trace = new float[TRACE_KEPT];
        static int traceNext, flat = TRACE_KEPT;  // flat: samples in a row at rest, the newest ones
        static float traceRun, springY, springV, lastHit, lastLevel;
        static int lastEvent = Integer.MIN_VALUE;
        static long springAt, drawnAt;  // uptime ms of the trace's last step, and of the last line that drew it
        static boolean pulseShown;  // a line in the PULSE style is attached

        Line(View bar) {
            this.bar = bar;
            dp = bar.getResources().getDisplayMetrics().density;
            android.util.DisplayMetrics screen = bar.getResources().getDisplayMetrics();
            full = Math.max(1f, Math.min(screen.widthPixels, screen.heightPixels) - 2f * EDGE * dp);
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
            float clampedCollapse = Math.max(0f, Math.min(1f, collapse));
            m3eCollapse = clampedCollapse;
            float fade = 1f - clampedCollapse;
            if (fade <= 0.01f) {
                lastFrame = 0;
                return;  // the immersive mode's thin line is the bar's own again
            }
            progress = Math.max(0f, Math.min(1f, progress));
            long now = SystemClock.uptimeMillis();
            float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
            lastFrame = now;
            boolean moving;
            if (style == M3E_WAVE) {
                moving = waveMotion.drag(dragging, dt);
                grab = waveMotion.amount();
            } else {
                grab += ((dragging ? 1f : 0f) - grab) * Math.min(1f, dt * 14f);
                moving = grab > 0.01f && grab < 0.99f;
            }
            progress = glide(progress, dragging, playing, dt);

            float cy = height - CENTER_FROM_BOTTOM * dp;
            float x0 = EDGE * dp;
            float x1 = width - EDGE * dp;
            float hx = x0 + (x1 - x0) * progress;
            float bx = x0 + (x1 - x0) * Math.max(progress, Math.min(1f, buffer));
            int save = canvas.save();
            if (fade < 1f) {
                canvas.saveLayerAlpha(0, 0, width, height, Math.round(fade * 255));
            }
            if (loading) {
                drawLoading(canvas, x0, x1, cy, track, wave, now);
                moving = true;
            } else {
                level = beats ? Beat.hit() : 0f;
                playerAt = now;
                swings = 1f;
                moving |= drawStyle(canvas, x0, x1, cy, hx, bx, wave, track, bufferColor, onWave, playing, dt, progress);
            }
            canvas.restoreToCount(save);
            moving |= playing;  // the head glides between the client's progress updates
            if (moving && bar.isShown() && bar.getAlpha() > 0f) {
                bar.postInvalidateOnAnimation();
            } else if (!moving) {
                lastFrame = 0;
            }
        }

        /** The popup player's line: no client's bar, every value given. True while it wants the next frame. */
        boolean drawFree(Canvas canvas, int look, float x0, float x1, float cy, float reported, boolean held,
                         boolean playing, int wave, int track, int onWave) {
            style = look;
            m3eCollapse = 0f;
            long now = SystemClock.uptimeMillis();
            float dt = lastFrame == 0 || now - lastFrame > 400 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
            lastFrame = now;
            grab += ((held ? 1f : 0f) - grab) * Math.min(1f, dt * 14f);
            float progress = glide(Math.max(0f, Math.min(1f, reported)), held, playing, dt);
            float hx = x0 + (x1 - x0) * progress;
            float aim = held ? 1f : 0f;
            liftSpeed += ((aim - lifted) * 300f - liftSpeed * 24f) * dt;
            lifted = Math.max(0f, lifted + liftSpeed * dt);
            lifting = Math.abs(aim - lifted) > 0.004f || Math.abs(liftSpeed) > 0.05f;
            if (!lifting) {
                lifted = aim;
                liftSpeed = 0f;
            }
            level = beats ? Beat.hit() : 0f;
            pace = Math.max(0.2f, Math.min(1f, (x1 - x0) / full));
            if (now - playerAt > 300) {
                swings = FREE_SWINGS;
            }
            boolean moving = drawStyle(canvas, x0, x1, cy, hx, hx, wave, track, track, onWave, playing, dt, progress);
            return moving || playing || lifting || grab > 0.01f && grab < 0.99f;
        }

        /**
         * The client moves the progress in steps (its timer, not every frame): between them the head goes on at
         * the song's own pace and leans gently toward the reported place, so it glides instead of hopping. A seek,
         * a drag or a jump bigger than a moment's worth puts it right there.
         */
        float glide(float reported, boolean dragging, boolean playing, float dt) {
            double length = duration();
            if (dragging || shown < 0f || length <= 0 || Math.abs(reported - shown) > Math.max(0.01f, 1.5f / (float) length)) {
                shown = reported;
                return shown;
            }
            if (playing) {
                float speed = 1f;
                try {
                    speed = Math.max(0.25f, Math.min(4f, free ? freeSpeed : speedField.getFloat(bar)));
                } catch (Throwable ignored) {
                }
                shown += (float) (dt * speed / length);
                shown += (reported - shown) * Math.min(1f, dt * 2.5f);
            } else {
                shown += (reported - shown) * Math.min(1f, dt * 12f);
            }
            shown = Math.max(0f, Math.min(1f, shown));
            return shown;
        }

        void line(Canvas canvas, float from, float to, float cy, float thick, int color) {
            if (to - from < 0.5f) {
                return;
            }
            thick = stout(thick);
            paint.setShader(null);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(thick);
            paint.setColor(color);
            canvas.drawLine(from + thick / 2f, cy, Math.max(from + thick / 2f, to - thick / 2f), cy, paint);
        }

        /** A thin stroke as it is drawn: on the popup's edge half of it is cut off, so a still look is thicker there. */
        float stout(float thick) {
            boolean still = style != PULSE && style != BARS && style != ONE_UI;
            return free && still && thick < 6f * dp ? thick * (1f + 1.1f * rim) : thick;
        }

        /** How big the dot on the line is: there is none on the popup's edge, half a dot looks like a mistake. */
        float knob() {
            return free ? 1f - rim : 1f;
        }

        static float ease(float t) {
            t = Math.max(0f, Math.min(1f, t));
            return t * t * (3f - 2f * t);
        }

        static float mid(float from, float to, float t) {
            return from + (to - from) * t;
        }

        /**
         * The round corner between a line's edge at y and a circle standing on it: an arc that touches both, so the
         * joint has no facets. side -1 the circle's left, 1 its right; down -1 over the line, 1 under it.
         */
        private void fillet(Canvas canvas, float x, float y, float r, float round, float edge, float side, float down) {
            if (round <= 0f) {
                return;
            }
            float fy = edge + down * round;
            float rise = y - fy;
            float reach = r + round;
            if (Math.abs(rise) >= reach) {
                return;  // the circle does not come to this edge
            }
            float fx = x + side * (float) Math.sqrt(reach * reach - rise * rise);
            float angle = (float) Math.toDegrees(Math.atan2(rise, x - fx));
            float sweep = (angle + 90f * down) % 360f;  // from the point on the line the short way to the circle
            sweep = sweep > 180f ? sweep - 360f : sweep < -180f ? sweep + 360f : sweep;
            rect.set(fx - round, fy - round, fx + round, fy + round);
            path.rewind();
            path.moveTo(fx, edge);
            path.arcTo(rect, -90f * down, sweep);
            path.lineTo(x, y);
            path.lineTo(x, edge);
            path.close();
            canvas.drawPath(path, paint);
        }

        /**
         * The popup's handle as a drop of the line itself (BroNik 2026-12-19): the line swells into a body w by h; held,
         * the body rises, its neck gets thin and breaks. base is how high its middle is while it lies. Returns its middle.
         */
        float drop(Canvas canvas, float cx, float w, float h, float thick, float base, float from, float to, float cy, int color) {
            float d = dp;
            float r = h / 2f;
            float gap = 4f * d;
            float middle = cy - mid(base, thick / 2f + gap + r, Math.min(1.15f, lifted));
            float lineTop = cy - thick / 2f;
            float low = middle + r;
            float left = cx - w / 2f;
            float right = cx + w / 2f;
            paint.setShader(null);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(color);
            rect.set(left, middle - r, right, low);
            canvas.drawRoundRect(rect, r, r, paint);
            float round = 4f * d * (1f - ease(lifted / 0.6f));
            if (round > 0.3f * d) {
                float end = cy + thick / 2f * rim;  // ahead of the song it runs out to nothing
                fillet(canvas, left + r, middle, r, Math.min(round, left - from), lineTop, -1f, -1f);
                fillet(canvas, left + r, middle, r, Math.min(round, left - from), cy + thick / 2f, -1f, 1f);
                fillet(canvas, right - r, middle, r, Math.min(round, to - right), end, 1f, -1f);
                fillet(canvas, right - r, middle, r, Math.min(round, to - right), end, 1f, 1f);
            }
            float open = lineTop - low;
            if (open <= 0f || lifted >= 1f && !lifting) {
                return middle;
            }
            float t = open / gap;
            path.rewind();
            if (t < 0.62f) {
                float neck = mid(Math.max(3f * d, w / 2f - r * 0.8f), 0.8f * d, ease(t / 0.62f));
                float flare = Math.min(5f * d, 1.5f * d + open);
                path.moveTo(cx - neck - flare, cy);
                path.lineTo(cx - neck - flare, lineTop);
                path.cubicTo(cx - neck, lineTop, cx - neck, low, cx - neck - flare * 0.6f, low - 1.5f * d);
                path.lineTo(cx + neck + flare * 0.6f, low - 1.5f * d);
                path.cubicTo(cx + neck, low, cx + neck, lineTop, cx + neck + flare, lineTop);
                path.lineTo(cx + neck + flare, cy);
            } else {
                float still = 1f - ease((t - 0.62f) / 0.38f);
                float tip = open * 0.5f * still;  // both halves draw back after the break
                path.moveTo(cx - 5f * d, low - 1.5f * d);
                path.quadTo(cx - 0.8f * d, low, cx, low + tip);
                path.quadTo(cx + 0.8f * d, low, cx + 5f * d, low - 1.5f * d);
                path.close();
                path.moveTo(cx - 5f * d, cy);
                path.quadTo(cx - 0.8f * d, lineTop, cx, lineTop - tip);
                path.quadTo(cx + 0.8f * d, lineTop, cx + 5f * d * still, cy);  // nothing of it stays ahead of the song
            }
            path.close();
            canvas.drawPath(path, paint);
            return middle;
        }

        void dot(Canvas canvas, float x, float cy, float radius, int color) {
            if (radius < 0.4f * dp) {
                return;
            }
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

        static final long TICK_MS = 33;  // the trace's step while no line draws it: 30 a second
        static Handler ticker;
        static boolean ticking;
        static Method mcInstance, mcPlaying, mcPaused;

        static final Runnable TICK = new Runnable() {
            @Override
            public void run() {
                ticking = false;
                if (!pulseShown) {
                    return;
                }
                long now = SystemClock.uptimeMillis();
                boolean playing = clientPlaying();
                if (now - drawnAt > 3 * TICK_MS) {  // the player is closed or its line is off screen
                    step(now, playing, beats ? Beat.hit() : 0f);
                }
                if (stirring(playing)) {
                    tick();
                }
            }
        };

        /** The next step of the trace on the main thread, once: it ends by itself when the trace is at rest. */
        static void tick() {
            if (ticking) {
                return;
            }
            if (ticker == null) {
                ticker = new Handler(Looper.getMainLooper());
            }
            ticking = true;
            ticker.postDelayed(TICK, TICK_MS);
        }

        /** Music plays now, asked of the client's MediaController (a closed player has no line to ask). */
        static boolean clientPlaying() {
            try {
                if (mcInstance == null) {
                    Class<?> type = Class.forName("org.telegram.messenger.MediaController");
                    mcInstance = type.getMethod("getInstance");
                    mcPlaying = type.getMethod("getPlayingMessageObject");
                    mcPaused = type.getMethod("isMessagePaused");
                }
                Object controller = mcInstance.invoke(null);
                return mcPlaying.invoke(controller) != null && !((Boolean) mcPaused.invoke(controller));
            } catch (Throwable error) {
                return false;
            }
        }

        static final float TRACE_SPEED = 40f;  // dp a second the trace runs back on the player's line (pace)
        static final float TRACE_STEP = 1f;  // dp between two samples
        static final float TRACE_TALL = 11f;  // dp: a full swing above or below the line
        static final float SPRING_W = (float) (2 * Math.PI * 3.2);  // 3.2 swings a second: one some 12 dp wide
        // the popup's line stands almost at the card's bottom edge (BroNik 2026-12-18): what moves rises over it and
        // barely goes under it, and its fine patterns are coarser than the same ones on the player's line
        static final float FREE_SWINGS = 0.48f;  // the spring is slower
        static final float FREE_RUN = 1.35f;  // and the trace runs faster: together a swing is almost twice as wide
        static final float FREE_SLOWEST = 0.45f;  // in focus the line is shorter, the trace on it is the same
        static final float FREE_RISE = 1.25f;
        static final float FREE_COARSE = 1.35f;  // the bars', beads' and dashes' step, the hills' period
        static final float TRACE_TAIL = 0.5f;  // how high the tail stays at the very start
        static final float SPRING_DAMP = 0.3f;  // a hit rings for about two swings

        /** A hit's kick by its strength (0.25..1) on a curve: a middling hit barely stirs the line, only a strong,
         *  loud one throws it full height (BroNik 2026-12-16). */
        static float curve(float strength) {
            float t = Math.max(0f, Math.min(1f, (strength - 0.3f) / 0.7f));
            float eased = t * t * (3f - 2f * t);
            return (0.11f + 0.89f * eased * (float) Math.sqrt(eased)) * 1.35f;  // the weakest still a small tremble
        }

        /** The spring over dt of playing: each rise of the hit kicks it up, a rise of the music's level a little. */
        static void spring(float dt, float hit, float energy) {
            float kick = Math.max(0f, energy - lastLevel) * 0.12f;
            if (beats) {
                // each hit Beat counts kicks on its own, also one that comes while the last still rings
                int count = Beat.events();
                if (count != lastEvent) {
                    if (lastEvent != Integer.MIN_VALUE) {
                        kick += curve(Beat.strength());
                        springV = Math.max(springV, 0f);  // a hit on the way down turns it up at once
                    }
                    lastEvent = count;
                }
            } else {
                kick += Math.max(0f, hit - lastHit) * 1.35f;
            }
            springV += kick * SPRING_W * swings;
            lastHit = hit;
            lastLevel = energy;
            settle(dt);
        }

        /** On a pause: no kicks, the spring settles and the trace runs on until it is flat. */
        static void drift(float dt) {
            if (beats) {
                lastEvent = Beat.events();  // hits counted meanwhile do not kick it when the music comes back
            }
            settle(dt);
        }

        /** The trace over dt since its last step, playing or not; a long gap (no line drew it, no tick) runs at rest. */
        static void step(long now, boolean playing, float hit) {
            float dt = springAt == 0 ? 0.016f : (now - springAt) / 1000f;
            springAt = now;
            if (dt > 0.1f) {
                drift(Math.min(dt - 0.05f, TRACE_KEPT * TRACE_STEP / TRACE_SPEED));
                dt = 0.05f;
            }
            if (playing) {
                spring(dt, hit, beats ? Beat.level() : 0f);
            } else {
                drift(dt);
            }
        }

        /** Still moving: playing, or the trace not yet flat after a pause. */
        static boolean stirring(boolean playing) {
            return playing || flat < TRACE_KEPT || Math.abs(springY) > 0.01f;
        }

        static void settle(float dt) {
            float left = dt;
            float w = SPRING_W * swings;
            while (left > 0f) {
                float h = Math.min(left, 1f / 240f);
                springV += (-w * w * springY - 2f * SPRING_DAMP * w * springV) * h;
                springY += springV * h;
                left -= h;
            }
            springY = Math.max(-1.25f, Math.min(1.25f, springY));
            traceRun += dt * TRACE_SPEED;
            while (traceRun >= TRACE_STEP) {
                traceRun -= TRACE_STEP;
                trace[traceNext] = springY;
                traceNext = (traceNext + 1) % TRACE_KEPT;
                flat = Math.abs(springY) < 0.01f ? Math.min(TRACE_KEPT, flat + 1) : 0;
            }
        }

        /** The spring's height i samples back; 0 is the head, now. */
        float traced(int i) {
            return i <= 0 ? springY : trace[(traceNext - i + TRACE_KEPT) % TRACE_KEPT];
        }

        /** A full swing's height, px: lower on a short line, as its swings are narrower there. */
        float tall() {
            return TRACE_TALL * dp * (free ? (float) Math.sqrt(Math.max(FREE_SLOWEST, pace)) * FREE_RISE : 1f);
        }

        /** A swing as it is drawn: as it is on the player's line, on the popup's a quarter of it goes under the line. */
        float swung(float y) {
            if (!free) {
                return y;
            }
            float under = 0.375f + 0.125f * rim;  // on the edge there is nothing under the line
            return (1f - under) * y + under * ((float) Math.sqrt(y * y + 0.0225f) - 0.15f);
        }

        /** What a fine pattern's step is times. */
        float coarse() {
            return free ? FREE_COARSE : 1f;
        }

        /** The played line as the trace: the head at the spring's height now, the samples behind it; fading toward
         *  the start. */
        void pulse(Canvas canvas, float x0, float hx, float cy, int wave) {
            float d = dp;
            float tall = tall();
            float run = free ? Math.max(FREE_SLOWEST, pace * FREE_RUN) : 1f;
            float gap = TRACE_STEP * d * run;  // the samples are moments of time: a short line packs them closer
            path.reset();
            // a touch of smoothing (BroNik 2026-12-16): each point is a light 1-6-1 average of its neighbours, and the
            // line bends through the midpoints between them instead of turning sharp corners
            float prevX = hx, prevY = cy - swung(traced(0)) * tall;
            path.moveTo(prevX, prevY);
            float x = hx - traceRun * d * run;
            // the whole trace calms from the head toward the line's start, on a curve, to half its height, not flat
            // (BroNik 2026-12-16)
            float calm = Math.max(1f, hx - x0);
            for (int i = 1; i <= TRACE_KEPT - 2 && prevX > x0; i++) {
                float u = 1f - Math.max(0f, Math.min(1f, (x - x0) / calm));  // 0 at the head, 1 at the start
                float y = cy - swung((traced(i - 1) + 6f * traced(i) + traced(i + 1)) / 8f) * tall
                        * (1f - (1f - TRACE_TAIL) * u * u);  // stays tall near the head, shrinks faster toward the start
                if (x <= x0) {  // the line's start: the last piece up to it
                    float t = (prevX - x0) / Math.max(0.0001f, prevX - x);
                    path.lineTo(x0, prevY + (y - prevY) * t);
                    break;
                }
                path.quadTo(prevX, prevY, (prevX + x) / 2f, (prevY + y) / 2f);
                prevX = x;
                prevY = y;
                x -= gap;
            }
            int key = wave ^ 1;  // not the comet's gradient, which shares these fields
            if (hx - x0 > 1f && (gradient == null || gradientColor != key || gradientFrom != x0 || gradientTo != hx)) {
                gradient = new LinearGradient(x0, 0, hx, 0, new int[]{alpha(wave, 0.25f), wave},
                        new float[]{0f, 1f}, Shader.TileMode.CLAMP);
                gradientColor = key;
                gradientFrom = x0;
                gradientTo = hx;
            }
            paint.setShader(hx - x0 > 1f ? gradient : null);
            paint.setColor(wave);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(stout(2.6f * d));
            paint.setStrokeJoin(Paint.Join.ROUND);
            paint.setStrokeCap(Paint.Cap.ROUND);
            canvas.drawPath(path, paint);
            paint.setShader(null);
            paint.setStrokeJoin(Paint.Join.MITER);
        }

        /** Draws the style; true while it moves on its own and wants the next frame. */
        boolean drawStyle(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track,
                          int buffer, int onWave, boolean playing, float dt, float progress) {
            float d = dp;
            switch (style) {
                case THIN: {
                    rest(canvas, hx, bx, x1, cy, 2f * d, track, buffer);
                    line(canvas, x0, hx, cy, 2.5f * d, wave);
                    dot(canvas, hx, cy, (5f + 2.5f * grab) * d * knob(), wave);
                    return false;
                }
                case APPLE: {
                    // resting a little in from the ends; held, it swells to the full width and twice as thick
                    int ink = wave;
                    if (!free && bubbleField != null) {
                        try {
                            ink = bubbleField.getInt(bar) | 0xff000000;
                        } catch (Throwable ignored) {
                        }
                    }
                    float thick = stout((5f + 5f * grab) * d);
                    float inset = 3f * d * (1f - grab);
                    float a0 = x0 + inset;
                    float a1 = x1 - inset;
                    float head = a0 + (a1 - a0) * progress;
                    float buffered = a0 + (a1 - a0) * Math.max(progress, (bx - x0) / Math.max(1f, x1 - x0));
                    rest(canvas, a0, buffered, a1, cy, thick, alpha(ink, 0.2f), alpha(ink, 0.28f));
                    line(canvas, a0, Math.max(head, a0 + thick), cy, thick, alpha(ink, 0.72f + 0.28f * grab));
                    return false;
                }
                case CAPSULE: {
                    float thick = (8f + 4f * grab) * d;
                    rest(canvas, x0, bx, x1, cy, thick, track, buffer);
                    line(canvas, x0, Math.max(hx, x0 + thick), cy, thick, wave);
                    return false;
                }
                case BEADS: {
                    float step = 7f * d * coarse();
                    int count = Math.max(2, (int) ((x1 - x0) / step));
                    float gap = (x1 - x0) / count;
                    cy -= free ? 1.6f * rim * d : 0f;  // whole beads, not halves
                    paint.setShader(null);
                    paint.setStyle(Paint.Style.FILL);
                    for (int i = 0; i <= count; i++) {
                        float x = x0 + i * gap;
                        boolean played = x <= hx;
                        paint.setColor(played ? wave : x <= bx ? buffer : track);
                        float size = (played ? 2.2f : 1.6f) * d;
                        if (free) {  // no handle: the beads swell where the song is, and shrink behind it
                            float off = (x - hx) / gap;
                            size += (1.6f + 0.6f * rim + 1.4f * grab) * d * (float) Math.exp(-off * off * 0.7f);
                        }
                        canvas.drawCircle(x, cy, free ? size * (1f + 0.25f * rim) : size, paint);
                    }
                    if (!free) {
                        dot(canvas, hx, cy, (5f + 2.5f * grab) * d, wave);
                    }
                    return false;
                }
                case DASHES: {
                    float dash = 6f * d * coarse();
                    float gap = 3.5f * d * coarse();
                    float thick = stout(3f * d);
                    cy -= free ? 1.5f * rim * d : 0f;  // whole dashes, not halves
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
                    float h = (16f + 4f * grab) * d * knob();
                    if (h < thick) {
                        return false;
                    }
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(wave);
                    rect.set(hx - w / 2f, cy - h / 2f, hx + w / 2f, cy + h / 2f);
                    canvas.drawRoundRect(rect, w / 2f, w / 2f, paint);
                    return false;
                }
                case PULSE: {
                    // a trace of the music: every hit kicks the line, it swings and settles, and runs back
                    rest(canvas, hx, bx, x1, cy, 3f * d, track, buffer);
                    long now = SystemClock.uptimeMillis();
                    step(now, playing, level);
                    drawnAt = now;
                    pulse(canvas, x0, hx, cy, wave);
                    // the dot rides the trace a little: a third of its swing
                    dot(canvas, hx, cy - swung(springY) * tall() * 0.33f, (5.5f + 1.5f * level + 2f * grab) * d * knob(), wave);
                    tick();
                    return stirring(playing);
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
                        if (free) {
                            paint.setColor(wave);  // the track's alpha would dim the tail away
                        }
                        paint.setShader(gradient);
                        if (free) {
                            // one body from the thin tail to the round head, instead of a line with a dot on it
                            float head = (3.6f + 0.6f * rim + 1.2f * level + 1.6f * grab) * d;
                            float tail = (0.8f + 1.4f * rim) * d;
                            paint.setStyle(Paint.Style.FILL);
                            path.rewind();
                            path.moveTo(x0, cy - tail);
                            path.cubicTo(mid(x0, hx, 0.6f), cy - tail, mid(x0, hx, 0.75f), cy - head, hx, cy - head);
                            rect.set(hx - head, cy - head, hx + head, cy + head);
                            path.arcTo(rect, -90f, 180f);
                            path.cubicTo(mid(x0, hx, 0.75f), cy + head, mid(x0, hx, 0.6f), cy + tail, x0, cy + tail);
                            path.close();
                            canvas.drawPath(path, paint);
                        } else {
                            paint.setStyle(Paint.Style.STROKE);
                            paint.setStrokeWidth(3.5f * d);
                            canvas.drawLine(x0 + 1.75f * d, cy, Math.max(x0 + 1.75f * d, hx), cy, paint);
                        }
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
                    if (!free) {
                        dot(canvas, hx, cy, (4.5f + 1.5f * level + 2f * grab) * d, wave);
                    }
                    return playing || level > 0.01f;
                }
                case COVER: {
                    rest(canvas, hx, bx, x1, cy, 3f * d, track, buffer);
                    line(canvas, x0, hx, cy, 3f * d, wave);
                    float radius = ((free ? 9f : 11f) + 2f * grab) * d;
                    if (free) {
                        float in = (radius + 3f * d) * rim;  // the card's round corners
                        hx = Math.max(x0 + in, Math.min(x1 - in, hx));
                    }
                    Bitmap bitmap = freeCover != null ? freeCover : cover();
                    if (free && bitmap != null) {  // the ring around it is a part of the line; there is no room under it
                        float body = 2f * (radius + 1.5f * d);
                        cy = drop(canvas, hx, body, body, stout(3f * d), (2.5f + 4.5f * rim) * d, x0, x1, cy, wave);
                    }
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
                    if (!free) {
                        dot(canvas, hx, cy, radius + 1.5f * d, wave);
                    }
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
                    float in = free ? 9f * d * rim : 0f;  // the card's round corners
                    float left = Math.max((free ? x0 : 0f) + in,
                            Math.min((free ? x1 - in : bar.getWidth()) - w, hx - w / 2f));
                    line(canvas, x0, free ? hx : left + h / 2f, cy, 3f * d, wave);
                    if (free) {
                        cy = drop(canvas, left + w / 2f, w, h, stout(3f * d), (h / 2f / d - 2.5f) * rim * d, x0, x1, cy, wave);
                    } else {
                        paint.setShader(null);
                        paint.setStyle(Paint.Style.FILL);
                        paint.setColor(wave);
                        rect.set(left, cy - h / 2f, left + w, cy + h / 2f);
                        canvas.drawRoundRect(rect, h / 2f, h / 2f, paint);
                    }
                    text.setColor(onWave | 0xff000000);
                    Paint.FontMetrics m = text.getFontMetrics();
                    canvas.drawText(label, left + w / 2f, cy - (m.ascent + m.descent) / 2f, text);
                    return false;
                }
                case BARS: {
                    // as a voice message in Telegram: the whole song's loudness as rounded bars (Waveform, read
                    // from its file), the played ones in the line's color, the rest in the track's; dots while the
                    // file is read, then the bars grow out of them
                    float step = 4.5f * d * coarse();
                    int count = Math.max(4, (int) ((x1 - x0) / step));
                    float gap = (x1 - x0) / count;
                    float[] wave2 = null;
                    try {
                        wave2 = Waveform.of(playingMessage(controller()), bar);
                    } catch (Throwable ignored) {
                    }
                    if (grown.length != count) {
                        grown = new float[count];
                    }
                    boolean growing = false;
                    paint.setShader(null);
                    paint.setStrokeWidth(2.6f * d);
                    for (int i = 0; i < count; i++) {
                        float target = 0f;
                        if (wave2 != null) {
                            int from = i * wave2.length / count;
                            int to = Math.max(from + 1, (i + 1) * wave2.length / count);
                            for (int k = from; k < to && k < wave2.length; k++) {
                                target = Math.max(target, wave2[k]);
                            }
                            target = 0.1f + 0.9f * target;
                        }
                        grown[i] += (target - grown[i]) * Math.min(1f, dt * 8f);
                        growing |= Math.abs(target - grown[i]) > 0.005f;
                    }
                    // the bars twice: in the track's colors, then in the line's own clipped at the head, so a bar
                    // fills bit by bit as the head passes over it
                    drawBars(canvas, x0, gap, count, cy, bx, false, wave, track, buffer);
                    int clip = canvas.save();
                    canvas.clipRect(0f, cy - 30f * d, hx, cy + 30f * d);  // the popup's line is at 0: not from the top
                    drawBars(canvas, x0, gap, count, cy, bx, true, wave, track, buffer);
                    canvas.restoreToCount(clip);
                    if (grab > 0.01f) {  // held: a thin thumb shows where the song will go on from
                        float w = 2.5f * d;
                        float h = 24f * d * grab;
                        paint.setStyle(Paint.Style.FILL);
                        paint.setColor(wave);
                        rect.set(hx - w / 2f, cy - h / 2f, hx + w / 2f, cy + h / 2f);
                        canvas.drawRoundRect(rect, w / 2f, w / 2f, paint);
                    }
                    return growing;
                }
                case ONE_UI: {
                    float target = playing ? (1f - grab) * (1f + 0.35f * level) : 0f;
                    swing += (target - swing) * Math.min(1f, dt * (target > swing ? 5f : 3f));
                    if (playing) {
                        for (int i = 0; i < MOUNDS; i++) {
                            drift[i] = wrap(drift[i] + dt * DRIFT[i]);
                            puff[i] = wrap(puff[i] + dt * PUFF[i]);
                        }
                    }
                    switch (oneUi) {
                        case ONE_UI_6:
                            oneUi6(canvas, x0, x1, cy, hx, bx, wave, track, buffer);
                            break;
                        case ONE_UI_7:
                            oneUi7(canvas, x0, x1, cy, hx, bx, wave, track, buffer);
                            break;
                        case ONE_UI_85:
                            oneUi85(canvas, x0, x1, cy, hx, bx, wave, track, buffer);
                            break;
                        default:
                            oneUi9(canvas, x0, x1, cy, hx, bx, wave, track, buffer);
                            break;
                    }
                    return playing || swing > 0.01f;
                }
                case M3E_WAVE:
                    return drawM3eWave(canvas, x0, x1, cy, hx, bx, wave, track, buffer, playing, dt);
                default:
                    return false;
            }
        }

        /**
         * Material 3 Expressive Wavy SeekBar: active left segment is a smooth 28 dp sine wave whose amplitude springs
         * cleanly to 0 on pause; inactive right segment is a flat 4 dp line; thumb is a 4x24 dp (5x28 dp dragging)
         * vertical rounded pill with 5 dp visual gaps on both sides. Zero per-frame allocations.
         */
        boolean drawM3eWave(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track,
                            int buffer, boolean playing, float dt) {
            float d = dp;
            boolean collapsed = m3eCollapse > 0.05f;
            boolean activeWave = playing && !collapsed;
            boolean ampMoving = waveMotion.wave(activeWave, dt);
            boolean animate = activeWave && !M3eMotion.reduced();
            if (animate) {
                float speed = 1f;
                try {
                    speed = Math.max(0.25f, Math.min(4f, free ? freeSpeed : speedField.getFloat(bar)));
                } catch (Throwable ignored) {
                }
                m3ePhase = wrap(m3ePhase + dt * 4.5f * speed);
            }

            float stroke = 4f * d;
            float halfStroke = stroke * 0.5f;
            float thumbW = (4f + 1f * grab) * d;
            float thumbH = (24f + 4f * grab) * d;
            float thumbHalf = thumbW * 0.5f;
            float thumbR = thumbHalf;
            if (!free) {
                hx = WaveMotion.center(hx, x0, x1, thumbHalf, d);
            }
            float gap = 5f * d;

            float activeLeft = x0 + halfStroke;
            float activeRight = hx - thumbHalf - gap - halfStroke;
            float inactiveLeft = hx + thumbHalf + gap + halfStroke;
            float inactiveRight = x1 - halfStroke;

            paint.setShader(null);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(stroke);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeJoin(Paint.Join.ROUND);

            // Inactive flat track right of thumb (+ optional buffer + M3E end stop dot).
            if (inactiveRight >= inactiveLeft) {
                paint.setColor(track);
                canvas.drawLine(inactiveLeft, cy, inactiveRight, cy, paint);
                float bufRight = Math.min(inactiveRight, bx - halfStroke);
                if (bufRight >= inactiveLeft && buffer != 0 && buffer != track) {
                    paint.setColor(buffer);
                    canvas.drawLine(inactiveLeft, cy, bufRight, cy, paint);
                }
                if (inactiveRight > inactiveLeft + 2f * d) {
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(wave);
                    canvas.drawCircle(inactiveRight, cy, 1.5f * d, paint);
                    paint.setStyle(Paint.Style.STROKE);
                }
            }

            // Active wavy (or settled flat) track left of thumb.
            float ampPx = Math.max(0f, waveMotion.amplitude.value) * d;
            if (activeRight >= activeLeft) {
                paint.setColor(wave);
                if (ampPx < 0.05f || activeRight - activeLeft < 1f) {
                    canvas.drawLine(activeLeft, cy, activeRight, cy, paint);
                } else {
                    float k = (float) (2.0 * Math.PI / (28.0 * d));
                    float step = Math.max(1f, 2f * d);
                    path.rewind();
                    float y0 = cy + (float) Math.sin((activeLeft - x0) * k - m3ePhase) * ampPx;
                    path.moveTo(activeLeft, y0);
                    for (float x = activeLeft + step; x < activeRight; x += step) {
                        float y = cy + (float) Math.sin((x - x0) * k - m3ePhase) * ampPx;
                        path.lineTo(x, y);
                    }
                    float yEnd = cy + (float) Math.sin((activeRight - x0) * k - m3ePhase) * ampPx;
                    path.lineTo(activeRight, yEnd);
                    canvas.drawPath(path, paint);
                }
            }
            paint.setStrokeJoin(Paint.Join.MITER);

            // Vertical M3E pill thumb (4x24 dp resting -> 5x28 dp dragging).
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(wave);
            rect.set(hx - thumbHalf, cy - thumbH * 0.5f, hx + thumbHalf, cy + thumbH * 0.5f);
            canvas.drawRoundRect(rect, thumbR, thumbR, paint);

            return animate || ampMoving;
        }

        /** Keeps an angle small, so the sine stays exact after hours of playback. */
        static float wrap(float angle) {
            float turn = 2f * (float) Math.PI;
            return angle - turn * (float) Math.floor(angle / turn);
        }

        static float smooth(float t) {
            t = Math.max(0f, Math.min(1f, t));
            return t * t * (3f - 2f * t);
        }

        static int mix(int color, int other, float share) {
            float s = Math.max(0f, Math.min(1f, share));
            int r = Math.round(((color >> 16) & 0xff) * (1f - s) + ((other >> 16) & 0xff) * s);
            int g = Math.round(((color >> 8) & 0xff) * (1f - s) + ((other >> 8) & 0xff) * s);
            int b = Math.round((color & 0xff) * (1f - s) + (other & 0xff) * s);
            return (color & 0xff000000) | (r << 16) | (g << 8) | b;
        }

        /** How tall a hill row stands now: its own breath, times the playback's swing. */
        float rise(float most, int i) {
            return most * dp * swing * (0.6f + 0.4f * (float) Math.sin(puff[i]));
        }

        /** One UI 6: the line itself swells into soft, solid bulges of its own color. */
        void oneUi6(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track, int buffer) {
            float d = dp;
            rest(canvas, hx, bx, x1, cy, 2.5f * d, track, buffer);
            float thick = 4f * d;
            float start = x0 + thick / 2f;
            if (hx > start + 1f && swing > 0.01f) {
                hill(canvas, start, hx, cy, thick / 2f, rise(6f, 0), 150f * d, drift[0] * 2f, 22f * d, wave);
                hill(canvas, start, hx, cy, thick / 2f, rise(5f, 1), 95f * d, drift[1] * 2f + 2f, 22f * d, wave);
            }
            line(canvas, x0, hx + thick / 2f, cy, thick, wave);
            dot(canvas, hx, cy, (6f + 2f * grab) * d * knob(), wave);
        }

        /** One UI 7: a light, thin line with see-through hills in pale tints of its color, row over row. */
        void oneUi7(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track, int buffer) {
            float d = dp;
            rest(canvas, hx, bx, x1, cy, 2.5f * d, track, buffer);
            float thick = 2.5f * d;
            float start = x0 + thick / 2f;
            int light = mix(wave, 0xffffffff, 0.75f);
            if (hx > start + 1f && swing > 0.01f) {
                float[] periods = {120f, 85f, 64f, 100f};
                float[] tints = {0.25f, 0.5f, 0.7f, 0.9f};
                for (int i = 0; i < 4; i++) {
                    hill(canvas, start, hx, cy, thick / 2f, rise(10f - i, i), periods[i] * d, drift[i] * 3f + i * 1.6f,
                         14f * d, alpha(mix(wave, 0xffffffff, tints[i]), 0.55f));
                }
            }
            line(canvas, x0, hx + thick / 2f, cy, thick, light);
            dot(canvas, hx, cy, (6.5f + 2f * grab) * d * knob(), mix(wave, 0xffffffff, 0.9f));
        }

        /** One UI 8.5: a bold line with one broad hill of the same color fused on, a paler one drifting behind. */
        void oneUi85(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track, int buffer) {
            float d = dp;
            rest(canvas, hx, bx, x1, cy, 4f * d, track, buffer);
            float thick = 4.5f * d;
            float start = x0 + thick / 2f;
            if (hx > start + 1f && swing > 0.01f) {
                hill(canvas, start, hx, cy, thick / 2f, rise(9f, 1), 200f * d, drift[1] * 2f + 1.7f, 26f * d,
                     alpha(mix(wave, 0xffffffff, 0.3f), 0.5f));
                hill(canvas, start, hx, cy, thick / 2f, rise(11f, 0), 260f * d, drift[0] * 2f, 26f * d, alpha(wave, 0.9f));
            }
            line(canvas, x0, hx + thick / 2f, cy, thick, wave);
            dot(canvas, hx, cy, (6f + 2f * grab) * d * knob(), mix(wave, 0xffffffff, 0.3f));
        }

        /** One UI 9: a bold line with soft mounds in pale tints of the cover's colors; the thumb in a white ring, glowing. */
        void oneUi9(Canvas canvas, float x0, float x1, float cy, float hx, float bx, int wave, int track, int buffer) {
            float d = dp;
            rest(canvas, hx, bx, x1, cy, 4f * d, alpha(track, 0.8f), buffer);
            tone(wave, cy);
            float thick = 4.5f * d;
            float span = hx - x0;
            if (span > 4f * d && swing > 0.01f) {
                float ramp = Math.min(0.9f * span, 240f * d);
                for (int i = 0; i < MOUNDS; i++) {
                    float spot = hx - ramp * (0.25f + 0.5f * (0.5f + 0.5f * (float) Math.sin(drift[i])));
                    float reach = ramp * (0.4f + 0.06f * i);
                    float height = rise(i == MOUNDS - 1 ? 4f : 9f, i);
                    mound(canvas, x0, hx, cy - thick / 2f, spot, reach, height, fills[i]);
                }
            }
            line(canvas, x0, hx + thick / 2f, cy, thick, wave);
            if (halo == null || haloColor != wave) {
                halo = new RadialGradient(0f, 0f, 1f, new int[]{alpha(wave, 0.6f), alpha(wave, 0.18f), alpha(wave, 0f)},
                        new float[]{0f, 0.5f, 1f}, Shader.TileMode.CLAMP);
                haloColor = wave;
            }
            float glowReach = (12f + 2f * level + 2f * grab) * d;
            matrix.reset();
            matrix.setScale(glowReach, glowReach);
            matrix.postTranslate(hx, cy);
            halo.setLocalMatrix(matrix);
            glow.setShader(halo);
            glow.setAlpha(255);
            canvas.drawCircle(hx, cy, glowReach, glow);
            dot(canvas, hx, cy, (7.5f + 2f * grab) * d * knob(), 0xffffffff);
            dot(canvas, hx, cy, (5.5f + 2f * grab) * d * knob(), wave);
        }

        /** ONE_UI 9: the mounds' colors, the cover's most vivid hues (shades of the line's color when there is none). */
        void tone(int wave, float cy) {
            Bitmap bitmap = freeCover != null ? freeCover : cover();
            if (!toned || bitmap != toneSource || wave != toneWave) {
                toneSource = bitmap;
                toneWave = wave;
                toned = true;
                int found = bitmap != null ? vivid(bitmap, tones, MOUNDS - 1) : 0;
                // a cover with fewer colors gets lighter and deeper shades of its own: no hue the cover lacks
                int base = found > 0 ? tones[0] : wave;
                float[] shades = {0f, 0.35f, -0.25f, 0.6f};
                for (int i = found; i < MOUNDS - 1; i++) {
                    float shade = shades[i];
                    tones[i] = shade >= 0f ? mix(base, 0xffffffff, shade) : mix(base, 0xff000000, -shade);
                }
                tones[MOUNDS - 1] = 0xffffffff;
                toneLine = -1f;
            }
            if (toneLine != cy) {
                toneLine = cy;
                for (int i = 0; i < MOUNDS; i++) {
                    int pale = i == MOUNDS - 1 ? tones[i] : mix(tones[i], 0xffffffff, 0.35f);
                    float strength = i == MOUNDS - 1 ? 0.45f : 0.85f;
                    fills[i] = new LinearGradient(0f, cy - 12f * dp, 0f, cy, new int[]{alpha(pale, strength),
                            alpha(pale, strength * 0.6f)}, null, Shader.TileMode.CLAMP);
                }
            }
        }

        /** Up to count vivid colors of the picture, one per hue, the most present first, made bright. */
        static int vivid(Bitmap bitmap, int[] into, int count) {
            int[] pixels = new int[24 * 24];
            try {
                Bitmap source = bitmap;
                if (source.getConfig() == Bitmap.Config.HARDWARE) {
                    source = source.copy(Bitmap.Config.ARGB_8888, false);
                }
                Bitmap small = Bitmap.createScaledBitmap(source, 24, 24, true);
                small.getPixels(pixels, 0, 24, 0, 0, 24, 24);
                if (small != source) {
                    small.recycle();
                }
                if (source != bitmap) {
                    source.recycle();
                }
            } catch (Throwable error) {
                return 0;
            }
            float[] weight = new float[12];
            float[][] sum = new float[12][3];
            float[] hsv = new float[3];
            for (int pixel : pixels) {
                Color.colorToHSV(pixel, hsv);
                float w = hsv[1] * hsv[1] * hsv[2];
                if (w < 0.03f) {
                    continue;
                }
                int bucket = ((int) (hsv[0] / 30f)) % 12;
                weight[bucket] += w;
                sum[bucket][0] += w * ((pixel >> 16) & 0xff);
                sum[bucket][1] += w * ((pixel >> 8) & 0xff);
                sum[bucket][2] += w * (pixel & 0xff);
            }
            float most = 0f;
            for (float w : weight) {
                most = Math.max(most, w);
            }
            float least = Math.max(0.6f, most * 0.2f);  // a speck of color (a logo, a sticker) is not the cover's
            int found = 0;
            while (found < count) {
                int best = -1;
                for (int b = 0; b < 12; b++) {
                    if (weight[b] > least && (best < 0 || weight[b] > weight[best])) {
                        best = b;
                    }
                }
                if (best < 0) {
                    break;
                }
                int color = Color.rgb(Math.round(sum[best][0] / weight[best]), Math.round(sum[best][1] / weight[best]),
                        Math.round(sum[best][2] / weight[best]));
                Color.colorToHSV(color, hsv);
                hsv[1] = Math.max(0.35f, hsv[1]);
                hsv[2] = Math.max(0.9f, hsv[2]);
                into[found++] = Color.HSVToColor(hsv);
                weight[best] = 0f;
            }
            return found;
        }

        /** ONE_UI 9: one soft mound over the line around spot, sinking at both ends of the played part. */
        void mound(Canvas canvas, float from, float to, float cy, float spot, float reach, float height, LinearGradient fill) {
            float left = Math.max(from, spot - reach);
            float right = Math.min(to, spot + reach);
            if (height < 0.3f || right - left < 2f) {
                return;
            }
            float ends = 20f * dp;
            path.rewind();
            path.moveTo(left, cy);
            for (float x = left; x <= right; x += 2f * dp) {
                float u = (x - spot) / reach;
                float shape = Math.max(0f, 1f - u * u);
                float sink = smooth((to - x) / ends) * smooth((x - from) / ends);
                path.lineTo(x, cy - height * shape * shape * sink);
            }
            path.lineTo(right, cy);
            path.close();
            paint.setShader(fill);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(0xffffffff);
            canvas.drawPath(path, paint);
            paint.setShader(null);
        }

        /** One see-through hill row over the line: rounded bumps of the given period, sinking at both ends. */
        void hill(Canvas canvas, float from, float to, float cy, float lift, float rise, float period, float shift,
                  float ends, int color) {
            if (rise < 0.3f) {
                return;
            }
            ends *= pace;
            float k = 2f * (float) Math.PI / (period * pace * coarse());
            float step = 2f * dp;
            path.rewind();
            path.moveTo(from, cy);
            for (float x = from; x < to; x += step) {
                path.lineTo(x, top(x, from, to, cy, lift, rise, k, shift, ends));
            }
            path.lineTo(to, cy - lift);
            path.lineTo(to, cy);
            path.close();
            paint.setShader(null);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(color);
            canvas.drawPath(path, paint);
        }

        static float top(float x, float from, float to, float cy, float lift, float rise, float k, float shift, float ends) {
            float bump = 0.5f + 0.5f * (float) Math.sin((x - from) * k + shift);
            float edge = smooth(Math.min((x - from) / ends, (to - x) / ends));
            return cy - lift - rise * edge * bump * bump;
        }

        /** The bars at their grown heights: played, all in the line's color; else the buffer's up to bx, the track's after. */
        void drawBars(Canvas canvas, float x0, float gap, int count, float cy, float bx, boolean played, int wave,
                      int track, int buffer) {
            float d = dp;
            for (int i = 0; i < count; i++) {
                float x = x0 + (i + 0.5f) * gap;
                paint.setColor(played ? wave : x <= bx ? buffer : track);
                if (grown[i] < 0.02f) {
                    paint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(x, cy, 1.3f * d, paint);
                } else {
                    float up = (1.3f + (free ? 12f : 8.7f) * grown[i]) * d;
                    float down = free ? (1.3f + 1.7f * grown[i]) * d : up;
                    paint.setStyle(Paint.Style.STROKE);
                    canvas.drawLine(x, cy - up, x, cy + down, paint);
                }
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
