package android.view;

import android.graphics.Rect;

public class View {
    public String name = "";
    public float x, y, tx, ty, alpha = 1f, seen = 1f;
    public int w, h;
    public boolean attached = true;
    public boolean selected;
    public boolean shown = true;
    public android.graphics.RenderEffect effect;
    public String clip = "-";
    public float sx = 1f, sy = 1f;
    public ViewParent parent;
    public OnTouchListener listener;

    public interface OnTouchListener { boolean onTouch(View view, MotionEvent event); }

    public static final class Metrics {
        public float density = 2f;

        public Metrics getDisplayMetrics() { return this; }
    }

    public Metrics getResources() { return new Metrics(); }
    public Object getContext() { return null; }
    public ViewParent getParent() { return parent; }
    public void setOnTouchListener(OnTouchListener with) { listener = with; }
    public void postDelayed(Runnable run, long ms) { android.os.Handler.later(run, ms); }
    public void removeCallbacks(Runnable run) { android.os.Handler.forget(run); }
    public ViewPropertyAnimator animate() { return new ViewPropertyAnimator(this); }
    public boolean performHapticFeedback(int kind) { return true; }
    public void setScaleX(float v) { sx = v; }
    public void setScaleY(float v) { sy = v; }
    public float getScaleX() { return sx; }
    public boolean isShown() { return attached && shown; }
    public boolean isSelected() { return selected; }
    public void setSelected(boolean value) { selected = value; }
    public void setRenderEffect(android.graphics.RenderEffect value) { effect = value; }

    public float getX() { return x + tx; }
    public float getY() { return y + ty; }
    public int getLeft() { return (int) x; }
    public int getTop() { return (int) y; }
    public int getRight() { return (int) x + w; }
    public int getBottom() { return (int) y + h; }
    public int getWidth() { return w; }
    public int getHeight() { return h; }
    public float getTranslationX() { return tx; }
    public float getTranslationY() { return ty; }
    public void setTranslationX(float v) { tx = v; }
    public void setTranslationY(float v) { ty = v; }
    public float getAlpha() { return alpha; }
    public void setAlpha(float v) { alpha = v; }
    public float getTransitionAlpha() { return seen; }
    public void setTransitionAlpha(float v) { seen = v; }
    public static final int VISIBLE = 0;
    public int getVisibility() { return VISIBLE; }
    public void setClipBounds(Rect r) { clip = r == null ? "-" : r.right + "x" + r.bottom; }
    public boolean isAttachedToWindow() { return attached; }
    public void invalidate() { }
    public void getLocationOnScreen(int[] at) { at[0] = (int) getX(); at[1] = (int) getY(); }

    public boolean dispatchTouchEvent(MotionEvent event) {
        sculpt.Rig.note("touch " + name + " " + event.getActionMasked());
        return true;
    }
}
