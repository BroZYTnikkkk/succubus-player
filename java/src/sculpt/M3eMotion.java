// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.view.Choreographer;
import android.view.View;

import java.util.IdentityHashMap;

/** Short UI transitions. One owner per view, only while in flight. UI thread only. */
public final class M3eMotion implements Choreographer.FrameCallback {
    private static final IdentityHashMap<View, M3eMotion> active = new IdentityHashMap<>();

    private final View view;
    private final Spring1D offset, scale, opacity;
    private long last;
    private Runnable done;
    private SwitchPaint paint;
    private boolean alphaOnly;

    interface SwitchPaint {
        void draw(float position, float color);
    }

    private M3eMotion(View v) {
        view = v;
        offset = Spring1D.create(v.getTranslationY(), Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        scale = Spring1D.create(v.getScaleX(), Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        opacity = Spring1D.create(v.getAlpha(), Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
    }

    static boolean reduced() {
        return Spring1D.motionCut() || !ValueAnimator.areAnimatorsEnabled();
    }

    /** A reversal keeps the velocity but supersedes the old completion (e.g. hide then show). */
    public static void move(View v, float y, float size, float alpha, boolean fast, Runnable end) {
        M3eMotion motion = active.get(v);
        if (motion == null) {
            motion = new M3eMotion(v);
        }
        motion.alphaOnly = false;
        motion.done = end;
        motion.offset.setTarget(y);
        motion.scale.setParams(fast ? Spring1D.FAST_SPATIAL_Z : Spring1D.DEFAULT_SPATIAL_Z,
                fast ? Spring1D.FAST_SPATIAL_K : Spring1D.DEFAULT_SPATIAL_K);
        motion.scale.setTarget(size);
        motion.opacity.setTarget(alpha);
        motion.schedule();
    }

    /** The dock and the lyrics module own their geometry, including any in-progress gesture. */
    public static void fade(View v, float alpha) {
        M3eMotion motion = active.get(v);
        if (motion == null) {
            if (v.getAlpha() == alpha) {
                return;
            }
            motion = new M3eMotion(v);
        } else if (Math.abs(v.getAlpha() - motion.opacity.value) > 0.0001f) {
            motion.opacity.snap(v.getAlpha());
        }
        motion.alphaOnly = true;
        motion.done = null;
        motion.opacity.setTarget(alpha);
        motion.schedule();
    }

    /** Position and colors both run from off (0) to on (1), even when the palette changes mid-tap. */
    static void toggle(View track, boolean on, boolean animate, SwitchPaint paint) {
        float from = track.isSelected() ? 1f : 0f;
        float to = on ? 1f : 0f;
        track.setSelected(on);
        M3eMotion motion = active.get(track);
        if (!animate || !track.isShown() || reduced() || (motion == null && from == to)) {
            cancel(track);
            paint.draw(to, to);
            return;
        }
        if (motion == null) {
            motion = new M3eMotion(track);
            motion.offset.setParams(Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);
            motion.offset.snap(from);
            motion.opacity.snap(from);
        }
        motion.paint = paint;
        motion.offset.setTarget(to);
        motion.opacity.setTarget(to);
        motion.schedule();
    }

    private void schedule() {
        if (reduced() || (offset.isSettled() && scale.isSettled() && opacity.isSettled())) {
            cancel(view);
            finish();
        } else if (!active.containsKey(view)) {
            active.put(view, this);
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    public static boolean cancel(View v) {
        M3eMotion old = active.remove(v);
        if (old != null) {
            Choreographer.getInstance().removeFrameCallback(old);
        }
        return old != null;
    }

    @Override
    public void doFrame(long now) {
        if (active.get(view) != this) {
            return;
        }
        if (alphaOnly && Math.abs(view.getAlpha() - opacity.value) > 0.0001f) {
            // A direct write (keyboard, fold, new gesture) has taken over.
            active.remove(view);
            return;
        }
        if (!view.isAttachedToWindow() || !view.isShown() || reduced()) {
            finish();
            return;
        }
        float dt = last == 0 ? 0f : (now - last) * 1e-9f;
        last = now;
        if (!alphaOnly) {
            offset.step(dt);
            scale.step(dt);
        }
        opacity.step(dt);
        // Pixel units need a pixel tolerance, especially on high-density, high-refresh screens.
        boolean arrived = paint != null ? offset.isSettled()
                : Math.abs(offset.value - offset.target) < 0.1f && Math.abs(offset.velocity) < 1f;
        if ((alphaOnly || (arrived && scale.isSettled())) && opacity.isSettled()) {
            finish();
            return;
        }
        apply(offset.value, scale.value, Math.min(1f, Math.max(0f, opacity.value)));
        Choreographer.getInstance().postFrameCallback(this);
    }

    private void apply(float y, float size, float alpha) {
        if (paint != null) {
            paint.draw(y, alpha);
            return;
        }
        if (!alphaOnly) {
            view.setTranslationY(y);
            view.setScaleX(size);
            view.setScaleY(size);
        }
        view.setAlpha(alpha);
    }

    private void finish() {
        active.remove(view);
        apply(offset.target, scale.target, opacity.target);
        if (done != null) {
            done.run();
        }
    }
}
