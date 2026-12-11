// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ObjectAnimator;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Map;
import java.util.WeakHashMap;

/**
 * The rows under the statistics' chart, built here: in Python one took 10 to 15 ms, a frame of the strip moving
 * above it, and a swipe across a day brings forty. Python says what a row shows and where; the colors are the
 * screen's, kept here per list, and every row takes them again when the cover changes (recolor).
 *
 * Each piece carries its role as its tag (an Integer), so recolor finds it without Python holding it.
 */
public final class StatsRows {
    private static final int TEXT = 1, MUTED = 2, ON_TONAL = 3, ACCENT = 4, COVER = 5, PILL = 6, ICON = 7, CHOSEN = 8;

    private static final class Palette {
        int text, muted, onTonal, tonal, accent, ripple;
        float coverRadius, pillRadius, chosenRadius;
        Typeface bold;
        Drawable icon;
    }

    private static final Map<View, Palette> palettes = new WeakHashMap<>();

    private StatsRows() {
    }

    /** The colors and shapes of the list's rows; given again when the cover changes, before recolor. */
    public static void palette(ViewGroup list, int text, int muted, int onTonal, int tonal, int accent,
                               float coverRadius, float pillRadius, float chosenRadius, Typeface bold, Drawable icon) {
        Palette p = palettes.get(list);
        if (p == null) {
            p = new Palette();
            palettes.put(list, p);
        }
        p.text = text;
        p.muted = muted;
        p.onTonal = onTonal;
        p.tonal = tonal;
        p.accent = accent;
        p.ripple = (text & 0x00ffffff) | (24 << 24);
        p.coverRadius = coverRadius;
        p.pillRadius = pillRadius;
        p.chosenRadius = chosenRadius;
        p.bold = bold;
        p.icon = icon;
    }

    /** Every row of the list in the colors last given. */
    public static void recolor(ViewGroup list) {
        Palette p = palettes.get(list);
        if (p == null) {
            return;
        }
        for (int i = 0; i < list.getChildCount(); i++) {
            paint(list.getChildAt(i), p);
        }
    }

