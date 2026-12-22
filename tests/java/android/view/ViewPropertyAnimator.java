package android.view;

import android.view.animation.DecelerateInterpolator;

/** Goes to its end at once. */
public class ViewPropertyAnimator {
    private final View view;
    private Float y;

    ViewPropertyAnimator(View view) { this.view = view; }
    public void cancel() { }
    public ViewPropertyAnimator translationY(float to) { y = to; return this; }
    public ViewPropertyAnimator setInterpolator(DecelerateInterpolator with) { return this; }
    public ViewPropertyAnimator setDuration(long ms) { return this; }
    public void start() { view.setTranslationY(y); }
}
