// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.os.SystemClock;
import android.view.View;
import android.view.ViewTreeObserver;

/**
 * Keeps the app's own window, which the open player covers whole, from drawing under it. Nobody sees that window, yet a
 * chat with an animated background or a moving plate redrew it 120 times a second, and the render thread drew both full
 * screens in turn: half of all frames, and scrolling the player's own lists was late because of it (2026-12-22).
 *
 * A window whose draw is put off asks again on every frame. While the player moves (its visualizer runs with the song) it
 * does not draw at all: a list of chats draws all it put off at once, 45 to 75 ms, and let through every ten seconds it
 * stopped the visualizer every ten seconds (P-221). Over a player that stands still, one that was SILENT_MS quiet has a
 * single change: it is let through, draws and goes quiet again; one that never stops is let through every EVERY_MS. The
 * chat seen on the way out is not old either way: it draws with the first pixel the player moves by. While covers move
 * and a song starts it does not draw at all (hold). As soon as the player moves away (a drag to close it,
 * its closing) the window draws as it likes. The way out to the right (Leave) is short and the chat is seen from its
 * first pixel: it keeps the picture it has.
 */
public final class Behind implements ViewTreeObserver.OnPreDrawListener {
    private static final int EVERY_MS = 10000, SILENT_MS = 500;
    private static final int STILL_MS = 300;  // the player's own window has not drawn for so long: nothing moves in it
    private static final int BACK_MS = 1500;  // back to the app: the system waits for this window's draw too
    private static Behind running;
    static boolean carried;  // Leave moves the player aside

    private final View decor;
    private final View player;
    private long until, askedAt, drawnAt;
    private int drawnWidth, drawnHeight;
    private long movedAt, startedAt;  // the player's own window last drew; and after a rest
    private final ViewTreeObserver.OnPreDrawListener moves = () -> {
        long now = SystemClock.uptimeMillis();
        if (now - movedAt > STILL_MS) {
            startedAt = now;
        }
        movedAt = now;
        return true;
    };

    private Behind(View decor, View player) {
        this.decor = decor;
        this.player = player;
        askedAt = drawnAt = SystemClock.uptimeMillis();
        drawnWidth = decor.getWidth();
        drawnHeight = decor.getHeight();
    }

    /** decor: of the window behind. player: the player's layout, which must fill its own window. For as long as the
     *  player is open; for the first ms the window does not draw at all. */
    public static void hold(View decor, View player, int ms) {
        long until = SystemClock.uptimeMillis() + ms;
        if (running != null && running.decor == decor && running.player == player && decor.getViewTreeObserver() == running.observer) {
            running.until = Math.max(running.until, until);
            return;
        }
        release();
        if (decor == null || player == null || player.getRootView() == decor.getRootView()) {
            return;
        }
        running = new Behind(decor, player);
        running.until = until;
        running.observer = decor.getViewTreeObserver();
        running.observer.addOnPreDrawListener(running);
        running.over = player.getViewTreeObserver();
        running.over.addOnPreDrawListener(running.moves);
    }

    /** For ms from now it does not draw at all, if the player is open (hold). */
    static void longer(int ms) {
        if (running != null) {
            running.until = Math.max(running.until, SystemClock.uptimeMillis() + ms);
        }
    }

    /** The open player hides the app's own window now: whatever changes there is not seen. */
    static boolean covers() {
        return running != null && running.covered();
    }

    private ViewTreeObserver observer, over;

    public static void release() {
        Behind old = running;
        running = null;
        carried = false;
        if (old != null) {
            ViewTreeObserver observer = old.decor.getViewTreeObserver();
            if (observer.isAlive()) {
                observer.removeOnPreDrawListener(old);
            }
            observer = old.player.getViewTreeObserver();
            if (observer.isAlive()) {
                observer.removeOnPreDrawListener(old.moves);
            }
        }
    }

    private boolean covered() {
        if (!player.isAttachedToWindow() || !player.isShown()) {
            return false;
        }
        if (carried) {
            return true;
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
        if (running != this) {
            return true;
        }
        long now = SystemClock.uptimeMillis();
        // the system waits for this window too after a turn or on the way back to the app: such a frame goes through
        boolean turned = decor.getWidth() != drawnWidth || decor.getHeight() != drawnHeight;
        boolean moving = carried || now < until || now - movedAt < STILL_MS && now - startedAt > BACK_MS;
        boolean due = now - askedAt > SILENT_MS || now - drawnAt >= EVERY_MS;
        askedAt = now;
        if (!turned && (moving || !due) && covered()) {
            return false;
        }
        drawnAt = now;
        drawnWidth = decor.getWidth();
        drawnHeight = decor.getHeight();
        return true;
    }
}
