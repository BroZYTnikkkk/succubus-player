// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.os.Build;
import android.view.Choreographer;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

/**
 * The mini player's swipe: its contents slide sideways with an optional fade and motion blur.
 *
 * Driven directly by Choreographer instead of ValueAnimator:
 * - delayFrames skips N frames before starting the clock, so a slide scheduled right after a UI-thread block
 *   (song change + bindMessage) starts on a clean frame instead of jumping over its first 100+ ms;
 * - each frame's time step is capped (MAX_STEP_MS), so a single late frame slows the move slightly instead of jumping;
 * - blur (Android 12+) uses BLUR_STEPS discrete radii instead of rebuilding a RenderEffect on every frame.
 *
 * Static-only API so Python never holds an instance of a plugin DEX class.
 */
public final class Slide implements Choreographer.FrameCallback {
    private static final float MAX_STEP_MS = 32f;
    private static final int BLUR_STEPS = 4;

    private static Slide active;

    private final View view;
    private final float start;
    private final float end;
    private final float startAlpha;
    private final float endAlpha;
    private final long duration;
    private final boolean blur;
    private final float strongest;
    private final Runnable done;
    private final DecelerateInterpolator interpolator = new DecelerateInterpolator(1.6f);
    private Spring1D travel, opacity;
    private float startScale;

    private int waitFrames;
    private boolean started;
    private boolean cancelled;
    private long lastNanos;
    private float elapsedMs;
    private int lastStep = -1;

    private Slide(View view, float start, float end, float startAlpha, float endAlpha,
                  long duration, float blurPx, int delayFrames, Runnable done) {
        this.view = view;
        this.start = start;
        this.end = end;
        this.startAlpha = startAlpha;
        this.endAlpha = endAlpha;
        this.duration = Math.max(0L, duration);
        this.blur = blurPx > 0f && Build.VERSION.SDK_INT >= 31;
        this.strongest = blurPx;
        this.waitFrames = Math.max(0, delayFrames);
        this.done = done;
    }

    /**
     * Moves view from start to end (px, translationX) and startAlpha to endAlpha over duration ms, decelerating.
     * blurPx above 0 blurs it sideways (Android 12+), strongest at the start and gone at the end. delayFrames waits
     * that many vsyncs before starting the clock (while holding the view at start / startAlpha). done runs once when
     * the slide finishes naturally, on the UI thread; cancel() stops it without calling done.
     */
    public static void run(final View view, final float start, final float end,
                           final float startAlpha, final float endAlpha,
                           final long duration, final float blurPx, final int delayFrames,
                           final Runnable done) {
        cancel(view);
        if (view == null) {
            return;
        }
        view.setTranslationX(start);
        view.setAlpha(startAlpha);
        final Slide slide = new Slide(view, start, end, startAlpha, endAlpha, duration, blurPx, delayFrames, done);
        active = slide;
        Choreographer.getInstance().postFrameCallback(slide);
    }

    /** M3E hands off the horizontal velocity in px/s. Only the normalized travel may overshoot. */
    public static void spring(View view, float start, float end, float startAlpha, float endAlpha,
                              float speed, float blurPx, int delayFrames, Runnable done) {
        cancel(view);
        Slide slide = new Slide(view, start, end, startAlpha, endAlpha, 0L, blurPx, delayFrames, done);
        slide.travel = Spring1D.create(0f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
        slide.opacity = Spring1D.create(0f, Spring1D.DEFAULT_EFFECTS_Z, Spring1D.DEFAULT_EFFECTS_K);
        slide.startScale = view.getScaleX();
        slide.travel.setTarget(1f);
        slide.opacity.setTarget(1f);
        if (Math.abs(end - start) > 1f && Spring1D.springsOn()) {
            float limit = (float) Math.sqrt(Spring1D.DEFAULT_SPATIAL_K);
            slide.travel.velocity = Math.max(-limit, Math.min(limit, speed / (end - start)));
        }
        view.setTranslationX(start);
        view.setAlpha(startAlpha);
        active = slide;
        if (M3eMotion.reduced()) {
            slide.finish();
        } else {
            Choreographer.getInstance().postFrameCallback(slide);
        }
    }

    /** Stops the running slide (if any, and on view if non-null) without calling its done callback. */
    public static void cancel(final View view) {
        final Slide current = active;
        if (current == null || (view != null && current.view != view)) {
            return;
        }
        active = null;
        current.cancelled = true;
        Choreographer.getInstance().removeFrameCallback(current);
        if (current.blur) {
            current.view.setRenderEffect(null);
        }
    }

    /** Stops any active slide and drops the static view reference on dispose or plugin unload. */
    public static void release() {
        cancel(null);
    }

    @Override
    public void doFrame(long frameTimeNanos) {
        if (cancelled || active != this) {
            return;
        }
        if (!view.isAttachedToWindow() || (travel != null && (!view.isShown() || M3eMotion.reduced()))) {
            finish();
            return;
        }
        if (waitFrames > 0) {
            waitFrames--;
            Choreographer.getInstance().postFrameCallback(this);
            return;
        }
        float seconds = 0f;
        if (!started) {
            started = true;
            lastNanos = frameTimeNanos;
            elapsedMs = 0f;
        } else {
            float dt = (frameTimeNanos - lastNanos) * 1e-6f;
            lastNanos = frameTimeNanos;
            if (dt > MAX_STEP_MS) {
                dt = MAX_STEP_MS;
            } else if (dt < 0f) {
                dt = 0f;
            }
            elapsedMs += dt;
            seconds = dt * 0.001f;
        }
        float t, fade;
        boolean finished;
        if (travel != null) {
            travel.step(seconds);
            opacity.step(seconds);
            t = travel.value;
            fade = Math.max(0f, Math.min(1f, opacity.value));
            float scale = startScale + (1f - startScale) * t;
            view.setScaleX(scale);
            view.setScaleY(scale);
            // Switch tracks as soon as the old row is transparent. Don't wait for an invisible spring.
            finished = (1f - fade) * Math.abs(endAlpha - startAlpha) < 1f / 255f
                    && (endAlpha == 0f || (Math.abs((end - start) * (1f - t)) < 0.5f
                    && Math.abs(travel.velocity) < 0.05f));
        } else {
            float raw = duration > 0L ? Math.min(1f, elapsedMs / duration) : 1f;
            fade = t = interpolator.getInterpolation(raw);
            finished = raw >= 1f;
        }
        view.setTranslationX(start + (end - start) * t);
        view.setAlpha(startAlpha + (endAlpha - startAlpha) * fade);
        if (blur) {
            final float factor = (1f - fade) * (1f - fade);
            final int step = Math.round(factor * BLUR_STEPS);
            if (step != lastStep) {
                lastStep = step;
                final float radius = strongest * step / BLUR_STEPS;
                view.setRenderEffect(step > 0 && radius > 0.6f
                        ? RenderEffect.createBlurEffect(radius, 0.01f, Shader.TileMode.DECAL) : null);
            }
        }
        if (finished) {
            finish();
        } else {
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    private void finish() {
        if (cancelled) {
            return;
        }
        cancelled = true;
        if (active == this) {
            active = null;
        }
        view.setTranslationX(end);
        view.setAlpha(endAlpha);
        if (travel != null) {
            view.setScaleX(1f);
            view.setScaleY(1f);
        }
        if (blur) {
            view.setRenderEffect(null);
        }
        if (done != null) {
            done.run();
        }
    }
}
