package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.view.animation.DecelerateInterpolator;

/** Only what a fold asks of the real one: a share it stands at, and a way to its end. */
public class Morph {
    static boolean now;
    static float share;
    private static ValueAnimator animator;
    private static Runnable landing;

    public static void shrink() { now = true; share = 1f; }
    public static boolean active() { return now; }

    public static void hold(float value) {
        if (now && animator == null) {
            share = value;
        }
    }

    public static void follow(float dy) { Rig.note("grow " + dy); }

    public static void settle(boolean open, Runnable done) {
        landing = done;
        animator = ValueAnimator.ofFloat(share, open ? 1f : 0f);
        animator.setDuration(200);
        animator.setInterpolator(new DecelerateInterpolator(1.6f));
        animator.addUpdateListener(a -> share = (float) a.getAnimatedValue());
        animator.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (animator == animation) {
                    drop();
                }
            }
        });
        animator.start();
    }

    public static void land() {
        if (now && animator != null) {
            drop();
        }
    }

    public static void drop() {
        ValueAnimator was = animator;
        Runnable done = landing;
        now = false;
        animator = null;
        landing = null;
        if (was != null) {
            was.cancel();
        }
        if (done != null) {
            done.run();
        }
    }
}
