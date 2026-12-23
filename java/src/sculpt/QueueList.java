// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Outline;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.Typeface;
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
import android.view.Choreographer;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.DefaultItemAnimator;
import androidx.recyclerview.widget.ItemTouchHelper;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.exteragram.messenger.player.PlayerCovers;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MessageObject;

import java.util.Arrays;
import java.util.WeakHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/**
 * The songs of one queue, as Musicolet shows them: a handle to drag, the cover, title, author and album, the
 * length, and a menu button; the current song on a plate of the accent colour, faint, as Mornye marks it.
 *
 * The Python side owns the data and gets events through a Handler.Callback (an interface Chaquopy can
 * implement): ROW (arg1 = position), MENU (arg1 = position, obj = the button), MOVED (arg1 = from, arg2 = to,
 * sent once when the finger is lifted), HELD (arg1 = position: a long press, which chooses the song), DRAG (arg1 = 1
 * as a row is lifted, 0 once it lies again: the rows must not be given anew between the two), ORDER (obj = the old
 * positions in their new order, "3,0,1,2": several chosen songs dragged together).
 */
public class QueueList extends RecyclerView {
    public static final int ROW = 1;
    public static final int MENU = 2;
    public static final int MOVED = 3;
    public static final int HELD = 4;
    public static final int DRAG = 5;
    public static final int ORDER = 6;

    private static final LruCache<String, Bitmap> COVERS = new LruCache<String, Bitmap>(8 * 1024 * 1024) {
        @Override
        protected int sizeOf(String key, Bitmap value) {
            return value.getByteCount();
        }
    };
    private static final ExecutorService DECODER = decoder();

    /** One thread that ends when no cover was asked for in a while: a static one stayed after each reload of the plugin. */
    private static ExecutorService decoder() {
        ThreadPoolExecutor made = new ThreadPoolExecutor(1, 1, 20, TimeUnit.SECONDS, new LinkedBlockingQueue<>(), r -> {
            Thread thread = new Thread(r, "suc-queue-cover");
            thread.setDaemon(true);
            return thread;
        });
        made.allowCoreThreadTimeOut(true);
        return made;
    }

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
    private boolean playsHere = true;  // false: another queue plays, the current row is only where this one was left
    private boolean[] chosen = new boolean[0];  // songs chosen together (the player's selection): a plate and a check
    private Drawable checkIcon;  // the check over a chosen song's cover, as the library draws it
    private int onAccentColor = 0xff000000;
    private int ringColor = 0xff000000;
    private final Paint badgePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    static final String ENDLESS_MARK = "\u221e ";  // Python puts it before the author of a song the playlist added
    private boolean dragEnabled = true;

    // a drag: the rows as they were at the lift, and which of them each place holds now
    private Data lifted;
    private int[] places = new int[0];
    private int[] placesAtLift = new int[0];
    private int heldPlace = -1;  // the held row's place at the lift
    private boolean[] gathered;  // the chosen songs lying under the held one, null when it goes alone
    private int gatheredCount;
    private Holder held;
    private float lift;  // 0 lying .. 1 in the hand
    private ValueAnimator lifting;
    private MotionEvent lastTouch;
    private float liftY = Float.NaN;
    private boolean feeding;
    private boolean rolling;
    private long rollStart;
    private long rollLast;
    private float rollRest;
    private final Choreographer.FrameCallback roll = this::roll;
    private final Runnable still = () -> {
        if (lifted == null) {
            setItemAnimator(null);
            send(DRAG, 0, 0, null);
        }
    };

    private int flashPosition = -1;  // the song a search led to: its row glows for a moment
    private long flashStart;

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

    // Material 3 Expressive segmented grouped list configuration (global across active queue lists).
    private static final WeakHashMap<QueueList, Boolean> INSTANCES = new WeakHashMap<>();
    private static boolean segEnabled = false;
    private static boolean segCompact = false;
    private static int segSurfaceMid = 0;
    private static int segPrimaryContainer = 0;
    private static int segOnPrimaryContainer = 0;
    private static int segOnSurface = 0;
    private static int segOnSurfaceVar = 0;

    // -- what Python calls -----------------------------------------------------------------
    //
    // Python never holds a QueueList: a reinstalled plugin loads this DEX again, and Chaquopy, still keeping
    // the first QueueList class by name, cannot wrap an object of the new one (whatever type it is read as).
    // So the list lives inside a plain FrameLayout that Python owns, and every call goes through it.

