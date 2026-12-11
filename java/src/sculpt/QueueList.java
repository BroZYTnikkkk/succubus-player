// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Outline;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.style.ReplacementSpan;
import android.util.LruCache;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.ItemTouchHelper;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.exteragram.messenger.player.PlayerCovers;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MessageObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The songs of one queue, as Musicolet shows them: a handle to drag, the cover, title, author and album, the
 * length, and a menu button; the current song on a plate of the accent colour, faint, as Mornye marks it.
 *
 * The Python side owns the data and gets events through a Handler.Callback (an interface Chaquopy can
 * implement): ROW (arg1 = position), MENU (arg1 = position, obj = the button), MOVED (arg1 = from, arg2 = to,
 * sent once when the finger is lifted), HELD (arg1 = position: a long press, which chooses the song).
 */
public class QueueList extends RecyclerView {
    public static final int ROW = 1;
    public static final int MENU = 2;
    public static final int MOVED = 3;
    public static final int HELD = 4;

    private static final LruCache<String, Bitmap> COVERS = new LruCache<String, Bitmap>(8 * 1024 * 1024) {
        @Override
        protected int sizeOf(String key, Bitmap value) {
            return value.getByteCount();
        }
    };
    private static final ExecutorService DECODER = Executors.newSingleThreadExecutor();

    private final Handler.Callback events;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Rows adapter = new Rows();
    private final LinearLayoutManager manager;
    private final ItemTouchHelper dragger;

    private String[] titles = new String[0];
    private String[] artists = new String[0];
    private String[] albums = new String[0];
    private String[] times = new String[0];
    private String[] covers = new String[0];
    private Object[] messages = new Object[0];  // a chat's song has no file to read a cover from: its message has it
    private int current = -1;
    private boolean[] chosen = new boolean[0];  // songs chosen together (the player's selection): a plate and a check
    private Drawable checkIcon;  // the check over a chosen song's cover, as the library draws it
    private int onAccentColor = 0xff000000;
    private int ringColor = 0xff000000;
    private final Paint badgePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    // the endless playlist (BroNik 2026-12-11): its tail fades a little, and after the queue's last song a faint
    // brush stroke of the infinity sign, gone once the songs it added play
    private boolean endlessFade = false;
    private boolean endlessSign = false;
    private Bitmap signBitmap;
    private final Paint signPaint = new Paint(Paint.FILTER_BITMAP_FLAG);
    static final String ENDLESS_MARK = "\u221e ";  // Python puts it before the author of a song the playlist added
    private static final float[] TAIL_ALPHA = {0.55f, 0.7f, 0.85f};  // the last row, the one before it, ...
    private boolean dragEnabled = true;
    private int dragFrom = -1;
    private int dragTo = -1;

    private int textColor = 0xffffffff;
    private int secondaryColor = 0xffaaaaaa;
    private int accentColor = 0xff88ccff;
    private int iconColor = 0xffffffff;
    private int coverColor = 0x22ffffff;
    private int handleIcon;
    private int menuIcon;

    // the design's look (Python's looks.py): until it is given, the rows look as they always did
    private boolean styled = false;
    private int coverSize;
    private int coverRadius;
    private int plateRadius;
    private int plateInset;
    private int dividerColor;
    private int plateColor;
    private int plateEnd;
    private int currentTitle;
    private int currentSecond;
    private boolean currentBold;
    private final Paint dividerPaint = new Paint();

    private static String dragLabel = "";
    private static String menuLabel = "";

    // -- what Python calls -----------------------------------------------------------------
    //
    // Python never holds a QueueList: a reinstalled plugin loads this DEX again, and Chaquopy, still keeping
    // the first QueueList class by name, cannot wrap an object of the new one (whatever type it is read as).
    // So the list lives inside a plain FrameLayout that Python owns, and every call goes through it.

