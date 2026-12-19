// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.util.Log;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

/**
 * Swipes on Telegram's bar with the song over the chats (BroNik 2026-12-18): down the bar grows into the player
 * (Morph), sideways its cover and words go and the other song's come, the bar itself stands. Up stays the client's own (it closes the bar), and so does everything while the bar shows a voice
 * message, a call or a location. One finger at a time, so one static state; everything runs on the UI thread.
 */
public final class BarSwipes {
    private static final int NONE = 0, DOWN = 1, SIDE = 2;
    private static final float OPEN_DP = 28f, GROW_DP = 60f, SWITCH_DP = 64f, FLING_DP = 500f, STRETCH_DP = 5f;

    private static XC_MethodHook.Unhook intercept, touch;
    private static Method touchMethod;
    private static Field style, location;
    private static boolean opens, switches;
    private static Runnable dress, opening;  // Python: what the bar grows into; the player is about to open
    private static Runnable dressTap, openingTap;  // the same for a tap: it opens the last tab, not always the player

    private static View bar;  // the one under the finger
    private static boolean watching, ready, busy, growing;
    private static final List<View> WORDS = new ArrayList<>();
    private static int drag;
    private static float startX, startY, baseY;
    private static VelocityTracker velocity;

    private BarSwipes() {
    }

    public static void configure(boolean open, boolean change) {
        opens = open;
        switches = change;
    }

    /** Null for both: down opens the player the plain way, with no picture (less motion, or the plugin is leaving). */
    public static void grow(Runnable ready, Runnable arrived, Runnable readyTap, Runnable arrivedTap) {
        dress = ready;
        opening = arrived;
        dressTap = readyTap;
        openingTap = arrivedTap;
    }

