// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

/**
 * The mini player's clock, twice a second: moves the line or the ring itself, and wakes Python only when the song, the pause
 * or the cover's picture changed (P-235). Python asked ten things of Java in each tick, and beside a busy Python thread
 * every one of them can wait 5 ms: 50 ms of the UI thread for nothing. One card at a time.
 */
public final class MiniClock implements Runnable {
    private static final long EVERY = 500;
    private static final Handler ui = new Handler(Looper.getMainLooper());
    private static MiniClock now;

    private final Runnable changed;
    private final ImageReceiver cover;
    private final View line;  // null: M3E's ring instead
    private final ViewGroup ring;
    private MessageObject song;
    private boolean paused, asks, looked;
    private int picture;

    private MiniClock(Runnable changed, ImageReceiver cover, View line, ViewGroup ring) {
        this.changed = changed;
        this.cover = cover;
        this.line = line;
        this.ring = ring;
    }

    public static void start(Runnable changed, ImageReceiver cover, View line, ViewGroup ring) {
        if (now != null) {
            stop(now.changed);
        }
        now = new MiniClock(changed, cover, line, ring);
        ui.postDelayed(now, EVERY);
    }

    /** changed: whose clock it is; another card's goes on. */
    public static void stop(Runnable changed) {
        if (now != null && now.changed == changed) {
            ui.removeCallbacks(now);
            now = null;
        }
    }

    /** Python waits for a cover that is being read: it is woken on every tick until it has it. */
    public static void asks(boolean every) {
        if (now != null) {
            now.asks = every;
        }
    }

    @Override
    public void run() {
        if (now != this) {
            return;
        }
        if (!MiniTouch.slides()) {
            MediaController media = MediaController.getInstance();
            MessageObject message = media.getPlayingMessageObject();
            boolean rests = media.isMessagePaused();
            Bitmap bitmap = cover == null ? null : cover.getBitmap();
            int id = bitmap == null ? 0 : System.identityHashCode(bitmap);
            if (!looked || asks || message == null || message != song || rests != paused || id != picture) {
                looked = true;
                song = message;
                paused = rests;
                picture = id;
                changed.run();
                if (now != this) {
                    return;  // nothing plays: the card has gone
                }
            } else if (line != null) {
                line.setScaleX(Math.max(0f, Math.min(1f, message.audioProgress)));
            } else if (ring != null) {
                M3eDock.miniProgress(ring, Math.max(0f, Math.min(1f, message.audioProgress)));
            }
        }
        ui.postDelayed(this, EVERY);
    }
}
