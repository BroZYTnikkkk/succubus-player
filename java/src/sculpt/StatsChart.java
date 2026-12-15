// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.util.TypedValue;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.animation.DecelerateInterpolator;
import android.widget.OverScroller;

import java.util.Calendar;
import java.util.HashMap;
import java.util.HashSet;

/**
 * The listening statistics as one strip of time: bars of months, weeks or days, by how far it is pinched; a day
 * pinched wide opens into the stretches of songs it was made of, each as long as the song played and in its
 * cover's color. One finger moves through time, two pinch around the point between them, a double tap goes one
 * step closer (year, month, week, day), a tap picks a bar or a song and holding the finger down drags the choice.
 * Flung, it flies as far as the swipe throws it and lands on a bar's edge (flingTo); pinched and let go while
 * pinching, it zooms on as fast and lands on a day, a week, a month or a year (pinchEnd); let go slowly after either,
 * it stays where the fingers left it.
 *
 * Every bar and stretch is in the theme's accent (BroNik 2026-12-11: the covers' colors looked off), the picked one
 * brighter; next to each other two songs differ by shade.
 *
 * Python owns the data and gets events through a Handler.Callback: SELECT (obj "bar START END", "song START END ID"
 * or null), VIEW (obj "START END"; arg1 1 while the strip moves, 0 once it comes to rest) and NEED (arg1 = year * 100 + month: that month's
 * stretches are wanted). Times are seconds since the epoch.
 */
public class StatsChart extends View {
    public static final int SELECT = 1;
    public static final int VIEW = 2;
    public static final int NEED = 3;

    private static final long DAY = 86400L;
    private static final double MIN_SPAN = 20 * 60;
    private static final double MAX_SPAN = 6 * 366 * DAY;
    private static final double SNAP = Math.log(1.25);  // how near a level the strip must be let go to settle on it

    // -- the data ---------------------------------------------------------------------

    private static final class Units {
        long[] start = new long[0];
        long[] end = new long[0];
        float[] seconds = new float[0];
        int[] color = new int[0];
    }

    private static final class Stretches {
        long[] start;
        float[] length;
        int[] song;
    }

    private final Units days = new Units();
    private final Units weeks = new Units();
    private final Units months = new Units();
    private final HashMap<Integer, Stretches> stretches = new HashMap<>();
    private final HashSet<Integer> asked = new HashSet<>();
    private final HashMap<Integer, Long> arrived = new HashMap<>();
    private static final long FADE_MS = 320;
    private String[] titles = new String[0];
    private int[] songColors = new int[0];

    private String[] weekdays = {"Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"};
    private String[] shortMonths = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"};
    private String hourUnit = "h";
    private String minuteUnit = "min";
    private String secondUnit = "s";

    private int textColor = 0xffffffff;
    private int mutedColor = 0x99ffffff;
    private int backColor = 0xff000000;
    private int accentColor = 0xffffffff;

    // -- the view: [t0, t0 + span) seconds across the width -----------------------------

    private double t0;
    private double span = 7 * DAY;
    private double shownMax = -1;

    private int selKind;  // 0 nothing, 1 a bar, 2 a song's stretch
    private long selStart;
    private long selEnd;
    private int selSong = -1;

    private final Handler.Callback events;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint words = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint unitWords = new Paint(Paint.ANTI_ALIAS_FLAG);  // the scale's "мин", "ч" under its numbers
    private final Paint bubbleWords = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final Calendar calendar = Calendar.getInstance();

    private final ScaleGestureDetector scaler;
    private final GestureDetector detector;
    private final OverScroller scroller;
    private final int touchSlop;
    private boolean dragging;
    private boolean scaling;
    private boolean scrubbing;
    private float fingerX = -1;  // while a held finger drags the choice: a line through it, its songs lit
    private long grownAt = -1;  // when the first bars came: they rise from the floor, left to right
    private long pickedAt;  // when the choice last changed: the bubble grows in
    private static final long GROW_MS = 520;
    private static final long BUBBLE_MS = 160;
    private boolean released;
    private float downX;
    private float downY;
    private float lastFocus;
    private double flingT0;
    private double zoomSpeed;  // how fast the pinch changed the span at the end: log of the span per second
    private long zoomAt;
    private ValueAnimator settler;

    private final Runnable sendSelection = this::sendSelection;

    // -- what Python calls ------------------------------------------------------------
    //
    // Python never holds a StatsChart (see QueueList): it lives inside a FrameLayout Python owns.

