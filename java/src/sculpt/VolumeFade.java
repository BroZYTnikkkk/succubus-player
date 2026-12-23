// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

/**
 * The fade on pause and play goes on with Telegram off the screen and with the screen off (P-231).
 *
 * The client fades with a ValueAnimator (MediaController.audioVolumeAnimator), and an animator needs the frame clock,
 * which stands still out there. Here the client's own animator is moved by a main-thread timer instead, as Crossfade
 * does: its listeners stay the client's, so the volume and the pause at the end are done by its own code. A fade that
 * is cancelled by the client (played again, another song) is not started any more, and the timer lets go of it.
 */
public final class VolumeFade {
    private static final long STEP_MS = 16;
    private static Handler handler;
    private static ValueAnimator moved;
    private static long start;
    private static long length;
    private static final Runnable TICK = new Runnable() {
        @Override
        public void run() {
            step();
        }
    };

    /**
     * Takes a started animator from its beginning to its end in ms; 0: at once. One already moved here goes on. from:
     * the volume a pause begins at (the client begins at full, whatever was heard), below zero for the animator's own.
     */
    public static void run(Object animator, int ms, float from) {
        if (!(animator instanceof ValueAnimator) || animator == moved) {
            return;
        }
        ValueAnimator next = (ValueAnimator) animator;
        if (!next.isStarted()) {
            return;
        }
        if (handler == null) {
            handler = new Handler(Looper.getMainLooper());
        }
        handler.removeCallbacks(TICK);
        if (ms <= 0) {
            moved = null;
            next.end();
            return;
        }
        moved = next;
        start = SystemClock.uptimeMillis();
        length = ms;
        next.pause(); // no frame moves it now, on the screen too
        if (from >= 0f) {
            next.setFloatValues(from, 0f);
        }
        handler.postDelayed(TICK, STEP_MS);
    }

    private static void step() {
        ValueAnimator animator = moved;
        if (animator == null) {
            return;
        }
        if (!animator.isStarted()) {
            moved = null;
            return;
        }
        float along = (SystemClock.uptimeMillis() - start) / (float) length;
        if (along >= 1f) {
            moved = null;
            animator.end();
            return;
        }
        animator.setCurrentFraction(along);
        handler.postDelayed(TICK, STEP_MS);
    }

    /**
     * Inside MediaController.pauseMessage: whether the headphones were pulled out (MusicPlayerService's receiver of
     * ACTION_AUDIO_BECOMING_NOISY). The music must not go on over the loudspeaker then, however short the fade.
     */
    public static boolean unplugged() {
        for (StackTraceElement at : new Throwable().getStackTrace()) {
            if (at.getMethodName().equals("onReceive") && at.getClassName().startsWith("org.telegram.messenger.MusicPlayerService$")) {
                return true;
            }
        }
        return false;
    }
}
