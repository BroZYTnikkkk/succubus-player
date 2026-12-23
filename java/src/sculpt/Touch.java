// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.graphics.Rect;
import android.graphics.RectF;
import android.os.Handler;
import android.os.Message;
import android.os.SystemClock;
import android.util.Log;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Method;

/**
 * The touches of the open player and what follows the finger there (P-208): a page between two tabs (sculpt/gestures.py),
 * the fold into the mini player and the Queue's lift (sculpt/fold.py), each with the way it goes by itself afterwards.
 * Python is asked once where a drag begins, once more when the finger turns back over its start, and at the end: no move
 * and no frame waits for it. One finger, one open sheet, so one static state; everything runs on the UI thread.
 */
public final class Touch {
    // what Python is asked; the same numbers stand in gestures.py
    private static final int WAKE = 1, SIDE = 2, NEXT = 3, UPRIGHT = 4, TAP = 5, PAGED = 6, FOLDED = 7, RISEN = 8;
    // state(): what most touches are answered from
    private static final int FOLDS = 1, PLAYER = 2, RETURNS = 4;
    // fold(): what moves and how
    private static final int LIFT = 1, OPENING = 2, OVER_PLAYER = 4, MORPH = 8;

    private static final int LYRICS = 1;  // MODE_LYRICS (common.py)
    private static final int TAP_MS = 350, HELD_MS = 3000, PAGE_MS = 240, FOLD_MS = 220, LIFT_MS = 300, LEAST_MS = 90;
    private static final float PAGE_COMMIT = 0.3f;  // of the width: past this the next tab comes even without a fling
    private static final float PAGE_FLING = 1100f, FOLD_FLING = 900f;  // px/s
    private static final float EDGE_PULL = 0.25f;  // how far a tab follows the finger where there is no tab beyond
    private static final float FOLLOW = 0.55f;  // how much of the finger's way the player's own views go

    private static final int NONE = 0, WAIT = 1, PAGE = 2, FOLD = 3;

    private static XC_MethodHook.Unhook touches, areas;
    private static Object sheet;  // the dialog whose touches are taken
    private static ViewGroup layout;
    private static View cover;
    private static View mini;
    private static Handler.Callback python;
    private static int state;
    private static float slop;
    private static boolean area;  // the touch began where the client lets a drag down close the player

    private static int phase;
    private static boolean wakes;  // Python wants the rest of this touch: the lyrics' buttons (immersive.py)
    private static boolean swallow;  // the drag was cut off: the views get nothing more of this touch
    private static float startX, startY;
    private static long startAt;
    private static long touchedAt;  // the last touch of the player's sheet
    private static boolean held;  // the finger is still down; sculpt.Leave may keep its end to itself: HELD_MS
    private static MotionEvent asked;  // the event Python is being asked about
    private static VelocityTracker velocity;
    private static ValueAnimator run;
    private static Object landing;  // the morph goes the rest of a fold's way

    private static Shifted here, next;  // the open tab's views and the ones of the tab beside it
    private static boolean herePlayer, nextPlayer;
    private static int side;  // 1: the tab on the right comes
    private static float width, offset, playerShift;
    private static View line;  // the marker under the open tab, by design: a line, M3E's pill or a light
    private static ViewGroup pill;
    private static float[] marks;

    private static Shifted own;  // the views the move goes over
    private static View[] roots, bars;
    private static View card;  // the mini player that goes up with a finger opening the player
    private static int how;
    private static float share, base, dragY, way, far, cardOffset;

    private Touch() {
    }

