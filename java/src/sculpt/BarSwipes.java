// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.util.Log;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.OvershootInterpolator;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

/**
 * Swipes on Telegram's bar with the song over the chats (BroNik 2026-12-18): down opens the player, sideways changes
 * the song. Up stays the client's own (it closes the bar), and so does everything while the bar shows a voice
 * message, a call or a location. One finger at a time, so one static state; everything runs on the UI thread.
 */
public final class BarSwipes {
    private static final int NONE = 0, DOWN = 1, SIDE = 2;
    private static final float OPEN_DP = 28f, SWITCH_DP = 64f, FLING_DP = 500f, STRETCH_DP = 14f;

    private static XC_MethodHook.Unhook intercept, touch;
    private static Method touchMethod;
    private static Field style, location;
    private static boolean opens, switches;

    private static View bar;  // the one under the finger
    private static boolean watching, ready, busy;
    private static int drag;
    private static float startX, startY, baseY;
    private static VelocityTracker velocity;

    private BarSwipes() {
    }

    public static void configure(boolean open, boolean change) {
        opens = open;
        switches = change;
    }

    /** "" when both hooks went in, else why not. */
    public static String install(Class<?> type) {
        uninstall();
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
                    if (!opens && !switches) {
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
            uninstall();
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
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
                    forget();
                    return false;
                }
                track(event);
                finish(view, event.getRawX() - startX, event.getRawY() - startY, action == MotionEvent.ACTION_UP);
                return true;
            default:
                return drag != NONE;
        }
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
        if (own) {  // the bar has seen the finger come down: no tap, no long press, no swipe of the client's
            MotionEvent cancel = MotionEvent.obtain(event);
            cancel.setAction(MotionEvent.ACTION_CANCEL);
            try {
                XposedBridge.invokeOriginalMethod(touchMethod, view, new Object[]{cancel});
            } catch (Throwable e) {
                Log.w("SculptPlayer", "bar swipe: " + e);
            }
            cancel.recycle();
        }
        view.setPressed(false);
        view.animate().cancel();
        return true;
    }

    private static void follow(View view, float dx, float dy) {
        float density = view.getResources().getDisplayMetrics().density;
        boolean now;
        if (drag == DOWN) {
            float way = Math.max(0f, dy) / density;
            view.setTranslationY(baseY + STRETCH_DP * density * (1f - (float) Math.exp(-way / 40f)));
            now = way >= OPEN_DP;
        } else {
            view.setTranslationX(dx * 0.7f);
            view.setAlpha(1f - 0.5f * Math.min(1f, Math.abs(dx) / Math.max(1f, view.getWidth() * 0.6f)));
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
        } else if (kind == DOWN) {
            rest(view);
            view.performClick();  // the client's own way to the player, the one a tap takes
        } else {
            change(view, dx < 0);
        }
    }

    private static void change(final View view, final boolean next) {
        busy = true;
        final float away = view.getWidth() * 0.4f * (next ? -1f : 1f);
        view.animate().translationX(view.getTranslationX() + away).alpha(0f).setDuration(120)
                .setInterpolator(new DecelerateInterpolator()).withEndAction(new Runnable() {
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
                        view.setTranslationX(-away);
                        view.animate().translationX(0f).alpha(1f).setDuration(220)
                                .setInterpolator(new DecelerateInterpolator(1.6f)).withEndAction(null);
                        busy = false;
                    }
                });
        // an animation cut off with the view never reports its end
        view.postDelayed(new Runnable() {
            @Override
            public void run() {
                busy = false;
            }
        }, 400);
    }

    private static void rest(View view) {
        view.animate().translationX(0f).translationY(baseY).alpha(1f).setDuration(260)
                .setInterpolator(new OvershootInterpolator(1.2f)).withEndAction(null);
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
