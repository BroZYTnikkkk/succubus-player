// LyricFy for Succubus Player. Sub-stepped 1D damped spring for Apple Music / Lyricify Fluid motion.
package lyricfy;

/**
 * Pure Java semi-implicit Euler 1D damped spring with fixed max substep for frame-rate independence
 * across 60 Hz, 90 Hz, and 120 Hz displays. Zero Android imports.
 */
public final class Spring {

    public static final float MAX_DT = 0.05f;
    public static final float MAX_STEP = 0.008f;

    // Apple Music / Lyricify Fluid presets
    public static final float SCROLL_STIFFNESS = 175f;
    public static final float SCROLL_DAMPING = 26f;

    public static final float SCALE_STIFFNESS = 220f;
    public static final float SCALE_DAMPING = 28f;

    public static final float ALPHA_STIFFNESS = 190f;
    public static final float ALPHA_DAMPING = 27f;

    private float value;
    private float velocity;
    private float target;
    private float stiffness;
    private float damping;
    private final float posEps;
    private final float velEps;

    public Spring(float stiffness, float damping) {
        this(stiffness, damping, 0.001f, 0.005f);
    }

    public Spring(float stiffness, float damping, float posEps, float velEps) {
        this.stiffness = stiffness;
        this.damping = damping;
        this.posEps = posEps;
        this.velEps = velEps;
    }

    public static Spring forScroll() {
        return new Spring(SCROLL_STIFFNESS, SCROLL_DAMPING, 0.25f, 1.0f);
    }

    public static Spring forScale() {
        return new Spring(SCALE_STIFFNESS, SCALE_DAMPING, 0.001f, 0.005f);
    }

    public static Spring forAlpha() {
        return new Spring(ALPHA_STIFFNESS, ALPHA_DAMPING, 0.001f, 0.005f);
    }

    public void snap(float v) {
        value = v;
        target = v;
        velocity = 0f;
    }

    public void offset(float delta) {
        value += delta;
        target += delta;
    }

    public void setTarget(float t) {
        target = t;
    }

    public void setParams(float stiffness, float damping) {
        this.stiffness = stiffness;
        this.damping = damping;
    }

    /** Advances the spring by dt seconds (clamped to MAX_DT). Returns true if still moving. */
    public boolean step(float dt) {
        if (isSettled()) {
            value = target;
            velocity = 0f;
            return false;
        }
        float rem = dt < 0f ? 0f : Math.min(dt, MAX_DT);
        if (rem <= 0f) {
            return true;
        }
        while (rem > 0f) {
            final float h = rem > MAX_STEP ? MAX_STEP : rem;
            final float acc = stiffness * (target - value) - damping * velocity;
            velocity += acc * h;
            value += velocity * h;
            rem -= h;
        }
        if (isSettled()) {
            value = target;
            velocity = 0f;
            return false;
        }
        return true;
    }

    public boolean isSettled() {
        return Math.abs(target - value) <= posEps && Math.abs(velocity) <= velEps;
    }

    public float getValue() {
        return value;
    }

    public float getTarget() {
        return target;
    }

    public float getVelocity() {
        return velocity;
    }

    /**
     * Smooth rise and soft settle curve for the active singing word's upward lift.
     * Returns 0 at u <= 0 and u >= 1, peaks smoothly at 1.0 around u = 0.48, always in [0, 1].
     */
    public static float wordLiftCurve(float u) {
        if (u <= 0f || u >= 1f) {
            return 0f;
        }
        final float peak = 0.48f;
        final float t = u < peak ? u / peak : (1f - u) / (1f - peak);
        final float s = t * t * (3f - 2f * t);
        return s < 0f ? 0f : (s > 1f ? 1f : s);
    }
}
