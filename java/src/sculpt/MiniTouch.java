// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.Handler;
import android.os.Message;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewParent;
import android.view.animation.DecelerateInterpolator;

/**
 * The touches of the mini player's card (sculpt/mini_player.py, P-208): a swipe moves the song's cover and words, a pull up
 * grows the card into the player (Morph) or lifts it a little. Python is asked what a move that begins is, and told how it
 * ended. One card, so one static state; everything runs on the UI thread.
 */
public final class MiniTouch implements View.OnTouchListener {
    // what Python is asked; the same numbers stand in mini_player.py
    private static final int MOVES = 1, HELD_LONG = 2, TAPPED = 3, GROWN = 4, LIFTED = 5, SWIPED = 6;
    // what the finger does, by their places in mini_player.GESTURES
    private static final int NONE = 0, TAP = 1, LIFT = 2, SWIPE = 3, GROW = 4;

    private static final int LONG_MS = 450;  // a press this long opens the song's menu
    private static final float LIFT_DP = 36f;  // a swipe up longer than this opens the player
    private static final float GROW_DP = 56f;  // and this long, it stays open once the finger lets go of the growing card
    private static final float LIFT_FOLLOW = 0.5f;  // how much of the finger's way up the card goes
    private static final float FLING = 900f;  // px/s
    private static final int KEPT = 6;  // moves the speed is taken from

    private static View card, root, slider, hintLeft, hintRight;
    private static Handler.Callback python;
    private static float density;
    private static boolean sliding;  // a song slides out or in: its contents are not the finger's
    private static boolean wide;  // M3E's swipe: the contents shrink, an arrow comes from the side
    private static int gesture;
    private static float downX, downY, offset;
    private static final float[] XS = new float[KEPT], YS = new float[KEPT];
    private static final long[] TIMES = new long[KEPT];
    private static int kept;
    private static float wentX, wentSpeed;
    private static final Runnable LONG = () -> {
        if (gesture == TAP) {
            ask(HELD_LONG, 0);
        }
    };

    private MiniTouch() {
    }

    public static void attach(View cardView, View rootView, View contents, View left, View right, Handler.Callback answers) {
        detach(card);
        card = cardView;
        root = rootView;
        slider = contents;
        hintLeft = left;
        hintRight = right;
        python = answers;
        density = cardView.getResources().getDisplayMetrics().density;
        sliding = false;
        listen();
    }

    /** The card's touches are ours; again after the client's menu, which takes them and does not give them back. */
    public static void listen() {
        if (card != null) {
            card.removeCallbacks(LONG);
            gesture = NONE;
            card.setOnTouchListener(new MiniTouch());
        }
    }

    public static void detach(View cardView) {
        if (card == null || cardView != card) {
            return;
        }
        card.removeCallbacks(LONG);
        card.setOnTouchListener(null);
        M3eMotion.cancel(root);
        M3eMotion.cancel(hintLeft);
        M3eMotion.cancel(hintRight);
        card = root = slider = hintLeft = hintRight = null;
        python = null;
        gesture = NONE;
    }

    public static void sliding(boolean now) {
        sliding = now;
    }

    static boolean slides() {
        return sliding;
    }

    public static int gesture() {
        return gesture;
    }

    /** What the finger does from here on: Python's answer to MOVES and HELD_LONG; none, and the touch does nothing. */
    public static void go(int what, float cardOffset, boolean m3e) {
        gesture = what;
        offset = cardOffset;
        wide = m3e;
    }

    /** {px sideways, px/s} of the swipe that ended. */
    public static float[] went() {
        return new float[]{wentX, wentSpeed};
    }

