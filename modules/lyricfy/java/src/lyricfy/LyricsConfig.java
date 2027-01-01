// LyricFy for Succubus Player. Typed settings store matching settings.py FX_DEFAULTS (0..63).
package lyricfy;

/**
 * Pure Java immutable-snapshot configuration matching lyricfy_py/settings.py FX_DEFAULTS.
 * Thread-safe reads via volatile array reference; zero locks on the UI render path.
 */
public final class LyricsConfig {

    public static final int P_BRIGHTNESS = 0;        // 0 fade, 1 sweep, 2 none
    public static final int P_ANCHOR = 1;            // 0 window centred on line start, 1 starting there
    public static final int P_HOLD = 2;              // % of line life in full state
    public static final int P_CURVE = 3;             // morph curve 0..6
    public static final int P_FADE_OUT_MS = 4;       // line dims this long after last word
    public static final int P_WORD_FADE = 5;         // words light up by their own timings
    public static final int P_CHAR_RAMP = 6;         // letter-by-letter ramp
    public static final int P_CHAR_RAMP_PCT = 7;     // % of word window one letter takes
    public static final int P_SCROLL = 8;            // 0 kinetic, 1 morph, 2 none
    public static final int P_SLIDE_MS = 9;
    public static final int P_DECELERATE = 10;
    public static final int P_OFFSET = 11;           // seconds added to position
    public static final int P_WHEEL = 12;            // untimed lyrics: 0 mill, 1 barrel, 2 flat
    public static final int P_WHEEL_RADIUS = 13;     // % of view height
    public static final int P_WHEEL_DRIFT = 14;      // % drift across a line (5..100)
    public static final int P_SWEEP_OUT = 15;        // % of line after which sweep dims sung text
    public static final int P_SWEEP_EARLY = 16;      // % of line lighting edge finishes early
    public static final int P_SWEEP_REVERSE = 17;    // dim back by word timings
    public static final int P_SWEEP_SOFT = 18;       // soft edges
    public static final int P_SWEEP_SOFT_DP = 19;
    public static final int P_SWEEP_CURVE = 20;      // 0..6
    public static final int P_SWEEP_WORD_CURVE = 21; // 0..4
    public static final int P_INACTIVE_SCALE = 22;
    public static final int P_INACTIVE_ALPHA = 23;
    public static final int P_BLUR = 24;             // depth blur by distance from active line
    public static final int P_BLUR_DP = 25;          // max blur dp
    public static final int P_ALIGN = 26;            // 0 start, 1 centre, 2 end
    public static final int P_DUET = 27;             // second voice on opposite edge
    public static final int P_BACKING_ALPHA = 28;
    public static final int P_FOCUS = 29;            // vertical focus fraction of height
    public static final int P_GAP_DP = 30;
    public static final int P_GLOW = 31;             // lit text glow
    public static final int P_TEXT_SCALE = 32;       // multiplier for player text size
    public static final int P_UNFILLED_ALPHA = 33;   // unlit words on current line
    public static final int P_PREDICT = 34;          // LFy Predict
    public static final int P_SOUNDS = 35;           // light syllables instead of words
    public static final int P_BACKING_SCALE = 36;    // backing line text size ratio
    public static final int P_DOUBLE_SEEK = 37;      // seek only on double tap
    public static final int P_TAP_PAUSE = 38;        // double tap current line pauses
    public static final int P_SWIPE = 39;            // horizontal track swipe
    public static final int P_SCRUB = 40;            // hold current line & drag scrub
    public static final int P_SCRUB_HOLD_MS = 41;
    public static final int P_SCRUB_SPEED = 42;
    public static final int P_HAPTIC = 43;
    public static final int P_SCRUB_FLAT = 44;       // all lines full scale while scrubbing
    public static final int P_PILL_OUTLINE = 45;     // scrub pill outline instead of fill
    public static final int P_PILL_ALPHA = 46;
    public static final int P_WIDE_TAP = 47;         // tap between lines takes nearest (48 dp)
    public static final int P_VIGNETTE = 48;         // 0..100 viewer only
    public static final int P_DIM = 49;              // 0..230 viewer only
    public static final int P_GRAIN = 50;            // 0..100 viewer only
    public static final int P_SHADOW = 51;           // shadow radius dp, 0 = none
    public static final int P_CAP_FIRST = 52;        // capitalize first letter
    public static final int P_ALL_CAPS = 53;         // ALL CAPS lyric lines
    public static final int P_ALL_CAPS_NO_BG = 54;   // exclude backing vocals from ALL CAPS
    public static final int P_AUTO_PAUSE = 55;       // auto-insert pause rows on gaps >= 5 s
    public static final int P_FREE_SCROLL_SEC = 56;  // seconds before auto-scroll returns (0..15)
    public static final int P_SCROLL_OFFSET = 57;    // early scroll lead seconds (-2..2)
    public static final int P_PAUSE_LIT_MS = 58;     // pause glyph fade-in ms (0 = auto)
    public static final int P_PAUSE_DIM_MS = 59;     // pause glyph fade-out ms (0 = auto)
    public static final int P_PAUSE_LIT_CURVE = 60;  // 0 smoothstep, 1 linear, 2 ease-in, 3 ease-out
    public static final int P_PAUSE_DIM_CURVE = 61;  // 0 smoothstep, 1 linear, 2 ease-in, 3 ease-out
    public static final int P_PILL_PAD_DP = 62;      // scrub pill horizontal padding dp
    public static final int P_PILL_RADIUS_PCT = 63;  // scrub pill roundness % (0..100)
    public static final int COUNT = 64;

