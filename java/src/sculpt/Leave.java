// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.graphics.drawable.Drawable;
import android.util.Log;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.animation.DecelerateInterpolator;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Method;

/**
 * The way out to Telegram by a drag to the right (sculpt/leaving.py, P-138): Python decides that the drag takes the sheet
 * and hands it over; from there every move, the settling and the dim are here, with no Python on a frame. It takes the
 * touches in MusicPlayerSheet.dispatchTouchEvent ahead of the player's Python hook. One finger, one sheet, so one static
 * state; everything runs on the UI thread.
 */
public final class Leave {
    private static final float COMMIT = 0.3f;  // of the width, as for a page (gestures.py)
    private static final float FLING_PX_S = 1100f;
    private static final int OUT_MS = 220;

    private static XC_MethodHook.Unhook hook;
    private static Object sheet;  // the dialog whose touches are taken
    private static View layout;
    private static Drawable dim;  // over Telegram, behind the sheet
    private static int dark;
    private static Runnable out;  // closes the sheet that is off the screen
    private static VelocityTracker velocity;
    private static ValueAnimator settling;
    private static float startX, offset, width;
    private static boolean dragging, gone, swallow;

    private Leave() {
    }

    /** "" when the hook went in, else why not. */
    public static String install(Method dispatch) {
        uninstall();
        try {
            hook = XposedBridge.hookMethod(dispatch, new XC_MethodHook(10000) {  // before the Python hook of the same method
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
                        Log.w("SculptPlayer", "leave: " + e);
                        forget();
                    }
                }
            });
            return hook != null ? "" : "no hook";
        } catch (Throwable e) {
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        if (hook != null) {
            try {
                hook.unhook();
            } catch (Throwable ignored) {
            }
        }
        hook = null;
        forget();
    }

    /** The drag that began at rawX startX of the screen is the sheet's now. event: the move that showed it. */
    public static void begin(Object dialog, View view, Drawable back, float from, MotionEvent event, Runnable close) {
        forget();
        sheet = dialog;
        layout = view;
        dim = back;
        dark = back != null ? back.getAlpha() : 0;
        out = close;
        startX = from;
        width = Math.max(1, view.getWidth());
        velocity = VelocityTracker.obtain();
        velocity.addMovement(event);
        dragging = true;
        Behind.carried = true;
        place(Math.max(0f, event.getRawX() - startX));
    }

    /** The sheet is gone, or another one comes: nothing of the last drag stays. */
    public static void forget() {
        ValueAnimator was = settling;
        settling = null;
        if (was != null) {
            was.cancel();
        }
        if (velocity != null) {
            velocity.recycle();
        }
        velocity = null;
        if (offset != 0f && layout != null) {
            place(0f);
        }
        offset = 0f;
        dragging = gone = swallow = false;
        Behind.carried = false;
        sheet = null;
        layout = null;
        dim = null;
        out = null;
    }

    private static boolean take(MotionEvent event) {
        int action = event.getActionMasked();
        if (dragging) {
            velocity.addMovement(event);
            if (action == MotionEvent.ACTION_MOVE) {
                place(Math.max(0f, event.getRawX() - startX));
            } else if (action == MotionEvent.ACTION_UP) {
                place(Math.max(0f, event.getRawX() - startX));  // the last move may not have come
                release(false);
            } else if (action == MotionEvent.ACTION_CANCEL || action == MotionEvent.ACTION_POINTER_DOWN) {
                swallow = action != MotionEvent.ACTION_CANCEL;
                release(true);
            }
            return true;
        }
        if (action == MotionEvent.ACTION_DOWN) {
            swallow = gone;
            if (!gone && settling != null) {
                settling.end();  // a new touch while the sheet comes back: it is back at once
            }
            return swallow;
        }
        if (!swallow) {
            return false;
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            swallow = false;
        }
        return true;
    }

    private static void place(float x) {
        offset = x;
        layout.setTranslationX(x);
        if (dim != null) {
            dim.setAlpha(Math.round(dark * (1f - Math.min(1f, x / width))));
        }
    }

    private static void release(boolean cancelled) {
        dragging = false;
        velocity.computeCurrentVelocity(1000);
        float speed = velocity.getXVelocity();
        velocity.recycle();
        velocity = null;
        gone = !cancelled && speed > -FLING_PX_S && (offset > width * COMMIT || speed > FLING_PX_S);
        float end = gone ? width : 0f;
        final ValueAnimator move = ValueAnimator.ofFloat(offset, end);
        move.setDuration(Math.max(90, Math.round(OUT_MS * Math.min(1f, Math.abs(end - offset) / width))));
        move.setInterpolator(new DecelerateInterpolator(1.6f));
        move.addUpdateListener(a -> {
            if (settling == a) {
                place((float) a.getAnimatedValue());
            }
        });
        move.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (settling != animation) {
                    return;
                }
                settling = null;
                Behind.carried = false;
                if (gone && out != null) {
                    out.run();
                }
            }
        });
        settling = move;
        move.start();
    }
}
