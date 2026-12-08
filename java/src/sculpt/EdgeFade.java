// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.RenderEffect;
import android.graphics.RuntimeShader;
import android.os.Build;
import android.view.View;
import android.view.ViewGroup;

/**
 * Soft top and bottom edges for a view (the lyrics in the Succubus design): its content fades out over the given
 * lengths instead of ending at a hard cut. One RenderEffect on the view, set again only when its height changes,
 * so the client's lines and LyricFy's pane over them both fade, with nothing called per frame. Android 13+;
 * older phones keep the hard edge.
 */
public final class EdgeFade {
    private static final String SHADER =
            "uniform shader content;\n"
            + "uniform float h;\n"
            + "uniform float top;\n"
            + "uniform float bottom;\n"
            + "half4 main(float2 p) {\n"
            + "  float a = smoothstep(0.0, top, p.y) * (1.0 - smoothstep(h - bottom, h, p.y));\n"
            + "  return content.eval(p) * a;\n"
            + "}\n";
    private static final int TAG = 0x5c0f_ade0;

    private EdgeFade() {
    }

    /** Fades view's content out over top px at the top and bottom px at the bottom; 0 and 0 take the fade off. */
    public static void apply(View view, float top, float bottom) {
        if (view == null || Build.VERSION.SDK_INT < 33) {
            return;
        }
        final Object old = view.getTag(TAG);
        if (old instanceof View.OnLayoutChangeListener) {
            view.removeOnLayoutChangeListener((View.OnLayoutChangeListener) old);
            view.setTag(TAG, null);
        }
        if (top <= 0f && bottom <= 0f) {
            view.setRenderEffect(null);
            return;
        }
        final RuntimeShader shader = new RuntimeShader(SHADER);
        final float[] height = {-1f};
        final View.OnLayoutChangeListener listener = (v, l, t, r, b, ol, ot, or, ob) -> set(v, shader, height, top, bottom);
        view.addOnLayoutChangeListener(listener);
        view.setTag(TAG, listener);
        set(view, shader, height, top, bottom);
    }

    private static void set(View view, RuntimeShader shader, float[] height, float top, float bottom) {
        final float h = view.getHeight();
        if (h <= 0f || h == height[0]) {
            return;
        }
        height[0] = h;
        shader.setFloatUniform("h", h);
        shader.setFloatUniform("top", Math.max(1f, Math.min(top, h / 2f)));
        shader.setFloatUniform("bottom", Math.max(1f, Math.min(bottom, h / 2f)));
        view.setRenderEffect(RenderEffect.createRuntimeShaderEffect(shader, "content"));
    }

    public static void clear(View view) {
        apply(view, 0f, 0f);
    }

    private static final int LINES_TAG = 0x5c0f_ade1;  // on the host: its layout listener
    private static final int PAD_TAG = 0x5c0f_ade2;  // on a layer of lines: its own padding, {top, bottom}

    /**
     * The lyrics' soft ends on their lines only: every child of host as large as host (the client's scrolling
     * lines, LyricFy's pane over them, added later) fades out over top and bottom px, and gets as much more
     * padding, with its drawing not clipped to it, so a line at rest sits clear of the fade and only lines on
     * their way out go through it. The small children (the buttons over the lines) stay sharp. 0 and 0: undone.
     */
    public static void lines(final ViewGroup host, final float top, final float bottom) {
        if (host == null || Build.VERSION.SDK_INT < 33) {
            return;
        }
        apply(host, 0f, 0f);  // the whole-view fade of 0.72.3, faded the buttons too
        final Object old = host.getTag(LINES_TAG);
        if (old instanceof View.OnLayoutChangeListener) {
            host.removeOnLayoutChangeListener((View.OnLayoutChangeListener) old);
            host.setTag(LINES_TAG, null);
        }
        final boolean on = top > 0f || bottom > 0f;
        if (on) {
            final View.OnLayoutChangeListener listener = (v, l, t, r, b, ol, ot, or, ob) -> dress(host, top, bottom);
            host.addOnLayoutChangeListener(listener);
            host.setTag(LINES_TAG, listener);
        }
        dress(host, top, bottom);
    }

    private static void dress(ViewGroup host, float top, float bottom) {
        final boolean on = top > 0f || bottom > 0f;
        final int w = host.getWidth();
        final int h = host.getHeight();
        for (int i = 0; i < host.getChildCount(); i++) {
            final View child = host.getChildAt(i);
            final boolean lines = on && w > 0 && child.getWidth() >= w * 0.9f && child.getHeight() >= h * 0.8f;
            final Object padded = child.getTag(PAD_TAG);
            if (lines && padded == null) {
                child.setTag(PAD_TAG, new int[]{child.getPaddingTop(), child.getPaddingBottom()});
                child.setPadding(child.getPaddingLeft(), child.getPaddingTop() + Math.round(top), child.getPaddingRight(),
                        child.getPaddingBottom() + Math.round(bottom));
                if (child instanceof ViewGroup) {
                    ((ViewGroup) child).setClipToPadding(false);
                }
                apply(child, top, bottom);
            } else if (!lines && padded instanceof int[]) {
                final int[] own = (int[]) padded;
                child.setTag(PAD_TAG, null);
                child.setPadding(child.getPaddingLeft(), own[0], child.getPaddingRight(), own[1]);
                apply(child, 0f, 0f);
            }
        }
    }
}
