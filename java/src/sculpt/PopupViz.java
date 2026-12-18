// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;

/**
 * The popup's visualizer: quiet bars in the cover's color standing on the card's bottom edge, behind everything else
 * on it. They hear the same band levels as the mini player's (MiniViz.bands), in one layer: the card lives over other
 * apps and must stay cheap. The popup draws it and decides when there is a next frame.
 */
final class PopupViz {
    private static final float SLOT = 7f;  // dp a bar and the gap after it
    private static final float MOST = 64f;  // dp, the tallest

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float dp;
    private float[] peaks = new float[0];
    private float[] levels = new float[0];
    private float[] values = new float[0];
    private float[] lines = new float[0];

    PopupViz(float dp) {
        this.dp = dp;
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
    }

    /** Draws the bars over the card's bottom edge; true while they still move. */
    boolean draw(Canvas canvas, float width, float height, int color, boolean playing, float dt) {
        int count = Math.max(8, Math.min(64, Math.round(width / (SLOT * dp))));
        if (values.length != count) {
            values = new float[count];
            lines = new float[count * 4];
        }
        float[] raw = playing ? MiniViz.bands() : null;
        hear(raw);
        float slot = width / count;
        float thick = slot * 0.58f;
        float tallest = Math.min(height * 0.5f, MOST * dp);
        float rise = Math.min(1f, dt * 24f);
        float fall = Math.min(1f, dt * 9f);
        float scale = levels.length > 1 ? (levels.length - 1) / (float) (count - 1) : 0f;
        boolean moving = false;
        int n = 0;
        for (int i = 0; i < count; i++) {
            float target = 0f;
            if (raw != null && levels.length > 1) {
                float at = i * scale;
                int low = Math.min(levels.length - 2, (int) at);
                target = levels[low] + (levels[low + 1] - levels[low]) * (at - low);
            }
            values[i] += (target - values[i]) * (target > values[i] ? rise : fall);
            if (values[i] < 0.01f) {
                continue;
            }
            moving = true;
            float x = (i + 0.5f) * slot;
            lines[n++] = x;
            lines[n++] = height + thick;  // the round foot is under the edge
            lines[n++] = x;
            lines[n++] = height - values[i] * tallest + thick / 2f;
        }
        if (n > 0) {
            paint.setStrokeWidth(thick);
            paint.setColor(color);
            canvas.drawLines(lines, 0, n, paint);
        }
        return moving || raw != null;
    }

    /** Each band against its own slowly falling peak, the top part spread over the height (as MiniViz does). */
    private void hear(float[] raw) {
        if (raw == null) {
            return;
        }
        if (levels.length != raw.length) {
            levels = new float[raw.length];
            peaks = new float[raw.length];
        }
        for (int i = 0; i < raw.length; i++) {
            float peak = Math.max(raw[i], Math.max(peaks[i] * 0.997f, 0.05f));
            peaks[i] = peak;
            float ratio = Math.max(0f, (raw[i] / peak - 0.55f) / 0.45f);
            levels[i] = ratio * ratio;
        }
    }
}
