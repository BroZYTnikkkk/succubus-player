// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.res.ColorStateList;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.View;
import android.widget.ImageView;
import android.widget.TextView;

/**
 * A tab's screen in the colors of a new song, in one call: from Python it was one to fifteen calls a view, and beside a
 * busy Python thread each of them waits up to 5 ms (1.3 s for five tabs instead of 25 ms, P-235). UI thread only.
 */
public final class Repaint {
    private Repaint() {
    }

    /** Words and icons: colors[i] for views[i]; how many are neither and are left as they are. */
    public static int tints(View[] views, int[] colors) {
        PorterDuffColorFilter filter = null;
        int of = 0, others = 0;
        for (int i = 0; i < views.length; i++) {
            View view = views[i];
            if (view instanceof TextView) {
                ((TextView) view).setTextColor(colors[i]);
            } else if (view instanceof ImageView) {
                if (filter == null || of != colors[i]) {
                    filter = new PorterDuffColorFilter(colors[i], PorterDuff.Mode.SRC_IN);
                    of = colors[i];
                }
                ((ImageView) view).setColorFilter(filter);
            } else {
                others++;
            }
        }
        return others;
    }

    /** Rounded plates behind views: four numbers each, the fill, the corner in px, the edge's color and its width (0: none). */
    public static void plates(View[] views, int[] looks) {
        for (int i = 0; i < views.length; i++) {
            GradientDrawable plate = new GradientDrawable();
            plate.setColor(looks[i * 4]);
            plate.setCornerRadius(Float.intBitsToFloat(looks[i * 4 + 1]));
            if (looks[i * 4 + 3] > 0) plate.setStroke(looks[i * 4 + 3], looks[i * 4 + 2]);
            views[i].setBackground(plate);
        }
    }

    /** playlist_looks' plates with springs: colors[i] at rest and pressed. */
    public static void morphs(View[] views, int[] colors) {
        for (int i = 0; i < views.length; i++) M3eControls.setPressMorphState(views[i], colors[i], colors[i], false);
    }

    /** Rows with LibraryView.lined()'s background; how many have another one now and are left as they are. */
    public static int lines(View[] views, int line, int press) {
        ColorStateList pressed = ColorStateList.valueOf(press);
        int others = 0;
        for (View view : views) {
            Drawable back = view.getBackground();
            LayerDrawable layers = back instanceof LayerDrawable ? (LayerDrawable) back : null;
            if (layers == null || layers.getNumberOfLayers() != 2 || !(layers.getDrawable(0) instanceof RippleDrawable)
                    || !(layers.getDrawable(1) instanceof ColorDrawable)) {
                others++;
                continue;
            }
            ((RippleDrawable) layers.getDrawable(0)).setColor(pressed);
            ((ColorDrawable) layers.getDrawable(1)).setColor(line);
        }
        return others;
    }
}