    public static void attach(Context context, Handler.Callback events, ViewGroup holder) {
        // a strip on the left for the time scale's words (drawGrid): the chart starts after it and draws them into it
        android.widget.FrameLayout.LayoutParams at = new android.widget.FrameLayout.LayoutParams(-1, -1);
        at.leftMargin = Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, GUTTER_DP,
                context.getResources().getDisplayMetrics()));
        holder.setClipChildren(false);
        holder.addView(new StatsChart(context, events), at);
    }

    private static StatsChart in(ViewGroup holder) {
        for (int i = 0; i < holder.getChildCount(); i++) {
            if (holder.getChildAt(i) instanceof StatsChart) {
                return (StatsChart) holder.getChildAt(i);
            }
        }
        return null;
    }

    /** One kind of bars (0 days, 1 weeks, 2 months): where each starts and ends, its seconds and its color. */
    public static void units(ViewGroup holder, int kind, long[] start, long[] end, float[] seconds, int[] color) {
        StatsChart chart = in(holder);
        if (chart == null) {
            return;
        }
        Units units = kind == 0 ? chart.days : kind == 1 ? chart.weeks : chart.months;
        if (units.start.length == 0 && start.length > 0 && chart.grownAt < 0) {
            chart.grownAt = android.os.SystemClock.uptimeMillis();
        }
        units.start = start;
        units.end = end;
        units.seconds = seconds;
        units.color = color;
        chart.invalidate();
    }

    public static void songs(ViewGroup holder, String[] titles, int[] colors) {
        StatsChart chart = in(holder);
        if (chart != null) {
            chart.titles = titles;
            chart.songColors = colors;
            chart.invalidate();
        }
    }

    /** One month's stretches of listening, in the order they started. */
    public static void stretches(ViewGroup holder, int month, long[] start, float[] length, int[] song) {
        StatsChart chart = in(holder);
        if (chart != null) {
            Stretches kept = new Stretches();
            kept.start = start;
            kept.length = length;
            kept.song = song;
            if (!chart.stretches.containsKey(month)) {
                chart.arrived.put(month, android.os.SystemClock.uptimeMillis());  // new: it fades in, not pops
            }
            chart.stretches.put(month, kept);
            chart.asked.add(month);
            chart.invalidate();
        }
    }

    /** The stretches Python has are no longer all there are (music played since): asked for again when seen. */
    public static void forget(ViewGroup holder, int month) {
        StatsChart chart = in(holder);
        if (chart != null) {
            chart.asked.remove(month);
            chart.invalidate();
        }
    }

    public static void names(ViewGroup holder, String[] weekdays, String[] shortMonths, String hour, String minute, String second) {
        StatsChart chart = in(holder);
        if (chart != null) {
            chart.weekdays = weekdays;
            chart.shortMonths = shortMonths;
            chart.hourUnit = hour;
            chart.minuteUnit = minute;
            chart.secondUnit = second;
            chart.fitGutter();
            chart.invalidate();
        }
    }

    /**
     * The strip for the scale's words as wide as the widest of them in this language, measured with the paint they
     * are drawn with; set once, when the words are known (a layout pass reaches the player's sheet).
     */
    private void fitGutter() {
        // a number over its unit (BroNik 2026-12-15): the strip is as wide as the wider of the two, not of both
        float widest = Math.max(unitWords.measureText(hourUnit), unitWords.measureText(minuteUnit));
        for (int value : GRID_STEPS) {
            for (int k = 1; k <= 3; k++) {
                int amount = k * value;
                widest = Math.max(widest, words.measureText(String.valueOf(value >= 3600 ? amount / 3600 : amount / 60)));
            }
        }
        int wanted = Math.round(widest + dp(GUTTER_GAP_DP + 2));
        ViewGroup.LayoutParams params = getLayoutParams();
        if (params instanceof ViewGroup.MarginLayoutParams) {
            ViewGroup.MarginLayoutParams margins = (ViewGroup.MarginLayoutParams) params;
            if (Math.abs(margins.leftMargin - wanted) > 1) {
                margins.leftMargin = wanted;
                setLayoutParams(margins);
            }
        }
    }

    public static void colors(ViewGroup holder, int text, int muted, int back, int accent) {
        StatsChart chart = in(holder);
        if (chart != null) {
            chart.accentColor = accent;
            chart.textColor = text;
            chart.mutedColor = muted;
            chart.backColor = back;
            chart.invalidate();
        }
    }

    public static void show(ViewGroup holder, long start, long end, boolean animate) {
        StatsChart chart = in(holder);
        if (chart != null) {
            if (animate) {
                chart.animateTo(start, end - start);
            } else {
                chart.t0 = start;
                chart.span = end - start;
                chart.invalidate();
            }
        }
    }

    public static void clear(ViewGroup holder) {
        StatsChart chart = in(holder);
        if (chart != null) {
            chart.selKind = 0;
            chart.invalidate();
        }
    }

    // -- the view -----------------------------------------------------------------------

    public StatsChart(Context context, Handler.Callback events) {
        super(context);
        this.events = events;
        touchSlop = ViewConfiguration.get(context).getScaledTouchSlop();
        scroller = new OverScroller(context);
        words.setTextSize(sp(11));
        unitWords.setTextSize(sp(10));
        unitWords.setTextAlign(Paint.Align.RIGHT);
        bubbleWords.setTextSize(sp(12));
        bubbleWords.setFakeBoldText(true);
        line.setStrokeWidth(Math.max(1, dp(1)));
        scaler = new ScaleGestureDetector(context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override
            public boolean onScaleBegin(ScaleGestureDetector detector) {
                scaling = true;
                stopMoving();
                lastFocus = detector.getFocusX();
                zoomSpeed = 0;
                zoomAt = detector.getEventTime();
                claim(true);
                return true;
            }

            @Override
            public boolean onScale(ScaleGestureDetector detector) {
                float focus = detector.getFocusX();
                double width = Math.max(1, getWidth());
                double at = t0 + focus / width * span;
                double next = clampSpan(span / Math.max(0.2f, detector.getScaleFactor()));
                long now = detector.getEventTime();
                long dt = now - zoomAt;
                if (dt > 0) {
                    double speed = Math.log(next / span) * 1000.0 / dt;  // in e-folds of the span per second
                    zoomSpeed = zoomSpeed * 0.5 + speed * 0.5;
                }
                zoomAt = now;
                t0 = at - focus / width * next - (focus - lastFocus) / width * next;
                span = next;
                lastFocus = focus;
                clampView();
                invalidate();
                return true;
            }
        });
        scaler.setQuickScaleEnabled(false);
        detector = new GestureDetector(context, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onDown(MotionEvent e) {
                return true;
            }

            @Override
            public boolean onSingleTapConfirmed(MotionEvent e) {
                tap(e.getX());
                return true;
            }

            @Override
            public boolean onDoubleTap(MotionEvent e) {
                // on a bar one step closer; on empty space one step back out (BroNik 2026-12-15)
                if (emptyAt(e.getX(), e.getY())) {
                    farther(e.getX());
                } else {
                    closer(e.getX());
                }
                return true;
            }

            @Override
            public void onLongPress(MotionEvent e) {
                if (scaling || dragging) {
                    return;
                }
                scrubbing = true;
                fingerX = e.getX();
                claim(true);
                performHapticFeedback(0);
                pick(e.getX(), false);
                invalidate();
            }

            @Override
            public boolean onFling(MotionEvent e1, MotionEvent e2, float vx, float vy) {
                if (scaling || scrubbing || !dragging) {
                    return false;
                }
                flingTo(vx);
                return true;
            }
        });
        long today = dayStart(System.currentTimeMillis() / 1000L);
        calendar.setTimeInMillis(today * 1000L);
        int back = (calendar.get(Calendar.DAY_OF_WEEK) + 5) % 7;
        t0 = today - back * DAY;
        span = 7 * DAY;
    }

    private float dp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private float sp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, value, getResources().getDisplayMetrics());
    }

    private void claim(boolean mine) {
        ViewParent parent = getParent();
        while (parent != null) {
            parent.requestDisallowInterceptTouchEvent(mine);
            parent = parent.getParent();
        }
    }

    // -- touch --------------------------------------------------------------------------

    /** The strip moves through time sideways: whoever pages with sideways drags leaves them to it. */
    @Override
    public boolean canScrollHorizontally(int direction) {
        return true;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        scaler.onTouchEvent(event);
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            stopMoving();
            dragging = false;
            scaling = false;
            scrubbing = false;
            released = false;
            downX = event.getX();
            downY = event.getY();
            lastFocus = downX;
            claim(true);
        }
        if (action == MotionEvent.ACTION_MOVE && !scaling) {
            float x = event.getX();
            if (scrubbing) {
                fingerX = x;
                pick(x, false);
                invalidate();
            } else if (!dragging && event.getPointerCount() == 1) {
                float dx = Math.abs(x - downX);
                float dy = Math.abs(event.getY() - downY);
                if (dy > touchSlop && dy > dx) {
                    claim(false);  // up and down belong to the page around the strip
                    detector.onTouchEvent(cancel(event));
                    return false;
                }
                if (dx > touchSlop) {
                    dragging = true;
                    lastFocus = x;
                }
            }
            if (dragging && event.getPointerCount() == 1) {
                t0 -= (x - lastFocus) / Math.max(1.0, getWidth()) * span;
                lastFocus = x;
                clampView();
                invalidate();
            }
        }
        if (action == MotionEvent.ACTION_POINTER_UP) {
            // the finger that stays goes on moving the strip from where it is, without a jump
            int left = event.getActionIndex() == 0 ? 1 : 0;
            lastFocus = event.getX(left);
        }
        boolean handled = detector.onTouchEvent(event);
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            claim(false);
            if (scrubbing) {
                scrubbing = false;
                fingerX = -1;
                invalidate();
                main.removeCallbacks(sendSelection);
                sendSelection();
            }
            // a pinch settles on a level; a drag let go slowly stays where the finger left it (BroNik 2026-12-15),
            // only a fling settles, once it runs out (computeScroll)
            boolean flinging = !scroller.isFinished() || settler != null;
            if (scaling && !flinging) {
                pinchEnd();
            } else if (dragging && !flinging) {
                sendView();
            }
            dragging = false;
            scaling = false;
        }
        return handled || true;
    }

    private static MotionEvent cancel(MotionEvent event) {
        MotionEvent copy = MotionEvent.obtain(event);
        copy.setAction(MotionEvent.ACTION_CANCEL);
        return copy;
    }

    private void stopMoving() {
        if (!scroller.isFinished()) {
            scroller.forceFinished(true);
        }
        if (settler != null) {
            settler.cancel();
            settler = null;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        super.onDetachedFromWindow();
        stopMoving();
        main.removeCallbacksAndMessages(null);
    }

    @Override
    public void computeScroll() {
        if (scroller.isFinished()) {
            return;
        }
        if (scroller.computeScrollOffset()) {
            t0 = flingT0 + scroller.getCurrX() / Math.max(1.0, getWidth()) * span;
            if (clampView()) {
                scroller.forceFinished(true);
            }
            postInvalidateOnAnimation();
        }
        if (scroller.isFinished() && !released) {
            released = true;
            settle();
        }
    }

    private double clampSpan(double value) {
        return Math.max(MIN_SPAN, Math.min(MAX_SPAN, value));
    }

    /** Keeps some of the strip on the time that has data: true when it had to stop. */
    private boolean clampView() {
        double now = System.currentTimeMillis() / 1000.0;
        double first = days.start.length > 0 ? days.start[0] : now - 7 * DAY;
        double latest = Math.max(now, endOf(7, (long) now)) - span * 0.15;
        double earliest = first - span * 0.85;
        if (t0 > latest) {
            t0 = latest;
            return true;
        }
        if (t0 < earliest) {
            t0 = earliest;
            return true;
        }
        return false;
    }

    /** Let go: near a year, a month, a week or a day the strip settles on exactly one, else it stays as it is. */
    private void settle() {
        long middle = (long) (t0 + span / 2);
        int[] levels = {365, 30, 7, 1};
        for (int level : levels) {
            long start = startOf(level, middle);
            long length = endOf(level, middle) - start;
            if (Math.abs(Math.log(span / length)) < SNAP) {
                animateTo(start, length);
                return;
            }
        }
        sendView();
    }

    /**
     * A fling (BroNik 2026-12-15): the strip flies as far as the swipe throws it, at most two screens, and lands on
     * the nearest bar's edge, a day in a week, a week in a month. A light swipe moves to the next day, a strong one a
     * week or two. It starts at the finger's speed and slows down to rest.
     */
    private void flingTo(float vx) {
        int width = Math.max(1, getWidth());
        double perPx = span / width;
        scroller.fling(0, 0, (int) -vx, 0, -100000000, 100000000, 0, 0);
        double travel = scroller.getFinalX() * perPx;  // how far the platform's friction would carry it
        scroller.forceFinished(true);
        travel = Math.max(-2 * span, Math.min(2 * span, travel));
        double length = span;
        long middle = (long) (t0 + span / 2);
        for (int level : new int[]{365, 30, 7, 1}) {
            long start = startOf(level, middle);
            long whole = endOf(level, middle) - start;
            if (Math.abs(Math.log(span / whole)) < SNAP) {
                length = whole;  // near a week (a month...): it lands as exactly one
                break;
            }
        }
        int unit = length > 100 * DAY ? 30 : length > 10 * DAY ? 7 : length > 1.5 * DAY ? 1 : 0;
        double target = t0 + travel;
        if (unit == 0) {
            target = Math.round(target / 3600.0) * 3600.0;  // within a day: on the hour
        } else {
            long at = (long) target;
            long a = startOf(unit, at);
            long b = endOf(unit, at);
            target = target - a < b - target ? a : b;
        }
        double kept = t0;
        double keptSpan = span;
        t0 = target;
        span = length;
        clampView();
        target = t0;
        t0 = kept;
        span = keptSpan;
        double speed = Math.abs(vx) * perPx;  // seconds of time per second
        double distance = Math.abs(target - t0);
        // a decelerate curve of factor 1 starts at twice distance / duration: at the finger's speed
        long duration = speed > 0 ? (long) (2000 * distance / speed) : 300;
        animateTo(target, length, Math.max(220, Math.min(900, duration)), 1f);
    }

    /**
     * A pinch let go (BroNik 2026-12-15, as the fling): held still at the end, the strip stays as it is; let go
     * while still pinching, it goes on as fast as the fingers went and lands on the nearest of a day, a week, a month
     * and a year from where the pinch would carry it, around the period under the fingers. Closer than a day it only
     * glides on.
     */
    private void pinchEnd() {
        long idle = android.os.SystemClock.uptimeMillis() - zoomAt;
        double speed = idle > 90 ? 0 : zoomSpeed;
        if (Math.abs(speed) < 0.8) {
            sendView();
            return;
        }
        double travel = Math.max(-Math.log(6), Math.min(Math.log(6), speed * 0.28));
        double wanted = clampSpan(span * Math.exp(travel));
        double width = Math.max(1, getWidth());
        long at = (long) (t0 + lastFocus / width * span);
        long duration = (long) (2000 * Math.abs(Math.log(wanted / span)) / Math.abs(speed));
        duration = Math.max(220, Math.min(700, duration));
        if (wanted < 0.7 * DAY) {
            animateTo(at - wanted * lastFocus / width, wanted, duration, 1f);
            return;
        }
        int best = 1;
        double closest = Double.MAX_VALUE;
        for (int level : new int[]{1, 7, 30, 365}) {
            long length = endOf(level, at) - startOf(level, at);
            double off = Math.abs(Math.log(wanted / length));
            if (off < closest) {
                closest = off;
                best = level;
            }
        }
        long start = startOf(best, at);
        animateTo(start, endOf(best, at) - start, duration, 1f);
    }

    /** Nothing played under the point: no bar there (or above its top), no song in an opened day's slice. */
    private boolean emptyAt(float x, float y) {
        double at = t0 + x / Math.max(1.0, getWidth()) * span;
        if (openness() > 0.5f) {
            long size = bucket();
            long day = dayStart((long) at);
            long a = day + ((long) at - day) / size * size;
            return playedIn(a, a + size) <= 0;
        }
        Units units = mainUnits();
        int index = unitAt(units, (long) at);
        if (index < 0 || units.seconds[index] <= 0 || shownMax <= 0) {
            return true;
        }
        float top = laneTop();
        float bottom = laneBottom();
        float h = (float) (units.seconds[index] / shownMax) * (bottom - top);
        return y < bottom - h - dp(12);  // a little above the bar still counts as the bar
    }

    /** A double tap on empty space: one step out, onto the week, month or year around the finger; hours go to the day. */
    private void farther(float x) {
        long at = (long) (t0 + x / Math.max(1.0, getWidth()) * span);
        int level = span > 200 * DAY ? 0 : span > 20 * DAY ? 365 : span > 3 * DAY ? 30 : span > 0.7 * DAY ? 7 : 1;
        if (level == 0) {
            return;  // a year or more: nothing wider to go to
        }
        long start = startOf(level, at);
        animateTo(start, endOf(level, at) - start);
    }

    /** A double tap: one step closer, onto the month, week or day under the finger; past a day, three times closer. */
    private void closer(float x) {
        long at = (long) (t0 + x / Math.max(1.0, getWidth()) * span);
        int level = span > 100 * DAY ? 30 : span > 10 * DAY ? 7 : span > 1.5 * DAY ? 1 : 0;
        if (level == 0) {
            double next = clampSpan(span / 3);
            animateTo(at - next * x / Math.max(1.0, getWidth()), next);
            return;
        }
        long start = startOf(level, at);
        animateTo(start, endOf(level, at) - start);
    }

    private void animateTo(double start, double length) {
        animateTo(start, length, 260, 1.6f);
    }

    private void animateTo(double start, double length, long duration, float ease) {
        stopMoving();
        final double fromT0 = t0;
        final double fromLog = Math.log(span);
        final double toLog = Math.log(clampSpan(length));
        final double toT0 = start;
        settler = ValueAnimator.ofFloat(0f, 1f);
        settler.setDuration(duration);
        settler.setInterpolator(new DecelerateInterpolator(ease));
        settler.addUpdateListener(animation -> {
            float f = (float) animation.getAnimatedValue();
            span = Math.exp(fromLog + (toLog - fromLog) * f);
            t0 = fromT0 + (toT0 - fromT0) * f;
            invalidate();
        });
        settler.addListener(new android.animation.AnimatorListenerAdapter() {
            boolean cancelled;

            @Override
            public void onAnimationCancel(android.animation.Animator animation) {
                cancelled = true;
            }

            @Override
            public void onAnimationEnd(android.animation.Animator animation) {
                if (settler == animation) {
                    settler = null;  // at rest: no longer moving
                }
                if (!cancelled) {
                    sendView();
                }
            }
        });
        settler.start();
    }

    // -- choosing --------------------------------------------------------------------

    private void tap(float x) {
        int kind = selKind;
        long start = selStart;
        int song = selSong;
        pick(x, true);
        if (selKind != 0 && selKind == kind && selStart == start && selSong == song) {
            selKind = 0;  // the same again: let go of it
            invalidate();
        }
        main.removeCallbacks(sendSelection);
        sendSelection();
    }

    /** Picks what is under x: a song's stretch when the day is open, else the bar. */
    private void pick(float x, boolean now) {
        double width = Math.max(1, getWidth());
        double at = t0 + x / width * span;
        int oldKind = selKind;
        long oldStart = selStart;
        int oldSong = selSong;
        selKind = 0;
        if (openness() > 0.5f) {
            long size = bucket();
            long day = dayStart((long) at);
            long a = day + ((long) at - day) / size * size;
            if (playedIn(a, a + size) > 0) {
                selKind = 1;
                selStart = a;
                selEnd = a + size;
                selSong = -1;
            }
        } else {
            Units units = mainUnits();
            int index = unitAt(units, (long) at);
            if (index >= 0 && units.seconds[index] > 0) {
                selKind = 1;
                selStart = units.start[index];
                selEnd = units.end[index];
                selSong = -1;
            }
        }
        if (selKind != oldKind || selStart != oldStart || selSong != oldSong) {
            pickedAt = android.os.SystemClock.uptimeMillis();
            if (!now && selKind != 0) {
                performHapticFeedback(4);  // a light tick as the finger moves onto the next one
            }
            invalidate();
            if (!now) {
                main.removeCallbacks(sendSelection);
                main.postDelayed(sendSelection, 140);
            }
        }
    }

    private void sendSelection() {
        String what = null;
        if (selKind == 1) {
            what = "bar " + selStart + " " + selEnd;
        } else if (selKind == 2) {
            what = "song " + selStart + " " + selEnd + " " + selSong;
        }
        send(SELECT, 0, what);
    }

    private void sendView() {
        main.removeCallbacks(liveCheck);
        livePosted = false;  // its post is gone with it: the next move posts again
        liveT0 = Double.NaN;
        send(VIEW, 0, Math.round(t0) + " " + Math.round(t0 + span));
    }

    // -- what is in sight while the strip moves --------------------------------------
    // The rows under the chart follow the strip as it moves, not only once it rests: the window in sight is told at
    // most every LIVE_MS, once it has moved by a fortieth of itself.

    private static final long LIVE_MS = 200;
    private double liveT0 = Double.NaN;
    private double liveSpan;
    private long liveSent;
    private boolean livePosted;
    private final Runnable liveCheck = this::live;

    private boolean moving() {
        return dragging || scaling || !scroller.isFinished() || settler != null;
    }

    private void live() {
        livePosted = false;
        if (!moving() || days.start.length == 0) {
            return;
        }
        if (!Double.isNaN(liveT0) && Math.abs(t0 - liveT0) < span / 40 && Math.abs(Math.log(span / liveSpan)) < 0.03) {
            return;
        }
        long now = android.os.SystemClock.uptimeMillis();
        if (now - liveSent < LIVE_MS) {
            main.removeCallbacks(liveCheck);
            main.postDelayed(liveCheck, LIVE_MS - (now - liveSent));
            return;
        }
        main.removeCallbacks(liveCheck);
        liveT0 = t0;
        liveSpan = span;
        liveSent = now;
        send(VIEW, 1, Math.round(t0) + " " + Math.round(t0 + span));  // arg1 1: still moving
    }

    private void send(int what, int arg1, Object obj) {
        if (events == null) {
            return;
        }
        Message message = Message.obtain();
        message.what = what;
        message.arg1 = arg1;
        message.obj = obj;
        try {
            events.handleMessage(message);
        } catch (Throwable ignored) {
        }
    }

    // -- levels -------------------------------------------------------------------------

    private float dayPx() {
        return (float) (DAY / span * getWidth());
    }

    private static float clamp01(float value) {
        return value < 0 ? 0 : value > 1 ? 1 : value;
    }

    /** 0 while days are bars, 1 once a day is wide open into its songs. */
    private float openness() {
        return clamp01((dayPx() - dp(90)) / dp(110));
    }

    private float dayShare() {
        return clamp01((dayPx() - dp(5)) / dp(3));
    }

    private float weekShare() {
        // from 1.6 dp a day: a year on a wide screen (540 dp, BroNik's) is 1.4 dp a day and must be months only,
        // weeks showed through them faintly (2026-12-15)
        return clamp01((dayPx() - dp(1.6f)) / dp(1.0f)) * (1 - dayShare());
    }

    private Units mainUnits() {
        float d = dayShare();
        float w = weekShare();
        float m = 1 - d - w;
        return d >= w && d >= m ? days : w >= m ? weeks : months;
    }

    private static int unitAt(Units units, long at) {
        int lo = 0;
        int hi = units.start.length - 1;
        while (lo <= hi) {
            int mid = (lo + hi) >>> 1;
            if (units.end[mid] <= at) {
                lo = mid + 1;
            } else if (units.start[mid] > at) {
                hi = mid - 1;
            } else {
                return mid;
            }
        }
        return -1;
    }

    private static int firstVisible(Units units, double from) {
        int lo = 0;
        int hi = units.end.length;
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (units.end[mid] <= from) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        return lo;
    }

    private static int firstEnding(Stretches month, long from) {
        int lo = 0;
        int hi = month.start.length;
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (month.start[mid] < from) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        return Math.max(0, lo - 1);
    }

    // -- calendar -------------------------------------------------------------------

    private long dayStart(long at) {
        calendar.setTimeInMillis(at * 1000L);
        calendar.set(Calendar.HOUR_OF_DAY, 0);
        calendar.set(Calendar.MINUTE, 0);
        calendar.set(Calendar.SECOND, 0);
        calendar.set(Calendar.MILLISECOND, 0);
        return calendar.getTimeInMillis() / 1000L;
    }

    /** The start of the year (365), month (30), week (7, from Monday) or day (1) that `at` is in. */
    private long startOf(int level, long at) {
        dayStart(at);
        if (level == 7) {
            int back = (calendar.get(Calendar.DAY_OF_WEEK) + 5) % 7;
            calendar.add(Calendar.DAY_OF_MONTH, -back);
        } else if (level == 30) {
            calendar.set(Calendar.DAY_OF_MONTH, 1);
        } else if (level == 365) {
            calendar.set(Calendar.DAY_OF_YEAR, 1);
        }
        return calendar.getTimeInMillis() / 1000L;
    }

    private long endOf(int level, long at) {
        startOf(level, at);
        if (level == 7) {
            calendar.add(Calendar.DAY_OF_MONTH, 7);
        } else if (level == 30) {
            calendar.add(Calendar.MONTH, 1);
        } else if (level == 365) {
            calendar.add(Calendar.YEAR, 1);
        } else {
            calendar.add(Calendar.DAY_OF_MONTH, 1);
        }
        return calendar.getTimeInMillis() / 1000L;
    }

    private int monthKey(long at) {
        calendar.setTimeInMillis(at * 1000L);
        return calendar.get(Calendar.YEAR) * 100 + calendar.get(Calendar.MONTH) + 1;
    }

    // -- drawing ---------------------------------------------------------------------

    private float laneTop() {
        return dp(34);  // room for the bubble over the tallest bar
    }

    private float laneBottom() {
        return getHeight() - dp(22);
    }

    private float x(double at) {
        return (float) ((at - t0) / span * getWidth());
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int width = getWidth();
        if (width <= 0 || span <= 0) {
            return;
        }
        if (moving() && !livePosted) {
            livePosted = true;  // told after this frame: the rows below change outside of drawing
            main.post(liveCheck);
        }
        float top = laneTop();
        float bottom = laneBottom();
        float d = dayShare();
        float w = weekShare();
        float m = Math.max(0, 1 - d - w);
        float open = openness();
        canvas.save();
        canvas.clipRect(0, 0, width, getHeight());  // the parent lets the scale's words out on the left, not the bars

        // the tallest bar of the main kind in sight sets the scale; it follows smoothly as the strip moves
        Units main = mainUnits();
        float target = 0;
        for (int i = firstVisible(main, t0); i < main.start.length && main.start[i] < t0 + span; i++) {
            target = Math.max(target, main.seconds[i]);
        }
        if (target <= 0) {
            target = 1;
        }
        if (shownMax <= 0) {
            shownMax = target;
        } else if (Math.abs(shownMax - target) > target * 0.01) {
            shownMax += (target - shownMax) * 0.22;
            postInvalidateOnAnimation();
        } else {
            shownMax = target;
        }

        // the grid: a hairline at the bottom
        line.setColor(withAlpha(mutedColor, 60));
        canvas.drawLine(0, bottom, width, bottom, line);
        drawGrid(canvas, top, bottom, open);
        drawTicks(canvas, top, bottom, open);

        if (m > 0.01f) {
            drawBars(canvas, months, m, top, bottom, 0);
        }
        if (w > 0.01f) {
            drawBars(canvas, weeks, w, top, bottom, 0);
        }
        if (d > 0.01f) {
            drawBars(canvas, days, d * (1 - open), top, bottom, open);
            if (open > 0.01f) {
                drawPoints(canvas, open, top, bottom);
            }
        }
        drawFinger(canvas, top, bottom);
        drawBubble(canvas, top, bottom, open);
        canvas.restore();
        drawGridWords(canvas, top, bottom, open);
    }

    // the time scale (BroNik 2026-12-15): two or three faint lines with how long they stand for, on the bars' scale
    private static final float GUTTER_DP = 30;  // until fitGutter measures the words
    private static final float GUTTER_GAP_DP = 5;  // between a word and the chart
    private static final int[] GRID_STEPS = {60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400};

    private int gridStep(float open) {
        if (1 - open < 0.02f || shownMax <= 60) {
            return 0;  // a day opened into its songs has its own scale
        }
        for (int candidate : GRID_STEPS) {
            if (shownMax / candidate <= 3) {
                return candidate;
            }
        }
        return GRID_STEPS[GRID_STEPS.length - 1];
    }

    private void drawGrid(Canvas canvas, float top, float bottom, float open) {
        int step = gridStep(open);
        if (step == 0) {
            return;
        }
        float lane = bottom - top;
        line.setColor(withAlpha(mutedColor, (int) (30 * (1 - open))));
        for (int k = 1; k * step <= shownMax; k++) {
            float y = bottom - (float) (k * step / shownMax) * lane;
            canvas.drawLine(0, y, getWidth(), y, line);
        }
    }

    /** The scale's words, in the strip left of the chart (outside its clip): never over a bar. */
    private void drawGridWords(Canvas canvas, float top, float bottom, float open) {
        int step = gridStep(open);
        if (step == 0) {
            return;
        }
        float lane = bottom - top;
        int color = withAlpha(mutedColor, (int) (Color.alpha(mutedColor) * (1 - open)));
        words.setColor(color);
        words.setTextAlign(Paint.Align.RIGHT);
        unitWords.setColor(color);
        float under = -unitWords.getFontMetrics().ascent;
        float right = -dp(GUTTER_GAP_DP);
        for (int k = 1; k * step <= shownMax; k++) {
            float y = bottom - (float) (k * step / shownMax) * lane;
            int value = k * step;
            // the number just over its line, the unit just under it
            // the step picks the unit: half hours stay minutes (90), whole hours are hours
            boolean hours = step >= 3600;
            canvas.drawText(String.valueOf(hours ? value / 3600 : value / 60), right, y - dp(2), words);
            canvas.drawText(hours ? hourUnit : minuteUnit, right, y + dp(1) + under, unitWords);
        }
    }

    private int shade(boolean chosen, boolean second) {
        int alpha = chosen ? 255 : selKind != 0 ? 70 : 150;
        if (second && !chosen) {
            alpha = alpha * 2 / 3;
        }
        return withAlpha(accentColor, alpha);
    }

    private static int withAlpha(int color, int alpha) {
        return (color & 0x00ffffff) | (Math.max(0, Math.min(255, alpha)) << 24);
    }

    private boolean chosen(long start, long end) {
        if (selKind == 0) {
            return false;
        }
        return start < selEnd && end > selStart && (selKind == 1 || start >= selStart - 1);
    }

    private void drawBars(Canvas canvas, Units units, float alpha, float top, float bottom, float open) {
        float lane = bottom - top;
        float radius = dp(4);
        float stub = dp(2);
        for (int i = firstVisible(units, t0); i < units.start.length && units.start[i] < t0 + span; i++) {
            float left = x(units.start[i]);
            float right = x(units.end[i]);
            float slot = right - left;
            float inset = slot * 0.16f;
            float l = left + inset;
            float r = right - inset;
            if (r - l < 1) {
                r = l + 1;
            }
            float value = units.seconds[i];
            float h = value > 0 ? Math.max(stub * 1.5f, (float) (value / shownMax) * lane) : stub;
            h *= rise((left + right) / 2);
            if (open > 0) {
                h = h + (lane - h) * open;  // the day's bar grows into the lane its songs will fill
            }
            boolean picked = chosen(units.start[i], units.end[i]);
            int color = value > 0 ? shade(picked, false) : withAlpha(mutedColor, 50);
            fill.setColor(withAlpha(color, (int) (Color.alpha(color) * alpha)));
            topRounded(canvas, l, bottom - h, r, bottom, Math.min(radius, (r - l) / 2));
        }
    }

    // the day as points: how many minutes played in each hour (each half hour, quarter... when pinched closer),
    // joined by short lines that stop before the points, as the statistics drew them before (BroNik 2026-12-11)
    private static final long[] BUCKETS = {300, 600, 900, 1800, 3600};
    private final float[] bucketValues = new float[512];
    private double shownPointMax = -1;

    private long bucket() {
        double perPx = span / Math.max(1, getWidth());
        for (long size : BUCKETS) {
            if (size / perPx >= dp(13)) {
                return size;
            }
        }
        return 3600;
    }

    /** The first bucket in sight's start and how many there are; their seconds are in bucketValues. */
    private int fillBuckets(long size, long[] first) {
        long from = (long) t0 - size;
        long day = dayStart(from);
        long start = day + (from - day) / size * size;
        int count = (int) Math.min(bucketValues.length, (t0 + span - start) / size + 2);
        java.util.Arrays.fill(bucketValues, 0, count, 0f);
        long end = start + count * size;
        int key = monthKey(start - 6 * 3600);
        int last = monthKey(end);
        while (key <= last) {
            if (!asked.contains(key)) {
                asked.add(key);
                final int wanted = key;
                main.post(() -> send(NEED, wanted, null));
            }
            Stretches month = stretches.get(key);
            if (month != null) {
                for (int i = firstEnding(month, start - 6 * 3600); i < month.start.length && month.start[i] < end; i++) {
                    long a = Math.max(start, month.start[i]);
                    long b = Math.min(end, month.start[i] + (long) month.length[i]);
                    while (a < b) {
                        int index = (int) ((a - start) / size);
                        long edge = Math.min(b, start + (index + 1) * size);
                        if (index >= 0 && index < count) {
                            bucketValues[index] += edge - a;
                        }
                        a = edge;
                    }
                }
            }
            int number = key % 100;
            key = number == 12 ? (key / 100 + 1) * 100 + 1 : key + 1;
        }
        first[0] = start;
        return count;
    }

    private final long[] firstBucket = new long[1];

    private void drawPoints(Canvas canvas, float open, float top, float bottom) {
        long size = bucket();
        int count = fillBuckets(size, firstBucket);
        long start = firstBucket[0];
        float target = 1;
        for (int i = 0; i < count; i++) {
            target = Math.max(target, bucketValues[i]);
        }
        if (shownPointMax <= 0) {
            shownPointMax = target;
        } else if (Math.abs(shownPointMax - target) > target * 0.01) {
            shownPointMax += (target - shownPointMax) * 0.22;
            postInvalidateOnAnimation();
        } else {
            shownPointMax = target;
        }
        float fade = 1f;
        Long came = arrived.get(monthKey((long) (t0 + span / 2)));
        if (came != null) {
            fade = clamp01((android.os.SystemClock.uptimeMillis() - came) / (float) FADE_MS);
            if (fade < 1f) {
                postInvalidateOnAnimation();
            }
            fade = 1f - (1f - fade) * (1f - fade);
        }
        float lane = bottom - top - dp(8);
        float radius = dp(4);
        float gap = radius + dp(4);
        float previousX = 0;
        float previousY = 0;
        boolean hasPrevious = false;
        float alpha = open * fade;
        line.setStrokeCap(Paint.Cap.ROUND);
        float was = line.getStrokeWidth();
        for (int i = 0; i < count; i++) {
            long a = start + i * size;
            float px = x(a + size / 2.0);
            float value = bucketValues[i];
            float py = bottom - dp(4) - (float) (value / shownPointMax) * lane * (0.5f + 0.5f * fade);
            if (hasPrevious) {
                float dx = px - previousX;
                float dy = py - previousY;
                float length = (float) Math.hypot(dx, dy);
                if (length > gap * 2 + dp(1)) {
                    float ux = dx / length;
                    float uy = dy / length;
                    line.setStrokeWidth(dp(2.5f));
                    line.setColor(withAlpha(accentColor, (int) (150 * alpha)));
                    canvas.drawLine(previousX + ux * gap, previousY + uy * gap, px - ux * gap, py - uy * gap, line);
                }
            }
            boolean picked = selKind == 1 && a >= selStart && a + size <= selEnd + 1 && selEnd - selStart < DAY;
            if (fingerX >= 0 && Math.abs(px - fingerX) < dp(22)) {
                picked = true;  // the points under the held finger light up
            }
            if (picked && value > 0) {
                fill.setColor(withAlpha(accentColor, (int) (70 * alpha)));
                canvas.drawCircle(px, py, radius * 2.2f, fill);
            }
            int color = value > 0 ? accentColor : mutedColor;
            int base = value > 0 ? (picked || selKind == 0 ? 255 : 130) : 110;
            fill.setColor(withAlpha(color, (int) (base * alpha)));
            canvas.drawCircle(px, py, value > 0 || picked ? radius : radius * 0.7f, fill);
            previousX = px;
            previousY = py;
            hasPrevious = true;
        }
        line.setStrokeWidth(was);
        line.setStrokeCap(Paint.Cap.BUTT);
    }

    /** The seconds played in [from, to), from the stretches Python sent. */
    private float playedIn(long from, long to) {
        float sum = 0;
        int key = monthKey(from - 6 * 3600);
        int last = monthKey(to);
        while (key <= last) {
            Stretches month = stretches.get(key);
            if (month != null) {
                for (int i = firstEnding(month, from - 6 * 3600); i < month.start.length && month.start[i] < to; i++) {
                    long a = Math.max(from, month.start[i]);
                    long b = Math.min(to, month.start[i] + (long) month.length[i]);
                    if (b > a) {
                        sum += b - a;
                    }
                }
            }
            int number = key % 100;
            key = number == 12 ? (key / 100 + 1) * 100 + 1 : key + 1;
        }
        return sum;
    }

    /** A bar rounded at the top only, in one shape: a see-through rounded and a square part laid over each other
     * would show a brighter seam where they meet. */
    private void topRounded(Canvas canvas, float l, float t, float r, float b, float radius) {
        canvas.save();
        canvas.clipRect(l, t, r, b);
        rect.set(l, t, r, b + radius);
        canvas.drawRoundRect(rect, radius, radius, fill);
        canvas.restore();
    }

    private int readableOn(int color) {
        double light = 0.299 * Color.red(color) + 0.587 * Color.green(color) + 0.114 * Color.blue(color);
        return light > 150 ? 0xdd000000 : 0xeeffffff;
    }

    // ticks: a label every step, the step the smallest that leaves room between labels
    private static final long[] STEPS = {600, 1800, 3600, 2 * 3600, 3 * 3600, 6 * 3600, 12 * 3600, DAY, 2 * DAY,
            7 * DAY, 30 * DAY, 91 * DAY, 365 * DAY};

    private void drawTicks(Canvas canvas, float top, float bottom, float open) {
        int width = getWidth();
        double perPx = span / Math.max(1, width);
        double room = dp(52) * perPx;
        long step = STEPS[STEPS.length - 1];
        for (long candidate : STEPS) {
            if (candidate >= room) {
                step = candidate;
                break;
            }
        }
        words.setColor(mutedColor);
        words.setTextAlign(Paint.Align.CENTER);
        line.setColor(withAlpha(mutedColor, (int) (35 * Math.max(open, step < DAY ? 1 : 0))));
        long at = (long) t0 - step;
        // walk the calendar from a boundary of the step's kind
        long cursor = alignTick(at, step);
        int guard = 0;
        while (cursor < t0 + span + step && guard++ < 200) {
            float px = x(cursor);
            if (px > -dp(40) && px < width + dp(40)) {
                String label = tickLabel(cursor, step);
                float labelX = step >= DAY && step < 30 * DAY ? x(cursor + Math.min(step, DAY) / 2.0) : px;
                if (step >= 30 * DAY) {
                    labelX = x(cursor) + dp(2);
                    words.setTextAlign(Paint.Align.LEFT);
                } else {
                    words.setTextAlign(Paint.Align.CENTER);
                }
                float labelW = words.measureText(label);
                if (words.getTextAlign() == Paint.Align.CENTER && (labelX < 0 || labelX > width)) {
                    cursor = nextTick(cursor, step);  // its middle is out of sight: pushed in, it would sit on its neighbour
                    continue;
                }
                if (words.getTextAlign() == Paint.Align.CENTER) {
                    labelX = Math.max(labelW / 2 + dp(2), Math.min(width - labelW / 2 - dp(2), labelX));
                } else {
                    labelX = Math.max(dp(2), Math.min(width - labelW - dp(2), labelX));
                }
                canvas.drawText(label, labelX, bottom + dp(15), words);
                if (step < DAY && open > 0.05f) {
                    canvas.drawLine(px, top, px, bottom, line);
                }
            }
            cursor = nextTick(cursor, step);
        }
        words.setTextAlign(Paint.Align.LEFT);
    }

    private long alignTick(long at, long step) {
        if (step < DAY) {
            long day = dayStart(at);
            return day + ((at - day) / step) * step;
        }
        if (step <= 2 * DAY) {
            return dayStart(at);
        }
        if (step == 7 * DAY) {
            return startOf(7, at);
        }
        if (step == 30 * DAY || step == 91 * DAY) {
            return startOf(30, at);
        }
        return startOf(365, at);
    }

    private long nextTick(long at, long step) {
        if (step < DAY) {
            long next = at + step;
            long tomorrow = endOf(1, at);
            return Math.min(next, tomorrow);  // every day starts its own count from midnight
        }
        calendar.setTimeInMillis(at * 1000L);
        if (step <= 2 * DAY) {
            calendar.add(Calendar.DAY_OF_MONTH, (int) (step / DAY));
        } else if (step == 7 * DAY) {
            calendar.add(Calendar.DAY_OF_MONTH, 7);
        } else if (step == 30 * DAY) {
            calendar.add(Calendar.MONTH, 1);
        } else if (step == 91 * DAY) {
            calendar.add(Calendar.MONTH, 3);
        } else {
            calendar.add(Calendar.YEAR, 1);
        }
        return calendar.getTimeInMillis() / 1000L;
    }

    private String tickLabel(long at, long step) {
        calendar.setTimeInMillis(at * 1000L);
        int hour = calendar.get(Calendar.HOUR_OF_DAY);
        int minute = calendar.get(Calendar.MINUTE);
        int day = calendar.get(Calendar.DAY_OF_MONTH);
        int month = calendar.get(Calendar.MONTH);
        if (step < DAY) {
            if (hour == 0 && minute == 0) {
                return day + " " + shortMonths[month];
            }
            return hour + ":" + (minute < 10 ? "0" : "") + minute;
        }
        if (step <= 2 * DAY) {
            int weekday = (calendar.get(Calendar.DAY_OF_WEEK) + 5) % 7;
            return dayPx() > dp(34) ? weekdays[weekday] + " " + day : String.valueOf(day);
        }
        if (step == 7 * DAY) {
            return day + " " + shortMonths[month];
        }
        if (step == 30 * DAY || step == 91 * DAY) {
            return month == 0 ? shortMonths[month] + " " + calendar.get(Calendar.YEAR) : shortMonths[month];
        }
        return String.valueOf(calendar.get(Calendar.YEAR));
    }

    private String duration(float seconds) {
        int all = (int) seconds;
        int hours = all / 3600;
        int minutes = all % 3600 / 60;
        if (hours > 0) {
            return hours + " " + hourUnit + " " + minutes + " " + minuteUnit;
        }
        if (minutes > 0) {
            return minutes + " " + minuteUnit;
        }
        return all + " " + secondUnit;
    }

    private String clock(long at) {
        calendar.setTimeInMillis(at * 1000L);
        int minute = calendar.get(Calendar.MINUTE);
        return calendar.get(Calendar.HOUR_OF_DAY) + ":" + (minute < 10 ? "0" : "") + minute;
    }

    private String dayName(long at) {
        calendar.setTimeInMillis(at * 1000L);
        int weekday = (calendar.get(Calendar.DAY_OF_WEEK) + 5) % 7;
        return weekdays[weekday] + ", " + calendar.get(Calendar.DAY_OF_MONTH) + " " + shortMonths[calendar.get(Calendar.MONTH)];
    }

    private void drawBubble(Canvas canvas, float top, float bottom, float open) {
        if (selKind == 0) {
            return;
        }
        String text;
        float anchorX;
        float anchorY;
        float lane = bottom - top;
        if (selKind == 1 && selEnd - selStart < DAY - 60) {
            // a point of the open day: its hours and the time played in them
            float value = playedIn(selStart, selEnd);
            text = clock(selStart) + "–" + clock(selEnd) + " · " + duration(value);
            anchorX = x((selStart + selEnd) / 2.0);
            anchorY = bottom - dp(4) - (float) (value / Math.max(1, shownPointMax)) * (lane - dp(8)) - dp(6);
        } else if (selKind == 2) {
            String title = selSong >= 0 && selSong < titles.length ? titles[selSong] : "";
            text = title + " · " + clock(selStart) + "–" + clock(selEnd);
            anchorX = (x(selStart) + x(selEnd)) / 2;
            anchorY = top;
        } else {
            Units units = selEnd - selStart <= DAY + 3600 ? days : selEnd - selStart <= 8 * DAY ? weeks : months;
            int index = unitAt(units, selStart);
            float value = index >= 0 ? units.seconds[index] : 0;
            String when;
            if (units == days) {
                when = dayName(selStart);
            } else if (units == weeks) {
                calendar.setTimeInMillis(selStart * 1000L);
                int a = calendar.get(Calendar.DAY_OF_MONTH);
                calendar.setTimeInMillis((selEnd - 1) * 1000L);
                when = a + "–" + calendar.get(Calendar.DAY_OF_MONTH) + " " + shortMonths[calendar.get(Calendar.MONTH)];
            } else {
                calendar.setTimeInMillis(selStart * 1000L);
                when = shortMonths[calendar.get(Calendar.MONTH)] + " " + calendar.get(Calendar.YEAR);
            }
            text = when + " · " + duration(value);
            anchorX = (x(selStart) + x(selEnd)) / 2;
            float h = (float) (value / shownMax) * lane;
            if (units == days && open > 0) {
                h = h + (lane - h) * open;
            }
            anchorY = bottom - Math.max(dp(3), h);
        }
        int width = getWidth();
        float padX = dp(8);
        float textW = Math.min(bubbleWords.measureText(text), width * 0.8f);
        float boxW = textW + padX * 2;
        float boxH = dp(24);
        float left = Math.max(dp(2), Math.min(width - boxW - dp(2), anchorX - boxW / 2));
        float boxBottom = Math.max(boxH + dp(2), anchorY - dp(6));
        float appear = clamp01((android.os.SystemClock.uptimeMillis() - pickedAt) / (float) BUBBLE_MS);
        if (appear < 1f) {
            postInvalidateOnAnimation();
        }
        appear = 1f - (1f - appear) * (1f - appear);
        canvas.save();
        float scale = 0.86f + 0.14f * appear;
        canvas.scale(scale, scale, Math.max(left, Math.min(left + boxW, anchorX)), boxBottom);
        fill.setColor(withAlpha(textColor, (int) (255 * appear)));
        rect.set(left, boxBottom - boxH, left + boxW, boxBottom);
        canvas.drawRoundRect(rect, dp(8), dp(8), fill);
        bubbleWords.setColor(withAlpha(backColor, (int) (255 * appear)));
        canvas.save();
        canvas.clipRect(left + padX, boxBottom - boxH, left + padX + textW, boxBottom);
        canvas.drawText(text, left + padX, boxBottom - boxH / 2 + bubbleWords.getTextSize() * 0.35f, bubbleWords);
        canvas.restore();
        canvas.restore();
    }

    /** How far a bar at px has risen from the floor since the first bars came (1 once all are up). */
    private float rise(float px) {
        if (grownAt < 0) {
            return 1f;
        }
        float g = (android.os.SystemClock.uptimeMillis() - grownAt) / (float) GROW_MS;
        if (g >= 1.6f) {
            grownAt = -1;
            return 1f;
        }
        postInvalidateOnAnimation();
        float share = clamp01(px / Math.max(1f, getWidth()));
        float local = clamp01(g * 1.6f - share * 0.6f);
        return 1f - (1f - local) * (1f - local) * (1f - local);
    }

    private void drawFinger(Canvas canvas, float top, float bottom) {
        if (fingerX < 0) {
            return;
        }
        line.setColor(withAlpha(textColor, 170));
        float was = line.getStrokeWidth();
        line.setStrokeWidth(dp(1.5f));
        canvas.drawLine(fingerX, top - dp(4), fingerX, bottom, line);
        line.setStrokeWidth(was);
        fill.setColor(textColor | 0xff000000);
        canvas.drawCircle(fingerX, bottom, dp(3), fill);
    }
}