    public static void attach(Context context, Handler.Callback events, ViewGroup holder, String drag, String menu) {
        dragLabel = drag;
        menuLabel = menu;
        holder.addView(new QueueList(context, events), new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private static QueueList in(ViewGroup holder) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof QueueList) {
                return (QueueList) child;
            }
        }
        return null;
    }

    public static void rows(ViewGroup holder, String[] titles, String[] artists, String[] albums, String[] times, String[] covers, int current, Object[] messages) {
        QueueList list = in(holder);
        if (list != null) {
            list.setRows(titles, artists, albums, times, covers, current, messages);
        }
    }

    public static void chosen(ViewGroup holder, boolean[] marks) {
        QueueList list = in(holder);
        if (list != null && !java.util.Arrays.equals(list.chosen, marks)) {
            list.chosen = marks;
            list.adapter.notifyDataSetChanged();
        }
    }

    public static void current(ViewGroup holder, int position) {
        QueueList list = in(holder);
        if (list != null) {
            list.setCurrent(position);
        }
    }

    public static void cover(ViewGroup holder, int position, String path) {
        QueueList list = in(holder);
        if (list != null) {
            list.setCover(position, path);
        }
    }

    public static void drag(ViewGroup holder, boolean enabled) {
        QueueList list = in(holder);
        if (list != null) {
            list.setDragEnabled(enabled);
        }
    }

    public static void colors(ViewGroup holder, int text, int secondary, int accent, int icon) {
        QueueList list = in(holder);
        if (list != null) {
            list.setColors(text, secondary, accent, icon);
        }
    }

    /** The check over a chosen song's cover: its icon, its color and the ring around its circle (the background). */
    public static void check(ViewGroup holder, int icon, int onAccent, int ring) {
        QueueList list = in(holder);
        if (list != null) {
            list.checkIcon = icon != 0 ? list.getContext().getResources().getDrawable(icon, null).mutate() : null;
            list.onAccentColor = onAccent;
            list.ringColor = ring;
            list.invalidate();
        }
    }

    public static void icons(ViewGroup holder, int handle, int menu) {
        QueueList list = in(holder);
        if (list != null) {
            list.setIcons(handle, menu);
        }
    }

    /** The design's look: px sizes and the playing row's colors; plateEnd != plate fades the plate sideways. */
    public static void look(ViewGroup holder, int cover, int coverRadius, int plateRadius, int inset, int divider,
                            int plate, int plateEnd, int title, int second, boolean bold) {
        QueueList list = in(holder);
        if (list != null) {
            list.setLook(cover, coverRadius, plateRadius, inset, divider, plate, plateEnd, title, second, bold);
        }
    }

    public static void scroll(ViewGroup holder, int position, int offset) {
        QueueList list = in(holder);
        if (list != null) {
            list.scrollTo(position, offset);
        }
    }

    /** Room under the rows (the mini player's card or the selection bar over the bottom of the screen). */
    public static void endless(ViewGroup holder, boolean fade, boolean sign) {
        QueueList list = in(holder);
        if (list != null) {
            list.setEndless(fade, sign);
        }
    }

    public static void pad(ViewGroup holder, int bottom) {
        QueueList list = in(holder);
        if (list != null && list.getPaddingBottom() != bottom) {
            list.setClipToPadding(false);
            list.setPadding(list.getPaddingLeft(), list.getPaddingTop(), list.getPaddingRight(), bottom);
        }
    }

    public QueueList(Context context, Handler.Callback events) {
        super(context);
        this.events = events;
        manager = new LinearLayoutManager(context);
        setLayoutManager(manager);
        setHasFixedSize(true);
        setItemAnimator(null);
        setAdapter(adapter);
        setClipToPadding(false);
        dragger = new ItemTouchHelper(new Drag());
        dragger.attachToRecyclerView(this);
        addItemDecoration(new Lines());
        addItemDecoration(new Checks());
        addItemDecoration(new Sign());
    }

    public void setEndless(boolean fade, boolean sign) {
        if (fade == endlessFade && sign == endlessSign) {
            return;
        }
        endlessFade = fade;
        endlessSign = sign;
        adapter.notifyDataSetChanged();
        invalidateItemDecorations();
    }

    public void setLook(int cover, int coverRadius, int plateRadius, int inset, int divider, int plate, int plateEnd,
                        int title, int second, boolean bold) {
        styled = true;
        coverSize = cover;
        this.coverRadius = coverRadius;
        this.plateRadius = plateRadius;
        plateInset = inset;
        dividerColor = divider;
        plateColor = plate;
        this.plateEnd = plateEnd;
        currentTitle = title;
        currentSecond = second;
        currentBold = bold;
        dividerPaint.setColor(divider);
        adapter.notifyDataSetChanged();
        invalidateItemDecorations();
    }

    /** Hairlines between the rows, from the text on, in the designs that divide their lists. */
    private class Lines extends RecyclerView.ItemDecoration {
        @Override
        public void onDraw(Canvas canvas, RecyclerView parent, RecyclerView.State state) {
            if (!styled || dividerColor == 0) {
                return;
            }
            float height = Math.max(1, dp(0.5f));
            for (int i = 0; i < parent.getChildCount(); i++) {
                View child = parent.getChildAt(i);
                int position = parent.getChildAdapterPosition(child);
                if (position < 0 || position >= titles.length - 1 || position == current || position + 1 == current) {
                    continue;
                }
                float start = child.getLeft() + child.getTranslationX() + dp(4 + 40 + 12) + coverSize;
                float bottom = child.getBottom() + child.getTranslationY();
                canvas.drawRect(start, bottom - height, child.getRight() - dp(8), bottom, dividerPaint);
            }
        }
    }

    /** A chosen song: a check in the accent's circle over the bottom end of its cover, as in the library. */
    private class Checks extends RecyclerView.ItemDecoration {
        @Override
        public void onDrawOver(Canvas canvas, RecyclerView parent, RecyclerView.State state) {
            if (chosen.length == 0) {
                return;
            }
            float radius = dp(10);
            float ring = dp(2);
            for (int i = 0; i < parent.getChildCount(); i++) {
                View child = parent.getChildAt(i);
                int position = parent.getChildAdapterPosition(child);
                if (position < 0 || position >= chosen.length || !chosen[position]) {
                    continue;
                }
                RecyclerView.ViewHolder holder = parent.getChildViewHolder(child);
                if (!(holder instanceof Holder)) {
                    continue;
                }
                View cover = ((Holder) holder).cover;
                float x = child.getLeft() + child.getTranslationX() + cover.getRight() - radius + dp(2);
                float y = child.getTop() + child.getTranslationY() + cover.getBottom() - radius + dp(2);
                badgePaint.setColor(ringColor);
                canvas.drawCircle(x, y, radius + ring, badgePaint);
                badgePaint.setColor(accentColor);
                canvas.drawCircle(x, y, radius, badgePaint);
                if (checkIcon != null) {
                    int half = (int) (radius * 0.7f);
                    checkIcon.setBounds((int) x - half, (int) y - half, (int) x + half, (int) y + half);
                    checkIcon.setColorFilter(new PorterDuffColorFilter(onAccentColor, PorterDuff.Mode.SRC_IN));
                    checkIcon.draw(canvas);
                }
            }
        }
    }

    /** The endless playlist's sign (BroNik 2026-12-11): a dry brush stroke of the infinity sign across the whole list,
     *  its upper half over the last songs, faint. Each queue, and each batch of songs the playlist adds, gets a sign of
     *  its own (a seed from the rows), alike but never the same. Drawn into a bitmap off the UI thread; a frame copies it. */
    private class Sign extends RecyclerView.ItemDecoration {
        @Override
        public void getItemOffsets(Rect outRect, View view, RecyclerView parent, RecyclerView.State state) {
            int position = parent.getChildAdapterPosition(view);
            boolean last = endlessSign && position >= 0 && position == titles.length - 1;
            outRect.set(0, 0, 0, last ? (int) (signHeight(parent.getWidth()) * SIGN_BELOW) : 0);
        }

        @Override
        public void onDraw(Canvas canvas, RecyclerView parent, RecyclerView.State state) {
            if (!endlessSign || titles.length == 0 || parent.getWidth() <= 0) {
                return;
            }
            for (int i = 0; i < parent.getChildCount(); i++) {
                View child = parent.getChildAt(i);
                if (parent.getChildAdapterPosition(child) != titles.length - 1) {
                    continue;
                }
                Bitmap sign = signBitmap(parent.getWidth());
                if (sign == null) {
                    return;  // being drawn: it comes in a moment
                }
                float left = (parent.getWidth() - sign.getWidth()) / 2f;
                float top = child.getBottom() + child.getTranslationY() - sign.getHeight() * (1f - SIGN_BELOW);
                signPaint.setAlpha(SIGN_ALPHA);
                canvas.drawBitmap(sign, left, top, signPaint);
            }
        }
    }

    private static final float SIGN_BELOW = 0.55f;  // the part of the sign under the last row; the rest lies over the songs
    private static final int SIGN_ALPHA = 0x34;  // faint: seen, not read
    private static final float SIGN_THICK = 0.13f;  // the brush's width against the sign's (the widest variant)
    private static final float SIGN_TALL = 1.42f;  // the lemniscate stretched up and down (the tallest variant)
    private long signKey;  // what the shown bitmap was drawn for: width, accent and seed
    private long signWanted;  // what is being drawn now, off the UI thread

    private int signHeight(int listWidth) {
        int width = listWidth - dp(24);
        float widest = width * SIGN_THICK;
        float a = width / 2f - widest * 0.6f;
        // the lemniscate reaches 0.354 a up and down, the brush (and its loose bristles) past that
        return (int) (2 * (0.354f * a * SIGN_TALL + widest * 0.75f));
    }

    /** The sign for these rows, or null while it is being drawn (the last one shows meanwhile, if its width fits). */
    private Bitmap signBitmap(int listWidth) {
        int width = listWidth - dp(24);
        int seed = (titles.length > 0 && titles[0] != null ? titles[0].hashCode() : 0) * 31 + titles.length;
        long key = ((long) width << 48) ^ ((long) (accentColor & 0xffffff) << 24) ^ (seed & 0xffffffL);
        if (signBitmap != null && key == signKey) {
            return signBitmap;
        }
        if (key != signWanted) {
            signWanted = key;
            int height = signHeight(listWidth);
            int color = accentColor;
            float density = getResources().getDisplayMetrics().density;
            DECODER.execute(() -> {
                Bitmap drawn = drawSign(width, height, color, seed, density);
                main.post(() -> {
                    if (signWanted != key) {
                        drawn.recycle();
                        return;
                    }
                    Bitmap old = signBitmap;
                    signBitmap = drawn;
                    signKey = key;
                    if (old != null) {
                        old.recycle();
                    }
                    invalidate();
                });
            });
        }
        return signBitmap != null && signBitmap.getWidth() == width ? signBitmap : null;
    }

    /** Bernoulli's lemniscate in one move of a dry brush, as BroNik's picture has it: the brush lands just past the
     *  crossing, goes down and right round the right loop, up through the middle (the crossing gets paint twice, so it
     *  is fuller), round the left loop and back, running out of paint until its bristles break and scatter before
     *  the crossing. Only bristles, each a line of its own: dense in the middle of the brush, broken at its edges. */
    private static Bitmap drawSign(int width, int height, int color, int seed, float density) {
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        java.util.Random random = new java.util.Random(seed);
        float thick = SIGN_THICK * (0.85f + 0.15f * random.nextFloat());
        float tall = SIGN_TALL * (0.86f + 0.14f * random.nextFloat());
        float widest = width * thick;
        float a = width / 2f - width * SIGN_THICK * 0.6f;
        float cx = width / 2f;
        float cy = height / 2f;
        float startU = 0.01f + 0.03f * random.nextFloat();
        float endU = 0.90f + 0.06f * random.nextFloat();
        float dryFrom = 0.5f + 0.15f * random.nextFloat();  // where the paint begins to run out
        float sway = 0.04f + 0.04f * random.nextFloat();
        float swayPhase = random.nextFloat() * 6.28f;
        int steps = 520;
        float[] xs = new float[steps + 1];
        float[] ys = new float[steps + 1];
        float[] ws = new float[steps + 1];
        float[] load = new float[steps + 1];
        for (int s = 0; s <= steps; s++) {
            float u = startU + (endU - startU) * s / steps;
            double t = Math.PI / 2 - 2 * Math.PI * u;
            double sin = Math.sin(t);
            double denominator = 1 + sin * sin;
            xs[s] = cx + (float) (a * Math.cos(t) / denominator);
            ys[s] = cy + (float) (a * sin * Math.cos(t) / denominator) * tall;
            float k = (float) s / steps;
            float land = Math.min(1f, k / 0.05f);
            load[s] = k < dryFrom ? 1f : (float) Math.pow(Math.max(0f, 1f - (k - dryFrom) / (1f - dryFrom)), 1.3);
            ws[s] = widest * (0.6f + 0.4f * land) * (0.8f + 0.2f * load[s])
                    * (1f + sway * (float) Math.sin(swayPhase + k * 19) + 0.03f * (float) Math.sin(k * 57));
        }
        float[] nx = new float[steps + 1];
        float[] ny = new float[steps + 1];
        for (int s = 0; s <= steps; s++) {
            int from = Math.max(0, s - 1);
            int to = Math.min(steps, s + 1);
            float dx = xs[to] - xs[from];
            float dy = ys[to] - ys[from];
            float length = (float) Math.max(1e-3, Math.hypot(dx, dy));
            nx[s] = -dy / length;
            ny[s] = dx / length;
        }
        int rgb = color & 0x00ffffff;
        Paint bristle = new Paint(Paint.ANTI_ALIAS_FLAG);
        bristle.setStyle(Paint.Style.STROKE);
        bristle.setStrokeCap(Paint.Cap.ROUND);
        bristle.setStrokeJoin(Paint.Join.ROUND);
        int count = 170;
        for (int b = 0; b < count; b++) {
            // half spread evenly, half gathered in the middle: the brush holds most paint there
            float base = b % 2 == 0 ? random.nextFloat() - 0.5f
                    : (random.nextFloat() + random.nextFloat() + random.nextFloat()) / 3f - 0.5f;
            float edge = Math.min(1f, Math.abs(base) * 2f);
            float strength = (0.3f + 0.7f * random.nextFloat()) * (1f - 0.45f * edge);
            float phase = random.nextFloat() * 6.28f;
            float drift = 0.01f + 0.02f * random.nextFloat();
            Path line = new Path();
            boolean drawing = false;
            int gap = 0;
            for (int s = 0; s <= steps; s++) {
                float dry = edge * edge * 0.3f + (1f - load[s]) * (0.55f + 0.45f * edge);
                if (gap > 0) {
                    gap--;
                } else if (random.nextFloat() < 0.002f + dry * 0.025f) {
                    gap = 6 + random.nextInt(10 + (int) (dry * 40));  // a skip of the dry brush
                }
                boolean ink = gap == 0;
                // running out, the bristles part and scatter
                float across = (base + drift * (float) Math.sin(phase + s * 0.03f)) * (1f + (1f - load[s]) * 0.45f);
                float x = xs[s] + nx[s] * ws[s] * across;
                float y = ys[s] + ny[s] * ws[s] * across;
                if (ink) {
                    if (drawing) {
                        line.lineTo(x, y);
                    } else {
                        line.moveTo(x, y);
                    }
                }
                drawing = ink;
            }
            float fine = random.nextFloat();
            bristle.setStrokeWidth(density * (0.35f + 1.3f * fine * fine) * (widest / (density * 40f)));
            bristle.setColor(rgb | ((int) (0x20 + 0xc0 * strength * strength) << 24));
            canvas.drawPath(line, bristle);
        }
        return bitmap;
    }

    /** The endless playlist's mark before an author: an infinity sign in a small square of the accent. */
    private static final class EndlessMark extends ReplacementSpan {
        private final int color;
        private final float density;
        private final RectF box = new RectF();
        private final Paint plate = new Paint(Paint.ANTI_ALIAS_FLAG);

        EndlessMark(int color, float density) {
            this.color = color;
            this.density = density;
        }

        @Override
        public int getSize(Paint paint, CharSequence text, int start, int end, Paint.FontMetricsInt fm) {
            return (int) (paint.getTextSize() * 1.25f + 6 * density);
        }

        @Override
        public void draw(Canvas canvas, CharSequence text, int start, int end, float x, int top, int y, int bottom, Paint paint) {
            float side = paint.getTextSize() * 1.25f;
            float middle = (top + bottom) / 2f;
            box.set(x, middle - side / 2f, x + side, middle + side / 2f);
            plate.setColor((color & 0x00ffffff) | 0x33000000);
            canvas.drawRoundRect(box, 4 * density, 4 * density, plate);
            int old = paint.getColor();
            Paint.Align align = paint.getTextAlign();
            paint.setColor(color);
            paint.setTextAlign(Paint.Align.CENTER);
            Paint.FontMetrics metrics = paint.getFontMetrics();
            canvas.drawText("\u221e", box.centerX(), middle - (metrics.ascent + metrics.descent) / 2f, paint);
            paint.setColor(old);
            paint.setTextAlign(align);
        }
    }

    // -- data ----------------------------------------------------------------------------

    public void setRows(String[] titles, String[] artists, String[] albums, String[] times, String[] covers, int current, Object[] messages) {
        // the same rows again (a song started, a part of the queue arrived with nothing new on screen): only the
        // playing mark moves, so the list does not rebind and blink
        if (java.util.Arrays.equals(this.titles, titles) && java.util.Arrays.equals(this.artists, artists)
                && java.util.Arrays.equals(this.albums, albums) && java.util.Arrays.equals(this.times, times)
                && java.util.Arrays.equals(this.covers, covers) && java.util.Arrays.equals(this.messages, messages)) {
            if (current != this.current) {
                setCurrent(current);
            }
            return;
        }
        this.titles = titles;
        this.artists = artists;
        this.albums = albums;
        this.times = times;
        this.covers = covers;
        this.messages = messages;
        this.current = current;
        adapter.notifyDataSetChanged();
    }

    public void setCurrent(int position) {
        int old = current;
        current = position;
        if (old >= 0 && old < titles.length) {
            adapter.notifyItemChanged(old);
        }
        if (position >= 0 && position < titles.length) {
            adapter.notifyItemChanged(position);
        }
    }

    public void setCover(int position, String path) {
        if (position >= 0 && position < covers.length) {
            covers[position] = path;
            adapter.notifyItemChanged(position);
        }
    }

    public void removeRow(int position) {
        if (position < 0 || position >= titles.length) {
            return;
        }
        titles = without(titles, position);
        artists = without(artists, position);
        albums = without(albums, position);
        times = without(times, position);
        covers = without(covers, position);
        Object[] kept = new Object[messages.length - 1];
        System.arraycopy(messages, 0, kept, 0, position);
        System.arraycopy(messages, position + 1, kept, position, messages.length - position - 1);
        messages = kept;
        if (current == position) {
            current = -1;
        } else if (current > position) {
            current--;
        }
        adapter.notifyItemRemoved(position);
    }

    public void setDragEnabled(boolean enabled) {
        if (dragEnabled == enabled) {
            return;
        }
        dragEnabled = enabled;
        adapter.notifyDataSetChanged();
    }

    public void setColors(int text, int secondary, int accent, int icon) {
        textColor = text;
        secondaryColor = secondary;
        accentColor = accent;
        iconColor = icon;
        coverColor = (icon & 0x00ffffff) | 0x22000000;
        adapter.notifyDataSetChanged();
    }

    public void setIcons(int handle, int menu) {
        handleIcon = handle;
        menuIcon = menu;
        adapter.notifyDataSetChanged();
    }

    public void scrollTo(int position, int offset) {
        manager.scrollToPositionWithOffset(Math.max(0, position), offset);
    }

    // -- helpers ---------------------------------------------------------------------------

    private static String[] without(String[] items, int position) {
        String[] out = new String[items.length - 1];
        System.arraycopy(items, 0, out, 0, position);
        System.arraycopy(items, position + 1, out, position, items.length - position - 1);
        return out;
    }

    private static void move(Object[] items, int from, int to) {
        Object item = items[from];
        if (from < to) {
            System.arraycopy(items, from + 1, items, from, to - from);
        } else {
            System.arraycopy(items, to, items, to + 1, from - to);
        }
        items[to] = item;
    }

    private int dp(float value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private void send(int what, int arg1, int arg2, Object obj) {
        if (events == null) {
            return;
        }
        Message message = Message.obtain();
        message.what = what;
        message.arg1 = arg1;
        message.arg2 = arg2;
        message.obj = obj;
        try {
            events.handleMessage(message);
        } catch (Throwable ignored) {
            // the Python side reports its own failures
        }
    }

    private void loadCover(final ImageView view, final String path) {
        if (path != null && path.equals(view.getTag()) && view.getDrawable() != null) {
            return;  // already shows this cover: a rebind leaves it be instead of clearing it first
        }
        view.setTag(path);
        if (path == null) {
            view.setImageDrawable(null);
            return;
        }
        Bitmap cached = COVERS.get(path);
        if (cached != null) {
            view.setImageBitmap(cached);
            return;
        }
        view.setImageDrawable(null);
        DECODER.execute(() -> {
            final Bitmap bitmap = BitmapFactory.decodeFile(path);
            if (bitmap == null) {
                return;
            }
            COVERS.put(path, bitmap);
            main.post(() -> {
                if (path.equals(view.getTag())) {
                    view.setImageBitmap(bitmap);
                }
            });
        });
    }

    // -- rows ------------------------------------------------------------------------------

    /** A cover from a file, or, for a song in a chat, the one exteraGram's own queue would show: Telegram loads it. */
    private static final class CoverView extends ImageView {
        private final ImageReceiver receiver = new ImageReceiver(this);
        private MessageObject shown;

        CoverView(Context context) {
            super(context);
        }

        void showMessage(MessageObject message) {
            if (message == shown) {
                return;
            }
            shown = message;
            setTag(null);
            setImageDrawable(null);
            // 56: the row's size in dp. true: artwork already found for a song without its own picture; nothing is fetched
            PlayerCovers.setCover(receiver, message, 56, true);
            invalidate();
        }

        void showFile() {
            if (shown != null) {
                shown = null;
                receiver.clearImage();
            }
        }

        /**
         * A cover of a fixed size: a picture that arrives late changes nothing around it. Without this each one asked
         * for a layout that went up to the whole player, a dozen times a second while the queue scrolls.
         */
        @Override
        public void requestLayout() {
            ViewGroup.LayoutParams params = getLayoutParams();
            if (params != null && params.width > 0 && params.height > 0 && getWidth() > 0) {
                return;
            }
            super.requestLayout();
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            receiver.onAttachedToWindow();
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            receiver.onDetachedFromWindow();
        }

        @Override
        protected void onDraw(android.graphics.Canvas canvas) {
            super.onDraw(canvas);
            if (shown != null) {
                receiver.setImageCoords(0f, 0f, getWidth(), getHeight());
                receiver.draw(canvas);
            }
        }
    }

    /**
     * Three bars by the playing song, beside its menu button: they bounce while the music plays and stand still on a
     * pause. The pause is read from MediaController on each frame; paused, it is looked at again three times a second.
     */
    private static final class PlayingBars extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float bar;
        private final float gap;
        private final float[] phases = {0f, 2.1f, 4.2f};
        private final float[] speeds = {7.3f, 9.1f, 6.2f};
        private final float[] still = {0.45f, 0.8f, 0.6f};
        private float[] last = {0.45f, 0.8f, 0.6f};
        private boolean running;
        private final Runnable recheck = this::invalidate;

        PlayingBars(Context context, float density) {
            super(context);
            bar = 3f * density;
            gap = 2.5f * density;
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeWidth(bar);
        }

        void setColor(int color) {
            if (paint.getColor() != color) {
                paint.setColor(color);
                invalidate();
            }
        }

        private static boolean paused() {
            try {
                org.telegram.messenger.MediaController controller = org.telegram.messenger.MediaController.getInstance();
                return controller.getPlayingMessageObject() == null || controller.isMessagePaused();
            } catch (Throwable e) {
                return true;
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            removeCallbacks(recheck);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            if (getVisibility() != VISIBLE) {
                return;
            }
            boolean paused = paused();
            if (!paused) {
                double t = android.os.SystemClock.uptimeMillis() / 1000.0;
                float[] now = new float[3];
                for (int i = 0; i < 3; i++) {
                    now[i] = 0.25f + 0.75f * (float) Math.abs(Math.sin(t * speeds[i] * 0.5 + phases[i]));
                }
                last = now;
            } else if (running) {
                last = still;
            }
            running = !paused;
            float total = 3 * bar + 2 * gap;
            float left = (getWidth() - total) / 2f + bar / 2f;
            float height = Math.min(getHeight(), bar * 6f);
            float bottom = (getHeight() + height) / 2f - bar / 2f;
            float room = height - bar;
            for (int i = 0; i < 3; i++) {
                float x = left + i * (bar + gap);
                canvas.drawLine(x, bottom, x, bottom - room * last[i], paint);
            }
            removeCallbacks(recheck);
            if (paused) {
                postDelayed(recheck, 330);
            } else {
                postInvalidateOnAnimation();
            }
        }
    }

    private class Holder extends RecyclerView.ViewHolder {
        final ImageView handle;
        final PlayingBars bars;
        final CoverView cover;
        final TextView title;
        final TextView artist;
        final TextView album;
        final TextView time;
        final ImageView menu;
        final GradientDrawable frame = new GradientDrawable();
        final GradientDrawable coverBack = new GradientDrawable();

        @SuppressLint("ClickableViewAccessibility")
        Holder(Context context) {
            super(new LinearLayout(context));
            LinearLayout row = (LinearLayout) itemView;
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(4), dp(8), dp(8), dp(8));
            row.setLayoutParams(new RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
            frame.setCornerRadius(dp(14));
            row.setBackground(frame);

            handle = new ImageView(context);
            handle.setScaleType(ImageView.ScaleType.CENTER);
            handle.setContentDescription(dragLabel);
            handle.setOnTouchListener((v, event) -> {
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN && dragEnabled) {
                    dragger.startDrag(Holder.this);
                }
                return false;
            });
            row.addView(handle, new LinearLayout.LayoutParams(dp(40), dp(48)));

            cover = new CoverView(context);
            cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
            coverBack.setCornerRadius(dp(8));
            cover.setBackground(coverBack);
            cover.setOutlineProvider(new ViewOutlineProvider() {
                @Override
                public void getOutline(View view, Outline outline) {
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), styled ? coverRadius : dp(8));
                }
            });
            cover.setClipToOutline(true);
            LinearLayout.LayoutParams coverParams = new LinearLayout.LayoutParams(dp(56), dp(56));
            coverParams.rightMargin = dp(12);
            row.addView(cover, coverParams);

            FrameLayout middle = new FrameLayout(context);
            LinearLayout texts = new LinearLayout(context);
            texts.setOrientation(LinearLayout.VERTICAL);
            title = line(context, 16);
            artist = line(context, 13);
            album = line(context, 13);
            texts.addView(title);
            texts.addView(artist);
            texts.addView(album);
            middle.addView(texts, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER_VERTICAL));
            time = line(context, 13);
            time.setGravity(Gravity.END);
            FrameLayout.LayoutParams timeParams = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM | Gravity.END);
            middle.addView(time, timeParams);
            row.addView(middle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            bars = new PlayingBars(context, context.getResources().getDisplayMetrics().density);
            bars.setVisibility(View.GONE);
            LinearLayout.LayoutParams barsParams = new LinearLayout.LayoutParams(dp(18), dp(48));
            barsParams.leftMargin = dp(6);
            row.addView(bars, barsParams);

            menu = new ImageView(context);
            menu.setScaleType(ImageView.ScaleType.CENTER);
            menu.setContentDescription(menuLabel);
            menu.setOnClickListener(v -> {
                int position = getAdapterPosition();
                if (position >= 0) {
                    send(MENU, position, 0, v);
                }
            });
            row.addView(menu, new LinearLayout.LayoutParams(dp(44), dp(48)));

            row.setOnClickListener(v -> {
                int position = getAdapterPosition();
                if (position >= 0) {
                    send(ROW, position, 0, null);
                }
            });
            row.setOnLongClickListener(v -> {
                int position = getAdapterPosition();
                if (position >= 0) {
                    send(HELD, position, 0, null);
                }
                return position >= 0;
            });
        }

        /** The row in the design's look: cover size and corners, the playing row's plate and words. */
        private void styleRow(boolean playing) {
            LinearLayout.LayoutParams coverParams = (LinearLayout.LayoutParams) cover.getLayoutParams();
            if (coverParams.width != coverSize) {
                coverParams.width = coverSize;
                coverParams.height = coverSize;
                cover.setLayoutParams(coverParams);
            }
            cover.invalidateOutline();
            coverBack.setCornerRadius(coverRadius);
            RecyclerView.LayoutParams rowParams = (RecyclerView.LayoutParams) itemView.getLayoutParams();
            if (rowParams != null && (rowParams.leftMargin != plateInset || rowParams.rightMargin != plateInset)) {
                rowParams.leftMargin = plateInset;
                rowParams.rightMargin = plateInset;
                itemView.setLayoutParams(rowParams);
            }
            title.setTextColor(playing ? currentTitle : textColor);
            title.setTypeface(playing && currentBold ? android.graphics.Typeface.DEFAULT_BOLD : android.graphics.Typeface.DEFAULT);
            artist.setTextColor(playing ? currentSecond : secondaryColor);
            album.setTextColor(playing ? currentSecond : secondaryColor);
            time.setTextColor(playing ? currentSecond : secondaryColor);
            frame.setCornerRadius(plateRadius);
            if (playing && plateEnd != plateColor) {
                frame.setOrientation(GradientDrawable.Orientation.LEFT_RIGHT);
                frame.setColors(new int[] {plateColor, plateEnd});
            } else {
                frame.setColor(playing ? plateColor : 0);
            }
        }

        private TextView line(Context context, int size) {
            TextView view = new TextView(context);
            view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size);
            view.setSingleLine(true);
            view.setEllipsize(TextUtils.TruncateAt.END);
            return view;
        }

        void bind(int position) {
            boolean playing = position == current;
            title.setText(titles[position]);
            String author = artists[position] == null ? "" : artists[position];
            if (author.startsWith(ENDLESS_MARK)) {
                // the mark keeps its place (the first character) and is drawn as a square of its own color
                SpannableString marked = new SpannableString(author);
                marked.setSpan(new EndlessMark(accentColor, itemView.getResources().getDisplayMetrics().density),
                        0, ENDLESS_MARK.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                artist.setText(marked);
            } else {
                artist.setText(author);
            }
            int fromEnd = titles.length - 1 - position;
            itemView.setAlpha(endlessFade && !playing && fromEnd < TAIL_ALPHA.length ? TAIL_ALPHA[fromEnd] : 1f);
            album.setText(albums[position]);
            album.setVisibility(TextUtils.isEmpty(albums[position]) ? View.GONE : View.VISIBLE);
            time.setText(times[position]);
            // the length sits at the bottom right, so the last text line stops short of it
            int room = (int) time.getPaint().measureText(times[position] == null ? "" : times[position]) + dp(8);
            album.setPadding(0, 0, room, 0);
            if (album.getVisibility() == View.GONE) {
                artist.setPadding(0, 0, room, 0);
            } else {
                artist.setPadding(0, 0, 0, 0);
            }
            if (styled) {
                styleRow(playing);
            } else {
                title.setTextColor(playing ? accentColor : textColor);
                artist.setTextColor(playing ? accentColor : secondaryColor);
                album.setTextColor(playing ? accentColor : secondaryColor);
                time.setTextColor(playing ? accentColor : secondaryColor);
                // a faint plate of the accent behind the row instead of a frame around it
                frame.setColor(playing ? (accentColor & 0x00ffffff) | 0x2e000000 : 0);
            }
            frame.setStroke(0, 0);
            if (position < chosen.length && chosen[position]) {
                frame.setColor((accentColor & 0x00ffffff) | 0x28000000);
            }
            coverBack.setColor(coverColor);
            PorterDuffColorFilter tint = new PorterDuffColorFilter(playing ? accentColor : iconColor, PorterDuff.Mode.SRC_IN);
            handle.setImageResource(handleIcon);
            handle.setColorFilter(tint);
            handle.setAlpha(dragEnabled ? 1f : 0.3f);
            menu.setImageResource(menuIcon);
            menu.setColorFilter(tint);
            bars.setVisibility(playing ? View.VISIBLE : View.GONE);
            bars.setColor(accentColor);
            itemView.setSelected(playing);
            Object message = position < messages.length ? messages[position] : null;
            if (covers[position] == null && message instanceof MessageObject) {
                cover.showMessage((MessageObject) message);
            } else {
                cover.showFile();
                loadCover(cover, covers[position]);
            }
        }
    }

    private class Rows extends RecyclerView.Adapter<Holder> {
        @Override
        public Holder onCreateViewHolder(ViewGroup parent, int type) {
            return new Holder(parent.getContext());
        }

        @Override
        public void onBindViewHolder(Holder holder, int position) {
            holder.bind(position);
        }

        @Override
        public int getItemCount() {
            return titles.length;
        }
    }

    private class Drag extends ItemTouchHelper.Callback {
        @Override
        public int getMovementFlags(RecyclerView recyclerView, RecyclerView.ViewHolder viewHolder) {
            return makeMovementFlags(dragEnabled ? 3 : 0, 0);  // up and down
        }

        @Override
        public boolean isLongPressDragEnabled() {
            return false;  // only the handle starts a drag, so a long press stays free
        }

        @Override
        public boolean isItemViewSwipeEnabled() {
            return false;
        }

        @Override
        public boolean onMove(RecyclerView recyclerView, RecyclerView.ViewHolder from, RecyclerView.ViewHolder to) {
            int a = from.getAdapterPosition();
            int b = to.getAdapterPosition();
            if (a < 0 || b < 0) {
                return false;
            }
            if (dragFrom < 0) {
                dragFrom = a;
            }
            dragTo = b;
            move(titles, a, b);
            move(artists, a, b);
            move(albums, a, b);
            move(times, a, b);
            move(covers, a, b);
            move(messages, a, b);
            if (current == a) {
                current = b;
            } else if (a < current && current <= b) {
                current--;
            } else if (b <= current && current < a) {
                current++;
            }
            adapter.notifyItemMoved(a, b);
            return true;
        }

        @Override
        public void onSwiped(RecyclerView.ViewHolder viewHolder, int direction) {
        }

        @Override
        public void clearView(RecyclerView recyclerView, RecyclerView.ViewHolder viewHolder) {
            super.clearView(recyclerView, viewHolder);
            if (dragFrom >= 0 && dragTo >= 0 && dragFrom != dragTo) {
                send(MOVED, dragFrom, dragTo, null);
            }
            dragFrom = -1;
            dragTo = -1;
        }
    }
}
