package android.view;

import android.os.Handler;

/** A tap and a long press, as Android's own tells them. */
public class GestureDetector {
    public interface OnGestureListener {
        boolean onDown(MotionEvent event);
        void onShowPress(MotionEvent event);
        boolean onSingleTapUp(MotionEvent event);
        boolean onScroll(MotionEvent first, MotionEvent event, float dx, float dy);
        void onLongPress(MotionEvent event);
        boolean onFling(MotionEvent first, MotionEvent event, float vx, float vy);
    }

    private final OnGestureListener to;
    private MotionEvent down;
    private final Runnable held = this::held;

    private void held() {
        MotionEvent of = down;
        down = null;
        to.onLongPress(of);
    }

    public GestureDetector(Object context, OnGestureListener to) { this.to = to; }

    public boolean onTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            down = event;
            Handler.later(held, 500);
            return to.onDown(event);
        }
        boolean far = down != null && Math.hypot(event.getX() - down.getX(), event.getY() - down.getY()) > 16;
        if (action == MotionEvent.ACTION_UP && down != null && !far) {
            to.onSingleTapUp(event);
        }
        if (action != MotionEvent.ACTION_MOVE || far) {
            down = null;
            Handler.forget(held);
        }
        return false;
    }
}
