// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.util.Log;
import android.view.View;

import java.lang.reflect.Field;

import de.robv.android.xposed.XC_MethodHook;

/**
 * The play button's look chosen in the settings ("play_style"), over any design: PlayerControlsView.drawPlay is
 * replaced by a shape of ours with the client's own play / pause icon (its morph stays) tinted on it, and the skips
 * stand on fixed places around it. Python sends the look and the colors (set); Frame calls drawPlay / placeSkip from
 * the controls' hooks. DESIGN leaves everything to the design, CLIENT to exteraGram's own morphing pill.
 */
public final class PlayLook {
    public static final int DESIGN = 0;
    public static final int CLIENT = 1;  // exteraGram's own (M3E): the design's hooks stay off
    public static final int CIRCLE = 2;
    public static final int SQUIRCLE = 3;
    public static final int SQUARE = 4;
    public static final int PILL = 5;
    public static final int FLOWER = 6;  // M3's scalloped "cookie"
    public static final int RING = 7;
    public static final int GLASS = 8;
    public static final int GLOW = 9;
    public static final int BARE = 10;

    private static final String TAG = "SculptPlayer";
    private static final float GAP = 14f, SKIP_BOX = 48f, ICON = 28f;  // dp; ICON: the client's PLAY_ICON_DP

    static volatile int look;
    private static int fill, onFill, text;
    private static boolean broken;
    private static Field iconField, loadingField, spinnerField;
    private static final Paint PAINT = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint LINE = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint HALO = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF BOX = new RectF();
    private static final Path FLOWER_PATH = new Path();
    private static float flowerSize = -1f;
    private static int haloColor;
    private static float haloRadius = -1f;

    private PlayLook() {
    }

    /** The look and its colors: fill = the accent, onFill = the icon on it, text = the player's text color. */
    public static void set(int chosen, int fillColor, int onFillColor, int textColor) {
        look = chosen;
        fill = fillColor;
        onFill = onFillColor;
        text = textColor;
    }

    static boolean drawn() {
        return look >= CIRCLE && !broken;
    }

    private static float side(View view) {
        return view.getHeight() * 0.9f;  // 65 dp of the 72 dp row
    }

    private static float halfWidth(View view) {
        float d = side(view);
        return look == PILL ? d * 0.75f : look == BARE ? d * 0.4f : d / 2f;
    }

    /** drawSkip: the skip's box on its fixed place beside our play (the client places it by its own play's width). */
    static void placeSkip(XC_MethodHook.MethodHookParam param, float dp) {
        if (!drawn()) {
            return;
        }
        View view = (View) param.thisObject;
        float cx = view.getWidth() / 2f, cy = view.getHeight() / 2f;
        float reach = halfWidth(view) + GAP * dp + SKIP_BOX * dp / 2f;
        float center = Boolean.TRUE.equals(param.args[4]) ? cx + reach : cx - reach;
        float half = SKIP_BOX * dp / 2f;
        ((RectF) param.args[1]).set(center - half, cy - half, center + half, cy + half);
    }

    /** drawPlay(canvas, rect, radius): our shape and the client's icon on it, instead of the client's. */
    static void drawPlay(XC_MethodHook.MethodHookParam param, float dp) {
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
            }
            // the client animates the radius (36 dp paused, 24 dp playing, down to 16 dp pressed): only the press counts
            float press = radius >= 24f * dp ? 0f : Math.min(1f, (24f * dp - radius) / (8f * dp));
            float k = 1f - 0.08f * press;
            float cx = view.getWidth() / 2f, cy = view.getHeight() / 2f;
            float d = side(view) * k;
            int iconColor = onFill;
            float iconScale = 1f;
            switch (look) {
                case CIRCLE:
                    PAINT.setColor(fill);
                    canvas.drawCircle(cx, cy, d / 2f, PAINT);
                    break;
                case SQUIRCLE:
                case SQUARE:
                    PAINT.setColor(fill);
                    BOX.set(cx - d / 2f, cy - d / 2f, cx + d / 2f, cy + d / 2f);
                    float corner = d * (look == SQUIRCLE ? 0.32f : 0.16f);
                    canvas.drawRoundRect(BOX, corner, corner, PAINT);
                    break;
                case PILL:
                    PAINT.setColor(fill);
                    float h = d * 0.78f;
                    BOX.set(cx - d * 0.75f, cy - h / 2f, cx + d * 0.75f, cy + h / 2f);
                    canvas.drawRoundRect(BOX, h / 2f, h / 2f, PAINT);
                    break;
                case FLOWER:
                    PAINT.setColor(fill);
                    canvas.save();
                    canvas.translate(cx, cy);
                    canvas.drawPath(flower(d), PAINT);
                    canvas.restore();
                    break;
                case RING:
                    LINE.setStyle(Paint.Style.STROKE);
                    LINE.setStrokeWidth(2.5f * dp);
                    LINE.setColor(fill);
                    canvas.drawCircle(cx, cy, d / 2f - 1.25f * dp, LINE);
                    iconColor = fill;
                    break;
                case GLASS:
                    PAINT.setColor(withAlpha(text, 0.14f));
                    canvas.drawCircle(cx, cy, d / 2f, PAINT);
                    LINE.setStyle(Paint.Style.STROKE);
                    LINE.setStrokeWidth(dp);
                    LINE.setColor(withAlpha(text, 0.32f));
                    canvas.drawCircle(cx, cy, d / 2f - dp / 2f, LINE);
                    iconColor = text;
                    break;
                case GLOW:
                    float reach = d * 0.85f;
                    if (haloColor != fill || haloRadius != reach) {
                        haloColor = fill;
                        haloRadius = reach;
                        HALO.setShader(new RadialGradient(0f, 0f, reach,
                                new int[]{withAlpha(fill, 0.55f), withAlpha(fill, 0.22f), fill & 0x00ffffff},
                                new float[]{0.5f, 0.72f, 1f}, Shader.TileMode.CLAMP));
                    }
                    canvas.save();
                    canvas.translate(cx, cy);
                    canvas.drawCircle(0f, 0f, reach, HALO);
                    canvas.restore();
                    PAINT.setColor(fill);
                    canvas.drawCircle(cx, cy, d / 2f, PAINT);
                    break;
                case BARE:
                default:
                    iconColor = text;
                    iconScale = 1.6f;
                    break;
            }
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
        } catch (Throwable e) {
            broken = true;  // the client's own button stays; the rest of the frame goes on
            Log.w(TAG, "play look: " + e, e);
        }
    }

    /** M3's cookie: a circle with soft scallops (8), side d, around 0. */
    private static Path flower(float d) {
        if (flowerSize == d) {
            return FLOWER_PATH;
        }
        flowerSize = d;
        FLOWER_PATH.reset();
        int lobes = 8, steps = 96;
        float r = d / 2f, depth = r * 0.075f;
        for (int i = 0; i <= steps; i++) {
            double a = Math.PI * 2 * i / steps;
            float rr = r - depth + depth * (float) Math.cos(a * lobes);
            float px = (float) (Math.cos(a) * rr), py = (float) (Math.sin(a) * rr);
            if (i == 0) {
                FLOWER_PATH.moveTo(px, py);
            } else {
                FLOWER_PATH.lineTo(px, py);
            }
        }
        FLOWER_PATH.close();
        return FLOWER_PATH;
    }

    private static int withAlpha(int color, float share) {
        int a = Math.round(((color >>> 24) & 0xff) * share);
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
