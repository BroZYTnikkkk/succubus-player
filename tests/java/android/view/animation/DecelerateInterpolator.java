package android.view.animation;

public class DecelerateInterpolator {
    private final float factor;

    public DecelerateInterpolator(float factor) { this.factor = factor; }
    public float getInterpolation(float t) { return at(t); }
    public float at(float t) { return (float) (1.0 - Math.pow(1.0 - t, 2 * factor)); }
}
