// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.FrameLayout;

/**
 * The light under the open tab of the bottom panel ("Свет с пола", the Succubus design): a wide warm glow in the
 * cover's color rising from the panel's bottom edge. It flows like a liquid between tabs: each of its two edges
 * chases the target, the leading one fast and the trailing one slower, so on the way the light stretches and at
 * the end it gathers again. A finger paging the tabs only moves the target; the motion is drawn here, frame by
 * frame, with no call from Python per frame.
 *
 * Static state only: Python cannot hold objects of this DEX. Python gives it a FrameLayout over the panel to live
 * in (attach), its color and the tab's width (style), and where the open tab is (go).
 */
public final class TabLight {
    private static final float LEAD_MS = 60f;  // time constant of the leading edge
    private static final float TRAIL_MS = 150f;  // of the trailing edge: the stretch on the way
    private static final float FADE_MS = 110f;
    private static final float SPREAD = 0.75f;  // the glow reaches this many tab widths out from a tab's center
    private static final float SOURCE_MS = 90f;  // the glow's source and power moving to a new tab's
    private static final float ARRIVED = 0.25f;  // tab widths from the target: a higher source may rise from here

    private static Light light;

    private TabLight() {
    }

    /** Puts the light into holder (taking it out of wherever it was). */
    public static void attach(ViewGroup holder) {
        if (holder == null) {
            return;
        }
        if (light == null || light.getContext() != holder.getContext()) {
            light = new Light(holder.getContext());
        }
        ViewParent parent = light.getParent();
        if (parent == holder) {
            light.invalidate();
            return;
        }
        if (parent instanceof ViewGroup) {
            ((ViewGroup) parent).removeView(light);
        }
        holder.addView(light, new FrameLayout.LayoutParams(-1, -1));
    }

    /** color: ARGB of the light (its alpha is ignored); slot: one tab's width, px. */
    public static void style(int color, float slot) {
        if (light != null) {
            Light view = light;
            view.slot = Math.max(1f, slot);
            Tint.to("tab light", view.color, color & 0x00ffffff, now -> {
                view.color = now;
                view.shaderKey = Float.NaN;
                view.invalidate();
            });
        }
    }

    /** y: where the glow comes from, px from the holder's top (the tab's name); 0 or less: its bottom edge. */
    public static void source(float y) {
        if (light != null && light.sourceTarget != y) {
            light.sourceTarget = y;
            light.wake();
        }
    }

    /** power: how bright the light is, 1 for a tab's; more around the main tab, whose own pill hides its middle. */
    public static void power(float power) {
        if (light != null && light.powerTarget != power) {
            light.powerTarget = power;
            light.wake();
        }
    }

    /** center: the open tab's center, px from the holder's left; jump: there at once, without the flow. */
    public static void go(float center, boolean jump) {
        Light view = light;
        if (view == null) {
            return;
        }
        view.target = center;
        if (jump || !view.placed) {
            view.left = view.right = center;
            view.placed = true;
        }
        view.wake();
    }

    /** on: the light shows; off: it fades out (the main tab, which stands out on its own, is open). */
    public static void shown(boolean on) {
        if (light != null) {
            light.alphaTarget = on ? 1f : 0f;
            light.wake();
        }
    }

    public static void release() {
        if (light != null) {
            ViewParent parent = light.getParent();
            if (parent instanceof ViewGroup) {
                ((ViewGroup) parent).removeView(light);
            }
            light = null;
        }
    }

    static final class Light extends View {
        int color = 0xf3af9b;
        float slot = 100f;
        float sourceTarget;
        float powerTarget = 1f;
        float sourceY = Float.NaN;  // where the glow comes from now, px from the top
        float power = 1f;
        float target;
        float left;
        float right;
        boolean placed;
        float alpha = 1f;
        float alphaTarget = 1f;
        float shaderKey = Float.NaN;
        private long last;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Matrix matrix = new Matrix();

        Light(Context context) {
            super(context);
            setWillNotDraw(false);
        }

        void wake() {
            last = 0;
            postInvalidateOnAnimation();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            long now = SystemClock.uptimeMillis();
            float dt = last == 0 ? 16f : Math.min(48f, now - last);
            last = now;
            float mid = (left + right) / 2f;
            float fast = 1f - (float) Math.exp(-dt / LEAD_MS);
            float slow = 1f - (float) Math.exp(-dt / TRAIL_MS);
            boolean toRight = target > mid;
            right += (target - right) * (toRight ? fast : slow);
            left += (target - left) * (toRight ? slow : fast);
            alpha += (alphaTarget - alpha) * (1f - (float) Math.exp(-dt / FADE_MS));
            // the source (the main tab's is higher, around its pill) rises only once the light has come: on the way
            // the light always flows low, under the tabs (BroNik 2026-12-13); it goes down at once
            float height = getHeight();
            float wantedY = sourceTarget > 0f ? Math.min(sourceTarget, height) : height;
            if (Float.isNaN(sourceY)) {
                sourceY = wantedY;
                power = powerTarget;
            }
            boolean coming = Math.abs(target - (left + right) / 2f) > slot * ARRIVED;
            if (!(coming && wantedY < sourceY)) {
                float k = 1f - (float) Math.exp(-dt / SOURCE_MS);
                sourceY += (wantedY - sourceY) * k;
                power += (powerTarget - power) * k;
            }
            boolean moving = Math.abs(target - left) > 0.5f || Math.abs(target - right) > 0.5f
                    || Math.abs(alphaTarget - alpha) > 0.004f || Math.abs(wantedY - sourceY) > 0.5f
                    || Math.abs(powerTarget - power) > 0.004f;
            if (!moving) {
                left = right = target;
                alpha = alphaTarget;
                sourceY = wantedY;
                power = powerTarget;
            }
            if (alpha > 0.004f && placed) {
                float reach = slot * SPREAD;
                float x0 = Math.min(left, right) - reach;
                float x1 = Math.max(left, right) + reach;
                float cx = (x0 + x1) / 2f;
                // from the tab's name, reaching up over its icon and down under the navigation bar; or from the bottom
                float cy = sourceY;
                float ry = cy < height - 0.5f ? Math.max(cy * 1.05f, height - cy) : height * 0.98f;
                float rx = (x1 - x0) / 2f;
                int a = Math.round(255 * alpha);
                float key = (a * 31f + color) * power;
                if (key != shaderKey || paint.getShader() == null) {
                    shaderKey = key;
                    paint.setShader(new RadialGradient(0f, 0f, 1f,
                            new int[]{color | (Math.min(255, Math.round(a * 0.5f * power)) << 24),
                                    color | (Math.min(255, Math.round(a * 0.12f * power)) << 24), color},
                            new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP));
                }
                // a unit circle stretched into the glow's ellipse, its center at the source
                matrix.setScale(rx, ry);
                matrix.postTranslate(cx, cy);
                paint.getShader().setLocalMatrix(matrix);
                canvas.drawRect(x0, 0f, x1, height, paint);
            }
            if (moving) {
                postInvalidateOnAnimation();
            } else {
                last = 0;
            }
        }
    }
}
