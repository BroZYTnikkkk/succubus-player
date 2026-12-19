// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Rect;
import android.view.View;
import android.view.ViewGroup;

/**
 * The player's children that the design gives no place (tools, tabs, badges of other designs) are laid out 0 x 0 at the
 * layout's corner. An ImageView or a TextView of no size still draws its content around that corner, because the player
 * does not clip its children. Such a view is clipped away here until it gets a size again.
 */
public final class Unplaced implements View.OnLayoutChangeListener {
    private static final Rect NOTHING = new Rect(0, 0, 0, 0);
    private static final Rect CLIP = new Rect();
    private static final Unplaced WATCH = new Unplaced();

    private Unplaced() {
    }

    /** After the layout: hides the direct children of no size, shows again those that have one now. */
    public static int hide(ViewGroup layout) {
        int hidden = 0;
        for (int i = layout.getChildCount() - 1; i >= 0; i--) {
            View view = layout.getChildAt(i);
            boolean ours = view.getClipBounds(CLIP) && CLIP.isEmpty();
            if (view.getWidth() > 0 && view.getHeight() > 0) {
                if (ours) {
                    show(view);
                }
            } else {
                hidden++;
                if (!ours && view.getClipBounds() == null) {
                    view.setClipBounds(NOTHING);
                    view.addOnLayoutChangeListener(WATCH);
                }
            }
        }
        return hidden;
    }

    private static void show(View view) {
        view.setClipBounds(null);
        view.removeOnLayoutChangeListener(WATCH);
    }

    @Override
    public void onLayoutChange(View view, int left, int top, int right, int bottom, int oldLeft, int oldTop,
                               int oldRight, int oldBottom) {
        if (right > left && bottom > top) {
            show(view);
        }
    }
}
