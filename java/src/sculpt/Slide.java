// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.os.Build;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

/**
 * The mini player's swipe: its contents slide sideways, smeared by a motion blur as strong as the move is fast.
 * Every frame runs here; it ran in Python before (a ValueAnimator listener calling into Python and building a
 * RenderEffect through JNI on each frame), which dropped frames on every song change.
 */
public final class Slide {
    private Slide() {
    }

    /**
     * Moves view from start to end (px, translationX) over duration ms, decelerating. blurPx above 0 blurs it
     * sideways (Android 12 on), strongest at the start where the move is fastest, gone at the end. done runs once
     * when it ends or is cancelled, on the UI thread. The animator is returned so it can be cancelled.
     */
    public static ValueAnimator run(final View view, final float start, final float end, long duration, float blurPx,
                                    final Runnable done) {
        final ValueAnimator animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(Math.max(0L, duration));
        animator.setInterpolator(new DecelerateInterpolator(1.6f));
        final boolean blur = blurPx > 0f && Build.VERSION.SDK_INT >= 31;
        final float strongest = blurPx;
        animator.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            private int lastStep = -1;

            @Override
            public void onAnimationUpdate(ValueAnimator a) {
                final float t = (float) a.getAnimatedValue();
                view.setTranslationX(start + (end - start) * t);
                if (blur) {
                    final float radius = strongest * (1f - t) * (1f - t);
                    // a new effect only when the radius moved by half a pixel: the same one is not built again
                    final int step = radius > 0.6f ? Math.round(radius * 2f) : 0;
                    if (step != lastStep) {
                        lastStep = step;
                        view.setRenderEffect(step > 0
                                ? RenderEffect.createBlurEffect(step / 2f, 0.01f, Shader.TileMode.DECAL) : null);
                    }
                }
            }
        });
        animator.addListener(new AnimatorListenerAdapter() {
            private boolean finished;

            private void finish() {
                if (finished) {
                    return;
                }
                finished = true;
                view.setTranslationX(end);
                if (blur) {
                    view.setRenderEffect(null);
                }
                if (done != null) {
                    done.run();
                }
            }

            @Override
            public void onAnimationEnd(Animator a) {
                finish();
            }

            @Override
            public void onAnimationCancel(Animator a) {
                finish();
            }
        });
        animator.start();
        return animator;
    }
}
