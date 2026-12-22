package android.view;

public class MotionEvent {
    public static final int ACTION_DOWN = 0, ACTION_UP = 1, ACTION_MOVE = 2, ACTION_CANCEL = 3, ACTION_POINTER_DOWN = 5;
    private int action;
    private final float x, y;
    private final long time;

    public MotionEvent(int action, float x, float y, long time) {
        this.action = action;
        this.x = x;
        this.y = y;
        this.time = time;
    }

    public static MotionEvent obtain(MotionEvent of) { return new MotionEvent(of.action, of.x, of.y, of.time); }
    public void recycle() { }
    public void setAction(int value) { action = value; }
    public int getActionMasked() { return action; }
    public float getRawX() { return x; }
    public float getRawY() { return y; }
    public float getX() { return x; }
    public float getY() { return y; }
    public long getEventTime() { return time; }
}
