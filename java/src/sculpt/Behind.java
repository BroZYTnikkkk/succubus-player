// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.SystemClock;
import android.view.View;
import android.view.ViewTreeObserver;

/**
 * Keeps the app's own window, which the open player covers whole, from drawing for a moment while the covers of a swipe
 * move and the new song starts. Nobody sees that window, yet its chat list followed the song change frame by frame
 * (the music plate's title, its progress), and the render thread drew both full screens in turn: 15-20 ms of every frame.
 *
 * It only ever lasts a moment: a window whose draw is put off asks again on every frame, and draws as soon as the time is
 * over or the player moves away (a drag to close it, its closing).
 */
public final class Behind implements ViewTreeObserver.OnPreDrawListener {
    private static Behind running;

    private final View decor;
    private final View player;
    private long until;

    private Behind(View decor, View player) {
        this.decor = decor;
        this.player = player;
    }

    /** decor: of the window behind. player: the player's layout, which must fill its own window. */
    public static void hold(View decor, View player, int ms) {
        long until = SystemClock.uptimeMillis() + ms;
        if (running != null && running.decor == decor && running.player == player) {
            running.until = Math.max(running.until, until);
            return;
        }
        release();
        if (decor == null || player == null || player.getRootView() == decor.getRootView()) {
            return;
        }
        running = new Behind(decor, player);
        running.until = until;
        decor.getViewTreeObserver().addOnPreDrawListener(running);
    }

    public static void release() {
        Behind old = running;
        running = null;
        if (old != null) {
            ViewTreeObserver observer = old.decor.getViewTreeObserver();
            if (observer.isAlive()) {
                observer.removeOnPreDrawListener(old);
            }
        }
    }

    private boolean covered() {
        if (!player.isAttachedToWindow() || !player.isShown() || !player.hasWindowFocus()) {
            return false;
        }
        View root = player.getRootView();
        for (View v = player; v != null; v = v.getParent() instanceof View ? (View) v.getParent() : null) {
            if (v.getTranslationY() != 0f || v.getTranslationX() != 0f || v.getAlpha() < 1f || v.getScaleX() != 1f) {
                return false;
            }
        }
        return player.getWidth() >= root.getWidth() && player.getHeight() >= decor.getHeight();
    }

    @Override
    public boolean onPreDraw() {
        if (running == this && SystemClock.uptimeMillis() < until && covered()) {
            return false;
        }
        if (running == this) {
            release();
        }
        return true;
    }
}
