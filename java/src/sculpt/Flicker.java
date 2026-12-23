// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

/**
 * Counts flashes in a video, for Flashes (P-234). The rule is WCAG 2.3.1's: at most three in any second, a flash being two
 * opposite changes of brightness by a tenth, or of saturated red, of a third of the picture at once: what moves across it
 * changes cells too, but one after another. A frame comes as W x H colors and is looked at in cells.
 * Nothing of Android here: tests/touch.py runs it.
 */
final class Flicker {
    static final int W = 16, H = 28;
    private static final int SIDE = 4, CELLS = W / SIDE * (H / SIDE);
    private static final int ENOUGH = CELLS / 3;
    private static final int TURNS = 6;  // opposite changes: three flashes
    private static final long SECOND = 1000, AT_ONCE = 70;  // two frames of a video
    private static final float LIGHT = 0.1f, DARK = 0.8f, RED = 0.0625f;
    private static final float[] LINEAR = new float[256];

    static {
        for (int i = 0; i < 256; i++) {
            float c = i / 255f;
            LINEAR[i] = c <= 0.04045f ? c / 12.92f : (float) Math.pow((c + 0.055f) / 1.055f, 2.4f);
        }
    }

    private final Signal light = new Signal(LIGHT, DARK), red = new Signal(RED, Float.MAX_VALUE);

    void reset() {
        light.begun = red.begun = false;
    }

    /** One more frame, W x H colors: whether the picture has flashed three times within a second. */
    boolean add(long now, int[] colors) {
        for (int cell = 0; cell < CELLS; cell++) {
            int left = cell % (W / SIDE) * SIDE, top = cell / (W / SIDE) * SIDE;
            float r = 0f, g = 0f, b = 0f;
            for (int i = 0; i < SIDE * SIDE; i++) {
                int color = colors[(top + i / SIDE) * W + left + i % SIDE];
                r += LINEAR[color >> 16 & 255];
                g += LINEAR[color >> 8 & 255];
                b += LINEAR[color & 255];
            }
            r /= SIDE * SIDE;
            g /= SIDE * SIDE;
            b /= SIDE * SIDE;
            light.values[cell] = 0.2126f * r + 0.7152f * g + 0.0722f * b;
            red.values[cell] = r >= 0.8f * (r + g + b) ? r - g - b : 0f;
        }
        return light.flashes(now) | red.flashes(now);
    }

    /** Brightness, or red: each cell's last extreme and turn, and the turns of the whole picture. */
    private static final class Signal {
        final float step, below;  // a change that counts, and how dark its darker side has to be
        final float[] values = new float[CELLS], extreme = new float[CELLS];
        final boolean[] falling = new boolean[CELLS];
        final long[] turned = new long[CELLS], turns = new long[TURNS];
        int next;
        boolean begun, fell;

        Signal(float step, float below) {
            this.step = step;
            this.below = below;
        }

        boolean flashes(long now) {
            if (!begun) {
                begun = true;
                fell = false;
                System.arraycopy(values, 0, extreme, 0, CELLS);
                java.util.Arrays.fill(falling, false);
                java.util.Arrays.fill(turned, now - 2 * SECOND);
                java.util.Arrays.fill(turns, now - 2 * SECOND);
                return false;
            }
            int up = 0, down = 0;
            for (int i = 0; i < CELLS; i++) {
                float value = values[i];
                if (falling[i] ? value < extreme[i] : value > extreme[i]) {
                    extreme[i] = value;
                } else if (Math.abs(value - extreme[i]) >= step && Math.min(value, extreme[i]) < below) {
                    falling[i] = !falling[i];
                    extreme[i] = value;
                    turned[i] = now;
                }
                if (now - turned[i] <= AT_ONCE) {
                    if (falling[i]) {
                        down++;
                    } else {
                        up++;
                    }
                }
            }
            if ((fell ? up : down) >= ENOUGH && (fell ? up > down : down > up)) {
                fell = !fell;
                turns[next] = now;
                next = (next + 1) % TURNS;
            }
            return now - turns[next] <= SECOND;  // the oldest of the last TURNS
        }
    }
}
