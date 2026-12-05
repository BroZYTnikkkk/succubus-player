// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.res.Resources;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.drawable.Drawable;

import java.lang.reflect.Method;

/**
 * The icon of a player module (.sbm) or a Mornye extension (.sflx) in chats: a cube with its top face filled and a
 * small spark over it, in place of the plain file sheet. exteraGram (13.2+) draws it as a mask in the file circle's
 * colors (PluginsController.registerFileIcon), so only its shape matters here.
 */
public final class ModuleIcon extends Drawable {
    private static final float SIZE = 24f;  // dp, on a 24-unit grid

    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path outline = new Path();
    private final Path top = new Path();
    private final Path inner = new Path();
    private final Path spark = new Path();
    private final int size;
    private int alpha = 255;

    private ModuleIcon(float density) {
        size = Math.round(SIZE * density);
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeJoin(Paint.Join.ROUND);
        stroke.setStrokeCap(Paint.Cap.ROUND);
        stroke.setColor(0xffffffff);
        fill.setStyle(Paint.Style.FILL);
        fill.setColor(0xffffffff);
    }

    public static Drawable create() {
        return new ModuleIcon(Resources.getSystem().getDisplayMetrics().density);
    }

    /**
     * Gives each extension this icon in chats (on) or takes it back (off), through exteraGram's
     * PluginsController.registerFileIcon (13.2+). Returns false where the client has no such list. Done here, not in
     * Python: Chaquopy cannot wrap objects of this DEX's classes.
     */
    public static boolean register(String[] extensions, boolean on) {
        try {
            Class<?> controller = Class.forName("com.exteragram.messenger.plugins.PluginsController", false,
                    ModuleIcon.class.getClassLoader());
            if (on) {
                Method method = controller.getMethod("registerFileIcon", String.class, Drawable.class);
                for (String extension : extensions) {
                    method.invoke(null, extension, create());
                }
            } else {
                Method method = controller.getMethod("unregisterFileIcon", String.class);
                for (String extension : extensions) {
                    method.invoke(null, extension);
                }
            }
            return true;
        } catch (Throwable error) {
            return false;
        }
    }

    @Override
    protected void onBoundsChange(Rect bounds) {
        float s = Math.min(bounds.width(), bounds.height()) / SIZE;
        float x = bounds.left + (bounds.width() - SIZE * s) / 2f;
        float y = bounds.top + (bounds.height() - SIZE * s) / 2f;
        stroke.setStrokeWidth(1.9f * s);
        // the cube: a hexagon from (11, 4) around, its center at (11, 13.5)
        outline.reset();
        moveTo(outline, x, y, s, 11f, 4.5f);
        lineTo(outline, x, y, s, 18.5f, 8.7f);
        lineTo(outline, x, y, s, 18.5f, 17.3f);
        lineTo(outline, x, y, s, 11f, 21.5f);
        lineTo(outline, x, y, s, 3.5f, 17.3f);
        lineTo(outline, x, y, s, 3.5f, 8.7f);
        outline.close();
        top.reset();
        moveTo(top, x, y, s, 11f, 4.5f);
        lineTo(top, x, y, s, 18.5f, 8.7f);
        lineTo(top, x, y, s, 11f, 12.9f);
        lineTo(top, x, y, s, 3.5f, 8.7f);
        top.close();
        inner.reset();
        moveTo(inner, x, y, s, 11f, 12.9f);
        lineTo(inner, x, y, s, 11f, 21.5f);
        // the spark: a four-pointed star at the top right
        spark.reset();
        float cx = 19.6f;
        float cy = 3.6f;
        float r = 3.4f;
        float w = 0.9f;
        moveTo(spark, x, y, s, cx, cy - r);
        lineTo(spark, x, y, s, cx + w, cy - w);
        lineTo(spark, x, y, s, cx + r, cy);
        lineTo(spark, x, y, s, cx + w, cy + w);
        lineTo(spark, x, y, s, cx, cy + r);
        lineTo(spark, x, y, s, cx - w, cy + w);
        lineTo(spark, x, y, s, cx - r, cy);
        lineTo(spark, x, y, s, cx - w, cy - w);
        spark.close();
    }

    private static void moveTo(Path path, float x, float y, float s, float px, float py) {
        path.moveTo(x + px * s, y + py * s);
    }

    private static void lineTo(Path path, float x, float y, float s, float px, float py) {
        path.lineTo(x + px * s, y + py * s);
    }

    @Override
    public void draw(Canvas canvas) {
        stroke.setAlpha(alpha);
        fill.setAlpha(alpha);
        canvas.drawPath(top, fill);
        canvas.drawPath(outline, stroke);
        canvas.drawPath(inner, stroke);
        canvas.drawPath(spark, fill);
    }

    @Override
    public void setAlpha(int value) {
        alpha = value;
    }

    @Override
    public void setColorFilter(ColorFilter filter) {
        stroke.setColorFilter(filter);
        fill.setColorFilter(filter);
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }

    @Override
    public int getIntrinsicWidth() {
        return size;
    }

    @Override
    public int getIntrinsicHeight() {
        return size;
    }
}
