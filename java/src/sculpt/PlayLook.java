// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BlurMaskFilter;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.RectF;
import android.graphics.SweepGradient;
import android.graphics.drawable.Drawable;
import android.os.SystemClock;
import android.util.Log;
import android.view.View;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;

import de.robv.android.xposed.XC_MethodHook;

/**
 * The play button's look chosen in the settings ("play_style"), over any design: PlayerControlsView.drawPlay is
 * replaced by a shape of ours with the client's own play / pause icon (its morph stays) tinted on it, and the skips
 * stand on fixed places around it. Python sends the look, the colors and the options (set); Frame calls drawPlay /
 * placeSkip from the controls' hooks. DESIGN leaves everything to the design, CLIENT to exteraGram's own pill.
 *
 * With MOTION the button lives while the music plays (the scalloped ones turn, the orbit's dot circles, the glass
 * shimmers, the neon flickers, the rest bounce on the hits) and comes to rest on a pause; it asks for the next frame
 * itself, nothing from Python per frame. With GLOW the shape itself glows (BroNik 2026-12-16: "по самой форме"):
 * soft strokes of the same outline under it, breathing with the hits; the design's own circle keeps sculpt.PlayHalo.
 */
public final class PlayLook {
    public static final int DESIGN = 0;
    public static final int CLIENT = 1;  // exteraGram's own (M3E): the design's hooks stay off
    public static final int CIRCLE = 2;
    public static final int SQUIRCLE = 3;
    public static final int SQUARE = 4;
    public static final int PILL = 5;
    public static final int FLOWER = 6;  // M3's scalloped "cookie"
    public static final int RING = 7;  // "Orbit": an outline with a dot going round it
    public static final int GLASS = 8;
    public static final int NEON = 9;  // a glowing tube (was "Glow" before the glow became its own option)
    public static final int BARE = 10;
    public static final int MORPH = 11;  // a rounded square while paused, a capsule while playing (Succubus 0.72.7)
    public static final int REMOTE = 12;  // one capsule under the skips and the morphing play (Succubus 0.72.8)
    public static final int SUN = 13;  // M3's soft burst, twelve rays
    public static final int CLOVER = 14;  // M3's four-leaf clover

    /** set()'s options. */
    public static final int MOTION = 1, BEATS = 2, GLOW = 4;
    // the glow: the shape blurred once into an alpha bitmap (per look, size and morph step), then only turned and
    // scaled on each frame; drawn in the accent
    private static final float GLOW_BLUR = 13f, GLOW_PAD = 26f;  // dp
    private static final Paint HALO = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private static final Paint SILHOUETTE = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final java.util.HashMap<Long, Bitmap> GLOWS = new java.util.HashMap<>();

    private static final String TAG = "SculptPlayer";
    private static final float GAP = 14f, SKIP_BOX = 48f, ICON = 28f;  // dp; ICON: the client's PLAY_ICON_DP
    private static final float STRETCH = 0.5f;  // MORPH, REMOTE: this much of the height is added while playing
    private static final float REMOTE_FILL = 0.88f, REMOTE_INSET = 5f, REMOTE_GAP = 8f, REMOTE_PAD = 4f;

    static volatile int look;
    private static int fill, onFill, text, options;
    private static boolean broken;
    private static Field iconField, loadingField, spinnerField, playingField;
    private static WeakReference<View> drawnOn = new WeakReference<>(null);  // the controls the button was drawn on last
    private static final Paint PAINT = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint LINE = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF BOX = new RectF();
    private static final Path SHAPE = new Path();
    private static int shapeLook = -1;
    private static float shapeSize = -1f;
    private static SweepGradient shimmer;
    private static int shimmerColor;

    // the motion: the turn in degrees, its speed 0..1 (eases to a stop on a pause), the frame's time
    private static float angle, speed;
    private static long lastFrame;

    private PlayLook() {
    }

    /** The look and its colors: fill = the accent, onFill = the icon on it, text = the player's text color. */
    public static void set(int chosen, int fillColor, int onFillColor, int textColor, int chosenOptions) {
        look = chosen;
        Tint.to("play fill", fill, fillColor, color -> fill = color);
        Tint.to("play icon", onFill, onFillColor, color -> onFill = color);
        Tint.to("play text", text, textColor, color -> text = color);
        options = chosenOptions;
        shimmer = null;
        // a button that stood asks for no frames: without one it would go on standing until the next pause (P-254)
        View view = drawnOn.get();
        if (view != null) {
            view.postInvalidateOnAnimation();
        }
    }

