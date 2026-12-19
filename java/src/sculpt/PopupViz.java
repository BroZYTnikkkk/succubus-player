// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;

/**
 * The popup's visualizer: bars, a wave or a line in the cover's color over the card's bottom edge, behind everything
 * else on it. It hears the same band levels as the mini player's (MiniViz.bands), in one layer: the card lives over
 * other apps and must stay cheap. The popup draws it and decides when there is a next frame. Its look is the popup's
 * options "vis_..." (popup.py).
 */
final class PopupViz {
    private static final float MOST = 0.6f;
    private static final int BARS = 0;
    private static final int WAVE = 1;
    private static final int LINE = 2;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final float dp;
    private float[] peaks = new float[0];
    private float[] levels = new float[0];
    private float[] values = new float[0];
    private float[] lines = new float[0];

    PopupViz(float dp) {
        this.dp = dp;
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
    }

    /** Draws it over the card's bottom edge; true while it still moves. */
    boolean draw(Canvas canvas, float width, float height, int color, boolean playing, float dt) {
        int shape = Popup.opt("vis_shape", BARS);
        boolean even = Popup.opt("vis_even", 0) != 0;  // the low notes in the middle, the same to both sides
        float slot = Popup.between(Popup.opt("vis_step", 7), 3, 24) * dp * (shape == BARS ? 1f : 2f);
        int count = Math.max(8, Math.min(96, Math.round(width / slot)));
        if (values.length != count) {
            values = new float[count];
            lines = new float[count * 4];
        }
        float[] raw = playing ? MiniViz.bands() : null;
        hear(raw);
        float rise = Math.min(1f, dt * 24f);
        float fall = Math.min(1f, dt * 9f);
        boolean moving = false;
        for (int i = 0; i < count; i++) {
            float target = 0f;
            if (raw != null && levels.length > 1) {
                float part = i / (float) (count - 1);
                float at = (even ? Math.abs(part - 0.5f) * 2f : part) * (levels.length - 1);
                int low = Math.min(levels.length - 2, (int) at);
                target = levels[low] + (levels[low + 1] - levels[low]) * (at - low);
            }
            values[i] += (target - values[i]) * (target > values[i] ? rise : fall);
            if (values[i] < 0.01f) {
                values[i] = 0f;
            } else {
                moving = true;
            }
        }
        if (moving) {
            // the same height whatever the card's, but never more than this part of a low one
            float tallest = Math.min(Popup.opt("vis_high", 48) * dp, height * MOST);
            paint.setColor(color);
            if (shape == BARS) {
                bars(canvas, width / count, height, tallest);
            } else {
                wave(canvas, width, height, tallest, shape == LINE);
            }
        }
        return moving || raw != null;
    }

    private void bars(Canvas canvas, float slot, float height, float tallest) {
        float thick = slot * 0.58f;
        int n = 0;
        for (int i = 0; i < values.length; i++) {
            if (values[i] == 0f) {
                continue;
            }
            float x = (i + 0.5f) * slot;
            lines[n++] = x;
            lines[n++] = height + thick;  // the round foot is under the edge
            lines[n++] = x;
            lines[n++] = height - values[i] * tallest + thick / 2f;
        }
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(thick);
        canvas.drawLines(lines, 0, n, paint);
    }

    /** One smooth curve through the tops: a hill filled down to the edge, or its outline alone. */
    private void wave(Canvas canvas, float width, float height, float tallest, boolean line) {
        float step = width / (values.length - 1);
        float lift = line ? 3f * dp : 0f;
        float x = 0f;
        float y = height - lift - values[0] * tallest * 0.9f;
        path.rewind();
        path.moveTo(0f, y);
        for (int i = 1; i < values.length; i++) {
            float toX = i * step;
            float toY = height - lift - values[i] * tallest * 0.9f;
            path.cubicTo(x + step / 2f, y, toX - step / 2f, toY, toX, toY);
            x = toX;
            y = toY;
        }
        if (line) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(2.5f * dp);
        } else {
            path.lineTo(width, height);
            path.lineTo(0f, height);
            path.close();
            paint.setStyle(Paint.Style.FILL);
        }
        canvas.drawPath(path, paint);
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
