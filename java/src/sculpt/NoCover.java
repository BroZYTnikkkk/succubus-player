// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

/** How much of the big cover's place belongs to songs without a cover, 0..1, for the frame drawn now (CanvasFx.solid, P-251):
 *  over a Canvas video their grey tile goes away. Between two songs it follows the finger, else it takes a moment. */
final class NoCover {
    static final long AFTER = 400L;  // ms an empty slot stands before it counts: its cover may be on the way
    private static final float WHOLE = 250f;  // ms from a whole tile to none

    private float share;
    private float target;
    private long since;
    private long drawn;
    private boolean waits;

    /** tile, next: the song here and the one swiped to have no cover; gone: how far the swipe is, 0..1. */
    float at(boolean tile, boolean next, float gone, long now) {
        if (!tile) {
            since = 0L;
        } else if (since == 0L) {
            since = share > 0.5f ? now - AFTER : now;  // swiped to, or the next one in a row: it counts already
        }
        waits = tile && now - since < AFTER;
        target = (tile && !waits ? 1f - gone : 0f) + (next ? gone : 0f);
        if (gone > 0f) {
            share = target;
        } else {
            float step = Math.min(64L, Math.max(0L, now - drawn)) / WHOLE;
            share = share < target ? Math.min(target, share + step) : Math.max(target, share - step);
        }
        drawn = now;
        return share;
    }

    /** Whether another frame is wanted although nothing moves on its own. */
    boolean moves() {
        return waits || share != target;
    }
}
