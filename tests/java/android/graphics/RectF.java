package android.graphics;

public class RectF {
    public float left, top, right, bottom;

    public RectF(float left, float top, float right, float bottom) {
        set(left, top, right, bottom);
    }

    public void set(float left, float top, float right, float bottom) {
        this.left = left;
        this.top = top;
        this.right = right;
        this.bottom = bottom;
    }

    public float height() { return bottom - top; }
    public boolean contains(float x, float y) { return x >= left && x < right && y >= top && y < bottom; }
}