    /** The controls draw their play button, in this look or the design's own. */
    static void on(Object view) {
        if (drawnOn.get() != view) {
            drawnOn = new WeakReference<>((View) view);
        }
    }

    static boolean drawn() {
        return look >= CIRCLE && !broken;
    }

    private static float side(View view) {
        return view.getHeight() * 0.9f;  // 65 dp of the 72 dp row
    }

    private static float remotePlay(View view, float dp) {
        return view.getHeight() * REMOTE_FILL - 2f * REMOTE_INSET * dp;
    }

    /** A skip's center from the middle: beside the widest our play gets. */
    private static float reach(View view, float dp) {
        if (look == REMOTE) {
            return remotePlay(view, dp) * (1f + STRETCH) / 2f + REMOTE_GAP * dp + SKIP_BOX * dp / 2f;
        }
        float d = side(view);
        float half = look == PILL || look == MORPH ? d * 0.75f : look == BARE ? d * 0.4f : d / 2f;
        return half + GAP * dp + SKIP_BOX * dp / 2f;
    }

    /** drawSkip: the skip's box on its fixed place beside our play (the client places it by its own play's width);
     *  before the previous one, REMOTE's capsule under all three. */
    static void placeSkip(XC_MethodHook.MethodHookParam param, float dp) {
        if (look == DESIGN && M3eControls.isTransportActive()) {
            M3eControls.placeTransportSkip(param, dp);
            return;
        }
        if (!drawn()) {
            return;
        }
        View view = (View) param.thisObject;
        float cx = view.getWidth() / 2f, cy = view.getHeight() / 2f;
        float reach = reach(view, dp);
        boolean next = Boolean.TRUE.equals(param.args[4]);
        float center = next ? cx + reach : cx - reach;
        float half = SKIP_BOX * dp / 2f;
        ((RectF) param.args[1]).set(center - half, cy - half, center + half, cy + half);
        if (look == REMOTE && !next) {
            float height = view.getHeight() * REMOTE_FILL;
            float end = reach + half + REMOTE_PAD * dp;
            PAINT.setColor(withAlpha(text, 0.14f));
            BOX.set(cx - end, cy - height / 2f, cx + end, cy + height / 2f);
            ((Canvas) param.args[0]).drawRoundRect(BOX, height / 2f, height / 2f, PAINT);
        }
    }

    /** drawPlay(canvas, rect, radius): our shape and the client's icon on it, instead of the client's. */
    static void drawPlay(XC_MethodHook.MethodHookParam param, float dp) {
        if (look == DESIGN && M3eControls.isTransportActive()) {
            M3eControls.drawTransportPlay(param, dp);
            return;
        }
        if (!drawn()) {
            return;
        }
        try {
            View view = (View) param.thisObject;
            Canvas canvas = (Canvas) param.args[0];
            float radius = (Float) param.args[2];
            if (iconField == null) {
                iconField = find(view.getClass(), "playPauseDrawable");
                loadingField = find(view.getClass(), "loading");
                spinnerField = find(view.getClass(), "loadingDrawable");
                playingField = find(view.getClass(), "playing");
            }
            boolean playing = playingField != null && playingField.getBoolean(view);
            // the client animates the radius (36 dp paused, 24 dp playing, down to 16 dp pressed)
            float press = radius >= 24f * dp ? 0f : Math.min(1f, (24f * dp - radius) / (8f * dp));
            float morph = radius >= 24f * dp ? Math.max(0f, Math.min(1f, (36f * dp - radius) / (12f * dp))) : 1f;
            boolean turning = step(playing);
            boolean beats = (options & MOTION) != 0 && (options & BEATS) != 0;
            float hit = beats ? Beat.hit() : 0f;
            float k = (1f - 0.08f * press) * (1f + 0.05f * hit * bounce());
            float cx = view.getWidth() / 2f, cy = view.getHeight() / 2f;
            float d = side(view) * k;
            if ((options & GLOW) != 0) {
                glow(canvas, view, cx, cy, d, k, morph, hit, dp);
            }
            int iconColor = shape(canvas, look, cx, cy, side(view), remotePlay(view, dp), k, morph, hit, dp, options,
                    fill, onFill, text, angle);
            float iconScale = look == BARE ? 1.6f : 1f;
            boolean loading = loadingField != null && loadingField.getBoolean(view);
            Drawable icon = (Drawable) (loading && spinnerField != null ? spinnerField.get(view) : iconField.get(view));
            int half = Math.round((loading ? 26f : ICON * iconScale * k) * dp / 2f);
            int x = Math.round(cx), y = Math.round(cy);
            icon.setBounds(x - half, y - half, x + half, y + half);
            int saved = canvas.saveLayer(x - half - 2, y - half - 2, x + half + 2, y + half + 2, null);
            icon.draw(canvas);
            canvas.drawColor(iconColor, PorterDuff.Mode.SRC_IN);  // the client's icon in our color
            canvas.restoreToCount(saved);
            param.setResult(null);
            boolean pulsing = beats && (playing || Beat.moving());
            if ((turning || pulsing) && view.isShown()) {
                view.postInvalidateOnAnimation();
            }
        } catch (Throwable e) {
            broken = true;  // the client's own button stays; the rest of the frame goes on
            Log.w(TAG, "play look: " + e, e);
        }
    }

