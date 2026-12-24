// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;

import org.telegram.messenger.ImageReceiver;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.HashMap;
import java.util.Random;
import java.util.WeakHashMap;

/**
 * The player's backdrop: the cover blurred across the screen, and a glass plate under the tab bar that is made of
 * the same picture. Every kind is prepared once per cover on a small bitmap (a three pass box blur is close to a
 * Gaussian one), so a frame costs one or two bitmap draws. Static calls only: Python cannot hold objects of this
 * DEX across a reinstall.
 *
 * Kinds: 2 Gaussian, 3 vivid (Mornye's own: saturated and darker), 4 frosted glass, 5 liquid glass, 6 ColorOS glass.
 */
public final class Backdrop {

    public static final int GLOW = 1;
    public static final int GAUSS = 2;
    public static final int VIVID = 3;
    public static final int FROST = 4;
    public static final int LIQUID = 5;
    public static final int COLOROS = 6;
    public static final int GRADIENT = 7;  // Spotify: the cover's own color running down into the dark, no blur
    public static final int MUTED = 8;  // Mornye: two muted tones of the cover's average, corner to corner, no blur
    public static final int LIVE = 9;  // Apple Music: the cover blurred deep and saturated, slowly flowing while it plays

    // drawFrame's flags beyond the first seven (backdrop.py)
    private static final int LIVE_MOTION = 128;  // the living backdrop may move (the graphics level keeps the glow)
    private static final int SHADOW_PAUSE = 256;  // the cover's shadow fades as the paused cover shrinks

    private static final int SIZE = 128;
    private static final int SMALLEST = 88;  // the blurred picture's side, px: small for a strong blur, large for a weak one
    private static final int LARGEST = 560;

    private static final Paint PAINT = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
    private static final Paint FILL = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint STROKE = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint SHADOW = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF RECT = new RectF();
    private static final RectF PLATE = new RectF();
    private static final RectF SOURCE = new RectF();
    private static final RectF EDGE = new RectF();
    private static final Matrix MATRIX = new Matrix();

    // the plate's picture: the backdrop blurred once more (frosted and ColorOS glass blur what is behind them harder)
    private static Bitmap heavy;
    private static Bitmap heavyOf;
    private static Bitmap noise;
    private static BitmapShader noiseShader;
    private static Object liquid;  // RuntimeShader, API 33+; Object so the class loads on older phones
    private static boolean liquidBroken;
    private static LinearGradient rim;
    private static float rimTop = -1f;
    private static float rimBottom = -1f;
    private static LinearGradient deepShader;
    private static int deepKey;
    private static Bitmap plateBitmap;
    private static BitmapShader plateShader;
    private static Bitmap liquidBitmap;
    private static BitmapShader liquidShader;
    private static ColorMatrixColorFilter colorOsFilter;
    public static String why = "";

    // Cached reflection and per-frame state for drawFrame / drawPlate / shadowMoved / modeSegment / peeks / hitScan.
    private static final HashMap<String, Field> FIELDS = new HashMap<>();
    private static final HashMap<String, Method> METHODS = new HashMap<>();
    private static final WeakHashMap<View, Integer> LAST_MODE_TINT = new WeakHashMap<>();
    private static WeakReference<Bitmap> lastSourceRef;
    private static int lastSourceGen;
    private static Bitmap currentBackdrop;
    private static int lastMadeKind = -1;
    private static float lastMadeStrength = -1f;
    private static boolean lastPainted;
    private static int lastBaseColor;
    private static boolean hasBaseColor;
    private static int lastDarkBg;
    private static boolean lastDarkVal;
    private static boolean hasDarkVal;
    private static float lastShadowScale = 1f;
    private static int lastFrameWidth;
    private static int lastFrameHeight;
    private static float lastFrameShown;
    private static int lastFrameBg;
    private static int lastFrameText;
    private static boolean lastFrameDark;
    private static Paint[] shadePaints;
    private static int shadeW;
    private static int shadeH;
    private static Object lastSpeedBg;
    private static int lastSpeedDot;
    private static String lastPeekTitle;
    private static int lastPeekRoom = -1;
    private static String lastPeekShown = "";
    private static float lastPeekHalf;
    private static final int[] SCAN_LOC = new int[2];
    private static Field buttonRectsField;
    private static boolean buttonRectsBroken;

    private Backdrop() {
    }

    /** The blurred cover for one kind. strength 0..1 scales the blur. Null when there is nothing to blur. */
    public static Bitmap make(Bitmap source, int kind, float strength) {
        return make(source, kind, strength, true);
    }

