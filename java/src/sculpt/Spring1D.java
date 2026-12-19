// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

/**
 * Material 3 Expressive 1D damped harmonic oscillator (semi-implicit Euler with sub-stepping).
 * Matches the 6 official MotionScheme.expressive() spring tokens and falls back to critically
 * damped motion (1.0 / 1800) when springs are disabled or reduced motion is active.
 */
public final class Spring1D {
    // Official M3E spatial spring tokens (underdamped: lively overshoot).
    public static final float FAST_SPATIAL_Z = 0.6f;
    public static final float FAST_SPATIAL_K = 800f;
    public static final float DEFAULT_SPATIAL_Z = 0.8f;
    public static final float DEFAULT_SPATIAL_K = 380f;
    public static final float SLOW_SPATIAL_Z = 0.8f;
    public static final float SLOW_SPATIAL_K = 200f;

    // Official M3E effects spring tokens (critically damped: zero overshoot).
    public static final float FAST_EFFECTS_Z = 1.0f;
    public static final float FAST_EFFECTS_K = 3800f;
    public static final float DEFAULT_EFFECTS_Z = 1.0f;
    public static final float DEFAULT_EFFECTS_K = 1600f;
    public static final float SLOW_EFFECTS_Z = 1.0f;
    public static final float SLOW_EFFECTS_K = 800f;

    // Critically damped non-spring fallback token.
    public static final float FLAT_Z = 1.0f;
    public static final float FLAT_K = 1800f;

    private static final float MAX_DT = 0.05f;
    private static final float POS_EPS = 0.0005f;
    private static final float VEL_EPS = 0.001f;

    private static volatile boolean springs = true;
    private static volatile boolean morph = true;
    private static volatile boolean cutMotion = false;

    public float value;
    public float velocity;
    public float target;

    private float baseZeta;
    private float baseStiffness;
    private float lastZeta = -1f;
    private float lastStiffness = -1f;
    private float damping;

    public Spring1D(float initial, float dampingRatio, float stiffness) {
        this.value = initial;
        this.target = initial;
        this.velocity = 0f;
        setParams(dampingRatio, stiffness);
    }

    /** Creates a new spring initialized at rest at initial with the given M3E token parameters. */
    public static Spring1D create(float initial, float zeta, float stiffness) {
        return new Spring1D(initial, zeta, stiffness);
    }

    /** Updates global M3E physics flags from Python (springs, shape morphing, reduced motion). */
    public static void setConfig(boolean springsEnabled, boolean morphEnabled, boolean reducedMotion) {
        springs = springsEnabled;
        morph = morphEnabled;
        cutMotion = reducedMotion;
    }

    public static boolean springsOn() {
        return springs;
    }

    public static boolean morphOn() {
        return morph;
    }

    public static boolean motionCut() {
        return cutMotion;
    }

    /** Updates base spring parameters without resetting value or velocity. */
    public void setParams(float dampingRatio, float stiffness) {
        this.baseZeta = Math.max(0f, dampingRatio);
        this.baseStiffness = Math.max(0.01f, stiffness);
        this.lastZeta = -1f;
        this.lastStiffness = -1f;
    }

    /** Interruptibly sets a new target; preserves current value and velocity unless motion is cut. */
    public void setTarget(float nextTarget) {
        this.target = nextTarget;
        if (cutMotion) {
            this.value = nextTarget;
            this.velocity = 0f;
        }
    }

    /** Immediately snaps value and target to v and clears velocity. */
    public void snap(float v) {
        this.value = v;
        this.target = v;
        this.velocity = 0f;
    }

    public float effectiveZeta() {
        return (springs && !cutMotion) ? baseZeta : FLAT_Z;
    }

    public float effectiveStiffness() {
        return (springs && !cutMotion) ? baseStiffness : FLAT_K;
    }

    public boolean isSettled() {
        return Math.abs(value - target) < POS_EPS && Math.abs(velocity) < VEL_EPS;
    }

    /**
     * Advances the spring by dt seconds (clamped to [0, 0.05]).
     * Returns true while still moving; returns false once settled (caller should stop invalidating).
     */
    public boolean step(float dt) {
        if (cutMotion) {
            value = target;
            velocity = 0f;
            return false;
        }
        if (dt < 0f) {
            dt = 0f;
        } else if (dt > MAX_DT) {
            dt = MAX_DT;
        }
        float k = effectiveStiffness();
        float z = effectiveZeta();
        if (k != lastStiffness || z != lastZeta) {
            lastStiffness = k;
            lastZeta = z;
            damping = 2f * z * (float) Math.sqrt(k);
        }
        int steps = k > 1000f ? 4 : 2;
        float h = dt / steps;
        float c = damping;
        for (int i = 0; i < steps; i++) {
            float accel = -k * (value - target) - c * velocity;
            velocity += accel * h;
            value += velocity * h;
        }
        if (Math.abs(value - target) < POS_EPS && Math.abs(velocity) < VEL_EPS) {
            value = target;
            velocity = 0f;
            return false;
        }
        return true;
    }
}
