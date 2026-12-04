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
import android.graphics.RectF;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.os.Build;

import java.util.Random;

/**
 * The player's backdrop: the cover blurred across the screen, and a glass plate under the tab bar that is made of
 * the same picture. Every kind is prepared once per cover on a small bitmap (a three pass box blur is close to a
 * Gaussian one), so a frame costs one or two bitmap draws. Static calls only: Python cannot hold objects of this
 * DEX across a reinstall.
 *
 * Kinds: 2 Gaussian, 3 vivid (Mornye's own: saturated and darker), 4 frosted glass, 5 liquid glass, 6 ColorOS glass.
 */
public final class Backdrop {

    public static final int GAUSS = 2;
    public static final int VIVID = 3;
    public static final int FROST = 4;
    public static final int LIQUID = 5;
    public static final int COLOROS = 6;
    public static final int GRADIENT = 7;  // Spotify: the cover's own color running down into the dark, no blur

    private static final int SIZE = 128;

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
    public static String why = "";

    private Backdrop() {
    }

    /** The blurred cover for one kind. strength 0..1 scales the blur. Null when there is nothing to blur. */
    public static Bitmap make(Bitmap source, int kind, float strength) {
        if (source == null || source.isRecycled()) {
            return null;
        }
        try {
            Bitmap software = source.getConfig() == Bitmap.Config.HARDWARE ? source.copy(Bitmap.Config.ARGB_8888, false) : source;
            if (software == null) {
                return null;
            }
            Bitmap small = Bitmap.createScaledBitmap(software, SIZE, SIZE, true);
            int[] pixels = new int[SIZE * SIZE];
            small.getPixels(pixels, 0, SIZE, 0, 0, SIZE, SIZE);
            float s = Math.max(0f, Math.min(1f, strength));
            if (kind == GRADIENT) {
                return gradient(pixels, s);
            }
            int radius;
            float saturation;
            float brightness;
            switch (kind) {
                case VIVID:  // Mornye: blur(60px) saturate(1.7) brightness(.8) on a page about 400 px wide
                    radius = 3 + Math.round(7 * s);
                    saturation = 1.7f;
                    brightness = 0.8f;
                    break;
                case FROST:
                    radius = 3 + Math.round(6 * s);
                    saturation = 0.85f;
                    brightness = 1f;
                    break;
                case LIQUID:  // the glass is clear: the picture stays readable, only softened
                    radius = 1 + Math.round(3 * s);
                    saturation = 1.25f;
                    brightness = 0.95f;
                    break;
                case COLOROS:
                    radius = 4 + Math.round(7 * s);
                    saturation = 1.35f;
                    brightness = 1.05f;
                    break;
                default:
                    radius = 2 + Math.round(7 * s);
                    saturation = 1.1f;
                    brightness = 1f;
                    break;
            }
            adjust(pixels, saturation, brightness);
            blur(pixels, radius, 3);
            Bitmap result = Bitmap.createBitmap(pixels, SIZE, SIZE, Bitmap.Config.ARGB_8888);
            if (kind == FROST || kind == COLOROS) {
                blur(pixels, radius * 2 + 2, 3);
                heavy = Bitmap.createBitmap(pixels, SIZE, SIZE, Bitmap.Config.ARGB_8888);
                heavyOf = result;
            }
            return result;
        } catch (Throwable t) {
            why = "make: " + t;
            return null;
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
    private static void blur(int[] pixels, int radius, int passes) {
        if (radius <= 0) {
            return;
        }
        int[] buffer = new int[pixels.length];
        for (int pass = 0; pass < passes; pass++) {
            box(pixels, buffer, radius, 1, SIZE);
            box(buffer, pixels, radius, SIZE, 1);
        }
    }

    private static void box(int[] in, int[] out, int radius, int step, int next) {
        int span = radius * 2 + 1;
        for (int line = 0; line < SIZE; line++) {
            int start = line * next;
            int r = 0;
            int g = 0;
            int b = 0;
            for (int i = -radius; i <= radius; i++) {
                int c = in[start + clamp(i) * step];
                r += (c >> 16) & 255;
                g += (c >> 8) & 255;
                b += c & 255;
            }
            for (int i = 0; i < SIZE; i++) {
                out[start + i * step] = 0xff000000 | ((r / span) << 16) | ((g / span) << 8) | (b / span);
                int gone = in[start + clamp(i - radius) * step];
                int come = in[start + clamp(i + radius + 1) * step];
                r += ((come >> 16) & 255) - ((gone >> 16) & 255);
                g += ((come >> 8) & 255) - ((gone >> 8) & 255);
                b += (come & 255) - (gone & 255);
            }
        }
    }

    private static int clamp(int value) {
        return value < 0 ? 0 : Math.min(value, SIZE - 1);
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
        canvas.drawBitmap(backdrop, null, RECT, PAINT);
        float flat;
        float bottom;
        switch (kind) {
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
            default:
                flat = 0.36f;
                bottom = 0.60f;
                break;
        }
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
        BitmapShader shader = new BitmapShader(picture, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        shader.setLocalMatrix(MATRIX);
        PAINT.setShader(shader);
        if (kind == COLOROS) {
            ColorMatrix vivid = new ColorMatrix();
            vivid.setSaturation(1.4f);
            PAINT.setColorFilter(new ColorMatrixColorFilter(vivid));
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
            BitmapShader image = new BitmapShader(backdrop, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
            image.setLocalMatrix(MATRIX);
            shader.setInputShader("img", image);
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

    public static void release() {
        heavy = null;
        heavyOf = null;
        liquid = null;
        rim = null;
        deepShader = null;
        lastBackdrop = null;
    }
}
