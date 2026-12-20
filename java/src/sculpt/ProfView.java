// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

/**
 * The profiler's plate over the player: the last frames as bars (a late one is yellow, a hitch red, the line is the
 * time a frame has) and three lines of words. It redraws itself only while the player moves anyway (Prof.count) and
 * when Python brings new words, once a second: a meter must not be the load it shows.
 */
public final class ProfView extends View {
    private static final int LATE = 0xffffc857, HITCH = 0xffff5a4e, FAINT = 0x66ffffff;
    private static ProfView shown; // Python cannot hold it

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint text = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final float[] frames = new float[Prof.ring.length];
    private final float dp;
    private int good = 0xffffffff;
    private String first = "", second = "", third = "";
    private boolean alarm;

    private ProfView(Context context) {
        super(context);
        dp = context.getResources().getDisplayMetrics().density;
        text.setTypeface(Typeface.DEFAULT);
        setClickable(false);
        setFocusable(false);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    /** Puts the plate over the window, top px from its top; accent colors the frames that were in time. */
    public static void show(ViewGroup decor, int top, int accent) {
        if (shown == null || shown.getParent() != decor) {
            hide();
            shown = new ProfView(decor.getContext());
            float dp = shown.dp;
            FrameLayout.LayoutParams params = new FrameLayout.LayoutParams((int) (264 * dp), (int) (92 * dp), 49);
            params.topMargin = top;
            decor.addView(shown, params);
        }
        shown.good = accent;
        shown.bringToFront();
        shown.invalidate();
    }

    public static void hide() {
        if (shown != null && shown.getParent() instanceof ViewGroup) {
            ((ViewGroup) shown.getParent()).removeView(shown);
        }
        shown = null;
    }

    /** The window itself goes: it takes the plate along. Removing a view while its window is being taken apart breaks
     * that (a NullPointerException in dispatchDetachedFromWindow), and the empty window stays and eats every touch. */
    public static void forget() {
        shown = null;
    }

    /** alarm: the third line is about a hitch, in its color. */
    public static void words(String first, String second, String third, boolean alarm) {
        ProfView view = shown;
        if (view != null) {
            view.first = first;
            view.second = second;
            view.third = third;
            view.alarm = alarm;
            view.invalidate();
        }
    }

    static void poke() {
        ProfView view = shown;
        if (view != null) {
            view.postInvalidate();
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight(), side = 12 * dp;
        fill.setColor(0xd9000000);
        canvas.drawRoundRect(0, 0, w, h, 14 * dp, 14 * dp, fill);

        int at;
        synchronized (Prof.class) {
            System.arraycopy(Prof.ring, 0, frames, 0, frames.length);
            at = Prof.at;
        }
        float budget = Prof.budgetMs();
        float most = Math.max(50f, budget * 3); // the chart's top; a longer frame stands at it
        float top = 8 * dp, bottom = 36 * dp, step = (w - 2 * side) / frames.length;
        for (int i = 0; i < frames.length; i++) {
            float ms = frames[(at + i) % frames.length];
            if (ms == 0f) {
                continue;
            }
            boolean late = ms < 0, hitch = ms <= -Prof.HITCH;
            ms = hitch ? -ms - Prof.HITCH : Math.abs(ms);
            fill.setColor(hitch ? HITCH : late ? LATE : good);
            float x = side + i * step;
            canvas.drawRect(x, bottom - Math.max(dp, (bottom - top) * Math.min(1f, ms / most)), x + step * 0.72f, bottom, fill);
        }
        fill.setColor(FAINT);
        float line = bottom - (bottom - top) * budget / most;
        canvas.drawRect(side, line, w - side, line + Math.max(1f, dp * 0.5f), fill);

        line(canvas, first, 52, 13f, 0xffffffff);
        line(canvas, second, 67, 11f, 0xccffffff);
        line(canvas, third, 82, 11f, alarm ? HITCH : 0xccffffff);
    }

    private void line(Canvas canvas, String words, float y, float size, int color) {
        text.setTextSize(size * dp);
        text.setColor(color);
        CharSequence fits = TextUtils.ellipsize(words, text, getWidth() - 24 * dp, TextUtils.TruncateAt.END);
        canvas.drawText(fits, 0, fits.length(), 12 * dp, y * dp, text);
    }
}
