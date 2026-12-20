// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ObjectAnimator;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.util.LruCache;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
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
    private static final int TILE = 9, CHIP = 10;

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
            if (role == CHOSEN || role == TILE) {
                view.setBackground(plate(p.tonal, p.chosenRadius));
            }
            if (role == CHIP) {
                view.setBackground(plate(p.tonal, p.pillRadius));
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

    /** A cover's place has its size from the start: another picture in it does not lay the whole list out again. */
    private static final class Cover extends ImageView {
        private boolean filling;

        Cover(Context context) {
            super(context);
        }

        void fill(Bitmap bitmap) {
            filling = true;
            setImageBitmap(bitmap);
            filling = false;
        }

        @Override
        public void requestLayout() {
            if (!filling) {
                super.requestLayout();
            }
        }
    }

    private static final LruCache<String, Bitmap> COVERS = new LruCache<String, Bitmap>(6 * 1024 * 1024) {
        @Override
        protected int sizeOf(String key, Bitmap value) {
            return value.getByteCount();
        }
    };

    /** A cover's file read at a row's size (a 640 px one for 44 dp took sixteen times the memory). Any thread. */
    public static Bitmap read(Context context, String key, String file) {
        Bitmap kept = COVERS.get(key);
        if (kept != null) {
            return kept;
        }
        int side = dp(context, 44);
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(file, options);
        int shorter = Math.min(options.outWidth, options.outHeight);
        options.inJustDecodeBounds = false;
        options.inSampleSize = 1;
        while (shorter / (options.inSampleSize * 2) >= side) {
            options.inSampleSize *= 2;
        }
        Bitmap bitmap = BitmapFactory.decodeFile(file, options);
        if (bitmap != null) {
            bitmap.prepareToDraw();
            COVERS.put(key, bitmap);
        }
        return bitmap;
    }

    /** A cover read before: in its row at once. False when it has to be read. */
    public static boolean kept(ViewGroup row, String key) {
        Bitmap bitmap = COVERS.get(key);
        if (bitmap == null) {
            return false;
        }
        fill(row, bitmap, false);
        return true;
    }

    /** A new row comes up into its place, each a little after the one before. */
    public static void arrive(View row, int order) {
        row.forceHasOverlappingRendering(false);  // its parts do not overlap: fading it needs no buffer
        row.setAlpha(0f);
        row.setTranslationY(dp(row.getContext(), 10));
        row.animate().alpha(1f).translationY(0f).setStartDelay(order * 18L).setDuration(200)
                .setInterpolator(new DecelerateInterpolator(1.5f)).start();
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
        ImageView cover = new Cover(context);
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

    /**
     * The three numbers over the list (BroNik 2026-12-15, variant A): the plays, big and in the accent, then the
     * songs and the time, each on its own plate. Values and their words in pairs.
     */
    public static LinearLayout tiles(ViewGroup list, int index, String plays, String playsWord, String songs,
                                     String songsWord, String time, String timeWord) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(context, 12), 0, dp(context, 2));
        String[] values = {plays, songs, time};
        String[] words = {playsWord, songsWord, timeWord};
        for (int i = 0; i < 3; i++) {
            LinearLayout tile = new LinearLayout(context);
            tile.setOrientation(LinearLayout.VERTICAL);
            tile.setTag(TILE);
            tile.setBackground(plate(p.tonal, p.chosenRadius));
            tile.setPadding(dp(context, 12), dp(context, 10), dp(context, 8), dp(context, 10));
            // the words on the plate in its own color: the accent on the accent's plate could hardly be read
            tile.addView(label(context, p, i == 0 ? 26 : 19, ON_TONAL, true, values[i]));
            TextView word = label(context, p, 12, ON_TONAL, false, words[i]);
            word.setAlpha(0.72f);
            tile.addView(word);
            LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(0, -1, i == 0 ? 1.3f : 1f);
            if (i > 0) {
                at.setMarginStart(dp(context, 6));
            }
            row.addView(tile, at);
        }
        put(list, index, row, new LinearLayout.LayoutParams(-1, -2));
        return row;
    }

    /** New numbers for the tiles. */
    public static void setTiles(ViewGroup row, String plays, String playsWord, String songs, String songsWord,
                                String time, String timeWord) {
        String[] texts = {plays, playsWord, songs, songsWord, time, timeWord};
        for (int i = 0; i < 3 && i < row.getChildCount(); i++) {
            ViewGroup tile = (ViewGroup) row.getChildAt(i);
            ((TextView) tile.getChildAt(0)).setText(texts[i * 2]);
            ((TextView) tile.getChildAt(1)).setText(texts[i * 2 + 1]);
        }
    }

    /**
     * A song of the most heard: cover, title, "author · time" under it, and how many times it was heard to the end
     * on the right, big in the accent with its word under it (count null: not once yet, nothing there).
     */
    public static LinearLayout ranked(ViewGroup list, int index, String title, String line, String count, String word) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(context, 4), 0, dp(context, 4), 0);
        GradientDrawable mask = plate(0xffffffff, p.chosenRadius);
        row.setForeground(new RippleDrawable(ColorStateList.valueOf(p.ripple), null, mask));  // a tap opens its card
        ImageView cover = new Cover(context);
        cover.setTag(ICON);
        cover.setClipToOutline(true);
        cover.setBackground(plate(p.tonal, p.coverRadius));
        if (p.icon != null) {
            Drawable.ConstantState state = p.icon.getConstantState();
            cover.setImageDrawable(state != null ? state.newDrawable().mutate() : p.icon);
        }
        cover.setScaleType(ImageView.ScaleType.CENTER);
        cover.setColorFilter(new PorterDuffColorFilter(p.onTonal, PorterDuff.Mode.SRC_IN));
        int side = dp(context, 44);
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(side, side);
        at.setMarginEnd(dp(context, 12));
        row.addView(cover, at);
        LinearLayout texts = new LinearLayout(context);
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.addView(label(context, p, 15, TEXT, false, title));
        texts.addView(label(context, p, 13, MUTED, false, line));
        row.addView(texts, new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout column = new LinearLayout(context);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setGravity(Gravity.CENTER_HORIZONTAL);
        column.setMinimumWidth(dp(context, 40));
        if (count != null) {
            TextView big = label(context, p, 20, ACCENT, true, count);
            big.setGravity(Gravity.CENTER_HORIZONTAL);
            column.addView(big);
            TextView small = label(context, p, 12, MUTED, false, word);
            small.setGravity(Gravity.CENTER_HORIZONTAL);
            column.addView(small);
        }
        LinearLayout.LayoutParams end = new LinearLayout.LayoutParams(-2, -2);
        end.setMarginStart(dp(context, 8));
        row.addView(column, end);
        put(list, index, row, new LinearLayout.LayoutParams(-1, dp(context, 60)));
        return row;
    }

    /** A ranked song's "author · time" line. */
    public static void setLine(ViewGroup row, String line) {
        ViewGroup texts = (ViewGroup) row.getChildAt(1);
        say(texts.getChildAt(texts.getChildCount() - 1), line);
    }

    /** New numbers for a ranked song that has some: the line under its title, the big one and its word. */
    public static void setRanked(ViewGroup row, String line, String count, String word) {
        setLine(row, line);
        ViewGroup column = (ViewGroup) row.getChildAt(2);
        if (count != null && column.getChildCount() == 2) {
            say(column.getChildAt(0), count);
            say(column.getChildAt(1), word);
        }
    }

    private static void say(View view, String text) {
        TextView label = (TextView) view;
        if (!text.contentEquals(label.getText())) {
            label.setText(text);
        }
    }

    /**
     * What the songs are sorted by (BroNik 2026-12-15): a row of words, the chosen one on the tonal pill. Python sets
     * a click on each child (a TextView, in the order of names).
     */
    public static LinearLayout filters(ViewGroup list, int index, String[] names, int chosen) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, 0, 0, dp(context, 6));
        for (int i = 0; i < names.length; i++) {
            boolean on = i == chosen;
            TextView chip = label(context, p, 14, on ? PILL : MUTED, on, names[i]);
            chip.setGravity(Gravity.CENTER);
            chip.setPadding(dp(context, 14), 0, dp(context, 14), 0);
            if (on) {
                chip.setBackground(plate(p.tonal, p.pillRadius));
            } else {
                GradientDrawable mask = plate(0xffffffff, p.pillRadius);
                chip.setBackground(new RippleDrawable(ColorStateList.valueOf(p.ripple), null, mask));
            }
            LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(-2, dp(context, 34));
            at.setMarginEnd(dp(context, 6));
            row.addView(chip, at);
        }
        put(list, index, row, new LinearLayout.LayoutParams(-1, -2));
        return row;
    }

    /** The authors heard most, as chips that wrap: the name and, in the accent, how many plays (or the time). */
    public static FrameLayout chips(ViewGroup list, int index, String[] names, String[] amounts) {
        Palette p = palettes.get(list);
        Context context = list.getContext();
        Flow flow = new Flow(context, dp(context, 6));
        for (int i = 0; i < names.length; i++) {
            LinearLayout chip = new LinearLayout(context);
            chip.setOrientation(LinearLayout.HORIZONTAL);
            chip.setTag(CHIP);
            chip.setBackground(plate(p.tonal, p.pillRadius));
            chip.setPadding(dp(context, 12), dp(context, 6), dp(context, 12), dp(context, 6));
            TextView name = label(context, p, 14, TEXT, false, names[i]);
            name.setMaxWidth(dp(context, 200));
            chip.addView(name);
            TextView amount = label(context, p, 14, ACCENT, true, amounts[i]);
            amount.setPadding(dp(context, 6), 0, 0, 0);
            chip.addView(amount);
            flow.addView(chip);
        }
        FrameLayout box = new FrameLayout(context);  // Python holds no object of this DEX's own classes
        box.setPadding(0, dp(context, 2), 0, dp(context, 4));
        box.addView(flow, new FrameLayout.LayoutParams(-1, -2));
        put(list, index, box, new LinearLayout.LayoutParams(-1, -2));
        return box;
    }

    /** Children left to right, on to the next line when one does not fit. */
    private static final class Flow extends ViewGroup {
        private final int gap;

        Flow(Context context, int gap) {
            super(context);
            this.gap = gap;
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            int width = MeasureSpec.getSize(widthSpec);
            int x = 0, y = 0, line = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View child = getChildAt(i);
                child.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.AT_MOST), MeasureSpec.UNSPECIFIED);
                int w = child.getMeasuredWidth(), h = child.getMeasuredHeight();
                if (x > 0 && x + w > width) {
                    x = 0;
                    y += line + gap;
                    line = 0;
                }
                x += w + gap;
                line = Math.max(line, h);
            }
            setMeasuredDimension(width, y + line);
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int width = r - l;
            int x = 0, y = 0, line = 0;
            boolean rtl = getLayoutDirection() == LAYOUT_DIRECTION_RTL;
            for (int i = 0; i < getChildCount(); i++) {
                View child = getChildAt(i);
                int w = child.getMeasuredWidth(), h = child.getMeasuredHeight();
                if (x > 0 && x + w > width) {
                    x = 0;
                    y += line + gap;
                    line = 0;
                }
                int left = rtl ? width - x - w : x;
                child.layout(left, y, left + w, y + h);
                x += w + gap;
                line = Math.max(line, h);
            }
        }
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
        fill(row, bitmap, true);
    }

    private static void fill(ViewGroup row, Bitmap bitmap, boolean fade) {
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
                ((Cover) cover).fill(bitmap);
                if (fade) {
                    cover.setAlpha(0f);
                    ObjectAnimator.ofFloat(cover, View.ALPHA, 0f, 1f).setDuration(160).start();
                }
                return;
            }
        }
    }
}