    /** "" when the hooks went in, else why not. */
    public static String install(Method dispatch, Method dismissArea) {
        uninstall();
        try {
            touches = XposedBridge.hookMethod(dispatch, new XC_MethodHook(9000) {  // after Leave, which has a drag it was given
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    if (sheet == null || param.thisObject != sheet) {
                        return;
                    }
                    try {
                        if (take((MotionEvent) param.args[0])) {
                            param.setResult(true);
                        }
                    } catch (Throwable e) {
                        Log.w("SculptPlayer", "touch", e);
                        giveUp();
                    }
                }
            });
            areas = XposedBridge.hookMethod(dismissArea, new XC_MethodHook(9000) {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    if (sheet != null && param.thisObject == sheet && kept((Float) param.args[0], (Float) param.args[1])) {
                        param.setResult(false);
                    }
                }

                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    // the player open whole is not dragged away: the same drag folds it, and the Queue goes back down
                    if (sheet != null && param.thisObject == sheet && (state & FOLDS) != 0 && (state & (PLAYER | RETURNS)) != 0) {
                        area = Boolean.TRUE.equals(param.getResult());
                        param.setResult(false);
                    }
                }
            });
            return touches != null && areas != null ? "" : "no hook";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        for (XC_MethodHook.Unhook hook : new XC_MethodHook.Unhook[]{touches, areas}) {
            if (hook != null) {
                try {
                    hook.unhook();
                } catch (Throwable ignored) {
                }
            }
        }
        touches = areas = null;
        detach(sheet);
    }

    public static void attach(Object dialog, ViewGroup view, View coverView, int touchSlop, Handler.Callback answers) {
        detach(sheet);
        sheet = dialog;
        layout = view;
        cover = coverView;
        slop = touchSlop;
        python = answers;
    }

    /** The sheet closes: what still moved stands in its place again, and Python hears nothing more. */
    public static void detach(Object dialog) {
        if (sheet == null || dialog != sheet) {
            return;
        }
        python = null;
        land();
        drop();
        sheet = null;
        layout = null;
        cover = mini = null;
        area = false;
    }

    /** The open tab changed, or the mode did. bits: FOLDS, the mode without the Player button; PLAYER, the player's own tab
     *  is open; RETURNS, a drag down by the tab's header leads back to where it was opened from. */
    public static void state(int bits, View miniPlayer) {
        state = bits;
        mini = miniPlayer;
    }

    // -- for Python, while it is asked and in between

    /** The same number while the layout has the same views, in any order. */
    public static int children(ViewGroup view) {
        int sum = view.getChildCount();
        for (int i = view.getChildCount() - 1; i >= 0; i--) {
            sum += System.identityHashCode(view.getChildAt(i)) * 31;
        }
        return sum;
    }

    public static boolean dragging() {
        return phase == FOLD;
    }

    /** ms since the last touch, 0 while the finger is down: what takes long waits for a quiet moment (ahead.py). */
    public static int quiet() {
        long since = SystemClock.uptimeMillis() - touchedAt;
        return held && since < HELD_MS ? 0 : (int) Math.min(Integer.MAX_VALUE, since);
    }

    public static boolean area() {
        return area;
    }

    /** Where the finger went down, on the screen. */
    public static float[] began() {
        return new float[]{startX, startY};
    }

    /** px a page has moved the player's own views. */
    public static float shift() {
        return playerShift;
    }

    /** The touch is a drag from here on: the views under it get a cancel and nothing more. */
    public static void cancel() {
        if (asked == null || layout == null) {
            return;
        }
        MotionEvent event = MotionEvent.obtain(asked);
        event.setAction(MotionEvent.ACTION_CANCEL);
        layout.dispatchTouchEvent(event);
        event.recycle();
    }

    /** What still moves lands at once: a new touch, or another tab on its way. */
    public static void land() {
        if (landing != null) {
            Morph.land();
        }
        ValueAnimator was = run;
        if (was != null) {
            was.end();
        }
    }

    // -- a touch

    private static boolean take(MotionEvent event) {
        int action = event.getActionMasked();
        touchedAt = event.getEventTime();
        held = action != MotionEvent.ACTION_UP && action != MotionEvent.ACTION_CANCEL;
        if (action == MotionEvent.ACTION_DOWN) {
            land();
            swallow = wakes = false;
            phase = NONE;
        }
        if (swallow) {
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                swallow = false;
            }
            return true;
        }
        if (phase == PAGE || phase == FOLD) {
            return follow(event, action);
        }
        if (action == MotionEvent.ACTION_DOWN ? lyrics() : wakes) {
            wakes = ask(WAKE, 0, event);
            action = event.getActionMasked();  // a tap that only brings the hidden buttons back becomes a cancel
        }
        if (action == MotionEvent.ACTION_DOWN) {
            startX = event.getRawX();
            startY = event.getRawY();
            startAt = event.getEventTime();
            phase = WAIT;
            track(event);
            return false;
        }
        if (phase != WAIT) {
            return false;
        }
        if (action == MotionEvent.ACTION_MOVE) {
            velocity.addMovement(event);
            boolean ours = decide(event);
            if (phase == NONE) {
                track(null);
            }
            return ours;
        }
        phase = NONE;
        track(null);
        if (action == MotionEvent.ACTION_UP && Math.abs(event.getRawX() - startX) < slop && Math.abs(event.getRawY() - startY) < slop
                && event.getEventTime() - startAt < TAP_MS && lyrics()) {
            ask(TAP, 0, event);
        }
        return false;
    }

    /** What the finger is doing, once it went far enough to tell. */
    private static boolean decide(MotionEvent event) {
        float dx = event.getRawX() - startX, dy = event.getRawY() - startY, enough = slop * 1.5f;
        if (dy > 0f && area && (state & (FOLDS | PLAYER)) == (FOLDS | PLAYER)) {
            enough = slop;  // nothing else goes down there: the player folds sooner
        }
        if (Math.abs(dy) > enough && Math.abs(dy) >= Math.abs(dx)) {
            phase = NONE;  // a scroll up or down: not a page any more
            if (!still() || !folds(dy) || !ask(UPRIGHT, 0, event) || own == null) {
                return false;
            }
            phase = FOLD;
            wakes = false;
            base = share;
            dragY = event.getRawY();
            return true;
        }
        if (Math.abs(dx) > enough && Math.abs(dx) > 1.5f * Math.abs(dy)) {
            phase = NONE;
            side = dx < 0f ? 1 : -1;
            if (!still() || !ask(SIDE, side, event)) {  // it started on something dragged by itself: that one moves
                if (here != null) {
                    endPage();
                }
                return false;
            }
            wakes = false;
            if (here != null) {  // else sculpt.Leave has the rest of this touch
                phase = PAGE;
                pageTo(dx);
            }
            return true;
        }
        return false;
    }

    private static boolean follow(MotionEvent event, int action) {
        velocity.addMovement(event);
        if (action == MotionEvent.ACTION_MOVE || action == MotionEvent.ACTION_UP) {  // the last move may not have come
            if (phase == PAGE) {
                pageTo(event.getRawX() - startX);
            } else {
                float gone = (event.getRawY() - dragY) / Math.max(1f, way);
                foldTo(Math.max(0f, Math.min(1f, base + ((how & LIFT) != 0 ? -gone : gone))));
            }
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL || action == MotionEvent.ACTION_POINTER_DOWN) {
            swallow = action == MotionEvent.ACTION_POINTER_DOWN;
            boolean cancelled = action != MotionEvent.ACTION_UP;
            boolean page = phase == PAGE;
            velocity.computeCurrentVelocity(1000);
            float speed = page ? velocity.getXVelocity() : velocity.getYVelocity();
            track(null);
            phase = NONE;
            if (page) {
                releasePage(speed, cancelled);
            } else {
                releaseFold(speed, cancelled);
            }
        }
        return true;
    }

    /** Whether a drag up or down may be a move of fold.py's at all; most are a list's scroll, and Python is not asked. */
    private static boolean folds(float dy) {
        if ((state & FOLDS) == 0) {
            return false;
        }
        if ((state & PLAYER) != 0) {
            return true;
        }
        return dy > 0f ? (state & RETURNS) != 0 : mini == null || !mini.isAttachedToWindow() || over(mini, startX, startY);
    }

    /** The player's own tab is open, with no lyrics over it: the cover stands there whole. */
    static boolean coverStands() {
        try {
            return (state & PLAYER) != 0 && Frame.field(sheet, "modeProgress").getFloat(sheet) < 0.01f;
        } catch (Throwable e) {
            return false;
        }
    }

    private static boolean still() {
        return run == null && landing == null;
    }

    private static boolean lyrics() {
        try {
            return (state & PLAYER) != 0 && Frame.field(sheet, "mode").getInt(sheet) == LYRICS;
        } catch (Throwable e) {
            return (state & PLAYER) != 0;  // Python looks itself
        }
    }

    /** Where the client may not drag the player down to close it: a list scrolls under the finger there, and on the cover
     *  the same drag sets the volume and the rest (CoverSwipes). */
    private static boolean kept(float x, float y) {
        try {
            if ((state & PLAYER) == 0) {
                return y >= Frame.field(layout, "headerBottom").getInt(layout);
            }
            if (cover == null || !coverStands()) {
                return false;
            }
            RectF rect = (RectF) Frame.method(cover, "getCoverRect").invoke(cover);
            return rect != null && rect.contains(x - layout.getX() - cover.getX(), y - layout.getY() - cover.getY());
        } catch (Throwable e) {
            return false;
        }
    }

    private static final int[] AT = new int[2];

    private static boolean over(View view, float x, float y) {
        view.getLocationOnScreen(AT);
        return x >= AT[0] && x < AT[0] + view.getWidth() && y >= AT[1] && y < AT[1] + view.getHeight();
    }

    private static boolean ask(int what, int arg, MotionEvent event) {
        Handler.Callback to = python;
        if (to == null) {
            return false;
        }
        MotionEvent before = asked;
        asked = event;
        Message message = Message.obtain();
        message.what = what;
        message.arg1 = arg;
        message.obj = event;
        try {
            return to.handleMessage(message);
        } finally {
            asked = before;
            message.recycle();
        }
    }

    private static void track(MotionEvent event) {
        if (velocity != null) {
            velocity.recycle();
        }
        velocity = null;
        if (event != null) {
            velocity = VelocityTracker.obtain();
            velocity.addMovement(event);
        }
    }

    // -- a page between two tabs

    /** The open tab goes with the finger from here on. slide: what the marker does for one tab to the right: the line's
     *  way (x, y), the pill's place and its step, the light's place and its step; a step of 0: there is none. */
    public static void page(View[] views, boolean player, float pageWidth, View lineView, ViewGroup pillHolder, float[] slide) {
        here = new Shifted(views, false);
        herePlayer = player;
        next = null;
        width = Math.max(1f, pageWidth);
        line = lineView;
        pill = pillHolder;
        marks = slide;
    }

    /** The tab that comes from the side Python was asked about; not called when there is none. */
    public static void next(View[] views, boolean player) {
        next = new Shifted(views, false);
        nextPlayer = player;
    }

    private static void pageTo(float x) {
        int to = x < 0f ? 1 : -1;
        if (to != side) {  // back over where it began: the tab on the other side comes
            unshift();
            side = to;
            ask(NEXT, to, null);
        }
        placePage(next != null ? x : x * EDGE_PULL);
    }

    private static void placePage(float x) {
        offset = x;
        here.to(x);
        if (herePlayer) {
            shiftPlayer(x);
        }
        if (next != null) {
            float beside = x + side * width;
            next.to(beside);
            if (nextPlayer) {
                shiftPlayer(beside);
            }
        }
        mark(-x / width);
    }

    private static void unshift() {
        if (next != null) {
            next.to(0f);
            if (nextPlayer) {
                shiftPlayer(0f);
            }
        }
        next = null;
    }

    /** The visualizer is drawn by the layout itself and moves with the player's views. */
    private static void shiftPlayer(float x) {
        playerShift = x;
        Frame.shift(x);
        if (layout != null) {
            layout.invalidate();
        }
    }

    private static void mark(float tabs) {
        if (line != null) {
            line.setTranslationX(tabs * marks[0]);
            line.setTranslationY(tabs * marks[1]);
        }
        if (pill != null && marks[3] != 0f) {
            M3eDock.movePill(pill, marks[2] + tabs * marks[3], false);
        }
        if (marks[5] != 0f) {
            TabLight.go(marks[4] + tabs * marks[5], false);
        }
    }

    private static void releasePage(float speed, boolean cancelled) {
        float toward = -side * speed;  // of the next tab
        final boolean going = !cancelled && next != null && toward >= -PAGE_FLING
                && (Math.abs(offset) > width * PAGE_COMMIT || toward > PAGE_FLING);
        float end = going ? -side * width : 0f;
        move(offset, end, PAGE_MS * Math.min(1f, Math.abs(end - offset) / width), Touch::placePage, () -> {
            endPage();
            ask(PAGED, going ? 1 : 0, null);
        });
    }

    private static void endPage() {
        here.to(0f);
        if (herePlayer) {
            shiftPlayer(0f);
        }
        mark(0f);
        unshift();
        here = null;
        line = null;
        pill = null;
        marks = null;
        offset = 0f;
    }

    // -- the fold and the lift

    /** A move of fold.py's: its views, how (LIFT, OPENING, OVER_PLAYER, MORPH) and at: the share it stands at (0: what it
     *  goes over is whole, 1: the tab), px of its whole way, the share it is let go from, the mini player's own offset. */
    public static void fold(View[] under, View[] tab, View[] panel, View miniPlayer, int kind, float[] at) {
        own = new Shifted(under, true);
        roots = tab;
        bars = panel;
        card = miniPlayer;
        how = kind;
        way = at[1];
        far = at[2];
        cardOffset = at[3];
        if ((kind & MORPH) != 0) {
            share = at[0];  // the morph stands there already
        } else {
            foldTo(at[0]);
        }
    }

    private static void foldTo(float to) {
        share = to;
        if ((how & MORPH) != 0) {
            Morph.hold(1f - to);
            return;
        }
        boolean lift = (how & LIFT) != 0, opening = (how & OPENING) != 0;
        // how soon the player goes: under the Queue at once; under a finger that opens it, it shows earlier than it would go
        // folding, and the tab leaves sooner
        float seen = 1f - Math.min(1f, to * (lift ? 3f : opening ? 1.4f : 1.8f));
        see(bars, (how & OVER_PLAYER) != 0 ? to : 1f - to);  // the Queue over a tab: the tab's bar goes
        see(own.views, seen);
        if (lift) {
            own.to(-to * way * FOLLOW);
            int below = (int) ((1f - to) * way);
            for (View root : roots) {
                root.setAlpha(Math.min(1f, to * 1.5f));
                root.setTranslationY(below);
                // what is still below its place does not show through the tab bar and the mini player
                root.setClipBounds(new Rect(0, 0, root.getWidth(), Math.max(0, root.getHeight() - below)));
            }
            return;
        }
        own.to(to * way * FOLLOW);
        float from = opening ? 0.5f : 0.25f;
        for (View root : roots) {
            root.setAlpha(Math.max(0f, (to - from) / (1f - from)));  // the player is mostly gone by then: no double picture
        }
        if (opening && card != null) {
            card.setTranslationY(-cardOffset - (1f - to) * way);  // it goes up with the finger
        }
    }

    private static void releaseFold(float speed, boolean cancelled) {
        float toward = (how & LIFT) != 0 ? -speed : speed;  // of the tab
        float done = share;
        if (base != 0f) {
            toward = -toward;
            done = 1f - done;
        }
        boolean going = !cancelled && toward > -FOLD_FLING && (done > far || toward > FOLD_FLING);
        settle(going ? 1f - base : base);
    }

    /** The rest of the way by itself: 1, the tab; 0, what the move goes over. */
    public static void settle(final float end) {
        if (own == null) {
            return;
        }
        if ((how & MORPH) == 0) {
            move(share, end, ((how & LIFT) != 0 ? LIFT_MS : FOLD_MS) * Math.abs(end - share), Touch::foldTo, () -> endFold(end));
            return;
        }
        final Object mine = landing = new Object();
        Runnable landed = () -> {
            if (landing == mine) {
                landing = null;
                see(roots, 1f);
                endFold(end);
            }
        };
        if (Morph.active()) {
            Morph.settle(end == 0f, landed);
        } else {
            landed.run();
        }
    }

    private static void endFold(float end) {
        rest();
        ask(FOLDED, end == 1f ? 1 : 0, null);
    }

    private static void rest() {
        own.to(0f);
        for (View root : roots) {
            root.setTranslationY(0f);
            root.setClipBounds(null);
        }
        own = null;
        roots = bars = null;
        card = null;
        share = 0f;
    }

    /** The player just opened whole: it comes up into its place from px below. */
    public static void rise(final View[] player, final View[] panel, final float px, int ms) {
        land();
        final Shifted views = new Shifted(player, true);
        Step step = t -> {
            see(panel, Math.max(0f, 1f - 2f * t));
            see(player, 0.35f + 0.65f * t);  // never an empty screen between the tab and the player
            views.to(px * (1f - t));
        };
        step.at(0f);
        move(0f, 1f, ms, step, () -> {
            views.to(0f);
            ask(RISEN, 0, null);
        });
    }

    // -- what they share

    private interface Step {
        void at(float value);
    }

    private static void move(float from, float to, float ms, final Step step, final Runnable done) {
        final ValueAnimator animator = ValueAnimator.ofFloat(from, to);
        animator.setDuration(Math.max(LEAST_MS, (long) ms));
        animator.setInterpolator(new DecelerateInterpolator(1.6f));
        animator.addUpdateListener(a -> {
            if (run == a) {
                step.at((float) a.getAnimatedValue());
            }
        });
        animator.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (run == animation) {
                    run = null;
                    done.run();
                }
            }
        });
        run = animator;
        animator.start();
    }

    private static void see(View[] views, float alpha) {
        for (View view : views) {
            view.setTransitionAlpha(alpha);
        }
    }

    /** An error in the middle of a drag: it is over, and Python puts its own part back. */
    private static void giveUp() {
        boolean page = here != null, fold = own != null, back = base != 0f;
        drop();
        if (page) {
            ask(PAGED, 0, null);
        }
        if (fold) {
            ask(FOLDED, back ? 1 : 0, null);
        }
    }

    /** Everything stops and the views go back to their places; nobody is told. */
    private static void drop() {
        ValueAnimator was = run;
        run = null;
        landing = null;
        if (was != null) {
            was.cancel();
        }
        track(null);
        phase = NONE;
        wakes = swallow = false;
        if (here != null) {
            endPage();
        }
        if (own != null) {
            rest();
        }
        if (playerShift != 0f) {
            shiftPlayer(0f);
        }
    }

    /** Views moved aside over offsets of their own: with the lyrics open the title, the artist and the lyrics button stand
     *  aside by a translation, and a drag let go early set them to 0, off their places (BroNik 2026-12-16). */
    private static final class Shifted {
        final View[] views;
        private final float[] set, by;
        private final boolean down;

        Shifted(View[] views, boolean down) {
            this.views = views;
            this.down = down;
            set = new float[views.length];
            by = new float[views.length];
        }

        void to(float shift) {
            for (int i = 0; i < views.length; i++) {
                View view = views[i];
                float now = down ? view.getTranslationY() : view.getTranslationX();
                // what was set here last is still there: the view's own offset lies under it; set anew by its owner
                // meanwhile, what it holds now is its own
                float at = by[i] != 0f && Math.abs(now - set[i]) < 0.01f ? now - by[i] : now;
                float value = at + shift;
                if (value != now) {
                    if (down) {
                        view.setTranslationY(value);
                    } else {
                        view.setTranslationX(value);
                    }
                }
                set[i] = value;
                by[i] = shift;
            }
        }
    }
}
