package android.view;

import java.util.ArrayList;
import java.util.List;

public class Choreographer {
    public interface FrameCallback { void doFrame(long nanos); }

    private static final Choreographer ONE = new Choreographer();
    private List<FrameCallback> next = new ArrayList<>();

    public static Choreographer getInstance() { return ONE; }
    public void postFrameCallback(FrameCallback callback) { next.add(callback); }
    public void removeFrameCallback(FrameCallback callback) { next.remove(callback); }
    public int pending() { return next.size(); }

    /** The screen's next frame. */
    public void frame(long nanos) {
        List<FrameCallback> due = next;
        next = new ArrayList<>();
        for (FrameCallback each : due) {
            each.doFrame(nanos);
        }
    }
}