    /** "" when both hooks went in, else why not. */
    public static String install(Class<?> type) {
        unhook();
        try {
            style = type.getDeclaredField("currentStyle");
            style.setAccessible(true);
            location = type.getDeclaredField("isLocation");
            location.setAccessible(true);
            touchMethod = type.getDeclaredMethod("onTouchEvent", MotionEvent.class);
            touchMethod.setAccessible(true);
            Method asks = type.getDeclaredMethod("onInterceptTouchEvent", MotionEvent.class);
            XC_MethodHook hook = new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    if (!opens && !switches && dressTap == null) {
                        return;
                    }
                    try {
                        if (take((View) param.thisObject, (MotionEvent) param.args[0], param.method.getName().equals("onTouchEvent"))) {
                            param.setResult(true);
                        }
                    } catch (Throwable e) {
                        Log.w("SculptPlayer", "bar swipe: " + e);
                        forget();
                    }
                }
            };
            intercept = XposedBridge.hookMethod(asks, hook);
            touch = XposedBridge.hookMethod(touchMethod, hook);
            return intercept != null && touch != null ? "" : "no hook";
        } catch (Throwable e) {
            unhook();
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        unhook();
        dress = opening = dressTap = openingTap = null;
        Morph.drop();
    }

    private static void unhook() {
        for (XC_MethodHook.Unhook hook : new XC_MethodHook.Unhook[]{intercept, touch}) {
            if (hook != null) {
                try {
                    hook.unhook();
                } catch (Throwable ignored) {
                }
            }
        }
        intercept = touch = null;
        if (bar != null && drag != NONE) {
            rest(bar);
        }
        forget();
    }

    private static MessageObject song(View view) {
        try {
            MessageObject message = MediaController.getInstance().getPlayingMessageObject();
            return message != null && message.isMusic() && style.getInt(view) == 0 && !location.getBoolean(view) ? message : null;
        } catch (Throwable e) {
            return null;
        }
    }

    /** True: the event is ours and the bar must not see it. own: from onTouchEvent, else from onInterceptTouchEvent. */
    private static boolean take(View view, MotionEvent event, boolean own) {
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            if (busy) {
                return false;
            }
            if (!own || view != bar) {
                forget();
                if (song(view) != null) {
                    bar = view;
                    watching = true;
                    startX = event.getRawX();
                    startY = event.getRawY();
                    velocity = VelocityTracker.obtain();
                    track(event);
                }
            }
            return false;
        }
        if (view != bar || !watching) {
            return false;
        }
        switch (action) {
            case MotionEvent.ACTION_MOVE:
                track(event);
                float dx = event.getRawX() - startX;
                float dy = event.getRawY() - startY;
                if (drag == NONE && !begin(view, event, dx, dy, own)) {
                    return false;
                }
                follow(view, dx, dy);
                return true;
            case MotionEvent.ACTION_POINTER_DOWN:
                return drag != NONE;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (drag == NONE) {
                    boolean tapped = own && action == MotionEvent.ACTION_UP && dressTap != null
                            && event.getEventTime() - event.getDownTime() < ViewConfiguration.getLongPressTimeout();
                    forget();
                    return tapped && tap(view, event);
                }
                track(event);
                finish(view, event.getRawX() - startX, event.getRawY() - startY, action == MotionEvent.ACTION_UP);
                return true;
            default:
                return drag != NONE;
        }
    }

    /** The bar has seen the finger come down: no tap, no long press, no swipe of the client's. */
    private static void cancel(View view, MotionEvent event) {
        MotionEvent cancel = MotionEvent.obtain(event);
        cancel.setAction(MotionEvent.ACTION_CANCEL);
        try {
            XposedBridge.invokeOriginalMethod(touchMethod, view, new Object[]{cancel});
        } catch (Throwable e) {
            Log.w("SculptPlayer", "bar swipe: " + e);
        }
        cancel.recycle();
    }

    /** A tap grows the bar too. False: it does not, and the client takes the tap. */
    private static boolean tap(View view, MotionEvent event) {
        if (song(view) == null || Morph.active()) {
            return false;
        }
        try {
            dressTap.run();
            morph(view);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "bar morph: " + e);
        }
        if (!Morph.active()) {
            return false;
        }
        cancel(view, event);
        view.setPressed(false);
        open(view, openingTap);
        return true;
    }

    private static void morph(View view) {
        float radius = view.getWidth() < view.getRootView().getWidth() ? view.getHeight() / 2f : 0f;
        Morph.begin((ViewGroup) view.getRootView(), view, cover(view), radius, false);
    }

    private static void open(final View view, final Runnable telling) {
        busy = true;
        Morph.settle(true, new Runnable() {
            @Override
            public void run() {
                busy = false;
                if (telling != null) {
                    telling.run();
                }
                view.performClick();
            }
        });
        release(view, 1200);
    }

    /** The finger has gone far enough to tell a swipe of ours from a tap, the client's own swipe up, or neither. */
    private static boolean begin(View view, MotionEvent event, float dx, float dy, boolean own) {
        float slop = ViewConfiguration.get(view.getContext()).getScaledTouchSlop();
        float ax = Math.abs(dx);
        float ay = Math.abs(dy);
        if (Math.max(ax, ay) <= slop) {
            return false;
        }
        if (dy > 0 && ay > ax * 1.2f && opens) {
            drag = DOWN;
        } else if (ax > ay * 1.2f && switches) {
            drag = SIDE;
        } else {
            watching = false;
            return false;
        }
        startX += dx;  // from here on, so the bar does not jump by the slop
        startY += dy;
        baseY = view.getTranslationY();
        ready = false;
        if (view.getParent() != null) {
            view.getParent().requestDisallowInterceptTouchEvent(true);
        }
        view.cancelLongPress();
        if (own) {
            cancel(view, event);
        }
        view.setPressed(false);
        view.animate().cancel();
        growing = false;
        if (drag == DOWN && dress != null) {
            try {
                dress.run();
                morph(view);
                growing = Morph.active();
            } catch (Throwable e) {
                Log.w("SculptPlayer", "bar morph: " + e);
            }
        } else if (drag == SIDE) {
            readWords(view);
        }
        return true;
    }

    private static void follow(View view, float dx, float dy) {
        float density = view.getResources().getDisplayMetrics().density;
        boolean now;
        if (drag == DOWN) {
            float way = Math.max(0f, dy) / density;
            if (growing) {
                Morph.follow(dy);
            } else {
                view.setTranslationY(baseY + STRETCH_DP * density * (1f - (float) Math.exp(-way / 40f)));
            }
            now = way >= (growing ? GROW_DP : OPEN_DP);
        } else {
            float gone = Math.min(1f, Math.abs(dx) / Math.max(1f, view.getWidth() * 0.6f));
            for (View word : WORDS) {
                word.setTranslationX(dx * 0.7f);
                word.setAlpha(1f - 0.7f * gone);
            }
            now = Math.abs(dx) >= SWITCH_DP * density;
        }
        if (now != ready) {
            ready = now;
            if (now) {
                view.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            }
        }
    }

    private static void finish(final View view, float dx, float dy, boolean up) {
        float density = view.getResources().getDisplayMetrics().density;
        velocity.computeCurrentVelocity(1000);
        float vx = velocity.getXVelocity() / density;
        float vy = velocity.getYVelocity() / density;
        int kind = drag;
        boolean go;
        if (kind == DOWN) {
            go = up && vy > -FLING_DP && (ready || dy > 0 && vy > FLING_DP);
        } else {
            // thrown back the other way: the finger changed its mind
            go = up && vx * dx >= -FLING_DP * Math.abs(dx) && (ready || Math.abs(vx) > FLING_DP && vx * dx > 0);
        }
        forget();
        if (!go || song(view) == null) {
            rest(view);
        } else if (kind == DOWN && growing) {
            growing = false;
            open(view, opening);
        } else if (kind == DOWN) {
            rest(view);
            if (opening != null) {
                opening.run();
            }
            view.performClick();  // the client's own way to the player, the one a tap takes
        } else {
            change(view, dx < 0);
        }
    }

    /** What names the song: the cover and the words, not the card under them and not the buttons. */
    private static void readWords(View view) {
        WORDS.clear();
        ViewGroup group = (ViewGroup) view;
        for (int i = 0; i < group.getChildCount(); i++) {
            View child = group.getChildAt(i);
            boolean card = child.getWidth() >= group.getWidth() * 0.97f;
            if (child.getVisibility() == View.VISIBLE && child.getWidth() > 0 && child.getAlpha() > 0.5f
                    && !card && !child.hasOnClickListeners()) {
                WORDS.add(child);
            }
        }
        if (WORDS.isEmpty()) {  // a bar of another kind: it moves whole
            WORDS.add(view);
        }
    }

    private static View cover(View view) {
        ViewGroup group = (ViewGroup) view;
        for (int i = 0; i < group.getChildCount(); i++) {
            View child = group.getChildAt(i);
            if (child.getVisibility() == View.VISIBLE && child.getClass().getName().endsWith("CoverView")) {
                return child;
            }
        }
        return null;
    }

    private static void change(final View view, final boolean next) {
        busy = true;
        final List<View> words = new ArrayList<>(WORDS);
        final float away = view.getWidth() * 0.3f * (next ? -1f : 1f);
        for (View word : words) {
            word.animate().translationX(word.getTranslationX() + away).alpha(0f).setStartDelay(0).setDuration(130)
                    .setInterpolator(new DecelerateInterpolator());
        }
        view.postDelayed(new Runnable() {
            @Override
            public void run() {
                try {
                    MediaController controller = MediaController.getInstance();
                    MessageObject playing = controller.getPlayingMessageObject();
                    if (next) {
                        controller.playNextMessage();
                    } else if (playing != null) {
                        playing.audioProgressSec = 0;  // the song before, not this one from its start
                        controller.playPreviousMessage();
                    }
                } catch (Throwable e) {
                    Log.w("SculptPlayer", "bar swipe: " + e);
                }
                for (View word : words) {
                    word.animate().cancel();
                    word.setTranslationX(-away);
                    word.setAlpha(0f);
                    // a little later: the song's start holds the thread, and the way in would be lost with it
                    word.animate().translationX(0f).alpha(1f).setStartDelay(32).setDuration(240)
                            .setInterpolator(new DecelerateInterpolator(1.8f));
                }
                busy = false;
            }
        }, 140);
        release(view, 500);
    }

    /** An animation cut off with the view never reports its end. */
    private static void release(View view, long wait) {
        view.postDelayed(new Runnable() {
            @Override
            public void run() {
                busy = false;
            }
        }, wait);
    }

    private static void rest(View view) {
        if (growing) {
            growing = false;
            Morph.settle(false, null);
        }
        view.animate().translationY(baseY).setDuration(220).setInterpolator(new DecelerateInterpolator(1.6f));
        for (View word : WORDS) {
            word.animate().translationX(0f).alpha(1f).setStartDelay(0).setDuration(220)
                    .setInterpolator(new DecelerateInterpolator(1.6f));
        }
    }

    /** In screen coordinates: the bar moves under the finger. */
    private static void track(MotionEvent event) {
        MotionEvent raw = MotionEvent.obtain(event);
        raw.setLocation(event.getRawX(), event.getRawY());
        velocity.addMovement(raw);
        raw.recycle();
    }

    private static void forget() {
        watching = false;
        ready = false;
        drag = NONE;
        bar = null;
        if (velocity != null) {
            velocity.recycle();
            velocity = null;
        }
    }
}
