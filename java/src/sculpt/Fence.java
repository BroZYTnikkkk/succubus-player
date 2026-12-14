// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ScrollView;

/**
 * A ScrollView whose content's changes stop at it: a row added, moved or taken away lays out what scrolls, not the
 * whole player around it. Its own size comes from its parent alone, so laying out its inside again is enough. The
 * player's sheet hooks its layout in Python (PlayerLayout.onLayout), and the statistics change their rows while a
 * finger moves the chart: every such row cost the sheet a layout pass of ten milliseconds and more.
 *
 * Python never holds a Fence (see QueueList): it lives inside a FrameLayout Python owns, around Python's content.
 */
public class Fence extends ScrollView {
    private boolean posted;

    private final Runnable relayout = () -> {
        posted = false;
        if (getWidth() > 0 && getHeight() > 0) {
            measure(MeasureSpec.makeMeasureSpec(getWidth(), MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(getHeight(), MeasureSpec.EXACTLY));
            layout(getLeft(), getTop(), getRight(), getBottom());
        }
    };

    public static void attach(ViewGroup holder, View content) {
        Fence fence = new Fence(holder.getContext());
        fence.setVerticalScrollBarEnabled(false);
        fence.setOverScrollMode(View.OVER_SCROLL_NEVER);  // as the player's other lists
        fence.addView(content, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        holder.addView(fence, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    /** What the fence in holder scrolls: Python walks into it (touches, the mini player's room) without holding the fence. */
    public static View inner(ViewGroup holder) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof Fence && ((Fence) child).getChildCount() > 0) {
                return ((Fence) child).getChildAt(0);
            }
        }
        return null;
    }

    /** Scrolls the fence in holder to y (smooth: animated), as ScrollView.scrollTo / smoothScrollTo would. */
    public static void scrollTo(ViewGroup holder, int y, boolean smooth) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof Fence) {
                if (smooth) {
                    ((Fence) child).smoothScrollTo(0, y);
                } else {
                    child.scrollTo(0, y);
                }
            }
        }
    }

    /** Room under the content (the mini player's card over the bottom of the screen). */
    public static void pad(ViewGroup holder, int bottom) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof Fence) {
                child.setPadding(child.getPaddingLeft(), child.getPaddingTop(), child.getPaddingRight(), bottom);
                ((Fence) child).setClipToPadding(false);
            }
        }
    }

    public Fence(Context context) {
        super(context);
    }

    @Override
    public void requestLayout() {
        if (posted) {
            forceLayout();
            return;
        }
        if (getWidth() == 0 || getHeight() == 0 || getParent() == null || !isLaidOut() || isInLayout()) {
            super.requestLayout();
            return;
        }
        forceLayout();
        posted = true;
        postOnAnimation(relayout);
    }

    /**
     * The same stop for a view that scrolls by itself (QueueList's RecyclerView): a plain frame around it. A new
     * cover color redraws the queue's rows (notifyDataSetChanged, a layout request) a few times in a song change;
     * each one laid out the whole player.
     */
    public static final class Box extends FrameLayout {
        private boolean posted;

        private final Runnable relayout = () -> {
            posted = false;
            if (getWidth() > 0 && getHeight() > 0) {
                measure(MeasureSpec.makeMeasureSpec(getWidth(), MeasureSpec.EXACTLY),
                        MeasureSpec.makeMeasureSpec(getHeight(), MeasureSpec.EXACTLY));
                layout(getLeft(), getTop(), getRight(), getBottom());
            }
        };

        public Box(Context context) {
            super(context);
        }

        @Override
        public void requestLayout() {
            if (posted) {
                forceLayout();
                return;
            }
            if (getWidth() == 0 || getHeight() == 0 || getParent() == null || !isLaidOut() || isInLayout()) {
                super.requestLayout();
                return;
            }
            forceLayout();
            posted = true;
            postOnAnimation(relayout);
        }
    }
}
