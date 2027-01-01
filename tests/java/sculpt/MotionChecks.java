package sculpt;

import android.animation.ValueAnimator;
import android.graphics.RectF;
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

    private static void transport() {
        RectF left = new RectF(0, 0, 0, 0), middle = new RectF(0, 0, 0, 0), right = new RectF(0, 0, 0, 0);
        float[] factors = {0.72f, 0.86f, 1f, 1.14f, 1.28f};
        for (float d : new float[]{0.75f, 1f, 1.5f, 2.6f, 2.625f, 2.75f, 3.5f}) {
            for (float w : new float[]{0f, 80f, 143f, 144f, 150f, 159.5f, 160f, 220f, 280f, 342f, 412f}) {
                float width = w * d, eps = 0.001f * d;
                for (float pf : factors) {
                    for (float sf : factors) {
                        TransportLayout.place(middle, left, right, width, 72f * d, d, pf, sf);
                        float a = left.right - left.left, b = middle.right - middle.left;
                        float c = right.right - right.left, gap = middle.left - left.right;
                        check(Math.abs(a - c) < eps && Math.abs(left.left + right.right - width) < eps, "symmetry");
                        check(Math.abs(right.right - left.left - Math.min(342f, w) * d) < eps, "stable edges");
                        check(Math.abs(gap - (right.left - middle.right)) < eps && gap >= -eps, "no overlap");
                        check(w < 160f || Math.abs(gap - 8f * d) < eps, "full gaps");
                        check(Math.min(a, Math.min(b, c)) >= Math.min(48f, w / 3f) * d - eps, "touch width");
                        check(Math.abs(middle.height() - 68f * d) < eps && Math.abs(left.height() - 64f * d) < eps,
                                "transport heights");
                    }
                }
            }
        }
        TransportLayout.place(middle, left, right, 144, 72, 1, 1, 1);
        check(TransportLayout.hit(middle, left, right, null, 47, 36, 1) == left, "left inner edge");
        check(TransportLayout.hit(middle, left, right, null, 97, 36, 1) == right, "right inner edge");
        check(TransportLayout.hit(middle, left, right, null, 49, 36, 1) == middle, "play inner edge");
        check(TransportLayout.hit(middle, left, right, left, 52, 36, 1) == left, "hold through small drift");
        check(TransportLayout.hit(middle, left, right, left, 72, 36, 1) == null, "cancel without retargeting");
        check(TransportLayout.hit(middle, left, right, null, 72, -10, 1) == null, "outside");
        for (float[] state : new float[][]{{104, 118}, {97, 132}, {111, 104}}) {
            TransportLayout.place(middle, left, right, 342, 72, 1, state[1] / 118f, state[0] / 104f);
            check(Math.abs(left.right - state[0]) < 0.001f && Math.abs(middle.right - middle.left - state[1]) < 0.001f,
                    "prototype press widths");
        }
    }

    private static void seek(float dt) {
        WaveMotion m = new WaveMotion();
        for (float d : new float[]{0.75f, 1f, 2.625f, 3.5f}) {
            for (float half : new float[]{2f * d, 2.25f * d, 2.5f * d}) {
                float a = 2f * d, b = 318f * d;
                check(WaveMotion.center(a, a, b, half, d) >= half, "left edge");
                check(WaveMotion.center(b, a, b, half, d) + half <= 320f * d, "right edge");
                check(WaveMotion.center(80f, a, b, half, d) == 80f, "middle");
            }
        }
        check(m.drag(true, dt) && m.amount() > 0f, "seek press");
        check(m.wave(false, dt) && m.amplitude.value < 3.5f, "pause");
        for (int i = 0; i < 240; i++) {
            if (!(m.wave(true, dt) | m.drag(false, dt))) break;
        }
        check(m.amplitude.value == 3.5f && m.amount() == 0f, "resume and release");
        ValueAnimator.enabled = false;
        check(!m.drag(true, dt) && m.amount() == 1f, "instant drag");
        check(!m.wave(false, dt) && m.amplitude.value == 0f, "instant pause");
        ValueAnimator.enabled = true;
    }

    static void run() {
        transport();
        for (int hz : new int[]{60, 90, 120, 144}) {
            step = 1_000_000_000L / hz;
            seek(1f / hz);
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