    @Override
    public boolean onTouch(View view, MotionEvent event) {
        if (view != card) {
            return false;
        }
        int action = event.getActionMasked();
        float x = event.getRawX(), y = event.getRawY();
        if (action == MotionEvent.ACTION_DOWN) {
            gesture = TAP;
            downX = x;
            downY = y;
            kept = 0;
            keep(event);
            card.removeCallbacks(LONG);
            card.postDelayed(LONG, LONG_MS);
            root.animate().cancel();
            if (M3eMotion.cancel(root)) {
                root.setScaleX(1f);
                root.setScaleY(1f);
            }
            root.setAlpha(1f);
            restSlider();
            return true;
        }
        if (gesture == NONE) {
            return false;
        }
        float dx = x - downX, dy = y - downY;
        if (action == MotionEvent.ACTION_MOVE) {
            keep(event);
            float slop = 8f * density;
            if (gesture == TAP && (Math.abs(dx) > slop || Math.abs(dy) > slop)) {
                gesture = NONE;
                if (sliding) {
                    return true;  // a song is still sliding in: this touch does nothing
                }
                ask(MOVES, Math.abs(dx) > Math.abs(dy) ? 1 : 0);
                ViewParent parent = card.getParent();
                if (parent != null) {
                    parent.requestDisallowInterceptTouchEvent(true);
                }
            }
            if (gesture == GROW) {
                Morph.follow(dy);
            } else if (gesture == LIFT) {
                root.setTranslationY(-offset + Math.min(0f, dy) * LIFT_FOLLOW);
            } else if (gesture == SWIPE) {
                swipe(dx);
            }
            return true;
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            boolean up = action == MotionEvent.ACTION_UP;
            int was = gesture;
            gesture = NONE;
            card.removeCallbacks(LONG);
            if (was == TAP && up) {
                ask(TAPPED, 0);
            } else if (was == GROW) {
                float speed = up ? speed(YS) : 0f;
                ask(GROWN, up && speed < FLING && (-dy > GROW_DP * density || speed < -FLING) ? 1 : 0);
            } else if (was == LIFT) {
                if (up && dy < 0f && (-dy > LIFT_DP * density || -speed(YS) > FLING)) {
                    ask(LIFTED, 0);
                } else if (wide) {
                    M3eMotion.move(root, -offset, 1f, 1f, false, null);
                } else {
                    root.animate().translationY(-offset).setInterpolator(new DecelerateInterpolator(1.6f)).setDuration(200).start();
                }
            } else if (was == SWIPE) {
                wentX = up ? dx : 0f;  // a touch taken away (a system gesture) changes no song: the contents go back
                wentSpeed = up ? speed(XS) : 0f;
                ask(SWIPED, 0);
            }
        }
        return true;
    }

    private static void swipe(float dx) {
        if (!wide) {
            slider.setTranslationX(dx);
            slider.setAlpha(1f - Math.min(0.5f, Math.abs(dx) / Math.max(1f, slider.getWidth()) * 0.8f));
            return;
        }
        float limit = Math.max(110f * density, slider.getWidth() * 0.45f);
        float moved = Math.max(-limit, Math.min(limit, dx * 0.78f));
        float ratio = Math.min(1f, Math.abs(moved) / (72f * density));
        slider.setTranslationX(moved);
        slider.setScaleX(1f - 0.04f * ratio);
        slider.setScaleY(1f - 0.04f * ratio);
        slider.setAlpha(1f - 0.28f * ratio);
        float from = 8f * density, span = 36f * density;
        if (hintLeft != null) {
            hintLeft.setAlpha(Math.max(0f, Math.min(1f, (moved - from) / span)));
        }
        if (hintRight != null) {
            hintRight.setAlpha(Math.max(0f, Math.min(1f, (-moved - from) / span)));
        }
    }

    /** The song's cover and words fully seen again, unless a swipe is moving them: a swipe cut short (the touch taken away,
     *  the card hidden in the middle of a slide) must not leave them faded. */
    public static void restSlider() {
        if (sliding || slider == null) {
            return;
        }
        Slide.cancel(slider);  // still on its way back from a short swipe: a new touch takes over
        slider.animate().cancel();
        slider.setAlpha(1f);
        slider.setScaleX(1f);
        slider.setScaleY(1f);
        slider.setTranslationX(0f);
        for (View hint : new View[]{hintLeft, hintRight}) {
            if (hint != null) {
                M3eMotion.cancel(hint);
                hint.animate().cancel();
                hint.setAlpha(0f);
            }
        }
    }

    private static void keep(MotionEvent event) {
        if (kept == KEPT) {
            System.arraycopy(XS, 1, XS, 0, KEPT - 1);
            System.arraycopy(YS, 1, YS, 0, KEPT - 1);
            System.arraycopy(TIMES, 1, TIMES, 0, KEPT - 1);
            kept--;
        }
        XS[kept] = event.getRawX();
        YS[kept] = event.getRawY();
        TIMES[kept++] = event.getEventTime();
    }

    /** Of the finger over its last moves, px/s. */
    private static float speed(float[] along) {
        return kept < 2 ? 0f : (along[kept - 1] - along[0]) * 1000f / Math.max(1f, TIMES[kept - 1] - TIMES[0]);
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
