// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;
import android.view.FrameMetrics;
import android.view.Window;

/**
 * The profiler's frame counts (Settings -> Graphics -> Load on the phone): Android's own FrameMetrics of the player's
 * window, summed on a thread of their own while the profiler is open. Python takes a window's sums once a second
 * (take) as a line of numbers: it cannot hold objects of this DEX. Nothing runs while it is off.
 */
public final class Prof {
    private static final String TAG = "SculptPlayer";
    private static HandlerThread thread;
    private static Window window;
    private static Window.OnFrameMetricsAvailableListener listener;

    // the window's sums, in nanoseconds; guarded by Prof.class
    private static int frames, janky;
    private static long total, worst, layout, draw, render, input, deadline;

    private Prof() {
    }

    /** Starts counting the frames of w; true when this Android has FrameMetrics (7.0+). */
    public static synchronized boolean start(Window w) {
        stop();
        if (w == null || android.os.Build.VERSION.SDK_INT < 24) {
            return false;
        }
        try {
            thread = new HandlerThread("sculpt-prof");
            thread.start();
            listener = new Window.OnFrameMetricsAvailableListener() {
                @Override
                public void onFrameMetricsAvailable(Window win, FrameMetrics metrics, int dropped) {
                    count(metrics);
                }
            };
            w.addOnFrameMetricsAvailableListener(listener, new Handler(thread.getLooper()));
            window = w;
            reset();
            return true;
        } catch (Throwable e) {
            Log.w(TAG, "prof: " + e);
            stop();
            return false;
        }
    }

    public static synchronized void stop() {
        if (window != null && listener != null) {
            try {
                window.removeOnFrameMetricsAvailableListener(listener);
            } catch (Throwable ignored) {
            }
        }
        window = null;
        listener = null;
        if (thread != null) {
            thread.quitSafely();
            thread = null;
        }
    }

    /** The frame budget, ns: frames longer than it were late (a 60 Hz screen: 16.7 ms). */
    public static synchronized void budget(long nanos) {
        deadline = nanos;
    }

    private static synchronized void count(FrameMetrics m) {
        long all = m.getMetric(FrameMetrics.TOTAL_DURATION);
        frames++;
        total += all;
        if (all > worst) {
            worst = all;
        }
        if (deadline > 0 && all > deadline) {
            janky++;
        }
        layout += m.getMetric(FrameMetrics.LAYOUT_MEASURE_DURATION);
        draw += m.getMetric(FrameMetrics.DRAW_DURATION);
        render += m.getMetric(FrameMetrics.SYNC_DURATION) + m.getMetric(FrameMetrics.COMMAND_ISSUE_DURATION)
                + m.getMetric(FrameMetrics.SWAP_BUFFERS_DURATION);
        input += m.getMetric(FrameMetrics.INPUT_HANDLING_DURATION) + m.getMetric(FrameMetrics.ANIMATION_DURATION);
    }

    private static void reset() {
        frames = janky = 0;
        total = worst = layout = draw = render = input = 0;
    }

    /** The sums since the last take, and a new window: "frames janky total worst layout draw render input" (ns). */
    public static synchronized String take() {
        String line = frames + " " + janky + " " + total + " " + worst + " " + layout + " " + draw + " " + render + " " + input;
        reset();
        return line;
    }
}
