// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Choreographer;

import java.util.function.IntUnaryOperator;

/**
 * The frames of spread.Spread: Python is called only in a frame that has something for it. When it asked for each frame
 * itself, that was five calls into Java a frame, a finger on the screen included, and beside a busy Python thread each
 * of them waits for its turn up to 5 ms: the steps held the screen longer than the work in them (P-235). UI thread only.
 */
public final class Steps implements Choreographer.FrameCallback, Runnable {
    public static final int DARK = 0, FRAME = 1;  // what the work is called for: no frames come, or a frame
    public static final int NONE = 0, PIECES = 1, TABS = 2;  // what it has left; tabs wait while a finger is down
    private static final int DARK_MS = 1000, QUIET_MS = 250;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static Steps current;

    private final IntUnaryOperator work;
    private int left;
    private boolean posted, watched;
    private long framed;

    private Steps(IntUnaryOperator work) {
        this.work = work;
    }

    /** The work has something left (PIECES, TABS), or nothing any more. */
    public static void go(IntUnaryOperator work, int left) {
        if (current == null || current.work != work) {
            if (current != null) current.left = NONE;
            current = new Steps(work);
        }
        current.left = left;
        current.next();
        if (left == NONE) current = null;  // it holds the plugin
    }

    private void next() {
        if (left != NONE && !posted) {
            posted = true;
            Choreographer.getInstance().postFrameCallback(this);
        }
        if (left == PIECES && !watched) {
            watched = true;
            MAIN.postDelayed(this, DARK_MS);
        }
    }

    private void ask(int why) {
        try {
            left = work.applyAsInt(why);
        } catch (Throwable e) {
            left = NONE;
            Log.e("succubus", "steps", e);
        }
    }

    @Override
    public void doFrame(long nanos) {
        posted = false;
        framed = SystemClock.uptimeMillis();
        if (left == PIECES || left == TABS && Touch.quiet() >= QUIET_MS) ask(FRAME);
        next();
    }

    @Override
    public void run() {
        watched = false;
        if (left == PIECES && SystemClock.uptimeMillis() - framed >= DARK_MS) ask(DARK);
        next();
    }
}
