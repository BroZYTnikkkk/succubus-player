package sculpt;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.Region;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.DrawableWrapper;
import android.os.Build;
import android.view.View;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * The shuffle button's background (the client's ExpressiveStateDrawable) with a star where its "on" dot is: smart
 * shuffle. The client paints the dot again on every color change, so the dot is cut out at draw time instead, and the
 * star takes its color and its fade in and out.
 */
public final class DotStar extends DrawableWrapper {
    private static final float DOT_OFFSET_DP = 15f;  // MusicPlayerSheet.TOGGLE_DOT_DP: the dot below the center
    private static final float CUT_DP = 3f;  // half the side of the square cut out round the dot (its radius is 2 dp)
    private static final float STAR_DP = 9f;  // the star's full width
    private static final String STAR = "M12 1L14.2 9.8L23 12L14.2 14.2L12 23L9.8 14.2L1 12L9.8 9.8Z";

    private static Field dotColor;
    private static Method selectProgress, contentColor;
    private static boolean looked;

    private final float density;
    private final Path star;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private DotStar(Drawable inner, float density) {
        super(inner);
        this.density = density;
        this.star = SvgPath.parse(STAR);
    }

    /** Python: on puts the star on the button's background, off gives the button its own background back. */
    public static String apply(View button, boolean on) {
        Drawable background = button.getBackground();
        if (background == null) {
            return "no background";
        }
        if (background instanceof DotStar) {
            if (!on) {
                button.setBackground(((DotStar) background).getDrawable());
            }
            return "ok";
        }
        if (background.getClass().getName().equals("sculpt.DotStar") && background instanceof DrawableWrapper) {
            background = ((DrawableWrapper) background).getDrawable();  // left by the DEX before a reload
            button.setBackground(background);
        }
        if (on && background != null) {
            button.setBackground(new DotStar(background, button.getResources().getDisplayMetrics().density));
        }
        return "ok";
    }

    private static void look(Drawable inner) {
        if (looked) {
            return;
        }
        looked = true;
        for (Class<?> c = inner.getClass(); c != null && c != Object.class && dotColor == null; c = c.getSuperclass()) {
            try {
                dotColor = c.getDeclaredField("dotColor");
                dotColor.setAccessible(true);
            } catch (Throwable ignored) {
            }
        }
        try {
            selectProgress = inner.getClass().getMethod("getSelectProgress");
        } catch (Throwable ignored) {
        }
        try {
            contentColor = inner.getClass().getMethod("getContentColor");
        } catch (Throwable ignored) {
        }
    }

    @Override
    public void draw(Canvas canvas) {
        Drawable inner = getDrawable();
        if (inner == null) {
            return;
        }
        look(inner);
        Rect b = getBounds();
        float cx = b.exactCenterX();
        float cy = b.exactCenterY() + DOT_OFFSET_DP * density;
        float cut = CUT_DP * density;
        int save = canvas.save();
        if (Build.VERSION.SDK_INT >= 26) {
            canvas.clipOutRect(cx - cut, cy - cut, cx + cut, cy + cut);
        } else {
            canvas.clipRect(cx - cut, cy - cut, cx + cut, cy + cut, Region.Op.DIFFERENCE);
        }
        inner.draw(canvas);
        canvas.restoreToCount(save);
        float progress = 1f;
        int color = 0;
        try {
            if (selectProgress != null) {
                progress = (Float) selectProgress.invoke(inner);
            }
            if (dotColor != null) {
                color = dotColor.getInt(inner);
            }
            if (color == 0 && contentColor != null) {
                color = (Integer) contentColor.invoke(inner);
            }
        } catch (Throwable ignored) {
        }
        if (color == 0 || progress <= 0.01f) {
            return;
        }
        paint.setColor(color);
        paint.setAlpha((int) (Color.alpha(color) * Math.min(1f, progress) * getAlpha() / 255f));
        float half = STAR_DP * density / 2f * (0.5f + 0.5f * Math.min(1f, progress));
        save = canvas.save();
        canvas.translate(cx - half, cy - half);
        canvas.scale(half * 2f / 24f, half * 2f / 24f);
        canvas.drawPath(star, paint);
        canvas.restoreToCount(save);
    }
}