    /** The look's shape around cx, cy, side times k wide; the color its icon takes. The popup player draws with it too. */
    static int shape(Canvas canvas, int look, float cx, float cy, float side, float remote, float k, float morph,
                     float hit, float dp, int options, int fill, int onFill, int text, float angle) {
        float d = side * k;
        int iconColor = onFill;
        switch (look) {
            case CIRCLE:
                PAINT.setColor(fill);
                canvas.drawCircle(cx, cy, d / 2f, PAINT);
                break;
            case SQUIRCLE:
            case SQUARE: {
                PAINT.setColor(fill);
                BOX.set(cx - d / 2f, cy - d / 2f, cx + d / 2f, cy + d / 2f);
                float corner = d * (look == SQUIRCLE ? 0.32f : 0.16f);
                canvas.drawRoundRect(BOX, corner, corner, PAINT);
                break;
            }
            case PILL: {
                PAINT.setColor(fill);
                float h = d * 0.78f;
                BOX.set(cx - d * 0.75f, cy - h / 2f, cx + d * 0.75f, cy + h / 2f);
                canvas.drawRoundRect(BOX, h / 2f, h / 2f, PAINT);
                break;
            }
            case MORPH:
            case REMOTE: {
                float h = look == REMOTE ? remote * k : d;
                float w = h * (1f + STRETCH * morph);
                float corner = h * (0.32f + (0.5f - 0.32f) * morph);
                PAINT.setColor(fill);
                BOX.set(cx - w / 2f, cy - h / 2f, cx + w / 2f, cy + h / 2f);
                canvas.drawRoundRect(BOX, corner, corner, PAINT);
                break;
            }
            case FLOWER:
            case SUN:
            case CLOVER: {
                PAINT.setColor(fill);
                int saved = canvas.save();
                canvas.translate(cx, cy);
                canvas.rotate(angle * (look == SUN ? 0.6f : look == CLOVER ? 0.35f : 1f));
                float scale = k * (look == SUN ? 1f + 0.04f * hit : 1f);
                canvas.scale(scale, scale);
                canvas.drawPath(shape(look, side), PAINT);  // the path made once per size, scaled here
                canvas.restoreToCount(saved);
                break;
            }
            case RING: {
                LINE.setStyle(Paint.Style.STROKE);
                LINE.setStrokeWidth(2.5f * dp);
                LINE.setColor(fill);
                float r = d / 2f - 1.25f * dp;
                canvas.drawCircle(cx, cy, r, LINE);
                if ((options & MOTION) != 0) {  // the dot on its orbit
                    double a = Math.toRadians(angle * 3f - 90f);
                    PAINT.setColor(fill);
                    canvas.drawCircle(cx + (float) Math.cos(a) * r, cy + (float) Math.sin(a) * r, 4f * dp, PAINT);
                }
                iconColor = fill;
                break;
            }
            case GLASS: {
                PAINT.setColor(withAlpha(text, 0.14f));
                canvas.drawCircle(cx, cy, d / 2f, PAINT);
                LINE.setStyle(Paint.Style.STROKE);
                if ((options & MOTION) != 0) {  // a light running round the rim
                    if (shimmer == null || shimmerColor != text) {
                        shimmerColor = text;
                        int faint = withAlpha(text, 0.22f), bright = withAlpha(text, 0.85f);
                        shimmer = new SweepGradient(0f, 0f, new int[]{faint, bright, faint, faint},
                                new float[]{0f, 0.12f, 0.3f, 1f});
                    }
                    int saved = canvas.save();
                    canvas.translate(cx, cy);
                    canvas.rotate(angle * 2f);
                    LINE.setShader(shimmer);
                    LINE.setStrokeWidth(1.5f * dp);
                    canvas.drawCircle(0f, 0f, d / 2f - dp, LINE);
                    LINE.setShader(null);
                    canvas.restoreToCount(saved);
                } else {
                    LINE.setStrokeWidth(dp);
                    LINE.setColor(withAlpha(text, 0.32f));
                    canvas.drawCircle(cx, cy, d / 2f - dp / 2f, LINE);
                }
                iconColor = text;
                break;
            }
            case NEON: {
                // a tube of light: two faint wide strokes under a bright thin one; with motion it flickers
                float flicker = (options & MOTION) != 0
                        ? 0.8f + 0.12f * (float) Math.sin(Math.toRadians(angle * 7f)) + 0.2f * hit : 1f;
                float r = d / 2f - 4f * dp;
                LINE.setStyle(Paint.Style.STROKE);
                LINE.setStrokeWidth(10f * dp);
                LINE.setColor(withAlpha(fill, 0.13f * flicker));
                canvas.drawCircle(cx, cy, r, LINE);
                LINE.setStrokeWidth(5.5f * dp);
                LINE.setColor(withAlpha(fill, 0.3f * flicker));
                canvas.drawCircle(cx, cy, r, LINE);
                LINE.setStrokeWidth(2.2f * dp);
                LINE.setColor(withAlpha(fill, flicker));
                canvas.drawCircle(cx, cy, r, LINE);
                iconColor = fill;
                break;
            }
            case BARE:
            default:
                iconColor = text;
                break;
        }
        return iconColor;
    }

