// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.view.Choreographer;
import android.view.View;
import android.view.animation.AnimationUtils;

import java.lang.ref.WeakReference;

/**
 * A view's own frame rate, counted by the screen's frames. postInvalidateDelayed counts from the end of a draw: the
 * "30 fps" of 33 ms missed the second vsync by those few ms and came out as 17 a second, 50 and 67 ms by turns, and a
 * slow phone lost every other frame of "60 fps" the same way (P-221).
 */
final class Pace implements Choreographer.FrameCallback {
    private WeakReference<View> view = new WeakReference<>(null);
    private long shown;
    private long least;
    private boolean posted;

    /** The frame that is being drawn, ms: the same for all of it, however late the drawing comes. */
    static long frame() {
        return AnimationUtils.currentAnimationTimeMillis();
    }

    /** Draws the view again in the first frame at least ms after the one drawn at shownAt. */
    void next(View drawn, long shownAt, long ms) {
        if (view.get() != drawn) {
            view = new WeakReference<>(drawn);
        }
        shown = shownAt;
        least = ms;
        if (!posted) {
            posted = true;
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    @Override
    public void doFrame(long nanos) {
        View drawn = view.get();
        if (drawn == null || !drawn.isAttachedToWindow()) {
            posted = false;
        } else if (due(nanos / 1000000L, shown, least)) {
            posted = false;
            drawn.invalidate();  // its draw follows in this very frame
        } else {
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    static boolean due(long now, long shownAt, long ms) {
        return now - shownAt >= ms || now < shownAt;
    }
}
