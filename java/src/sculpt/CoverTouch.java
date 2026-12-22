// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.RectF;
import android.os.Handler;
import android.os.Message;
import android.util.Log;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewParent;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.reflect.Method;

/**
 * The touches of the big cover (PlayerCoverView.dispatchTouchEvent), told apart here so that a swipe to another song waits
 * for no Python (P-208): up and down sets a value (sculpt/cover_swipes.py), a tap and a long press are the cover's own
 * (player_taps.py), a tap on the quality pill under it is the pill's (quality.py). A swipe sideways stays the cover view's.
 */
public final class CoverTouch {
    // what Python is asked; the same numbers stand in cover_swipes.py
    private static final int LAND = 1, BEGIN = 2, VALUE = 3, END = 4, PILL = 5, TAPPED = 6, PRESSED = 7;
    private static final int FINE = 25;  // a value goes on to Python once it changed by this much of 10000
    private static final float SPAN = 0.85f;  // the share of the cover's height that runs a value from end to end
    private static final int HOLD_MS = 1500;

    private static XC_MethodHook.Unhook hook;
    private static View cover, pill;
    private static Handler.Callback python;
    private static GestureDetector detector;
    private static float slop, density;
    private static float startX, startY, height;
    private static int told;
    private static boolean onPill, undecided, setting, inside, cancelling;
    private static boolean landing;  // the covers of a swipe still fly, their song has not started yet

    private CoverTouch() {
    }

    /** "" when the hook went in, else why not. */
    public static String install(Method dispatch) {
        uninstall();
        try {
            hook = XposedBridge.hookMethod(dispatch, new XC_MethodHook(9000) {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    if (cover == null || param.thisObject != cover || cancelling) {
                        return;
                    }
                    try {
                        if (take((MotionEvent) param.args[0])) {
                            param.setResult(true);
                        }
                    } catch (Throwable e) {
                        Log.w("SculptPlayer", "cover touch", e);
                        rest();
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
        detach(cover);
    }

    public static void attach(View view, View qualityPill, int touchSlop, Handler.Callback answers) {
        cover = view;
        pill = qualityPill;
        slop = touchSlop;
        density = view.getResources().getDisplayMetrics().density;
        python = answers;
        landing = false;
        rest();
        detector = new GestureDetector(view.getContext(), new GestureDetector.OnGestureListener() {
            @Override
            public boolean onDown(MotionEvent event) {
                return true;
            }

            @Override
            public void onShowPress(MotionEvent event) {
            }

            @Override
            public boolean onSingleTapUp(MotionEvent event) {
                ask(TAPPED, 0);
                return false;
            }

            @Override
            public boolean onScroll(MotionEvent first, MotionEvent event, float dx, float dy) {
                return false;
            }

            @Override
            public void onLongPress(MotionEvent event) {
                ask(PRESSED, 0);
            }

            @Override
            public boolean onFling(MotionEvent first, MotionEvent event, float vx, float vy) {
                return false;
            }
        });
    }

    /** Told at once, not with the next frame's flags: a finger that comes in between would leave the song waiting. */
    public static void landing(boolean now) {
        landing = now;
    }

    public static void detach(View view) {
        if (cover == null || view != cover) {
            return;
        }
        rest();
        cover = pill = null;
        python = null;
        detector = null;
    }

    private static void rest() {
        onPill = undecided = setting = inside = false;
    }

    private static boolean take(MotionEvent event) {
        int action = event.getActionMasked();
        float x = event.getX(), y = event.getY();
        if (action == MotionEvent.ACTION_DOWN) {
            rest();
            startX = x;
            startY = y;
            onPill = overPill(x + cover.getLeft(), y + cover.getTop());
            if (onPill) {
                return true;  // it lies under the cover view, which takes its touches first
            }
            if (landing) {
                ask(LAND, 0);  // the next swipe already: the last one's song starts now
            }
            Behind.longer(HOLD_MS);  // it may become a swipe to another song
            RectF rect = rect();
            inside = undecided = rect != null && rect.contains(x, y) && Touch.coverStands();
            height = rect != null ? Math.max(1f, rect.height()) : 1f;
        } else if (onPill) {
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                onPill = false;
                if (action == MotionEvent.ACTION_UP && Math.abs(x - startX) < 12f * density && Math.abs(y - startY) < 12f * density) {
                    ask(PILL, 0);
                }
            }
            return true;
        } else if (setting) {
            if (action == MotionEvent.ACTION_MOVE) {
                int value = Math.round((startY - y) / (height * SPAN) * 10000f);
                if (Math.abs(value - told) >= FINE) {
                    told = value;
                    ask(VALUE, value);
                }
            } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                setting = false;
                ask(END, 0);
            }
            return true;
        } else if (undecided && action == MotionEvent.ACTION_MOVE) {
            float dx = Math.abs(x - startX), dy = Math.abs(y - startY);
            if (dy > slop && dy > dx * 1.3f) {
                RectF rect = rect();
                begin(event, rect != null && startX < (rect.left + rect.right) / 2f);
                return true;
            }
            if (dx > slop) {
                undecided = false;  // a swipe to another song
            }
        }
        if (inside) {
            detector.onTouchEvent(event);
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            inside = undecided = false;
        }
        return false;
    }

    /** The finger sets a value from here on: the cover view and the taps let go of it. */
    private static void begin(MotionEvent event, boolean left) {
        ViewParent parent = cover.getParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(true);
        }
        MotionEvent cancel = MotionEvent.obtain(event);
        cancel.setAction(MotionEvent.ACTION_CANCEL);
        cancelling = true;
        try {
            cover.dispatchTouchEvent(cancel);
            detector.onTouchEvent(cancel);
        } finally {
            cancelling = false;
            cancel.recycle();
        }
        inside = undecided = false;
        setting = true;
        startY = event.getY();
        told = 0;
        ask(BEGIN, left ? 1 : 0);
    }

    private static boolean overPill(float x, float y) {
        if (pill == null || pill.getVisibility() != View.VISIBLE || pill.getAlpha() < 0.5f) {
            return false;
        }
        float slack = 6f * density;
        return x >= pill.getLeft() - slack && x <= pill.getRight() + slack && y >= pill.getTop() - slack && y <= pill.getBottom() + slack;
    }

    private static RectF rect() {
        try {
            return (RectF) Frame.method(cover, "getCoverRect").invoke(cover);
        } catch (Throwable e) {
            return null;
        }
    }

    private static void ask(int what, int arg) {
        Handler.Callback to = python;
        if (to != null) {
            Message message = Message.obtain();
            message.what = what;
            message.arg1 = arg;
            to.handleMessage(message);
            message.recycle();
        }
    }
}