    /** The shape's glow: the look's silhouette, soft-blurred, in the accent under the shape; the hits make it breathe
     *  out and brighten. The fill drawn after it hides its inner part. */
    private static void glow(Canvas canvas, View view, float cx, float cy, float d, float k, float morph, float hit,
                             float dp) {
        if (look == BARE) {
            return;
        }
        float base = side(view);
        int step = look == MORPH || look == REMOTE ? Math.round(morph * 6f) : 0;  // the morph in seven steps
        long key = ((long) look << 40) | ((long) Math.round(base) << 8) | step;
        Bitmap bitmap = GLOWS.get(key);
        if (bitmap == null) {
            if (GLOWS.size() > 16) {
                GLOWS.clear();  // another size or look since: the old ones go
            }
            bitmap = silhouette(view, base, step / 6f, dp);
            GLOWS.put(key, bitmap);
        }
        float scale = k * (1f + 0.12f * hit);
        HALO.setColor(fill);
        HALO.setAlpha(Math.round(255 * Math.min(1f, 0.7f + 0.3f * hit)));
        int saved = canvas.save();
        canvas.translate(cx, cy);
        if (look == FLOWER || look == SUN || look == CLOVER) {
            canvas.rotate(angle * (look == SUN ? 0.6f : look == CLOVER ? 0.35f : 1f));
        }
        canvas.scale(scale, scale);
        canvas.drawBitmap(bitmap, -bitmap.getWidth() / 2f, -bitmap.getHeight() / 2f, HALO);
        canvas.restoreToCount(saved);
    }