    /** glass: the second, stronger blur the panels of FROST and COLOROS are made of is wanted too. */
    static Bitmap make(Bitmap source, int kind, float strength, boolean glass) {
        if (source == null || source.isRecycled()) {
            return null;
        }
        try {
            Bitmap software = source.getConfig() == Bitmap.Config.HARDWARE ? source.copy(Bitmap.Config.ARGB_8888, false) : source;
            if (software == null) {
                return null;
            }
            float s = Math.max(0f, Math.min(1f, strength));
            if (kind == GRADIENT || kind == MUTED) {
                int[] pixels = read(software, SIZE);
                return kind == GRADIENT ? gradient(pixels, s) : muted(pixels);
            }
            float wide;  // the radius of the three boxes on a picture of SIZE, not a whole number: every percent counts
            float saturation;
            float brightness;
            switch (kind) {
                case LIVE:  // no shape of the cover left, only its colors
                    wide = 6f + 6f * s;
                    saturation = 1.5f;
                    brightness = 0.85f;
                    break;
                case VIVID:  // Mornye: blur(60px) saturate(1.7) brightness(.8) on a page about 400 px wide
                    wide = 3f + 7f * s;
                    saturation = 1.7f;
                    brightness = 0.8f;
                    break;
                case FROST:
                    wide = 3f + 6f * s;
                    saturation = 0.85f;
                    brightness = 1f;
                    break;
                case LIQUID:  // the glass is clear: the picture stays readable, only softened
                    wide = 1f + 3f * s;
                    saturation = 1.25f;
                    brightness = 0.95f;
                    break;
                case COLOROS:
                    wide = 4f + 7f * s;
                    saturation = 1.35f;
                    brightness = 1.05f;
                    break;
                default:
                    wide = 2f + 7f * s;
                    saturation = 1.1f;
                    brightness = 1f;
                    break;
            }
            float spread = sigma(wide) / SIZE;  // of the picture's side
            // the box grows until it is smooth (3) and its picture is not under SMALLEST; the picture's size follows the strength
            int radius = 1;
            while ((radius < 3 || sigma(radius) / spread < SMALLEST) && sigma(radius + 1) / spread <= LARGEST) {
                radius++;
            }
            int size = Math.max(SMALLEST, Math.min(LARGEST, Math.round(sigma(radius) / spread)));
            int[] pixels = read(software, size);
            adjust(pixels, saturation, brightness);
            float part = spread * size / sigma(radius);
            int[] sharp = part < 0.97f ? pixels.clone() : null;
            blur(pixels, radius, 3, size);
            if (sharp != null) {  // a blur weaker than the smallest box: a part of it over the sharp picture
                soften(pixels, sharp, part * part);
            }
            Bitmap result = Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888);
            if (glass && (kind == FROST || kind == COLOROS)) {
                pixels = read(result, SIZE);
                blur(pixels, Math.round(wide * 2f) + 2, 3, SIZE);
                heavy = Bitmap.createBitmap(pixels, SIZE, SIZE, Bitmap.Config.ARGB_8888);
                heavyOf = result;
            }
            return result;
        } catch (Throwable t) {
            why = "make: " + t;
            return null;
        }
    }

    private static int[] read(Bitmap picture, int size) {
        Bitmap small = Bitmap.createScaledBitmap(picture, size, size, true);
        int[] pixels = new int[size * size];
        small.getPixels(pixels, 0, size, 0, 0, size, size);
        return pixels;
    }

    /** How wide a Gaussian three boxes of this radius are. */
    private static float sigma(float radius) {
        float span = 2f * radius + 1f;
        return (float) Math.sqrt((span * span - 1) / 4f);
    }

    private static void soften(int[] blurred, int[] sharp, float part) {
        int keep = Math.round(256 * Math.max(0f, Math.min(1f, part)));
        for (int i = 0; i < blurred.length; i++) {
            int a = blurred[i];
            int b = sharp[i];
            int rb = ((a & 0xFF00FF) * keep + (b & 0xFF00FF) * (256 - keep)) >>> 8 & 0xFF00FF;
            int g = ((a & 0xFF00) * keep + (b & 0xFF00) * (256 - keep)) >>> 8 & 0xFF00;
            blurred[i] = 0xFF000000 | rb | g;
        }
    }

    /**
     * The cover's leading color, the way Spotify paints its player: colorful pixels count more than grey ones, so a
     * small red title on a grey photo does not win but a large colored area does. Then a vertical gradient from
     * that color at the top to a much darker one at the bottom. strength: how far down the color reaches.
     */
    private static Bitmap gradient(int[] pixels, float strength) {
        double r = 0;
        double g = 0;
        double b = 0;
        double weight = 0;
        float[] hsv = new float[3];
        for (int c : pixels) {
            Color.colorToHSV(c, hsv);
            double w = 0.15 + hsv[1] * hsv[2];  // saturated and bright pixels lead
            r += ((c >> 16) & 255) * w;
            g += ((c >> 8) & 255) * w;
            b += (c & 255) * w;
            weight += w;
        }
        int lead = Color.rgb((int) (r / weight), (int) (g / weight), (int) (b / weight));
        Color.colorToHSV(lead, hsv);
        hsv[1] = Math.min(1f, hsv[1] * 1.2f + 0.05f);
        hsv[2] = Math.max(0.28f, Math.min(0.62f, hsv[2]));  // never neon, never black: the text stays readable on it
        int top = Color.HSVToColor(hsv);
        hsv[2] = hsv[2] * 0.22f;
        int bottom = Color.HSVToColor(hsv);
        int[] column = new int[SIZE * SIZE];
        float reach = 0.45f + 0.5f * strength;
        for (int y = 0; y < SIZE; y++) {
            float t = Math.min(1f, y / (SIZE * reach));
            t = t * t * (3f - 2f * t);
            int color = blend(top, bottom, t);
            for (int x = 0; x < SIZE; x++) {
                column[y * SIZE + x] = color;
            }
        }
        return Bitmap.createBitmap(column, SIZE, SIZE, Bitmap.Config.ARGB_8888);
    }

    /**
     * Mornye's player background (mornyePlayerGradient in mornye_player_background.dart): the cover's average, its
     * saturation held at 0.34 or under, as two tones from the top left to the bottom right. Bright and mid covers keep
     * their tones; darker ones go darker with the cover, so a black cover ends near black rather than on grey.
     */
    private static Bitmap muted(int[] pixels) {
        long r = 0;
        long g = 0;
        long b = 0;
        for (int c : pixels) {
            r += (c >> 16) & 255;
            g += (c >> 8) & 255;
            b += c & 255;
        }
        int n = Math.max(1, pixels.length);
        float[] hsl = toHsl((float) r / n / 255f, (float) g / n / 255f, (float) b / n / 255f);
        float light = hsl[2];
        float depth = 0.1f + 0.9f * Math.max(0f, Math.min(1f, light / 0.35f));
        float sat = Math.min(hsl[1], 0.34f);
        int top = fromHsl(hsl[0], sat, (0.28f + light * 0.24f) * depth);
        int bottom = fromHsl(hsl[0], sat, (0.14f + light * 0.20f) * depth);
        int[] field = new int[SIZE * SIZE];
        float last = 2f * (SIZE - 1);
        for (int y = 0; y < SIZE; y++) {
            for (int x = 0; x < SIZE; x++) {
                field[y * SIZE + x] = blend(top, bottom, (x + y) / last);
            }
        }
        return Bitmap.createBitmap(field, SIZE, SIZE, Bitmap.Config.ARGB_8888);
    }

    /** r, g, b in 0..1 to hue (0..360), saturation and lightness (0..1), as Flutter's HSLColor counts them. */
    private static float[] toHsl(float r, float g, float b) {
        float max = Math.max(r, Math.max(g, b));
        float min = Math.min(r, Math.min(g, b));
        float light = (max + min) / 2f;
        float delta = max - min;
        float hue = 0f;
        if (delta > 0f) {
            if (max == r) {
                hue = 60f * (((g - b) / delta) % 6f);
            } else if (max == g) {
                hue = 60f * ((b - r) / delta + 2f);
            } else {
                hue = 60f * ((r - g) / delta + 4f);
            }
        }
        if (hue < 0f) {
            hue += 360f;
        }
        float sat = light == 0f || light == 1f ? 0f : delta / (1f - Math.abs(2f * light - 1f));
        return new float[] {hue, Math.max(0f, Math.min(1f, sat)), light};
    }

    private static int fromHsl(float hue, float sat, float light) {
        light = Math.max(0f, Math.min(1f, light));
        float chroma = (1f - Math.abs(2f * light - 1f)) * sat;
        float x = chroma * (1f - Math.abs((hue / 60f) % 2f - 1f));
        float m = light - chroma / 2f;
        float r;
        float g;
        float b;
        if (hue < 60f) {
            r = chroma; g = x; b = 0f;
        } else if (hue < 120f) {
            r = x; g = chroma; b = 0f;
        } else if (hue < 180f) {
            r = 0f; g = chroma; b = x;
        } else if (hue < 240f) {
            r = 0f; g = x; b = chroma;
        } else if (hue < 300f) {
            r = x; g = 0f; b = chroma;
        } else {
            r = chroma; g = 0f; b = x;
        }
        return Color.rgb(Math.round((r + m) * 255f), Math.round((g + m) * 255f), Math.round((b + m) * 255f));
    }

    private static int blend(int a, int b, float t) {
        return Color.rgb((int) (Color.red(a) + (Color.red(b) - Color.red(a)) * t),
                (int) (Color.green(a) + (Color.green(b) - Color.green(a)) * t),
                (int) (Color.blue(a) + (Color.blue(b) - Color.blue(a)) * t));
    }

    /** Saturation and brightness on packed pixels, the way CSS saturate() and brightness() do it. */
    private static void adjust(int[] pixels, float saturation, float brightness) {
        if (saturation == 1f && brightness == 1f) {
            return;
        }
        for (int i = 0; i < pixels.length; i++) {
            int c = pixels[i];
            float r = (c >> 16) & 255;
            float g = (c >> 8) & 255;
            float b = c & 255;
            float l = 0.2126f * r + 0.7152f * g + 0.0722f * b;
            r = (l + (r - l) * saturation) * brightness;
            g = (l + (g - l) * saturation) * brightness;
            b = (l + (b - l) * saturation) * brightness;
            pixels[i] = 0xff000000 | (clamp255(r) << 16) | (clamp255(g) << 8) | clamp255(b);
        }
    }

    private static int clamp255(float v) {
        return v < 0f ? 0 : (v > 255f ? 255 : (int) v);
    }

    /** passes of a box blur in both directions: three of them are close to a Gaussian blur. */
    private static void blur(int[] pixels, int radius, int passes, int size) {
        if (radius <= 0) {
            return;
        }
        int[] buffer = new int[pixels.length];
        for (int pass = 0; pass < passes; pass++) {
            box(pixels, buffer, radius, 1, size, size);
            box(buffer, pixels, radius, size, 1, size);
        }
    }

    private static void box(int[] in, int[] out, int radius, int step, int next, int size) {
        int span = radius * 2 + 1;
        for (int line = 0; line < size; line++) {
            int start = line * next;
            int r = 0;
            int g = 0;
            int b = 0;
            for (int i = -radius; i <= radius; i++) {
                int c = in[start + clamp(i, size) * step];
                r += (c >> 16) & 255;
                g += (c >> 8) & 255;
                b += c & 255;
            }
            for (int i = 0; i < size; i++) {
                out[start + i * step] = 0xff000000 | ((r / span) << 16) | ((g / span) << 8) | (b / span);
                int gone = in[start + clamp(i - radius, size) * step];
                int come = in[start + clamp(i + radius + 1, size) * step];
                r += ((come >> 16) & 255) - ((gone >> 16) & 255);
                g += ((come >> 8) & 255) - ((gone >> 8) & 255);
                b += (come & 255) - (gone & 255);
            }
        }
    }

    private static int clamp(int value, int size) {
        return value < 0 ? 0 : Math.min(value, size - 1);
    }

    /** Where the square backdrop lands: centered and large enough to cover the whole player. */
    private static void cover(int width, int height) {
        float side = Math.max(width, height);
        RECT.set((width - side) / 2f, (height - side) / 2f, (width + side) / 2f, (height + side) / 2f);
    }

    private static void mapTo(Bitmap picture) {
        SOURCE.set(0, 0, picture.getWidth(), picture.getHeight());
        MATRIX.setRectToRect(SOURCE, RECT, Matrix.ScaleToFit.FILL);
    }

    /**
     * The backdrop across the player, then a scrim of the player's own background color so its text keeps the
     * contrast it was picked for: darker on a dark theme, lighter on a light one. alpha: 0..1, how far it shows.
     */
    public static void paint(Canvas canvas, Bitmap backdrop, int width, int height, int kind, float alpha, int surface) {
        if (backdrop == null || backdrop.isRecycled() || alpha <= 0f) {
            lastBackdrop = null;
            return;
        }
        lastBackdrop = backdrop;
        lastKind = kind;
        lastAlpha = alpha;
        lastSurface = surface;
        cover(width, height);
        PAINT.setShader(null);
        PAINT.setColorFilter(null);
        PAINT.setAlpha((int) (255 * Math.min(1f, alpha)));
        if (kind == LIVE) {
            drift(canvas, backdrop, width, height);
        } else {
            canvas.drawBitmap(backdrop, null, RECT, PAINT);
        }
        float[] veil = veil(kind);
        float flat = veil[0];
        float bottom = veil[1];
        int rgb = surface & 0x00ffffff;
        int a = (int) (255 * flat * Math.min(1f, alpha));
        canvas.drawColor(rgb | (a << 24));
        // the lower half, where the text and the buttons are, a little deeper still
        int deep = (int) (255 * (bottom - flat) * Math.min(1f, alpha));
        if (deep > 0) {
            int key = (rgb * 31 + deep) * 31 + height;
            if (deepShader == null || deepKey != key) {
                deepShader = new LinearGradient(0, height * 0.45f, 0, height, rgb, rgb | (deep << 24), Shader.TileMode.CLAMP);
                deepKey = key;
            }
            FILL.setShader(deepShader);
            FILL.setAlpha(255);
            canvas.drawRect(0, height * 0.45f, width, height, FILL);
            FILL.setShader(null);
        }
        if (kind == FROST) {
            grain(canvas, 0, 0, width, height, 0.045f * alpha);
        }
    }

    /** How much of the player's own color lies over the picture: everywhere, and at the bottom. */
    static float[] veil(int kind) {
        float flat;
        float bottom;
        switch (kind) {
            case LIVE:  // the colors are the point, the text still reads
                flat = 0.14f;
                bottom = 0.42f;
                break;
            case VIVID:
                flat = 0.30f;
                bottom = 0.62f;
                break;
            case FROST:
                flat = 0.46f;
                bottom = 0.60f;
                break;
            case LIQUID:
                flat = 0.26f;
                bottom = 0.55f;
                break;
            case COLOROS:
                flat = 0.40f;
                bottom = 0.58f;
                break;
            case GRADIENT:  // the color is the point: only a light veil, deeper at the bottom
                flat = 0.08f;
                bottom = 0.45f;
                break;
            case MUTED:  // already muted and dark: a faint veil, a little more under the controls
                flat = 0.04f;
                bottom = 0.24f;
                break;
            default:
                flat = 0.36f;
                bottom = 0.60f;
                break;
        }
        return new float[]{flat, bottom};
    }

    private static float liveTime;  // seconds the living backdrop has flowed: it moves only while the music plays
    private static long liveClock;
    private static long liveDue;

    /**
     * LIVE: the blurred cover turning slowly around a wandering point, and over it the same picture mirrored, larger
     * and turning the other way at half strength, so the cover's own colors flow into each other. Both squares are
     * wider than the screen's diagonal: no edge ever shows.
     */
    private static void drift(Canvas canvas, Bitmap picture, int width, int height) {
        float t = liveTime;
        float half = (float) Math.hypot(width, height) * 0.6f;
        int alpha = PAINT.getAlpha();
        canvas.save();
        canvas.translate(width * (0.5f + 0.06f * (float) Math.sin(t * 0.21f)),
                height * (0.5f + 0.04f * (float) Math.cos(t * 0.17f)));
        canvas.rotate(t * 4f);  // a full turn in 90 s
        RECT.set(-half, -half, half, half);
        canvas.drawBitmap(picture, null, RECT, PAINT);
        canvas.restore();
        canvas.save();
        canvas.translate(width * (0.5f - 0.08f * (float) Math.sin(t * 0.13f)),
                height * (0.5f + 0.06f * (float) Math.sin(t * 0.19f + 1f)));
        canvas.rotate(90f - t * 6f);
        canvas.scale(-1.3f, 1.3f);
        PAINT.setAlpha(alpha / 2);
        canvas.drawBitmap(picture, null, RECT, PAINT);
        canvas.restore();
        PAINT.setAlpha(alpha);
        cover(width, height);  // RECT back to the whole player for those that follow
    }

    private static boolean livePlayingBroken;

    /** PlayerCoverView.playing; a client without it keeps the living backdrop still instead of failing the frame. */
    private static boolean coverPlaying(Object cover) {
        if (livePlayingBroken) {
            return false;
        }
        try {
            return getBool(cover, "playing");
        } catch (Throwable e) {
            livePlayingBroken = true;
            return false;
        }
    }

    // what paint drew last, so Glass can replay it under the views it shows
    private static Bitmap lastBackdrop;
    private static int lastKind;
    private static float lastAlpha;
    private static int lastSurface;

    /** The backdrop paint drew this frame, again, onto another canvas (Glass's recording of what is under it). */
    public static void replay(Canvas canvas, int width, int height) {
        if (lastBackdrop != null && !lastBackdrop.isRecycled()) {
            paint(canvas, lastBackdrop, width, height, lastKind, lastAlpha, lastSurface);
        }
    }

    /** No backdrop this frame (the glow, or a video over it): Glass replays the background color alone. */
    public static void forget() {
        lastBackdrop = null;
    }

    public static void grainOver(Canvas canvas, float left, float top, float right, float bottom, float alpha) {
        grain(canvas, left, top, right, bottom, alpha);
    }

    /** Fine grain: frosted glass is not perfectly smooth. */
    private static void grain(Canvas canvas, float left, float top, float right, float bottom, float alpha) {
        if (noise == null) {
            int side = 64;
            int[] dots = new int[side * side];
            Random random = new Random(7);
            for (int i = 0; i < dots.length; i++) {
                int v = random.nextInt(256);
                dots[i] = Color.argb(random.nextInt(256), v, v, v);
            }
            noise = Bitmap.createBitmap(dots, side, side, Bitmap.Config.ARGB_8888);
            noiseShader = new BitmapShader(noise, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT);
        }
        FILL.setShader(noiseShader);
        FILL.setAlpha((int) (255 * Math.min(1f, alpha)));
        canvas.drawRect(left, top, right, bottom, FILL);
        FILL.setShader(null);
        FILL.setAlpha(255);
    }

    /**
     * The glass under the tab bar. left..bottom: the bar's box in the player; surface and text: the player's colors;
     * density: px per dp. Frosted glass is edge to edge, the other kinds float as a capsule.
     */
    public static void plate(Canvas canvas, Bitmap backdrop, int width, int height, float left, float top, float right,
                             float bottom, int kind, int surface, int text, boolean dark, float density, float alpha) {
        if (backdrop == null || backdrop.isRecycled() || alpha <= 0f) {
            return;
        }
        int a255 = (int) (255 * Math.min(1f, alpha));
        cover(width, height);
        float radius;
        if (kind == FROST) {
            PLATE.set(left, top, right, bottom);
            radius = 0f;
        } else {
            float inset = (kind == LIQUID ? 12f : 10f) * density;
            PLATE.set(left + inset, top + 2f * density, right - inset, bottom - 6f * density);
            radius = Math.min(PLATE.height() / 2f, 28f * density);
        }
        if (kind == LIQUID) {
            mapTo(backdrop);
            if (liquid(canvas, backdrop, radius, surface, dark, density, a255)) {
                return;
            }
        }
        if (kind != FROST) {  // a floating plate casts a shadow
            SHADOW.setColor(Color.argb((int) (a255 * (dark ? 0.35f : 0.16f)), 0, 0, 0));
            SHADOW.setShadowLayer(14f * density, 0f, 4f * density, Color.argb((int) (a255 * (dark ? 0.45f : 0.22f)), 0, 0, 0));
            canvas.drawRoundRect(PLATE, radius, radius, SHADOW);
        }
        Bitmap picture = (kind == FROST || kind == COLOROS) && heavyOf == backdrop && heavy != null && !heavy.isRecycled() ? heavy : backdrop;
        mapTo(picture);
        if (plateShader == null || plateBitmap != picture) {
            plateBitmap = picture;
            plateShader = new BitmapShader(picture, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        }
        plateShader.setLocalMatrix(MATRIX);
        PAINT.setShader(plateShader);
        if (kind == COLOROS) {
            if (colorOsFilter == null) {
                ColorMatrix vivid = new ColorMatrix();
                vivid.setSaturation(1.4f);
                colorOsFilter = new ColorMatrixColorFilter(vivid);
            }
            PAINT.setColorFilter(colorOsFilter);
        } else {
            PAINT.setColorFilter(null);
        }
        PAINT.setAlpha(a255);
        canvas.drawRoundRect(PLATE, radius, radius, PAINT);
        PAINT.setShader(null);
        PAINT.setColorFilter(null);
        // frosted glass takes the surface color; ColorOS glass is milky white over a light theme and smoked over a dark one
        int tint;
        if (kind == COLOROS) {
            tint = dark ? Color.argb((int) (a255 * 0.30f), Color.red(surface), Color.green(surface), Color.blue(surface))
                    : Color.argb((int) (a255 * 0.42f), 255, 255, 255);
        } else {
            tint = (surface & 0x00ffffff) | (((int) (a255 * 0.55f)) << 24);
        }
        FILL.setColor(tint);
        canvas.drawRoundRect(PLATE, radius, radius, FILL);
        if (kind == FROST) {
            grain(canvas, PLATE.left, PLATE.top, PLATE.right, PLATE.bottom, 0.06f * alpha);
            // a hairline where the glass meets the player
            FILL.setColor((text & 0x00ffffff) | (((int) (a255 * 0.14f)) << 24));
            canvas.drawRect(PLATE.left, PLATE.top, PLATE.right, PLATE.top + Math.max(1f, density * 0.5f), FILL);
        } else {
            // a lit edge, bright on top and fading down the sides
            if (rim == null || rimTop != PLATE.top || rimBottom != PLATE.bottom) {
                rim = new LinearGradient(0, PLATE.top, 0, PLATE.bottom, Color.argb(150, 255, 255, 255),
                        Color.argb(25, 255, 255, 255), Shader.TileMode.CLAMP);
                rimTop = PLATE.top;
                rimBottom = PLATE.bottom;
            }
            STROKE.setStyle(Paint.Style.STROKE);
            STROKE.setStrokeWidth(Math.max(1f, density));
            STROKE.setShader(rim);
            STROKE.setAlpha(a255);
            float half = STROKE.getStrokeWidth() / 2f;
            EDGE.set(PLATE.left + half, PLATE.top + half, PLATE.right - half, PLATE.bottom - half);
            canvas.drawRoundRect(EDGE, radius - half, radius - half, STROKE);
            STROKE.setShader(null);
        }
    }

    // Liquid glass: the picture behind the plate bends toward its rim like a lens, splits a little into colors there,
    // and a light from the top left catches the edge. The signed distance to a rounded box gives both the bend and
    // the edge's normal. After Apple's Liquid Glass (WWDC 2025) in spirit, written from scratch in AGSL.
    private static final String LIQUID_SHADER =
            "uniform shader img;\n"
            + "uniform float4 box;\n"
            + "uniform float rad;\n"
            + "uniform float edge;\n"
            + "uniform float bend;\n"
            + "uniform float4 tint;\n"
            + "uniform float light;\n"
            + "float sd(float2 p, float2 b, float r) { float2 q = abs(p) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }\n"
            + "half4 main(float2 xy) {\n"
            + "  float2 c = (box.xy + box.zw) * 0.5; float2 hb = (box.zw - box.xy) * 0.5; float2 p = xy - c;\n"
            + "  float d = sd(p, hb, rad);\n"
            + "  float2 e = float2(1.0, 0.0);\n"
            + "  float2 n = float2(sd(p + e.xy, hb, rad) - sd(p - e.xy, hb, rad), sd(p + e.yx, hb, rad) - sd(p - e.yx, hb, rad));\n"
            + "  n = n / max(length(n), 0.0001);\n"
            + "  float t = clamp(1.0 + d / edge, 0.0, 1.0);\n"
            + "  float k = t * t * t;\n"
            + "  float2 uv = xy - n * k * bend;\n"
            + "  half4 col = img.eval(uv);\n"
            + "  col.r = img.eval(uv - n * k * 2.5).r;\n"
            + "  col.b = img.eval(uv + n * k * 2.5).b;\n"
            + "  col.rgb = mix(col.rgb, half3(tint.rgb), half(tint.a));\n"
            + "  float lit = pow(clamp(dot(n, normalize(float2(-0.55, -0.85))), 0.0, 1.0), 2.0) * smoothstep(edge * 0.45, 0.0, -d);\n"
            + "  float back = pow(clamp(dot(n, normalize(float2(0.55, 0.85))), 0.0, 1.0), 3.0) * smoothstep(edge * 0.3, 0.0, -d);\n"
            + "  float ring = smoothstep(1.6, 0.0, abs(d + 0.8));\n"
            + "  col.rgb += half3(lit * 0.5 * light + back * 0.18 * light + ring * 0.22 * light);\n"
            + "  return half4(col.rgb, 1.0);\n"
            + "}\n";

    private static boolean liquid(Canvas canvas, Bitmap backdrop, float radius, int surface, boolean dark, float density, int a255) {
        if (Build.VERSION.SDK_INT < 33 || liquidBroken || !canvas.isHardwareAccelerated()) {
            return false;
        }
        try {
            if (liquid == null) {
                liquid = new RuntimeShader(LIQUID_SHADER);
            }
            RuntimeShader shader = (RuntimeShader) liquid;
            if (liquidShader == null || liquidBitmap != backdrop) {
                liquidBitmap = backdrop;
                liquidShader = new BitmapShader(backdrop, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
            }
            liquidShader.setLocalMatrix(MATRIX);
            shader.setInputShader("img", liquidShader);
            shader.setFloatUniform("box", PLATE.left, PLATE.top, PLATE.right, PLATE.bottom);
            shader.setFloatUniform("rad", radius);
            shader.setFloatUniform("edge", 18f * density);
            shader.setFloatUniform("bend", 14f * density);
            shader.setFloatUniform("tint", Color.red(surface) / 255f, Color.green(surface) / 255f, Color.blue(surface) / 255f,
                    dark ? 0.16f : 0.22f);
            shader.setFloatUniform("light", dark ? 0.8f : 1f);
            SHADOW.setColor(Color.argb((int) (a255 * (dark ? 0.30f : 0.14f)), 0, 0, 0));
            SHADOW.setShadowLayer(16f * density, 0f, 6f * density, Color.argb((int) (a255 * (dark ? 0.40f : 0.20f)), 0, 0, 0));
            canvas.drawRoundRect(PLATE, radius, radius, SHADOW);
            PAINT.setShader(shader);
            PAINT.setColorFilter(null);
            PAINT.setAlpha(a255);
            canvas.drawRoundRect(PLATE, radius, radius, PAINT);
            PAINT.setShader(null);
            return true;
        } catch (Throwable t) {
            liquidBroken = true;
            why = "liquid: " + t;
            return false;
        }
    }

    /** A soft shadow under the big cover, drawn before the cover view so the cover hides its shape. */
    public static void shadow(Canvas canvas, float left, float top, float size, float radius, float density, float alpha, boolean dark) {
        if (alpha <= 0.01f || size <= 0f) {
            return;
        }
        // layers growing outward and fading, each a little lower: a soft fall-off without a blur (a shadow layer
        // on a round rect came out as a hard dark frame on the phone)
        float peak = Math.min(1f, alpha) * (dark ? 0.30f : 0.14f);
        int layers = 10;
        float step = 2.4f * density;
        FILL.setShader(null);
        for (int i = layers; i >= 1; i--) {
            float t = i / (float) layers;
            float grow = i * step - 4f * density;
            float drop = 4f * density + t * 10f * density;
            // the layers stack: at the cover's edge nearly all of them overlap, farther out fewer, so the darkness
            // falls off on its own; the outer ones are a touch lighter still
            int a = (int) (255 * peak / layers * (1.2f - 0.4f * t));
            FILL.setColor(Color.argb(Math.max(0, Math.min(255, a)), 0, 0, 0));
            RECT.set(left - grow, top - grow + drop, left + size + grow, top + size + grow + drop);
            float r = radius + Math.max(0f, grow);
            canvas.drawRoundRect(RECT, r, r, FILL);
        }
        FILL.setColor(Color.BLACK);
    }

    public static String why() {
        return why;
    }

    public static void invalidate() {
        lastSourceRef = null;
        lastSourceGen = 0;
        lastMadeKind = -1;
        lastMadeStrength = -1f;
        lastPainted = false;
        lastBackdrop = null;
    }

    private static boolean isDarkColor(int color) {
        if (hasDarkVal && color == lastDarkBg) {
            return lastDarkVal;
        }
        double r = ((color >> 16) & 255) / 255.0;
        double g = ((color >> 8) & 255) / 255.0;
        double b = (color & 255) / 255.0;
        r = r < 0.04045 ? r / 12.92 : Math.pow((r + 0.055) / 1.055, 2.4);
        g = g < 0.04045 ? g / 12.92 : Math.pow((g + 0.055) / 1.055, 2.4);
        b = b < 0.04045 ? b / 12.92 : Math.pow((b + 0.055) / 1.055, 2.4);
        lastDarkBg = color;
        lastDarkVal = (0.2126 * r + 0.7152 * g + 0.0722 * b) < 0.5;
        hasDarkVal = true;
        return lastDarkVal;
    }

    private static void drawShade(Canvas canvas, int width, int height, float amount) {
        if (shadePaints == null || shadeW != width || shadeH != height) {
            shadeW = width;
            shadeH = height;
            shadePaints = shadePaints(width, height);
        }
        shade(canvas, shadePaints, width, height, amount);
    }

    /** The morph draws the same shade on its own thread, with paints of its own. */
    static void shade(Canvas canvas, Paint[] paints, float width, float height, float amount) {
        int alpha = (int) (255 * Math.max(0f, Math.min(1f, amount)));
        for (Paint paint : paints) {
            paint.setAlpha(alpha);
            canvas.drawRect(0f, 0f, width, height, paint);
        }
    }

    static Paint[] shadePaints(float width, float height) {
        float rx = Math.max(1f, 1.2f * width);
        float ry = Math.max(1f, 0.8f * height);
        RadialGradient radial = new RadialGradient(width / 2f, 0f, rx,
                new int[]{Color.argb(13, 0, 0, 0), Color.argb(140, 0, 0, 0)},
                new float[]{0f, 0.7f}, Shader.TileMode.CLAMP);
        Matrix stretch = new Matrix();
        stretch.setScale(1f, ry / rx, width / 2f, 0f);
        radial.setLocalMatrix(stretch);
        LinearGradient linear = new LinearGradient(0f, 0f, 0f, Math.max(1f, height),
                Color.argb(38, 0, 0, 0), Color.argb(166, 0, 0, 0), Shader.TileMode.CLAMP);
        Paint[] paints = {new Paint(Paint.ANTI_ALIAS_FLAG), new Paint(Paint.ANTI_ALIAS_FLAG)};
        paints[0].setShader(radial);
        paints[1].setShader(linear);
        return paints;
    }

    /**
     * One frame of the backdrop in Java: returns bitmask
     * 1 = passing (!fullscreen), 2 = pending plate, 4 = has canvas video, 8 = has bitmap, 16 = dark.
     */
    public static int drawFrame(Canvas canvas, Object sheet, Object layout, Object cover, int kind, float strength,
                                float coverRadiusPx, float density, int flags, float swipeShown) {
        try {
            if (!getBool(layout, "fullscreen")) {
                return 1;
            }
            Object colors = getObj(sheet, "colors");
            if (colors == null) {
                return 0;
            }
            int bg = getInt(colors, "background");
            int text = getInt(colors, "text");
            boolean dark = isDarkColor(bg);
            boolean coverShadow = (flags & 1) != 0;
            boolean shade = (flags & 2) != 0;
            boolean canvasInCover = (flags & 4) != 0;
            boolean videoCut = (flags & 8) != 0;
            boolean panelHidden = (flags & 16) != 0;
            boolean playerShift = (flags & 32) != 0;
            boolean glassAttached = (flags & 64) != 0;
            if (glassAttached && (!hasBaseColor || bg != lastBaseColor)) {
                lastBaseColor = bg;
                hasBaseColor = true;
                Glass.base(bg);
            }
            float canvasAmt;
            if (videoCut) {
                canvasAmt = 0f;
            } else if (swipeShown >= 0f) {
                canvasAmt = swipeShown;
            } else {
                canvasAmt = clamp01(getFloat(sheet, "canvasProgress"));
            }
            float shown = canvasInCover ? 1f : (1f - canvasAmt);
            View layoutView = (View) layout;
            int width = layoutView.getWidth();
            int height = layoutView.getHeight();
            boolean painted = false;
            if (kind != GLOW && shown > 0.01f) {
                Bitmap src = getCoverBitmap(cover);
                if (src != null && !src.isRecycled()) {
                    Bitmap prev = lastSourceRef == null ? null : lastSourceRef.get();
                    int srcGen = src.getGenerationId();
                    if (prev != src || srcGen != lastSourceGen || currentBackdrop == null || currentBackdrop.isRecycled()
                            || kind != lastMadeKind || Math.abs(strength - lastMadeStrength) > 0.001f) {
                        Bitmap made = make(src, kind, strength);
                        if (made != null) {
                            currentBackdrop = made;
                            lastSourceRef = new WeakReference<>(src);
                            lastSourceGen = srcGen;
                            lastMadeKind = kind;
                            lastMadeStrength = strength;
                            if (glassAttached) {
                                Glass.refresh();
                            }
                        }
                    }
                }
                if (currentBackdrop != null && !currentBackdrop.isRecycled()) {
                    paint(canvas, currentBackdrop, width, height, kind, shown, bg);
                    painted = true;
                    if (shade && dark) {
                        drawShade(canvas, width, height, shown);
                    }
                }
            }
            if (kind == LIVE && painted) {
                // about 15 frames a second is plenty for colors this soft and this slow; still while paused or under a tab
                long now = SystemClock.uptimeMillis();
                if ((flags & LIVE_MOTION) != 0 && !playerShift && coverPlaying(cover)) {
                    if (liveClock != 0) {
                        liveTime += Math.min(0.1f, (now - liveClock) / 1000f);
                    }
                    liveClock = now;
                    if (now >= liveDue) {
                        liveDue = now + 60;
                        layoutView.postInvalidateDelayed(66);
                    }
                } else {
                    liveClock = 0;
                }
            }
            if (painted != lastPainted) {
                lastPainted = painted;
                if (!painted) {
                    forget();
                }
                if (glassAttached) {
                    Glass.refresh();
                }
            }
            if (coverShadow) {
                float scale = coverScale(cover);
                lastShadowScale = scale;
                if (!playerShift && callFloat(cover, "getPageOffset") == 0f && callFloat(cover, "getTransitionAlpha") >= 0.5f) {
                    float mode = clamp01(getFloat(sheet, "modeProgress"));
                    float alpha = ((View) cover).getAlpha() * (1f - mode);
                    if ((flags & SHADOW_PAUSE) != 0) {
                        // the cover sinks on pause (0.73 at the bottom) and its shadow goes nearly away with it
                        float lift = clamp01((getFloat(cover, "pauseScale") - 0.73f) / 0.27f);
                        alpha *= 0.2f + 0.8f * lift;
                    }
                    if (alpha > 0.01f) {
                        float size = getFloat(layout, "coverSize");
                        float small = size * scale;
                        float left = getFloat(layout, "coverLeft") + (size - small) / 2f;
                        float top = getFloat(layout, "coverTop") + (size - small) / 2f;
                        shadow(canvas, left, top, small, coverRadiusPx * scale, density, alpha, dark);
                    }
                }
            }
            lastFrameWidth = width;
            lastFrameHeight = height;
            lastFrameShown = shown;
            lastFrameBg = bg;
            lastFrameText = text;
            lastFrameDark = dark;
            int result = 0;
            if ((kind == FROST || kind == LIQUID || kind == COLOROS) && !panelHidden) {
                result |= 2;
            }
            if (canvasAmt > 0.01f) {
                result |= 4;
            }
            if (currentBackdrop != null && !currentBackdrop.isRecycled()) {
                result |= 8;
            }
            if (dark) {
                result |= 16;
            }
            return result;
        } catch (Throwable t) {
            why = "drawFrame: " + t;
            return -1;
        }
    }

    /** Draws the tab plate via Glass (returns 1) or fallback picture plate (returns 0, -1 if glass threw). */
    public static int drawPlate(Canvas canvas, float left, float top, float right, float bottom, float radius,
                                int kind, float strength, float density, boolean useGlass) {
        if (useGlass) {
            try {
                Glass.place("tabbar", Math.round(left), Math.round(top), Math.round(right), Math.round(bottom),
                        radius, kind, lastFrameBg, lastFrameText, lastFrameDark, strength, 1f);
                return 1;
            } catch (Throwable t) {
                why = "glass place: " + t;
                return -1;
            }
        }
        if (currentBackdrop == null || currentBackdrop.isRecycled()) {
            return 0;
        }
        plate(canvas, currentBackdrop, lastFrameWidth, lastFrameHeight, left, top, right, bottom,
                kind, lastFrameBg, lastFrameText, lastFrameDark, density, lastFrameShown);
        return 0;
    }

    public static boolean hasBitmap() {
        return currentBackdrop != null && !currentBackdrop.isRecycled();
    }

    public static boolean shadowMoved(Object cover) {
        try {
            return Math.abs(coverScale(cover) - lastShadowScale) > 0.0005f;
        } catch (Throwable t) {
            return false;
        }
    }

    private static float coverScale(Object cover) throws Exception {
        float compact = clamp01(getFloat(cover, "compact"));
        float pause = getFloat(cover, "pauseScale");
        return pause + (1f - pause) * compact;
    }

    /** ModeSegmentColorsHook in one Java call: returns false if reflection fails so Python can fall back. */
    public static boolean applyModeSegment(ImageView view, Object background, Object colors) {
        try {
            int icon = getInt(colors, "icon");
            int accent = getInt(colors, "accent");
            float progress = callFloat(background, "getSelectProgress");
            float inv = 1f - progress;
            int tint = Color.argb(
                    (int) (Color.alpha(icon) * inv + Color.alpha(accent) * progress),
                    (int) (Color.red(icon) * inv + Color.red(accent) * progress),
                    (int) (Color.green(icon) * inv + Color.green(accent) * progress),
                    (int) (Color.blue(icon) * inv + Color.blue(accent) * progress));
            Integer prev = LAST_MODE_TINT.get(view);
            if (prev == null || prev != tint || view.getColorFilter() == null) {
                view.setColorFilter(tint, PorterDuff.Mode.SRC_IN);
                LAST_MODE_TINT.put(view, tint);
            }
            Object same = method(background, "setColors", int.class, int.class).invoke(background, tint, 0);
            if (same != null) {
                method(same, "setSelectedContainerColor", int.class).invoke(same, 0);
            }
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** SpeedColorsHook in one Java call: returns false if reflection fails. */
    public static boolean applySpeedColors(Object sheet, Object colors, boolean showDot, float dotDp, boolean clearOutline) {
        try {
            Object bg = getObj(sheet, "speedBackground");
            if (bg == null) {
                return true;
            }
            int dot = showDot && colors != null ? getInt(colors, "accent") : 0;
            if (showDot || lastSpeedBg != bg || lastSpeedDot != 0) {
                method(bg, "setDot", int.class, float.class).invoke(bg, dot, dotDp);
                lastSpeedBg = bg;
                lastSpeedDot = dot;
            }
            if (clearOutline) {
                method(bg, "setOutline", int.class, float.class).invoke(bg, 0, 1f);
            }
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** Peeks.draw in Java when a cover swipe is in flight. */
    public static void drawPeek(Canvas canvas, Object sheet, Object layout, Object cover, TextPaint paint,
                                String title, int textColor, boolean landscape, boolean landing,
                                float marginPx, float gapPx, float padPx) {
        try {
            float offset = callFloat(cover, "getPageOffset");
            if (offset == 0f || title == null || title.isEmpty()) {
                return;
            }
            float mode = clamp01(getFloat(sheet, "modeProgress"));
            if (mode >= 0.99f) {
                return;
            }
            float size = getFloat(layout, "coverSize");
            float page = callFloat(cover, "getPageWidth");
            if (size <= 0f || page <= 0f) {
                return;
            }
            int side = offset < 0f ? 1 : -1;
            float center = getFloat(layout, "coverLeft") + size / 2f + side * page + offset;
            float distance = Math.min(1f, Math.abs(side * page + offset) / page);
            float scale = 1f + (0.86f - 1f) * distance;
            float width = size * scale;
            float top = getFloat(layout, "coverTop") + (size - width) / 2f;
            float paneLeft = landscape ? getInt(layout, "stageLeft") : getInt(layout, "paneLeft");
            float paneWidth = landscape ? getInt(layout, "stageWidth") : getInt(layout, "paneWidth");
            float room = Math.min(width, paneWidth * 0.6f) - padPx;
            int roomInt = (int) room;
            if (!title.equals(lastPeekTitle) || roomInt != lastPeekRoom) {
                lastPeekTitle = title;
                lastPeekRoom = roomInt;
                lastPeekShown = TextUtils.ellipsize(title, paint, room, TextUtils.TruncateAt.END).toString();
                lastPeekHalf = paint.measureText(lastPeekShown) / 2f;
            }
            center = Math.max(paneLeft + marginPx + lastPeekHalf,
                    Math.min(paneLeft + paneWidth - marginPx - lastPeekHalf, center));
            float away = Math.abs(offset);
            if (landing) {
                away = Math.min(away, Math.max(0f, page - away));
            }
            float alpha = (1f - mode) * Math.min(1f, away / (page * 0.25f));
            paint.setARGB((int) (230 * alpha), (textColor >> 16) & 255, (textColor >> 8) & 255, textColor & 255);
            canvas.drawText(lastPeekShown, center, top - gapPx - paint.descent(), paint);
            ((View) layout).postInvalidateOnAnimation();
        } catch (Throwable ignored) {
        }
    }

    /** A line of text answers that it scrolls (its layout has no width of its own), but no finger moves it: a swipe from
     *  the days under the week's chart was left to it and pressed the chart. A field's text does move. */
    private static boolean scrollsSideways(View view) {
        return (!(view instanceof android.widget.TextView) || view instanceof android.widget.EditText)
                && (view.canScrollHorizontally(1) || view.canScrollHorizontally(-1));
    }

    /** TabPager.scan in Java: 0=none, 1=OWN, 2=STOP, 3=DRAG. */
    public static int hitScan(View view, float x, float y, View[] catchers, View cover, String handleDesc,
                              float dp16, float dp24, float dp4) {
        if (!(view instanceof ViewGroup)) {
            return 0;
        }
        ViewGroup group = (ViewGroup) view;
        View inner = "succubus_fence".equals(group.getTag()) ? Fence.inner(group) : null;
        int count = inner != null ? 1 : group.getChildCount();
        for (int i = count - 1; i >= 0; i--) {
            View child = inner != null ? inner : group.getChildAt(i);
            // the cover is swiped in its place also when a Canvas is seen through it: hidden by the setting, or no cover (P-251)
            if (child == null || child.getVisibility() != View.VISIBLE || child != cover && child.getAlpha() <= 0.01f
                    || child.getTransitionAlpha() <= 0.01f || Glass.isHolder(child)) {
                continue;
            }
            child.getLocationOnScreen(SCAN_LOC);
            int left = SCAN_LOC[0];
            int top = SCAN_LOC[1];
            int right = left + child.getWidth();
            int bottom = top + child.getHeight();
            if (x < left || x >= right || y < top || y >= bottom) {
                continue;
            }
            String simple = child.getClass().getSimpleName();
            if ("WavySeekBar".equals(simple)) {
                if (Math.abs(y - (bottom - dp16)) > dp24) {
                    continue;
                }
            } else if ("PlayerControlsView".equals(simple) && !buttonRectsBroken) {
                try {
                    if (buttonRectsField == null) {
                        buttonRectsField = child.getClass().getDeclaredField("buttonRects");
                        buttonRectsField.setAccessible(true);
                    }
                    Object rectsObj = buttonRectsField.get(child);
                    if (rectsObj instanceof Iterable) {
                        boolean hit = false;
                        float localX = x - left;
                        for (Object item : (Iterable<?>) rectsObj) {
                            if (item instanceof RectF) {
                                RectF r = (RectF) item;
                                if (r.left - dp4 <= localX && localX <= r.right + dp4) {
                                    hit = true;
                                    break;
                                }
                            }
                        }
                        if (!hit) {
                            continue;
                        }
                    } else if (rectsObj instanceof RectF[]) {
                        boolean hit = false;
                        float localX = x - left;
                        for (RectF r : (RectF[]) rectsObj) {
                            if (r != null && r.left - dp4 <= localX && localX <= r.right + dp4) {
                                hit = true;
                                break;
                            }
                        }
                        if (!hit) {
                            continue;
                        }
                    }
                } catch (Throwable ignored) {
                    buttonRectsBroken = true;
                }
            }
            if ((cover != null && child == cover && onCoverHit(child, x, y, left, top, view))
                    || scrollsSideways(child)
                    || simple.contains("Seek") || simple.contains("Slider")
                    || (handleDesc != null && child.getContentDescription() != null
                        && handleDesc.contentEquals(child.getContentDescription()))
                    || "succubus_drag".equals(child.getTag())) {
                return 3;
            }
            if (child.getClass().getName().startsWith("lyricfy.")) {
                return 1;
            }
            int inside = hitScan(child, x, y, catchers, cover, handleDesc, dp16, dp24, dp4);
            if (inside == 3) {
                return 3;
            }
            if (catchers != null) {
                for (View catcher : catchers) {
                    if (child == catcher) {
                        return inside != 0 ? inside : 2;
                    }
                }
            }
            if (inside != 0) {
                return inside;
            }
            if (child.isClickable() || child.isLongClickable()
                    || simple.contains("Seek") || simple.contains("Slider")
                    || simple.contains("Controls") || simple.contains("EditText")
                    || simple.contains("Switch") || simple.contains("CheckBox")) {
                return 1;
            }
        }
        return 0;
    }

    private static boolean onCoverHit(View cover, float x, float y, int left, int top, View parent) {
        try {
            Object rectObj = callObj(cover, "getCoverRect");
            if (rectObj instanceof RectF) {
                RectF rect = (RectF) rectObj;
                if (rect.width() > 0f) {
                    float lx = x - left;
                    float ly = y - top;
                    return rect.left <= lx && lx < rect.right && rect.top <= ly && ly < rect.bottom;
                }
            }
        } catch (Throwable ignored) {
        }
        try {
            if (parent != null) {
                parent.getLocationOnScreen(SCAN_LOC);
                float lx = x - SCAN_LOC[0];
                float ly = y - SCAN_LOC[1];
                float cl = getFloat(parent, "coverLeft");
                float ct = getFloat(parent, "coverTop");
                float size = getFloat(parent, "coverSize");
                if (size > 0f) {
                    return cl <= lx && lx < cl + size && ct <= ly && ly < ct + size;
                }
            }
        } catch (Throwable ignored) {
        }
        return true;
    }

    private static Bitmap getCoverBitmap(Object cover) throws Exception {
        Object ir = callObj(cover, "getImageReceiver");
        return ir instanceof ImageReceiver ? ((ImageReceiver) ir).getBitmap() : null;
    }

    private static float clamp01(float v) {
        return v < 0f ? 0f : (v > 1f ? 1f : v);
    }

    private static Field field(Object owner, String name) throws NoSuchFieldException {
        String key = owner.getClass().getName() + "#" + name;
        Field found = FIELDS.get(key);
        if (found == null) {
            for (Class<?> c = owner.getClass(); c != null && found == null; c = c.getSuperclass()) {
                try {
                    found = c.getDeclaredField(name);
                } catch (NoSuchFieldException ignored) {
                }
            }
            if (found == null) {
                throw new NoSuchFieldException(name);
            }
            found.setAccessible(true);
            FIELDS.put(key, found);
        }
        return found;
    }

    private static Method method(Object owner, String name, Class<?>... params) throws NoSuchMethodException {
        String key = owner.getClass().getName() + "#" + name + "#" + params.length;
        Method found = METHODS.get(key);
        if (found == null) {
            for (Class<?> c = owner.getClass(); c != null && found == null; c = c.getSuperclass()) {
                try {
                    found = c.getDeclaredMethod(name, params);
                } catch (NoSuchMethodException ignored) {
                }
            }
            if (found == null) {
                throw new NoSuchMethodException(name);
            }
            found.setAccessible(true);
            METHODS.put(key, found);
        }
        return found;
    }

    private static float getFloat(Object owner, String name) throws Exception {
        return field(owner, name).getFloat(owner);
    }

    private static int getInt(Object owner, String name) throws Exception {
        return field(owner, name).getInt(owner);
    }

    private static boolean getBool(Object owner, String name) throws Exception {
        return field(owner, name).getBoolean(owner);
    }

    private static Object getObj(Object owner, String name) throws Exception {
        return field(owner, name).get(owner);
    }

    private static float callFloat(Object owner, String name) throws Exception {
        return ((Number) method(owner, name).invoke(owner)).floatValue();
    }

    private static Object callObj(Object owner, String name) throws Exception {
        return method(owner, name).invoke(owner);
    }

    public static void release() {
        heavy = null;
        heavyOf = null;
        liquid = null;
        liquidBitmap = null;
        liquidShader = null;
        plateBitmap = null;
        plateShader = null;
        colorOsFilter = null;
        rim = null;
        deepShader = null;
        lastBackdrop = null;
        lastSourceRef = null;
        lastSourceGen = 0;
        currentBackdrop = null;
        lastMadeKind = -1;
        lastMadeStrength = -1f;
        lastPainted = false;
        hasBaseColor = false;
        hasDarkVal = false;
        lastShadowScale = 1f;
        shadePaints = null;
        shadeW = 0;
        shadeH = 0;
        lastSpeedBg = null;
        lastSpeedDot = 0;
        lastPeekTitle = null;
        lastPeekRoom = -1;
        lastPeekShown = "";
        buttonRectsField = null;
        buttonRectsBroken = false;
        LAST_MODE_TINT.clear();
        FIELDS.clear();
        METHODS.clear();
    }
}
