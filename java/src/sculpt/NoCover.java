// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

/** How much of the big cover's place belongs to songs without a picture, 0..1, for the frame drawn now (CanvasFx.solid,
 *  P-251): over a Canvas video their grey tile goes away. Each of the view's places fades on its own, so a swipe between
 *  two songs never jumps. */
final class NoCover {
    static final long AFTER = 400L;  // ms a place stands empty before it counts: its cover may be on the way
    private static final float WHOLE = 250f;  // ms from a whole tile to none
    private static final long LONG_AGO = 500L;  // ms without a frame: another opening, a cover stands there at once

    private final float[] clear = new float[3];  // 0 the place is as solid as ever .. 1 its tile is gone
    private final long[] since = new long[3];
    private long drawn;
    private boolean moves;

    /** here, next: the places of the song and of the one swiped to (-1: none), and whether they are empty; way: how far
     *  the swipe is, 0..1. */
    float at(int here, boolean empty, int next, boolean nextEmpty, float way, long now) {
        long ms = now - drawn;
        drawn = now;
        moves = false;
        float share = 0f;
        for (int i = 0; i < clear.length; i++) {
            if (i == here ? !empty : i != next || !nextEmpty) {
                since[i] = 0L;
            } else if (since[i] == 0L) {
                since[i] = now;
            }
            boolean waits = since[i] != 0L && now - since[i] < AFTER;
            float target = since[i] != 0L && (!waits || clear[i] == 1f) ? 1f : 0f;
            if (i != here && i != next || target == 0f && ms > LONG_AGO) {
                clear[i] = 0f;
                target = 0f;
            }
            float step = Math.min(64L, Math.max(0L, ms)) / WHOLE;
            clear[i] = clear[i] < target ? Math.min(target, clear[i] + step) : Math.max(target, clear[i] - step);
            moves |= waits || clear[i] != target;
            share += i == here ? clear[i] * (1f - way) : i == next ? clear[i] * way : 0f;
        }
        return share;
    }

    /** Whether another frame is wanted although nothing moves on its own. */
    boolean moves() {
        return moves;
    }
}