    public static void attach(Context context, Handler.Callback events, ViewGroup holder, String drag, String menu) {
        dragLabel = drag;
        menuLabel = menu;
        // in a Fence.Box: the list's own layout requests (new colors, rows, the current song) stop there
        Fence.Box box = new Fence.Box(context);
        box.addView(new QueueList(context, events), new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        holder.addView(box, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
    }

    private static QueueList in(ViewGroup holder) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            View child = holder.getChildAt(i);
            if (child instanceof QueueList) {
                return (QueueList) child;
            }
            if (child instanceof Fence.Box && ((Fence.Box) child).getChildCount() > 0
                    && ((Fence.Box) child).getChildAt(0) instanceof QueueList) {
                return (QueueList) ((Fence.Box) child).getChildAt(0);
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

    /** The rows around those shown, shift of them above: what is on the screen stays where it is. */
    public static void grow(ViewGroup holder, String[] titles, String[] artists, String[] albums, String[] times, String[] covers, int current, Object[] messages, int shift) {
        QueueList list = in(holder);
        if (list == null) {
            return;
        }
        android.view.View top = list.getChildCount() > 0 ? list.getChildAt(0) : null;
        int at = top == null ? -1 : list.getChildAdapterPosition(top);
        int offset = 0;
        if (top != null) {
            int margin = ((ViewGroup.MarginLayoutParams) top.getLayoutParams()).topMargin;
            offset = top.getTop() - margin - list.getPaddingTop();
        }
        list.setRows(titles, artists, albums, times, covers, current, messages);
        if (at >= 0) {
            list.scrollTo(at + shift, offset);
        }
    }

    public static void chosen(ViewGroup holder, boolean[] marks) {
        QueueList list = in(holder);
        if (list != null && !java.util.Arrays.equals(list.chosen, marks)) {
            list.chosen = marks;
            list.adapter.notifyDataSetChanged();
        }
    }

    /** Whether the queue shown is the one that plays: only then its current song has the bouncing bars. */
    public static void here(ViewGroup holder, boolean plays) {
        QueueList list = in(holder);
        if (list != null && list.playsHere != plays) {
            list.playsHere = plays;
            list.setCurrent(list.current);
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

    /**
     * Enables or updates Material 3 Expressive segmented grouped list styling for queue rows.
     * When enabled is false, existing non-segmented behavior and styling remain identical.
     */
    public static void setSegmented(boolean enabled, boolean compact, int surfaceMid, int primaryContainer,
                                    int onPrimaryContainer, int onSurface, int onSurfaceVar) {
        boolean changed = segEnabled != enabled || segCompact != compact || segSurfaceMid != surfaceMid
                || segPrimaryContainer != primaryContainer || segOnPrimaryContainer != onPrimaryContainer
                || segOnSurface != onSurface || segOnSurfaceVar != onSurfaceVar;
        segEnabled = enabled;
        segCompact = compact;
        segSurfaceMid = surfaceMid;
        segPrimaryContainer = primaryContainer;
        segOnPrimaryContainer = onPrimaryContainer;
        segOnSurface = onSurface;
        segOnSurfaceVar = onSurfaceVar;
        if (!changed) {
            return;
        }
        QueueList[] snapshot;
        synchronized (INSTANCES) {
            snapshot = INSTANCES.keySet().toArray(new QueueList[0]);
        }
        for (QueueList list : snapshot) {
            if (list != null) {
                list.notifySegmentedChanged();
            }
        }
    }

    public static void scroll(ViewGroup holder, int position, int offset) {
        QueueList list = in(holder);
        if (list != null) {
            list.scrollTo(position, offset);
        }
    }

    /** A found song: its row below the top edge, glowing for a moment, as in the library. */
    public static void reveal(ViewGroup holder, int position, int offset) {
        QueueList list = in(holder);
        if (list != null) {
            list.scrollTo(position, offset);
            list.flashPosition = position;
            list.flashStart = android.os.SystemClock.uptimeMillis();
            list.invalidate();
        }
    }

    /** Room under the rows (the mini player's card or the selection bar over the bottom of the screen). */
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
        setVerticalFadingEdgeEnabled(true);
        setFadingEdgeLength(dp(18));
        dragger = new ItemTouchHelper(new Drag());
        dragger.attachToRecyclerView(this);
        addItemDecoration(new Lines());
        addItemDecoration(new Checks());
        synchronized (INSTANCES) {
            INSTANCES.put(this, Boolean.TRUE);
        }
    }

    /** The rows run on under the padding, so the fade stands at the view's edge, not above the padding across a row. */
    @Override
    protected boolean isPaddingOffsetRequired() {
        return true;
    }

    @Override
    protected int getBottomPaddingOffset() {
        return getPaddingBottom();
    }

    private void notifySegmentedChanged() {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            adapter.notifyDataSetChanged();
            invalidateItemDecorations();
        } else {
            main.post(() -> {
                adapter.notifyDataSetChanged();
                invalidateItemDecorations();
            });
        }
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
            if (segEnabled || !styled || dividerColor == 0) {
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
            drawFlash(canvas);
            drawMarks(canvas, parent);
            drawStack(canvas);
        }

        private void drawMarks(Canvas canvas, RecyclerView parent) {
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

    private void drawFlash(Canvas canvas) {
        if (flashPosition < 0) {
            return;
        }
        long passed = android.os.SystemClock.uptimeMillis() - flashStart;
        float left = passed < 500 ? 1f : 1f - (passed - 500) / 900f;
        if (left <= 0f) {
            flashPosition = -1;
            return;
        }
        RecyclerView.ViewHolder holder = findViewHolderForAdapterPosition(flashPosition);
        if (holder != null) {
            View row = holder.itemView;
            stackBox.set(row.getLeft(), row.getTop(), row.getRight(), row.getBottom());
            badgePaint.setColor((accentColor & 0x00ffffff) | ((int) (96 * left) << 24));
            float round = styled ? plateRadius : dp(14);
            canvas.drawRoundRect(stackBox, round, round, badgePaint);
        }
        postInvalidateOnAnimation();
    }

    /** Several songs in the hand: the edges of the ones below, and how many there are. */
    private void drawStack(Canvas canvas) {
        Holder row = held;
        if (row == null || gatheredCount < 2 || lift <= 0f) {
            return;
        }
        View view = row.itemView;
        float left = view.getLeft() + view.getTranslationX();
        float right = view.getRight() + view.getTranslationX();
        float bottom = view.getBottom() + view.getTranslationY() + view.getHeight() * (view.getScaleY() - 1f) / 2f;
        float round = dp(12);
        for (int k = Math.min(2, gatheredCount - 1); k >= 1; k--) {
            float inset = dp(10) * k;
            canvas.save();
            canvas.clipRect(left, bottom + dpF(4) * (k - 1) * lift, right, bottom + dpF(4) * k * lift);
            stackBox.set(left + inset, bottom - dp(30), right - inset, bottom + dpF(4) * k * lift);
            badgePaint.setColor(mix(heldColor(false), accentColor, 0.16f * k));
            canvas.drawRoundRect(stackBox, round, round, badgePaint);
            canvas.restore();
        }
        String count = String.valueOf(gatheredCount);
        countPaint.setTextSize(dpF(12));
        countPaint.setTypeface(Typeface.DEFAULT_BOLD);
        countPaint.setTextAlign(Paint.Align.CENTER);
        countPaint.setColor(onAccentColor);
        float half = Math.max(dpF(10), countPaint.measureText(count) / 2f + dpF(6)) * lift;
        float x = left + row.cover.getLeft() + dpF(2);
        float y = view.getTop() + view.getTranslationY() + row.cover.getTop() + dpF(2);
        badgePaint.setColor(accentColor);
        stackBox.set(x - half, y - dpF(10) * lift, x + half, y + dpF(10) * lift);
        canvas.drawRoundRect(stackBox, dpF(10), dpF(10), badgePaint);
        if (lift > 0.6f) {
            Paint.FontMetrics metrics = countPaint.getFontMetrics();
            canvas.drawText(count, x, y - (metrics.ascent + metrics.descent) / 2f, countPaint);
        }
    }

    private final RectF stackBox = new RectF();
    private final Paint countPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private static int mix(int from, int to, float part) {
        int out = 0;
        for (int shift = 0; shift < 32; shift += 8) {
            int a = (from >>> shift) & 0xff, b = (to >>> shift) & 0xff;
            out |= Math.round(a + (b - a) * part) << shift;
        }
        return out;
    }

    /** A row in the hand has a solid plate: the others pass under it. */
    private int heldColor(boolean playing) {
        int base = segEnabled && segSurfaceMid != 0 ? segSurfaceMid : ringColor;
        int color = mix(base | 0xff000000, textColor | 0xff000000, segEnabled ? 0.05f : 0.10f);
        return playing ? mix(color, accentColor | 0xff000000, 0.18f) : color;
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
        if (segEnabled) {
            notifyIfValid(old - 1);
            notifyIfValid(old);
            notifyIfValid(old + 1);
            if (position - 1 != old - 1 && position - 1 != old && position - 1 != old + 1) {
                notifyIfValid(position - 1);
            }
            if (position != old - 1 && position != old && position != old + 1) {
                notifyIfValid(position);
            }
            if (position + 1 != old - 1 && position + 1 != old && position + 1 != old + 1) {
                notifyIfValid(position + 1);
            }
            return;
        }
        if (old >= 0 && old < titles.length) {
            adapter.notifyItemChanged(old);
        }
        if (position >= 0 && position < titles.length) {
            adapter.notifyItemChanged(position);
        }
    }

    private void notifyIfValid(int pos) {
        if (pos >= 0 && pos < titles.length) {
            adapter.notifyItemChanged(pos);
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
        if (segEnabled) {
            notifyIfValid(position - 1);
            notifyIfValid(position);
        }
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

    private static int placeOf(int[] places, int row) {
        for (int i = 0; i < places.length; i++) {
            if (places[i] == row) {
                return i;
            }
        }
        return -1;
    }

    /** The rows as they are now, to be laid out in another order. */
    private final class Data {
        final String[] titles = QueueList.this.titles, artists = QueueList.this.artists, albums = QueueList.this.albums;
        final String[] times = QueueList.this.times, covers = QueueList.this.covers;
        final Object[] messages = QueueList.this.messages;
        final boolean[] chosen = QueueList.this.chosen;
        final int current = QueueList.this.current;

        private String[] pick(String[] all, int[] places) {
            String[] out = new String[places.length];
            for (int i = 0; i < out.length; i++) {
                out[i] = all[places[i]];
            }
            return out;
        }

        void show(int[] places) {
            QueueList list = QueueList.this;
            list.titles = pick(titles, places);
            list.artists = pick(artists, places);
            list.albums = pick(albums, places);
            list.times = pick(times, places);
            list.covers = pick(covers, places);
            Object[] own = new Object[places.length];
            boolean[] marks = new boolean[chosen.length == titles.length ? places.length : 0];
            for (int i = 0; i < places.length; i++) {
                own[i] = messages[places[i]];
                if (i < marks.length) {
                    marks[i] = chosen[places[i]];
                }
            }
            list.messages = own;
            list.chosen = marks;
            list.current = placeOf(places, current);
        }
    }

    // -- dragging ----------------------------------------------------------------------------

    private void lift(Holder holder) {
        int at = holder.getAdapterPosition();
        if (!dragEnabled || lifted != null || at < 0 || at >= titles.length || messages.length != titles.length) {
            return;
        }
        removeCallbacks(still);
        DefaultItemAnimator moves = new DefaultItemAnimator();
        moves.setSupportsChangeAnimations(false);
        moves.setMoveDuration(190);
        moves.setAddDuration(150);
        moves.setRemoveDuration(110);
        setItemAnimator(moves);
        lifted = new Data();
        heldPlace = at;
        int count = 0;
        if (chosen.length == titles.length && chosen[at]) {
            for (boolean one : chosen) {
                count += one ? 1 : 0;
            }
        }
        gathered = count > 1 ? chosen.clone() : null;
        gatheredCount = count;
        places = new int[titles.length - (gathered == null ? 0 : count - 1)];
        for (int i = 0, k = 0; i < titles.length; i++) {
            if (gathered == null || !gathered[i] || i == at) {
                places[k++] = i;
            }
        }
        placesAtLift = places.clone();
        liftY = Float.NaN;
        held = holder;
        send(DRAG, 1, 0, null);
        dragger.startDrag(holder);
        performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
        holder.frame.setCornerRadius(Math.max(dp(12), styled ? plateRadius : dp(14)));
        int color = heldColor(at == current);
        holder.plate(color, color);
        raise(true);
        if (gathered != null) {
            lifted.show(places);
            for (int i = gathered.length - 1; i >= 0; i--) {
                if (gathered[i] && i != at) {
                    adapter.notifyItemRemoved(i);
                }
            }
        }
    }

    private void raise(boolean up) {
        if (lifting != null) {
            lifting.cancel();
        }
        final Holder row = held;
        if (row == null) {
            return;
        }
        lifting = ValueAnimator.ofFloat(lift, up ? 1f : 0f);
        lifting.setDuration(up ? 160 : 190);
        lifting.setInterpolator(new DecelerateInterpolator());
        lifting.addUpdateListener(animation -> {
            lift = (Float) animation.getAnimatedValue();
            row.itemView.setScaleX(1f + 0.02f * lift);
            row.itemView.setScaleY(1f + 0.02f * lift);
            row.itemView.setTranslationZ(dpF(8) * lift);
            invalidate();
        });
        lifting.start();
    }

    /** The finger is up and the row has reached its place (or the list is going away). */
    private void settle() {
        Data before = lifted;
        if (before == null) {
            return;
        }
        Holder row = held;
        int at = placeOf(places, heldPlace);
        boolean moved = !Arrays.equals(places, placesAtLift);
        if (lifting != null) {
            lifting.cancel();
        }
        if (row != null) {
            row.itemView.setScaleX(1f);
            row.itemView.setScaleY(1f);
            row.itemView.setTranslationZ(0f);
        }
        int[] now = places;
        if (gathered != null) {
            now = new int[before.titles.length];
            if (moved) {
                int k = 0;
                for (int place : places) {
                    if (place != heldPlace) {
                        now[k++] = place;
                        continue;
                    }
                    for (int i = 0; i < gathered.length; i++) {
                        if (gathered[i]) {
                            now[k++] = i;
                        }
                    }
                }
            } else {
                for (int i = 0; i < now.length; i++) {
                    now[i] = i;
                }
            }
            before.show(now);
            for (int i = 0; i < now.length; i++) {
                if (gathered[now[i]] && now[i] != heldPlace) {
                    adapter.notifyItemInserted(i);
                }
            }
        }
        boolean several = gathered != null;
        int from = heldPlace;
        lifted = null;
        held = null;
        gathered = null;
        gatheredCount = 0;
        lift = 0f;
        adapter.notifyItemRangeChanged(0, titles.length);  // the plates, and the corners of grouped rows
        if (moved && several) {
            StringBuilder order = new StringBuilder();
            for (int place : now) {
                order.append(order.length() == 0 ? "" : ",").append(place);
            }
            send(ORDER, 0, 0, order.toString());
        } else if (moved && from != at) {
            send(MOVED, from, at, null);
        }
        postDelayed(still, 260);
    }

    @SuppressLint("ClickableViewAccessibility")
    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (!feeding && lifted != null) {
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_MOVE) {
                forgetTouch();
                lastTouch = MotionEvent.obtain(event);
                if (Float.isNaN(liftY)) {
                    liftY = event.getY();
                }
                if (!rolling && depth() != 0f) {
                    rolling = true;
                    rollStart = 0;
                    rollRest = 0f;
                    Choreographer.getInstance().postFrameCallback(roll);
                }
            } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                stopRolling();
            }
        }
        return super.onTouchEvent(event);
    }

    /** How deep the finger is in the zone at an edge: -1.4 .. 1.4, up is negative, 0 outside the zones. */
    private float depth() {
        if (lastTouch == null || lifted == null) {
            return 0f;
        }
        float top = getPaddingTop(), bottom = getHeight() - getPaddingBottom(), y = lastTouch.getY();
        float zone = Math.max(1f, Math.min(dpF(120), (bottom - top) * 0.28f));
        // a row lifted inside the zone does not set the list off before the finger moves on to the edge
        if (y < top + zone && y < liftY - dpF(8)) {
            return -Math.min(1.4f, (top + zone - y) / zone);
        }
        if (y > bottom - zone && y > liftY + dpF(8)) {
            return Math.min(1.4f, (y - bottom + zone) / zone);
        }
        return 0f;
    }

    /** One frame of the list going by under the held row, the faster the nearer the finger is to the edge. */
    private void roll(long nanos) {
        float depth = depth();
        if (!rolling || depth == 0f || !canScrollVertically(depth < 0 ? -1 : 1)) {
            rolling = false;
            return;
        }
        if (rollStart == 0) {
            rollStart = rollLast = nanos;
        }
        float seconds = Math.min(0.032f, (nanos - rollLast) / 1e9f);
        rollLast = nanos;
        float ramp = Math.min(1f, 0.25f + (nanos - rollStart) / 5e8f);
        float speed = dpF(60) + dpF(1500) * depth * depth;
        rollRest += Math.signum(depth) * speed * ramp * seconds;
        int by = (int) rollRest;
        rollRest -= by;
        if (by != 0) {
            scrollBy(0, by);
            // the helper looks for the row's new place only when the finger moves: it is told again where the finger is
            MotionEvent same = MotionEvent.obtain(lastTouch);
            feeding = true;
            try {
                super.onTouchEvent(same);
            } finally {
                feeding = false;
                same.recycle();
            }
        }
        Choreographer.getInstance().postFrameCallback(roll);
    }

    private void stopRolling() {
        rolling = false;
        Choreographer.getInstance().removeFrameCallback(roll);
        forgetTouch();
    }

    private void forgetTouch() {
        if (lastTouch != null) {
            lastTouch.recycle();
            lastTouch = null;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        stopRolling();
        super.onDetachedFromWindow();
        if (lifted != null) {
            settle();
        }
    }

    private int dp(float value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private float dpF(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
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
        final LinearLayout texts;
        final TextView title;
        final TextView artist;
        final TextView album;
        final TextView time;
        final ImageView menu;
        final GradientDrawable frame = new GradientDrawable();
        final GradientDrawable coverBack = new GradientDrawable();
        private final float[] segRadii = new float[8];
        private final int[] plateColors = new int[2];
        private int lastTintColor;
        private PorterDuffColorFilter lastTintFilter;
        private boolean wasSegmented;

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
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
                    lift(Holder.this);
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
                    float radius = segEnabled ? dpF(segCompact ? 10f : 12f) : (styled ? coverRadius : dp(8));
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radius);
                }
            });
            cover.setClipToOutline(true);
            LinearLayout.LayoutParams coverParams = new LinearLayout.LayoutParams(dp(56), dp(56));
            coverParams.rightMargin = dp(12);
            row.addView(cover, coverParams);

            FrameLayout middle = new FrameLayout(context);
            texts = new LinearLayout(context);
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

        /** The row's plate. Always as a gradient: GradientDrawable.setColor leaves the shader of an older gradient in
         * its paint, so a row that had played showed its choice as a trace of that gradient. */
        private void plate(int start, int end) {
            frame.setOrientation(GradientDrawable.Orientation.LEFT_RIGHT);
            plateColors[0] = start;
            plateColors[1] = end;
            frame.setColors(plateColors);
        }

        private PorterDuffColorFilter tintFilter(int color) {
            if (lastTintFilter == null || lastTintColor != color) {
                lastTintColor = color;
                lastTintFilter = new PorterDuffColorFilter(color, PorterDuff.Mode.SRC_IN);
            }
            return lastTintFilter;
        }

        private void setButtonSize(View view, int width, int height, int rightMargin) {
            ViewGroup.LayoutParams raw = view.getLayoutParams();
            if (raw instanceof LinearLayout.LayoutParams) {
                LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) raw;
                if (lp.width != width || lp.height != height || lp.rightMargin != rightMargin) {
                    lp.width = width;
                    lp.height = height;
                    lp.rightMargin = rightMargin;
                    view.setLayoutParams(lp);
                }
            } else if (raw != null && (raw.width != width || raw.height != height)) {
                raw.width = width;
                raw.height = height;
                view.setLayoutParams(raw);
            }
        }

        /** M3 Expressive segmented grouped list row: standalone 20dp playing capsule, 20/4dp neighbors, zero borders. */
        private void styleSegmented(int position, boolean playing) {
            wasSegmented = true;
            int count = titles.length;
            int minH = dp(segCompact ? 60f : 72f);
            if (itemView.getMinimumHeight() != minH) {
                itemView.setMinimumHeight(minH);
            }
            int pL = dp(12f);
            int pV = dp(segCompact ? 6f : 8f);
            int pR = dp(8f);
            if (itemView.getPaddingLeft() != pL || itemView.getPaddingTop() != pV
                    || itemView.getPaddingRight() != pR || itemView.getPaddingBottom() != pV) {
                itemView.setPadding(pL, pV, pR, pV);
            }
            int textEndPad = dp(48f);
            if (texts.getPaddingRight() != textEndPad) {
                texts.setPadding(0, 0, textEndPad, 0);
            }
            int cSize = dp(segCompact ? 44f : 52f);
            float cRad = dpF(segCompact ? 10f : 12f);
            LinearLayout.LayoutParams coverParams = (LinearLayout.LayoutParams) cover.getLayoutParams();
            if (coverParams.width != cSize || coverParams.height != cSize) {
                coverParams.width = cSize;
                coverParams.height = cSize;
                cover.setLayoutParams(coverParams);
            }
            cover.invalidateOutline();
            coverBack.setCornerRadius(cRad);

            int btnH = dp(segCompact ? 44f : 48f);
            setButtonSize(handle, dp(32f), btnH, dp(4f));
            LinearLayout.LayoutParams barsLp = (LinearLayout.LayoutParams) bars.getLayoutParams();
            if (barsLp != null && (barsLp.leftMargin != dp(8f) || barsLp.rightMargin != dp(4f)
                    || barsLp.width != dp(20f) || barsLp.height != btnH)) {
                barsLp.width = dp(20f);
                barsLp.height = btnH;
                barsLp.leftMargin = dp(8f);
                barsLp.rightMargin = dp(4f);
                bars.setLayoutParams(barsLp);
            }
            setButtonSize(menu, dp(40f), btnH, 0);

            boolean flat = segSurfaceMid == 0;
            int sideM = dp(16f);
            int topM;
            int botM;
            float topR;
            float botR;
            if (playing) {
                float r20 = dpF(20f);
                topR = r20;
                botR = r20;
                topM = position == 0 ? 0 : dp(4f);
                botM = position == count - 1 ? 0 : dp(4f);
            } else if (flat) {
                float r12 = dpF(12f);
                topR = r12;
                botR = r12;
                topM = 0;
                botM = (position == count - 1 || position + 1 == current) ? 0 : dp(4f);
            } else {
                boolean isFirst = (position == 0) || (position - 1 == current);
                boolean isLast = (position == count - 1) || (position + 1 == current);
                float outer = dpF(20f);
                float inner = dpF(4f);
                topR = isFirst ? outer : inner;
                botR = isLast ? outer : inner;
                topM = 0;
                botM = (position == count - 1 || position + 1 == current) ? 0 : dp(2f);
            }

            RecyclerView.LayoutParams rowParams = (RecyclerView.LayoutParams) itemView.getLayoutParams();
            if (rowParams != null && (rowParams.leftMargin != sideM || rowParams.rightMargin != sideM
                    || rowParams.topMargin != topM || rowParams.bottomMargin != botM)) {
                rowParams.leftMargin = sideM;
                rowParams.rightMargin = sideM;
                rowParams.topMargin = topM;
                rowParams.bottomMargin = botM;
                itemView.setLayoutParams(rowParams);
            }

            segRadii[0] = topR;
            segRadii[1] = topR;
            segRadii[2] = topR;
            segRadii[3] = topR;
            segRadii[4] = botR;
            segRadii[5] = botR;
            segRadii[6] = botR;
            segRadii[7] = botR;
            frame.setCornerRadii(segRadii);
            int bgCol = playing ? segPrimaryContainer : segSurfaceMid;
            plate(bgCol, bgCol);

            int titleCol = playing ? segOnPrimaryContainer : segOnSurface;
            int subCol = playing ? ((segOnPrimaryContainer & 0x00ffffff) | 0xcc000000) : segOnSurfaceVar;
            title.setTextColor(titleCol);
            title.setTypeface(playing ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            artist.setTextColor(subCol);
            album.setTextColor(subCol);
            time.setTextColor(subCol);
        }

        /** Restores ViewHolder metrics and background when switching off M3E segmented mode. */
        private void restoreNonSegmented() {
            wasSegmented = false;
            if (itemView.getMinimumHeight() != 0) {
                itemView.setMinimumHeight(0);
            }
            itemView.setPadding(dp(4), dp(8), dp(8), dp(8));
            if (texts.getPaddingRight() != 0) {
                texts.setPadding(0, 0, 0, 0);
            }
            int cSize = styled ? coverSize : dp(56);
            LinearLayout.LayoutParams coverParams = (LinearLayout.LayoutParams) cover.getLayoutParams();
            if (coverParams.width != cSize || coverParams.height != cSize) {
                coverParams.width = cSize;
                coverParams.height = cSize;
                cover.setLayoutParams(coverParams);
            }
            cover.invalidateOutline();
            coverBack.setCornerRadius(styled ? coverRadius : dp(8));
            int btnH = dp(48);
            setButtonSize(handle, dp(40), btnH, 0);
            LinearLayout.LayoutParams barsLp = (LinearLayout.LayoutParams) bars.getLayoutParams();
            if (barsLp != null && (barsLp.leftMargin != dp(6) || barsLp.rightMargin != 0
                    || barsLp.width != dp(18) || barsLp.height != btnH)) {
                barsLp.width = dp(18);
                barsLp.height = btnH;
                barsLp.leftMargin = dp(6);
                barsLp.rightMargin = 0;
                bars.setLayoutParams(barsLp);
            }
            setButtonSize(menu, dp(44), btnH, 0);
            RecyclerView.LayoutParams rowParams = (RecyclerView.LayoutParams) itemView.getLayoutParams();
            int inset = styled ? plateInset : 0;
            if (rowParams != null && (rowParams.leftMargin != inset || rowParams.rightMargin != inset
                    || rowParams.topMargin != 0 || rowParams.bottomMargin != 0)) {
                rowParams.leftMargin = inset;
                rowParams.rightMargin = inset;
                rowParams.topMargin = 0;
                rowParams.bottomMargin = 0;
                itemView.setLayoutParams(rowParams);
            }
            frame.setCornerRadius(styled ? plateRadius : dp(14));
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
            plate(playing ? plateColor : 0, playing ? plateEnd : 0);
        }

        private TextView line(Context context, int size) {
            TextView view = new TextView(context);
            view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
            view.setIncludeFontPadding(false);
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
                int markColor = segEnabled ? (playing ? segOnPrimaryContainer : accentColor) : accentColor;
                marked.setSpan(new EndlessMark(markColor, itemView.getResources().getDisplayMetrics().density),
                        0, ENDLESS_MARK.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                artist.setText(marked);
            } else {
                artist.setText(author);
            }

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
            if (segEnabled) {
                styleSegmented(position, playing);
            } else {
                if (wasSegmented) {
                    restoreNonSegmented();
                }
                if (styled) {
                    styleRow(playing);
                } else {
                    title.setTextColor(playing ? accentColor : textColor);
                    artist.setTextColor(playing ? accentColor : secondaryColor);
                    album.setTextColor(playing ? accentColor : secondaryColor);
                    time.setTextColor(playing ? accentColor : secondaryColor);
                    // a faint plate of the accent behind the row instead of a frame around it
                    int color = playing ? (accentColor & 0x00ffffff) | 0x2e000000 : 0;
                    plate(color, color);
                }
            }
            frame.setStroke(0, 0);
            if (position < chosen.length && chosen[position]) {
                int color = segEnabled
                        ? ((segPrimaryContainer & 0x00ffffff) | 0x66000000)
                        : ((accentColor & 0x00ffffff) | 0x28000000);
                plate(color, color);
            }
            coverBack.setColor(coverColor);
            int iconTint = segEnabled
                    ? (playing ? segOnPrimaryContainer : segOnSurfaceVar)
                    : (playing ? accentColor : iconColor);
            PorterDuffColorFilter tint = tintFilter(iconTint);
            handle.setImageResource(handleIcon);
            handle.setColorFilter(tint);
            handle.setAlpha(dragEnabled ? 1f : 0.3f);
            menu.setImageResource(menuIcon);
            menu.setColorFilter(tint);
            bars.setVisibility(playing && playsHere ? View.VISIBLE : View.GONE);
            bars.setColor(segEnabled ? segOnPrimaryContainer : accentColor);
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
            if (lifted == null || a < 0 || b < 0 || a >= places.length || b >= places.length) {
                return false;
            }
            int place = places[a];
            if (a < b) {
                System.arraycopy(places, a + 1, places, a, b - a);
            } else {
                System.arraycopy(places, b, places, b + 1, a - b);
            }
            places[b] = place;
            lifted.show(places);
            adapter.notifyItemMoved(a, b);
            if (!rolling) {
                performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
            }
            return true;
        }

        @Override
        public int interpolateOutOfBoundsScroll(RecyclerView recyclerView, int size, int out, int total, long since) {
            return 0;  // roll() does it: by the finger's place, not only once the row hangs over the edge
        }

        @Override
        public long getAnimationDuration(RecyclerView recyclerView, int type, float dx, float dy) {
            return 190;
        }

        @Override
        public void onSelectedChanged(RecyclerView.ViewHolder viewHolder, int state) {
            super.onSelectedChanged(viewHolder, state);
            if (viewHolder == null) {
                stopRolling();
                raise(false);
            }
        }

        @Override
        public void onSwiped(RecyclerView.ViewHolder viewHolder, int direction) {
        }

        @Override
        public void clearView(RecyclerView recyclerView, RecyclerView.ViewHolder viewHolder) {
            super.clearView(recyclerView, viewHolder);
            if (recyclerView.isComputingLayout()) {
                post(QueueList.this::settle);
            } else {
                settle();
            }
        }
    }
}
