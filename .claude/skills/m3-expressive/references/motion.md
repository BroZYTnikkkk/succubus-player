# M3 Expressive Motion (Spring Physics)

M3 Expressive replaces fixed `duration + easing` curves with **physics-based springs** (`stiffness` + `dampingRatio`). Springs stay smooth and velocity-preserving when interrupted mid-flight (e.g., rapid taps or cover swipes).

## Official Expressive Spring Tokens (`MotionScheme.expressive()`)

### 1. Spatial Springs (position, size, scale, rotation, shape morph)
Underdamped (`dampingRatio < 1.0`) — intentional gentle overshoot for lively physical feel.

| Token | `dampingRatio` (ζ) | `stiffness` (k) | Use for |
|---|---|---|---|
| **Fast Spatial** | `0.6` | `800` | Small controls: icon button press/morph, switch thumb, chip toggle, play/pause shape |
| **Default Spatial** | `0.8` | `380` | Medium/partial-screen moves: bottom sheets, menus, floating dock pill, mini-player swipe |
| **Slow Spatial** | `0.8` | `200` | Full-screen transitions: player open/close, cover ↔ lyrics mode switch, tab page shift |

### 2. Effects Springs (color, alpha, elevation, blur amount)
Critically damped (`dampingRatio = 1.0`) — **zero overshoot** so alpha/color never clamp or flicker.

| Token | `dampingRatio` (ζ) | `stiffness` (k) | Use for |
|---|---|---|---|
| **Fast Effects** | `1.0` | `3800` | Small tint/state-layer flashes, icon recolor on tap |
| **Default Effects** | `1.0` | `1600` | Standard fades, tonal container highlight, text alpha |
| **Slow Effects** | `1.0` | `800` | Large backdrop color crossfade on song change, full-screen scrim fade |

## Java DEX Spring Integrator (zero dependencies, 60–120 Hz safe)

Do NOT rely on `androidx.dynamicanimation` if absent or obfuscated in client APK. A 15-line damped harmonic oscillator in Java DEX is exact, allocation-free, and frame-rate independent:

```java
// Semi-implicit Euler with sub-stepping for stability at high stiffness (k up to 3800)
public final class Spring1D {
    public float value, velocity, target;
    private float stiffness, damping; // damping = 2 * zeta * sqrt(k)

    public void setParams(float dampingRatio, float stiffness) {
        this.stiffness = stiffness;
        this.damping = 2f * dampingRatio * (float) Math.sqrt(stiffness);
    }

    /** Returns true while still moving. dt in seconds (clamped <= 0.05f). */
    public boolean step(float dt) {
        dt = Math.min(Math.max(dt, 0f), 0.05f);
        int steps = stiffness > 1000f ? 4 : 2;
        float h = dt / steps;
        for (int i = 0; i < steps; i++) {
            float accel = -stiffness * (value - target) - damping * velocity;
            velocity += accel * h;
            value += velocity * h;
        }
        if (Math.abs(value - target) < 0.0005f && Math.abs(velocity) < 0.001f) {
            value = target;
            velocity = 0f;
            return false;
        }
        return true;
    }
}
```

## Rules for Animation Quality & Token Economy

- **Interruptible by default:** never reset `value` or `velocity` when `target` flips mid-animation; only update `target` and keep stepping.
- **Stop invalidating when settled:** when `step(dt)` returns `false`, stop calling `postInvalidateOnAnimation()`. Idle views must cost 0 CPU/GPU.
- **Clamp visual outputs of spatial springs:** e.g., corner radius `>= 0`, scale `> 0.05f`, even when spring overshoots slightly.
- **HTML prototype approximation:** in `preview_template.html`, run the exact same JS `Spring1D` loop in `requestAnimationFrame` (not CSS transitions) so the browser preview matches Android 1:1.
