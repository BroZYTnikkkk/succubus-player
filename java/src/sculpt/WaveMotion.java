package sculpt;

/** State of one expressive seek bar, independent of the client's progress clock. */
final class WaveMotion {
    final Spring1D amplitude = Spring1D.create(3.5f, Spring1D.DEFAULT_SPATIAL_Z, Spring1D.DEFAULT_SPATIAL_K);
    private final Spring1D press = Spring1D.create(0f, Spring1D.FAST_SPATIAL_Z, Spring1D.FAST_SPATIAL_K);

    boolean drag(boolean held, float dt) {
        float target = held && Spring1D.morphOn() ? 1f : 0f;
        if (M3eMotion.reduced() || !Spring1D.morphOn()) {
            press.snap(target);
            return false;
        }
        press.setTarget(target);
        return press.step(dt);
    }

    float amount() {
        return Math.max(0f, Math.min(1f, press.value));
    }

    boolean wave(boolean active, float dt) {
        float target = active ? 3.5f : 0f;
        if (M3eMotion.reduced()) {
            amplitude.snap(target);
            return false;
        }
        amplitude.setTarget(target);
        return amplitude.step(dt);
    }

    static float center(float x, float start, float end, float halfWidth, float density) {
        // The native track has a 2 dp inset, less than half the pressed width.
        float extra = Math.min((end - start) * 0.5f, Math.max(0f, halfWidth - 2f * density));
        return Math.max(start + extra, Math.min(end - extra, x));
    }
}