    private static void paint(View view, Palette p) {
        Object tag = view.getTag();
        if (tag instanceof Integer) {
            int role = (Integer) tag;
            if (view instanceof TextView) {
                ((TextView) view).setTextColor(color(role, p));
            }
            if (role == COVER || role == ICON) {
                view.setBackground(plate(p.tonal, p.coverRadius));
            }
            if (role == ICON) {
                ((ImageView) view).setColorFilter(new PorterDuffColorFilter(p.onTonal, PorterDuff.Mode.SRC_IN));
            }
            if (role == PILL) {
                view.setBackground(plate(p.tonal, p.pillRadius));
            }
            if (role == CHOSEN) {
                view.setBackground(plate(p.tonal, p.chosenRadius));
            }
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                paint(group.getChildAt(i), p);
            }
        }
    }

    private static int color(int role, Palette p) {
        switch (role) {
            case MUTED:
                return p.muted;
            case ON_TONAL:
            case PILL:
                return p.onTonal;
            case ACCENT:
                return p.accent;
            default:
                return p.text;
        }
    }

    private static GradientDrawable plate(int color, float radius) {
        GradientDrawable plate = new GradientDrawable();
        plate.setColor(color);
        plate.setCornerRadius(radius);
        return plate;
    }

    private static int dp(Context context, float value) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, context.getResources().getDisplayMetrics()));
    }

    private static TextView label(Context context, Palette p, float size, int role, boolean bold, CharSequence text) {
        TextView view = new TextView(context);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        view.setSingleLine(true);
        view.setEllipsize(TextUtils.TruncateAt.END);
        if (bold && p.bold != null) {
            view.setTypeface(p.bold);
        }
        view.setTag(role);
        view.setTextColor(color(role, p));
        view.setText(text);
        return view;
    }

    private static void put(ViewGroup list, int index, View view, ViewGroup.LayoutParams params) {
        if (index < 0 || index > list.getChildCount()) {
            index = list.getChildCount();
        }
        if (params == null) {
            list.addView(view, index);
        } else {
            list.addView(view, index, params);
        }
    }

    /** A heading over a part of the list. */
    public static TextView section(ViewGroup list, int index, String text) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        TextView view = label(context, p, 17, TEXT, true, text);
        view.setPadding(0, dp(context, 22), 0, dp(context, 6));
        put(list, index, view, null);
        return view;
    }

    /** A line of text in the list's own words: the summary (TEXT, may wrap) or "show all" (ACCENT, bold). */
    public static TextView note(ViewGroup list, int index, String text, boolean accent) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        TextView view = label(context, p, 14, accent ? ACCENT : TEXT, accent, text);
        if (accent) {
            view.setPadding(0, dp(context, 10), 0, dp(context, 4));
        } else {
            view.setSingleLine(false);
            view.setEllipsize(null);
            view.setPadding(0, dp(context, 10), 0, 0);
        }
        put(list, index, view, null);
        return view;
    }

    /** A name and its time (the authors). */
    public static LinearLayout line(ViewGroup list, int index, String name, String amount) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.addView(label(context, p, 15, TEXT, false, name), new LinearLayout.LayoutParams(0, -2, 1f));
        row.addView(label(context, p, 14, MUTED, false, amount));
        put(list, index, row, new LinearLayout.LayoutParams(-1, dp(context, 48)));
        return row;
    }

    /**
     * A song: when (small rows of what played, else null), its cover's place, its names, a pill (or null) and its time.
     * chosen: on the tonal plate (the song picked on the chart); pressable: a press shows.
     */
    public static LinearLayout song(ViewGroup list, int index, String when, String title, String artist, String pill,
                                    String amount, boolean small, boolean chosen, boolean pressable) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(context, 4), 0, dp(context, 4), 0);
        if (chosen) {
            row.setTag(CHOSEN);
            row.setBackground(plate(p.tonal, p.chosenRadius));
        }
        if (pressable) {
            GradientDrawable mask = plate(0xffffffff, p.chosenRadius);
            row.setForeground(new RippleDrawable(ColorStateList.valueOf(p.ripple), null, mask));
        }
        if (when != null) {
            row.addView(label(context, p, 13, MUTED, false, when), new LinearLayout.LayoutParams(dp(context, 46), -2));
        }
        ImageView cover = new ImageView(context);
        cover.setTag(ICON);
        cover.setClipToOutline(true);
        cover.setBackground(plate(p.tonal, p.coverRadius));
        if (p.icon != null) {
            Drawable.ConstantState state = p.icon.getConstantState();
            cover.setImageDrawable(state != null ? state.newDrawable().mutate() : p.icon);
        }
        cover.setScaleType(ImageView.ScaleType.CENTER);
        cover.setColorFilter(new PorterDuffColorFilter(p.onTonal, PorterDuff.Mode.SRC_IN));
        int side = dp(context, small ? 38 : 44);
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(side, side);
        at.setMarginEnd(dp(context, 12));
        row.addView(cover, at);
        LinearLayout texts = new LinearLayout(context);
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.addView(label(context, p, 15, TEXT, false, title));
        if (artist != null && !artist.isEmpty()) {
            texts.addView(label(context, p, 13, MUTED, false, artist));
        }
        row.addView(texts, new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout column = new LinearLayout(context);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setGravity(Gravity.END);
        if (pill != null) {
            TextView tag = label(context, p, 12, PILL, true, pill);
            tag.setPadding(dp(context, 10), dp(context, 2), dp(context, 10), dp(context, 2));
            tag.setBackground(plate(p.tonal, p.pillRadius));
            column.addView(tag);
        }
        TextView time = label(context, p, 12, MUTED, false, amount);
        time.setPadding(0, dp(context, 2), dp(context, 2), 0);
        column.addView(time);
        LinearLayout.LayoutParams end = new LinearLayout.LayoutParams(-2, -2);
        end.setMarginStart(dp(context, 8));
        row.addView(column, end);
        put(list, index, row, new LinearLayout.LayoutParams(-1, dp(context, small ? 52 : 60)));
        return row;
    }

    /** A song row's time, or an author line's. */
    public static void amount(ViewGroup row, String text) {
        View last = row.getChildAt(row.getChildCount() - 1);
        if (last instanceof ViewGroup) {
            ViewGroup column = (ViewGroup) last;
            last = column.getChildAt(column.getChildCount() - 1);
        }
        if (last instanceof TextView) {
            ((TextView) last).setText(text);
        }
    }

    /** The cover of a song row, once read: in place of the note, faded in. */
    public static void cover(ViewGroup row, Bitmap bitmap) {
        for (int i = 0; i < row.getChildCount(); i++) {
            View child = row.getChildAt(i);
            if (child instanceof ImageView && Integer.valueOf(ICON).equals(child.getTag())) {
                ImageView cover = (ImageView) child;
                cover.setTag(COVER);
                cover.clearColorFilter();
                // the scale type first: ImageView works out its matrix when the picture is set, and setScaleType
                // alone does not do it again while the view keeps its size. Set after the picture, the note's
                // CENTER stayed and a 640 px cover showed only its middle (BroNik 2026-12-11: "zoomed in")
                cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
                cover.setImageBitmap(bitmap);
                cover.setAlpha(0f);
                ObjectAnimator.ofFloat(cover, View.ALPHA, 0f, 1f).setDuration(200).start();
                return;
            }
        }
    }
}