    /** The look's silhouette at rest (side d), blurred, as an alpha bitmap centered on its middle. */
    private static Bitmap silhouette(View view, float d, float morph, float dp) {
        float pad = GLOW_PAD * dp;
        float w = d, h = d;
        if (look == PILL) {
            w = d * 1.5f;
            h = d * 0.78f;
        } else if (look == MORPH || look == REMOTE) {
            h = look == REMOTE ? remotePlay(view, dp) : d;
            w = h * (1f + STRETCH * morph);
        }
        int bw = Math.max(1, Math.round(w + 2f * pad)), bh = Math.max(1, Math.round(h + 2f * pad));
        Bitmap bitmap = Bitmap.createBitmap(bw, bh, Bitmap.Config.ALPHA_8);
        Canvas c = new Canvas(bitmap);
        SILHOUETTE.setStyle(Paint.Style.FILL);
        SILHOUETTE.setColor(0xff000000);
        SILHOUETTE.setMaskFilter(new BlurMaskFilter(GLOW_BLUR * dp, BlurMaskFilter.Blur.NORMAL));
        float cx = bw / 2f, cy = bh / 2f;
        switch (look) {
            case SQUIRCLE:
            case SQUARE: {
                BOX.set(cx - d / 2f, cy - d / 2f, cx + d / 2f, cy + d / 2f);
                float corner = d * (look == SQUIRCLE ? 0.32f : 0.16f);
                c.drawRoundRect(BOX, corner, corner, SILHOUETTE);
                break;
            }
            case PILL:
            case MORPH:
            case REMOTE: {
                float corner = look == PILL ? h / 2f : h * (0.32f + (0.5f - 0.32f) * morph);
                BOX.set(cx - w / 2f, cy - h / 2f, cx + w / 2f, cy + h / 2f);
                c.drawRoundRect(BOX, corner, corner, SILHOUETTE);
                break;
            }
            case FLOWER:
            case SUN:
            case CLOVER: {
                c.translate(cx, cy);
                c.drawPath(shape(look, d), SILHOUETTE);
                break;
            }
            case RING:
            case NEON: {
                // the tube glows, not a disc: a thick ring
                SILHOUETTE.setStyle(Paint.Style.STROKE);
                SILHOUETTE.setStrokeWidth(6f * dp);
                c.drawCircle(cx, cy, d / 2f - (look == NEON ? 4f : 1.25f) * dp, SILHOUETTE);
                break;
            }
            default:
                c.drawCircle(cx, cy, d / 2f, SILHOUETTE);
                break;
        }
        SILHOUETTE.setMaskFilter(null);
        return bitmap;
    }

    /** The looks that bounce on the hits: the plain shapes (the others move their own way). */
    private static float bounce() {
        switch (look) {
            case CIRCLE:
            case SQUIRCLE:
            case SQUARE:
            case PILL:
            case MORPH:
            case REMOTE:
            case BARE:
                return 1f;
            default:
                return 0f;
        }
    }

    /** The turn of the frame: on while the music plays, easing to a stop on a pause. True while it still moves. */
    private static boolean step(boolean playing) {
        long now = SystemClock.uptimeMillis();
        float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
        lastFrame = now;
        boolean turning = look == FLOWER || look == SUN || look == CLOVER || look == RING || look == GLASS || look == NEON;
        float target = playing && turning && (options & MOTION) != 0 ? 1f : 0f;
        speed += (target - speed) * Math.min(1f, dt * 3f);
        if (speed < 0.002f && target == 0f) {
            speed = 0f;
            lastFrame = 0;
            return false;
        }
        angle = (angle + 30f * speed * dt) % 3600f;  // 30 degrees a second at full speed: a turn in 12 s
        return true;
    }

    /** M3's scalloped shapes around 0, side d: the cookie (8 soft lobes), the burst (12 rays), the clover (4 leaves). */
    private static Path shape(int which, float d) {
        if (shapeLook == which && shapeSize == d) {
            return SHAPE;
        }
        shapeLook = which;
        shapeSize = d;
        SHAPE.reset();
        int lobes = which == SUN ? 12 : which == CLOVER ? 4 : 8;
        float share = which == SUN ? 0.1f : which == CLOVER ? 0.16f : 0.075f;
        int steps = 144;
        float r = d / 2f, depth = r * share;
        for (int i = 0; i <= steps; i++) {
            double a = Math.PI * 2 * i / steps;
            double wave = Math.cos(a * lobes);
            if (which == CLOVER) {
                wave = Math.abs(Math.cos(a * lobes / 2.0)) * 2.0 - 1.0;  // round leaves with sharp valleys between
            }
            float rr = r - depth + depth * (float) wave;
            float px = (float) (Math.cos(a) * rr), py = (float) (Math.sin(a) * rr);
            if (i == 0) {
                SHAPE.moveTo(px, py);
            } else {
                SHAPE.lineTo(px, py);
            }
        }
        SHAPE.close();
        return SHAPE;
    }

    private static int withAlpha(int color, float share) {
        int a = Math.round(((color >>> 24) & 0xff) * Math.max(0f, Math.min(1f, share)));
        return (a << 24) | (color & 0x00ffffff);
    }

    private static Field find(Class<?> cls, String name) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {
            }
        }
        return null;
    }
}
