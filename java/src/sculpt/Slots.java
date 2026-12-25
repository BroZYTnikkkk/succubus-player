// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

/**
 * Cards in a line, one of them under a finger: where each stands, and the place nearest to the one that is held. The
 * others make way for it by springs, let go it goes to its place with the finger's speed. Along one line only, in any
 * unit; no Android in it, so tests/touch.py runs it on a computer.
 */
final class Slots {
    private static final float ZETA = 1f, STIFFNESS = 520f;  // no overshoot: a card that swings past its place looks lost
    private static final float PULL = 0.25f;  // past the ends the card goes on, but slower than the finger
    private static final float REST = 0.4f, SLOW = 8f;

    final int count;
    private final float[] start, size, gap;  // as they stood when the drag began, in that order; gap: after each place
    private final Spring1D[] at;
    private final int[] order;  // the card on each place
    private final float slack;  // a finger that trembles halfway does not make them jump to and fro
    private int held = -1;
    private boolean inHand;

    Slots(float[] start, float[] size, float slack) {
        count = start.length;
        this.start = start;
        this.size = size;
        this.slack = slack;
        gap = new float[count];
        at = new Spring1D[count];
        order = new int[count];
        for (int i = 0; i < count; i++) {
            gap[i] = i + 1 < count ? start[i + 1] - start[i] - size[i] : 0f;
            at[i] = Spring1D.create(start[i], ZETA, STIFFNESS);
            order[i] = i;
        }
    }

    int held() {
        return held;
    }

    boolean inHand() {
        return inHand;
    }

    /** Where a card stands now. */
    float at(int card) {
        return at[card].value;
    }

    /** Where it is going: the place that waits for the one held. */
    float place(int card) {
        float x = count == 0 ? 0f : start[0];
        for (int i = 0; i < count; i++) {
            if (order[i] == card) {
                return x;
            }
            x += size[order[i]] + gap[i];
        }
        return x;
    }

    /** The card at a point of the line, -1 for none. */
    int under(float x) {
        if (held >= 0 && x >= at(held) && x <= at(held) + size[held]) {
            return held;  // it lies over the others
        }
        for (int i = 0; i < count; i++) {
            if (x >= at(i) && x <= at(i) + size[i]) {
                return i;
            }
        }
        return -1;
    }

    void take(int card) {
        held = card;
        inHand = true;
        at[card].velocity = 0f;
    }

    /** The held card's start follows the finger. True when another place became the nearest. */
    boolean drag(float x) {
        if (!inHand) {
            return false;
        }
        float low = start[0], high = start[count - 1] + size[count - 1] - size[held];
        at[held].value = x < low ? low + (x - low) * PULL : x > high ? high + (x - high) * PULL : x;
        int now = 0;
        while (order[now] != held) {
            now++;
        }
        int best = now;
        float away = Math.abs(at[held].value - place(held)) - slack, begin = start[0];
        for (int i = 0; i < count; i++) {  // the held one on each place, the others over it in their order
            float far = Math.abs(at[held].value - begin);
            if (i != now && far < away) {
                away = far;
                best = i;
            }
            if (i + 1 < count) {
                begin += size[order[i < now ? i : i + 1]] + gap[i];
            }
        }
        if (best == now) {
            return false;
        }
        for (int i = now; i != best; i += best > now ? 1 : -1) {
            order[i] = order[i + (best > now ? 1 : -1)];
        }
        order[best] = held;
        return true;
    }

    /** The finger is up. keep: false puts all of them back where they stood. */
    void let(float speed, boolean keep) {
        inHand = false;
        if (!keep) {
            for (int i = 0; i < count; i++) {
                order[i] = i;
            }
        }
        if (held >= 0) {
            at[held].velocity = keep ? speed : 0f;
        }
    }

    /** One frame. True while anything moves by itself. */
    boolean step(float seconds) {
        boolean moves = false;
        for (int i = 0; i < count; i++) {
            if (inHand && i == held) {
                continue;
            }
            Spring1D spring = at[i];
            float to = place(i);
            if (spring.target != to) {
                spring.setTarget(to);
            }
            spring.step(seconds);
            if (Math.abs(spring.value - to) < REST && Math.abs(spring.velocity) < SLOW) {
                spring.snap(to);
            } else {
                moves = true;
            }
        }
        return moves;
    }

    boolean changed() {
        for (int i = 0; i < count; i++) {
            if (order[i] != i) {
                return true;
            }
        }
        return false;
    }

    int[] order() {
        return order.clone();
    }
}
