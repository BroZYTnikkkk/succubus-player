package android.view;

import java.util.ArrayList;

/** The speed over the last 100 ms, as Android's own takes it. */
public class VelocityTracker {
    private final ArrayList<float[]> moves = new ArrayList<>();
    private float vx, vy;

    public static VelocityTracker obtain() { return new VelocityTracker(); }
    public void recycle() { }
    public void addMovement(MotionEvent e) { moves.add(new float[]{e.getX(), e.getY(), e.getEventTime()}); }

    public void computeCurrentVelocity(int units) {
        float[] last = moves.get(moves.size() - 1), first = last;
        for (float[] move : moves) {
            if (last[2] - move[2] <= 100) {
                first = move;
                break;
            }
        }
        float passed = last[2] - first[2];
        vx = passed > 0 ? (last[0] - first[0]) / passed * units : 0f;
        vy = passed > 0 ? (last[1] - first[1]) / passed * units : 0f;
    }

    public float getXVelocity() { return vx; }
    public float getYVelocity() { return vy; }
}
