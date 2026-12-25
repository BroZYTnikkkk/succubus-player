// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.Rect;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.view.View;

/**
 * The covers beside the big one: where their room ends before the screen does, they go out softly over any background.
 * A foreground that rubs the edges out of the box's own layer, and not a view class: after the plugin is updated in a
 * running client Python cannot take an object of a class it already knows from the DEX before (the player did not open).
 */
public final class Sides extends Drawable {
    private final Paint rub = new Paint();
    private final int soft;  // px

    private Sides(int soft) {
        this.soft = soft;
        rub.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_OUT));
    }

    /** How wide the soft edges are, in px; 0: none, the covers go on to the screen's edges. */
    public static void soften(View box, int px) {
        Drawable now = box.getForeground();
        if ((now instanceof Sides ? ((Sides) now).soft : 0) == px) {
            return;
        }
        box.setForeground(px > 0 ? new Sides(px) : null);
        box.setLayerType(px > 0 ? View.LAYER_TYPE_HARDWARE : View.LAYER_TYPE_NONE, null);
    }

    @Override
    public void draw(Canvas canvas) {
        Rect all = getBounds();
        if (all.width() < 2 * soft) {
            return;
        }
        edge(canvas, all, all.left, all.left + soft, all.left, all.left + soft);
        edge(canvas, all, all.right, all.right - soft, all.right - soft, all.right);
    }

    private void edge(Canvas canvas, Rect all, float out, float in, float left, float right) {
        rub.setShader(new LinearGradient(out, 0f, in, 0f, 0xFF000000, 0, Shader.TileMode.CLAMP));
        canvas.drawRect(left, all.top, right, all.bottom, rub);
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
