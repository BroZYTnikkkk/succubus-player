package android.animation;

import android.view.animation.DecelerateInterpolator;

import java.util.ArrayList;

/** Android's own by a clock the test turns (tick). */
public class ValueAnimator extends Animator {
    public static boolean enabled = true;
    public static boolean areAnimatorsEnabled() { return enabled; }
    public interface AnimatorUpdateListener { void onAnimationUpdate(ValueAnimator animator); }

    private static final ArrayList<ValueAnimator> RUNNING = new ArrayList<>();
    private float from, to, value;
    private long duration, passed;
    private DecelerateInterpolator curve;
    private AnimatorUpdateListener update;
    private AnimatorListenerAdapter listener;

    public static ValueAnimator ofFloat(float... values) {
        ValueAnimator made = new ValueAnimator();
        made.from = values[0];
        made.to = values[1];
        return made;
    }

    public ValueAnimator setDuration(long ms) { duration = ms; return this; }
    public void setInterpolator(DecelerateInterpolator with) { curve = with; }
    public void addUpdateListener(AnimatorUpdateListener with) { update = with; }
    public void addListener(AnimatorListenerAdapter with) { listener = with; }
    public Object getAnimatedValue() { return value; }

    public void start() {
        RUNNING.add(this);
        step();
    }

    public void end() {
        if (RUNNING.contains(this)) {
            passed = duration;
            step();
        }
    }

    public void cancel() {
        if (RUNNING.remove(this)) {
            listener.onAnimationEnd(this);
        }
    }

    private void step() {
        float t = Math.min(1f, passed / (float) duration);
        value = from + (to - from) * curve.at(t);
        update.onAnimationUpdate(this);
        if (t >= 1f && RUNNING.remove(this)) {
            listener.onAnimationEnd(this);
        }
    }

    public static void tick(long ms) {
        for (ValueAnimator each : new ArrayList<>(RUNNING)) {
            each.passed += ms;
            if (RUNNING.contains(each)) {
                each.step();
            }
        }
    }

    public static int running() { return RUNNING.size(); }
}