    public static final float[] DEFAULTS = {
            0, 0, 30, 1, 350, 1, 1, 60, 0, 1500, 2.6f, 0, 0, 150, 35, 60, 10, 1, 0, 40, 0, 0,
            0.92f, 0.38f, 1, 4.8f, 0, 1, 0.6f, 0.4f, 16, 1, 1, 0.45f,
            0, 0, 0.8f,
            0, 1, 1, 1, 400, 1, 1, 1, 0, 0.1f, 1,
            52, 0, 35, 4,
            0, 0, 1, 1, 3, 0, 0, 0, 0, 0, 12, 80
    };

    private static volatile float[] state = DEFAULTS.clone();

    private LyricsConfig() {
    }

    public static void configure(float[] in) {
        final float[] next = new float[COUNT];
        for (int i = 0; i < COUNT; i++) {
            next[i] = in != null && i < in.length ? in[i] : DEFAULTS[i];
        }
        state = next;
    }

    public static float get(int index) {
        return state[index];
    }

    public static boolean on(int index) {
        return state[index] != 0f;
    }

    public static int getInt(int index) {
        return (int) state[index];
    }

    public static float clamp(float value, float low, float high) {
        return value < low ? low : Math.min(value, high);
    }

    // -- Typed getters

    public static int brightnessMode() { return (int) state[P_BRIGHTNESS]; }
    public static int anchorMode() { return (int) state[P_ANCHOR]; }
    public static float holdPct() { return clamp(state[P_HOLD], 0f, 90f); }
    public static int curveMode() { return Math.round(clamp(state[P_CURVE], 0f, 6f)); }
    public static float fadeOutSec() { return clamp(state[P_FADE_OUT_MS], 0f, 3000f) / 1000f; }
    public static boolean wordFade() { return state[P_WORD_FADE] != 0f; }
    public static boolean charRamp() { return state[P_CHAR_RAMP] != 0f; }
    public static float charRampPct() { return clamp(state[P_CHAR_RAMP_PCT], 10f, 100f) / 100f; }
    public static int scrollMode() { return (int) state[P_SCROLL]; }
    public static float slideMs() { return clamp(state[P_SLIDE_MS], 300f, 4000f); }
    public static float decelerate() { return clamp(state[P_DECELERATE], 0.5f, 5f); }
    public static float offsetSec() { return state[P_OFFSET]; }
    public static int wheelMode() { return (int) state[P_WHEEL]; }
    public static float wheelRadiusPct() { return clamp(state[P_WHEEL_RADIUS], 50f, 800f); }
    public static float wheelDrift() { return clamp(state[P_WHEEL_DRIFT], 5f, 100f) / 100f; }
    public static float sweepOutPct() { return clamp(state[P_SWEEP_OUT], 0f, 95f); }
    public static float sweepEarlyPct() { return clamp(state[P_SWEEP_EARLY], 0f, 95f); }
    public static boolean sweepReverse() { return state[P_SWEEP_REVERSE] != 0f; }
    public static boolean sweepSoft() { return state[P_SWEEP_SOFT] != 0f; }
    public static float sweepSoftDp() { return clamp(state[P_SWEEP_SOFT_DP], 8f, 100f); }
    public static int sweepCurve() { return Math.round(clamp(state[P_SWEEP_CURVE], 0f, 6f)); }
    public static int sweepWordCurve() { return Math.round(clamp(state[P_SWEEP_WORD_CURVE], 0f, 4f)); }
    public static float inactiveScale() { return clamp(state[P_INACTIVE_SCALE], 0.5f, 1f); }
    public static float inactiveAlpha() { return clamp(state[P_INACTIVE_ALPHA], 0.05f, 1f); }
    public static boolean blurEnabled() { return state[P_BLUR] != 0f; }
    public static float blurDp() { return clamp(state[P_BLUR_DP], 0f, 20f); }
    public static int align() { return (int) state[P_ALIGN]; }
    public static boolean duet() { return state[P_DUET] != 0f; }
    public static float backingAlpha() { return clamp(state[P_BACKING_ALPHA], 0.1f, 1f); }
    public static float focus() { return clamp(state[P_FOCUS], 0.15f, 0.85f); }
    public static float gapDp() { return clamp(state[P_GAP_DP], 0f, 64f); }
    public static boolean glowEnabled() { return state[P_GLOW] != 0f; }
    public static float textScale() { return clamp(state[P_TEXT_SCALE], 0.5f, 2.5f); }
    public static float unfilledAlpha() { return clamp(state[P_UNFILLED_ALPHA], 0.1f, 1f); }
    public static boolean predictEnabled() { return state[P_PREDICT] != 0f; }
    public static boolean soundsEnabled() { return state[P_SOUNDS] != 0f; }
    public static float backingScale() { return clamp(state[P_BACKING_SCALE], 0.5f, 1.2f); }
    public static boolean doubleSeek() { return state[P_DOUBLE_SEEK] != 0f; }
    public static boolean tapPause() { return state[P_TAP_PAUSE] != 0f; }
    public static boolean swipeEnabled() { return state[P_SWIPE] != 0f; }
    public static boolean scrubEnabled() { return state[P_SCRUB] != 0f; }
    public static long scrubHoldMs() { return (long) clamp(state[P_SCRUB_HOLD_MS], 200f, 1000f); }
    public static float scrubSpeed() { return clamp(state[P_SCRUB_SPEED], 0.3f, 3f); }
    public static boolean hapticEnabled() { return state[P_HAPTIC] != 0f; }
    public static boolean scrubFlat() { return state[P_SCRUB_FLAT] != 0f; }
    public static boolean pillOutline() { return state[P_PILL_OUTLINE] != 0f; }
    public static float pillAlpha() { return clamp(state[P_PILL_ALPHA], 0f, 1f); }
    public static boolean wideTap() { return state[P_WIDE_TAP] != 0f; }
    public static float vignette() { return clamp(state[P_VIGNETTE], 0f, 100f); }
    public static int dim() { return Math.round(clamp(state[P_DIM], 0f, 230f)); }
    public static float grain() { return clamp(state[P_GRAIN], 0f, 100f); }
    public static float shadowDp() { return clamp(state[P_SHADOW], 0f, 16f); }
    public static boolean capFirst() { return state[P_CAP_FIRST] != 0f; }
    public static boolean allCaps() { return state[P_ALL_CAPS] != 0f; }
    public static boolean allCapsNoBg() { return state[P_ALL_CAPS_NO_BG] != 0f; }
    public static boolean autoPause() { return state[P_AUTO_PAUSE] != 0f; }
    public static long freeScrollMs() { return Math.round(clamp(state[P_FREE_SCROLL_SEC], 0f, 15f) * 1000f); }
    public static float scrollOffsetSec() { return clamp(state[P_SCROLL_OFFSET], -2f, 2f); }
    public static float pauseLitMs() { return clamp(state[P_PAUSE_LIT_MS], 0f, 5000f); }
    public static float pauseDimMs() { return clamp(state[P_PAUSE_DIM_MS], 0f, 5000f); }
    public static int pauseLitCurve() { return (int) state[P_PAUSE_LIT_CURVE]; }
    public static int pauseDimCurve() { return (int) state[P_PAUSE_DIM_CURVE]; }
    public static float pillPadDp() { return clamp(state[P_PILL_PAD_DP], 4f, 28f); }
    public static float pillRadiusPct() { return clamp(state[P_PILL_RADIUS_PCT], 0f, 100f) / 100f; }
}
