package sculpt;

import android.animation.ValueAnimator;
import android.view.Choreographer;
import android.view.View;

/** Real Java frame callbacks, with a clock we can interrupt at any refresh rate. */
final class MotionChecks {
    private static final Choreographer frames = Choreographer.getInstance();
    private static long now, step;

    private static void check(boolean ok, String what) {
        if (!ok) {
            throw new IllegalStateException(what + " at " + step + " ns/frame");
        }
    }

    private static void tick() {
        check(frames.pending() == 1, "one callback");
        frames.frame(now += step);
    }

    private static void settle() {
        for (int i = 0; i < 240 && frames.pending() > 0; i++) {
            tick();
        }
        check(frames.pending() == 0, "idle");
    }

    static void run() {
        for (int hz : new int[]{60, 90, 120, 144}) {
            step = 1_000_000_000L / hz;
            View view = new View();
            int[] calls = {0};
            Runnable finished = () -> calls[0]++;
            M3eMotion.move(view, 132f, 0.96f, 0f, false, finished);
            tick();
            tick();
            float before = view.ty;
            check(before > 0 && before < 132 && view.alpha < 1f, "hide started");
            M3eMotion.move(view, 0f, 1f, 1f, false, finished);
            check(view.ty == before, "reversal did not reset position");
            tick();
            check(view.ty > before, "reversal kept velocity");
            settle();
            check(calls[0] == 1 && view.alpha == 1f && view.ty == 0f && view.sx == 1f, "last show wins");

            M3eMotion.SwitchPaint paint = (position, color) -> {
                view.tx = position;
                view.alpha = color;
            };
            M3eMotion.toggle(view, false, false, paint);
            M3eMotion.toggle(view, true, true, paint);
            float peak = 0f;
            for (int i = 0; i < hz && frames.pending() > 0 && peak <= 1f; i++) {
                float old = view.alpha;
                tick();
                peak = Math.max(peak, view.tx);
                check(view.alpha >= old && view.alpha <= 1f, "switch color overshot");
            }
            check(peak > 1f, "switch lost its spatial spring");
            M3eMotion.toggle(view, false, true, paint);
            tick();
            M3eMotion.toggle(view, true, true, paint);
            settle();
            check(view.selected && view.tx == 1f && view.alpha == 1f, "switch settled");
            M3eMotion.move(view, -650.4f, 1f, 1f, false, finished);
            settle();
            check(view.ty == -650.4f && calls[0] == 2, "large offset");
            M3eMotion.move(view, 0f, 1f, 0f, false, finished);
            M3eMotion.cancel(view);
            check(frames.pending() == 0 && calls[0] == 2, "cancelled completion");
            M3eMotion.move(view, 0f, 1f, 0f, false, null);
            view.attached = false;
            tick();
            check(frames.pending() == 0 && view.alpha == 0f, "detached");
            view.attached = true;

            M3eMotion.fade(view, 1f);
            tick();
            view.ty = 88f;
            view.sx = 0.84f;
            tick();
            check(view.alpha > 0f && view.alpha < 1f && view.ty == 88f && view.sx == 0.84f, "fold owns geometry");
            M3eMotion.fade(view, 0f);
            tick();
            view.alpha = 1f;
            tick();
            check(frames.pending() == 0 && view.alpha == 1f, "direct alpha took over");
            M3eMotion.fade(view, 1f);
            check(frames.pending() == 0, "no redundant fade");
            M3eMotion.fade(view, 0f);
            view.shown = false;
            tick();
            check(frames.pending() == 0 && view.alpha == 0f, "hidden during fade");
            view.shown = true;
            Spring1D.setConfig(false, true, false);
            M3eMotion.move(view, 0f, 1f, 1f, true, null);
            for (int i = 0; i < hz && frames.pending() > 0; i++) {
                tick();
                check(view.ty >= 0f && view.sx <= 1f && view.alpha <= 1f, "springs disabled");
            }
            check(frames.pending() == 0 && view.ty == 0f && view.alpha == 1f, "flat settled");
            Spring1D.setConfig(true, true, false);

            Slide.spring(view, -180f, -500f, 0.8f, 0f, -4000f, 12f, 0, finished);
            tick();
            tick();
            check(view.tx < -180f && view.effect != null, "swipe in flight");
            Slide.cancel(view);
            check(view.effect == null && frames.pending() == 0 && calls[0] == 2, "swipe cancelled");
            Slide.spring(view, 0f, 500f, 1f, 0f, 1500f, 12f, 0,
                    () -> Slide.spring(view, -300f, 0f, 0f, 1f, 0f, 0f, 2, finished));
            settle();
            check(view.tx == 0f && view.alpha == 1f && view.effect == null && calls[0] == 3, "new song");
            Slide.run(view, 0f, 200f, 1f, 0f, 130L, 0f, 0, finished);
            settle();
            check(view.tx == 200f && calls[0] == 4, "other designs");
            ValueAnimator.enabled = false;
            M3eMotion.fade(view, 0f);
            check(frames.pending() == 0 && view.alpha == 0f, "system fade off");
            M3eMotion.move(view, 90f, 1f, 1f, false, finished);
            check(frames.pending() == 0 && view.ty == 90f && calls[0] == 5, "system motion off");
            ValueAnimator.enabled = true;
            Spring1D.setConfig(true, true, true);
            Slide.spring(view, 200f, 0f, 0f, 1f, 100f, 0f, 2, finished);
            check(frames.pending() == 0 && view.tx == 0f && calls[0] == 6, "reduced motion");
            Spring1D.setConfig(true, true, false);
        }
    }
}
