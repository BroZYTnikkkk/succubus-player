// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.RectF;

/** Shared by drawing and hit testing. The host has already applied the page margins. */
final class TransportLayout {
    static final float SIDE = 104f;
    static final float PLAY = 118f;
    private static final float GAP = 8f;
    private static final float MIN = 48f;
    private static final float MAX_SPAN = 2 * SIDE + PLAY + 2 * GAP;

    private TransportLayout() {}

    /** Prefer the actual button over a neighbor's slop. Motion can only cancel the original press. */
    static RectF hit(RectF play, RectF prev, RectF next, RectF held, float x, float y, float dp) {
        if (held != null) {
            return within(held, x, y, 12f * dp) ? held : null;
        }
        float slop = 4f * dp;
        if (x < (prev.right + play.left) * 0.5f && within(prev, x, y, slop)) return prev;
        if (x > (play.right + next.left) * 0.5f && within(next, x, y, slop)) return next;
        return within(play, x, y, slop) ? play : null;
    }

    private static boolean within(RectF r, float x, float y, float slop) {
        return r.right > r.left && r.bottom > r.top && x >= r.left - slop && x <= r.right + slop
                && y >= r.top - slop && y <= r.bottom + slop;
    }

    static void place(RectF play, RectF prev, RectF next, float width, float height, float dp,
                      float playFactor, float sideFactor) {
        float cx = width * 0.5f, cy = height * 0.5f;
        float span = Math.min(width, MAX_SPAN * dp);
        float gap = Math.min(GAP * dp, Math.max(0f, (span - 3 * MIN * dp) * 0.5f));
        float room = span - 2 * gap;
        float min = Math.min(MIN * dp, room / 3f);
        // Distribute only the spare width; near the minimum all three buttons are equal.
        float unit = Math.max(0f, room - 3 * min) / (PLAY + 2 * SIDE - 3 * MIN);
        float p = (min + (PLAY - MIN) * unit) * Math.min(1.28f, Math.max(0.72f, playFactor));
        float s = (min + (SIDE - MIN) * unit) * Math.min(1.28f, Math.max(0.72f, sideFactor));
        // Normalize the two springs together so an interrupted press never moves the outer edges.
        float desired = room > 0f ? room * p / (p + 2 * s) : 0f;
        float half = Math.max(min, Math.min(room - 2 * min, desired)) * 0.5f;
        float playH = Math.min(cy, 34f * dp);
        float sideH = Math.min(cy, 32f * dp);
        if (play != null) {
            play.set(cx - half, cy - playH, cx + half, cy + playH);
        }
        if (prev != null) {
            prev.set(cx - span * 0.5f, cy - sideH, cx - half - gap, cy + sideH);
        }
        if (next != null) {
            next.set(cx + half + gap, cy - sideH, cx + span * 0.5f, cy + sideH);
        }
    }
}
