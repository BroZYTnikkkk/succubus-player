// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.os.Build;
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
        // as the player's other lists (common.soft_edges): it stretches, and there is no glow before Android 12
        fence.setOverScrollMode(Build.VERSION.SDK_INT >= 31 ? View.OVER_SCROLL_IF_CONTENT_SCROLLS : View.OVER_SCROLL_NEVER);
        fence.addView(content, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        holder.addView(fence, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    /**
     * The tabs' screens take every touch their rows leave, so nothing of the player under them is pressed. Clickable,
     * a screen went pressed on such a touch and handed that to all its rows that take no tap themselves: every switch
     * row lit up at once (BroNik 2026-12-16). A touch listener takes the touch without any pressed state.
     */
    public static void swallow(View screen) {
        screen.setClickable(false);
        screen.setOnTouchListener((view, event) -> true);
    }

    /** What the fence in holder scrolls: Python walks into it (touches, the mini player's room) without holding the fence. */
    public static View inner(ViewGroup holder) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if ((child instanceof Fence || child instanceof Box) && ((ViewGroup) child).getChildCount() > 0) {
                return ((ViewGroup) child).getChildAt(0);
            }
        }
        return null;
    }

    /**
     * A place for a tab's screens inside its root: a screen put there, or a word changed in it, lays out the tab alone. A
     * tab made ahead of its opening laid out the whole player three times (28 ms each), seen in whatever moved (P-221).
     */
    public static FrameLayout pages(ViewGroup root) {
        Box box = new Box(root.getContext());
        FrameLayout pages = new FrameLayout(root.getContext());
        box.addView(pages, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(box, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        return pages;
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
                Glass.card(child, bottom);
            }
        }
    }

    /**
     * A button over the page that leads down to a row far below (Settings: the way to an update not looked at yet):
     * shown while on and the row is off the screen, lifted over the room under the content. Followed here on every
     * scroll step, so Python is not called per frame; the button's tap is Python's.
     */
    public static void jump(ViewGroup holder, View row, View button, boolean on) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof Fence) {
                Fence fence = (Fence) child;
                fence.jumpRow = row;
                fence.jumpButton = button;
                fence.jumpOn = on;
                fence.checkJump();
            }
        }
    }

    private View jumpRow;
    private View jumpButton;
    private boolean jumpOn;
    private boolean jumpShown;

    private void checkJump() {
        View button = jumpButton;
        if (button == null) {
            return;
        }
        boolean want = false;
        View row = jumpRow;
        if (jumpOn && row != null && row.getHeight() > 0 && getHeight() > 0) {
            int top = 0;
            for (View v = row; v != null && v != this; v = v.getParent() instanceof View ? (View) v.getParent() : null) {
                top += v.getTop();
            }
            int bottom = getScrollY() + getHeight() - getPaddingBottom();
            want = top + row.getHeight() * 0.6f > bottom || top + row.getHeight() * 0.4f < getScrollY();
        }
        button.setTranslationY(-getPaddingBottom());
        if (want == jumpShown) {
            return;
        }
        jumpShown = want;
        button.animate().cancel();
        if (want) {
            button.setVisibility(View.VISIBLE);
            button.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(180).withEndAction(null).start();
        } else {
            button.animate().alpha(0f).scaleX(0.6f).scaleY(0.6f).setDuration(140)
                    .withEndAction(() -> {
                        if (!jumpShown) {
                            button.setVisibility(View.INVISIBLE);
                        }
                    }).start();
        }
    }

    @Override
    protected void onScrollChanged(int l, int t, int oldl, int oldt) {
        super.onScrollChanged(l, t, oldl, oldt);
        if (jumpButton != null) {
            checkJump();
        }
    }

    @Override
    protected void onLayout(boolean changed, int l, int t, int r, int b) {
        super.onLayout(changed, l, t, r, b);
        if (jumpButton != null) {
            checkJump();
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
