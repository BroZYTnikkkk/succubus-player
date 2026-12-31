// Pure desktop JVM test suite for LyricFy's Android-free core classes: Spring, LyricsConfig, Predict.
package lyricfy;

import java.util.Arrays;

public final class EngineTests {

    private static int passed = 0;

    private static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("FAIL: " + msg);
        }
        passed++;
    }

    private static void checkClose(double actual, double expected, double eps, String msg) {
        if (Double.isNaN(actual) || Double.isInfinite(actual) || Math.abs(actual - expected) > eps) {
            throw new AssertionError("FAIL: " + msg + " (expected " + expected + ", got " + actual + ")");
        }
        passed++;
    }

    // -- Spring tests

    private static void testSpring() {
        // 1. Convergence to target
        final Spring scroll = Spring.forScroll();
        scroll.snap(0f);
        scroll.setTarget(420f);
        boolean moving = true;
        for (int i = 0; i < 300; i++) {
            moving = scroll.step(1f / 60f);
            check(!Float.isNaN(scroll.getValue()) && !Float.isInfinite(scroll.getValue()), "scroll value finite");
            if (!moving) {
                break;
            }
        }
        check(scroll.isSettled(), "scroll spring settled within 5 s");
        checkClose(scroll.getValue(), 420.0, 0.5, "scroll converged to target");
        checkClose(scroll.getVelocity(), 0.0, 1e-4, "scroll velocity zero on settle");

        final Spring scale = Spring.forScale();
        scale.snap(0.92f);
        scale.setTarget(1.0f);
        for (int i = 0; i < 240; i++) {
            if (!scale.step(1f / 60f)) {
                break;
            }
        }
        check(scale.isSettled(), "scale spring settled");
        checkClose(scale.getValue(), 1.0, 1e-3, "scale converged");

        final Spring alpha = Spring.forAlpha();
        alpha.snap(0.38f);
        alpha.setTarget(1.0f);
        for (int i = 0; i < 240; i++) {
            if (!alpha.step(1f / 60f)) {
                break;
            }
        }
        check(alpha.isSettled(), "alpha spring settled");
        checkClose(alpha.getValue(), 1.0, 1e-3, "alpha converged");

        // 2. Stability under huge dt = 0.5f, 0f, -0.1f
        final Spring robust = Spring.forScroll();
        robust.snap(0f);
        robust.setTarget(1000f);
        check(robust.step(0f), "dt=0 returns moving when unsettled");
        checkClose(robust.getValue(), 0.0, 1e-6, "dt=0 does not move");
        check(robust.step(-0.1f), "negative dt returns moving when unsettled");
        checkClose(robust.getValue(), 0.0, 1e-6, "negative dt does not move");
        for (int i = 0; i < 100; i++) {
            robust.step(0.5f);
            check(!Float.isNaN(robust.getValue()) && !Float.isInfinite(robust.getValue()), "huge dt value finite");
            check(!Float.isNaN(robust.getVelocity()) && !Float.isInfinite(robust.getVelocity()), "huge dt vel finite");
        }
        check(robust.isSettled(), "huge dt spring still settles cleanly");
        checkClose(robust.getValue(), 1000.0, 0.5, "huge dt spring reaches target");

        // 3. snap() immediate settle
        final Spring snapped = Spring.forScale();
        snapped.setTarget(2.0f);
        snapped.step(0.016f);
        snapped.snap(0.85f);
        check(snapped.isSettled(), "snap settles immediately");
        checkClose(snapped.getValue(), 0.85, 1e-6, "snap value");
        checkClose(snapped.getTarget(), 0.85, 1e-6, "snap target");
        checkClose(snapped.getVelocity(), 0.0, 1e-6, "snap velocity zero");
        check(!snapped.step(0.016f), "step after snap returns false");

        // 4. wordLiftCurve() exact bounds
        checkClose(Spring.wordLiftCurve(-1.0f), 0.0, 1e-6, "wordLiftCurve(-1) == 0");
        checkClose(Spring.wordLiftCurve(-0.001f), 0.0, 1e-6, "wordLiftCurve(-eps) == 0");
        checkClose(Spring.wordLiftCurve(0.0f), 0.0, 1e-6, "wordLiftCurve(0) == 0");
        checkClose(Spring.wordLiftCurve(1.0f), 0.0, 1e-6, "wordLiftCurve(1) == 0");
        checkClose(Spring.wordLiftCurve(1.5f), 0.0, 1e-6, "wordLiftCurve(1.5) == 0");
        final float peakVal = Spring.wordLiftCurve(0.48f);
        check(peakVal >= 0.95f && peakVal <= 1.0f, "wordLiftCurve peak >= 0.95 at 0.48");
        float maxSeen = 0f;
        for (int k = -20; k <= 120; k++) {
            final float u = k / 100f;
            final float v = Spring.wordLiftCurve(u);
            check(!Float.isNaN(v) && v >= 0f && v <= 1f, "wordLiftCurve in [0,1] for u=" + u);
            if (v > maxSeen) {
                maxSeen = v;
            }
        }
        check(maxSeen >= 0.95f, "wordLiftCurve reaches >= 0.95 peak");
    }

    // -- LyricsConfig tests

    private static void testLyricsConfig() {
        check(LyricsConfig.COUNT == 64, "LyricsConfig.COUNT == 64");
        check(LyricsConfig.DEFAULTS.length == 64, "LyricsConfig.DEFAULTS.length == 64");

        // null resets to defaults
        LyricsConfig.configure(null);
        checkClose(LyricsConfig.get(LyricsConfig.P_TEXT_SCALE), 1.0, 1e-6, "default text scale");
        checkClose(LyricsConfig.get(LyricsConfig.P_PILL_RADIUS_PCT), 80.0, 1e-6, "default pill radius");

        // short array overlays prefix and keeps defaults for tail
        LyricsConfig.configure(new float[]{1f, 1f, 55f});
        check(LyricsConfig.brightnessMode() == 1, "short configure updates index 0");
        checkClose(LyricsConfig.get(LyricsConfig.P_HOLD), 55.0, 1e-6, "short configure updates index 2");
        checkClose(LyricsConfig.get(LyricsConfig.P_PILL_PAD_DP), 12.0, 1e-6, "short configure keeps tail default");

        // oversized array safely ignores extra elements
        final float[] big = new float[96];
        Arrays.fill(big, 0f);
        big[LyricsConfig.P_PREDICT] = 1f;
        big[LyricsConfig.P_TEXT_SCALE] = 999f;
        big[LyricsConfig.P_FOCUS] = -5f;
        big[LyricsConfig.P_BLUR_DP] = 999f;
        big[LyricsConfig.P_DIM] = 999f;
        big[LyricsConfig.P_VIGNETTE] = -20f;
        big[LyricsConfig.P_FREE_SCROLL_SEC] = 100f;
        big[LyricsConfig.P_SCROLL_OFFSET] = -99f;
        big[LyricsConfig.P_PILL_PAD_DP] = 0f;
        big[LyricsConfig.P_PILL_RADIUS_PCT] = 250f;
        LyricsConfig.configure(big);

        check(LyricsConfig.predictEnabled(), "oversized configure sets P_PREDICT");
        checkClose(LyricsConfig.textScale(), 2.5, 1e-6, "textScale clamped high");
        checkClose(LyricsConfig.focus(), 0.15, 1e-6, "focus clamped low");
        checkClose(LyricsConfig.blurDp(), 20.0, 1e-6, "blurDp clamped high");
        check(LyricsConfig.dim() == 230, "dim clamped to 230");
        checkClose(LyricsConfig.vignette(), 0.0, 1e-6, "vignette clamped low");
        check(LyricsConfig.freeScrollMs() == 15000L, "freeScrollMs clamped to 15000");
        checkClose(LyricsConfig.scrollOffsetSec(), -2.0, 1e-6, "scrollOffsetSec clamped low");
        checkClose(LyricsConfig.pillPadDp(), 4.0, 1e-6, "pillPadDp clamped low");
        checkClose(LyricsConfig.pillRadiusPct(), 1.0, 1e-6, "pillRadiusPct clamped high");

        LyricsConfig.configure(null);
    }

    // -- Predict tests

    private static void verifySpans(String text, int[][] spans, String label) {
        check(spans != null && spans.length > 0, label + " non-empty spans");
        int prevEnd = 0;
        int prevWord = -1;
        for (int i = 0; i < spans.length; i++) {
            final int s = spans[i][0];
            final int e = spans[i][1];
            final int w = spans[i][2];
            check(s >= prevEnd && e > s && e <= text.length(), label + " valid span bounds at " + i);
            check(w >= prevWord && w >= 0, label + " non-decreasing word index at " + i);
            prevEnd = e;
            prevWord = w;
        }
    }

    private static void testPredictSyllables() {
        checkClose(Predict.SOUND_GAP_SHARE, 0.0, 1e-9, "SOUND_GAP_SHARE must stay 0.0 (E5 disabled)");

        // EN
        final String en = "Hello wonderful make loved (rock-n-roll!)";
        final int[][] enSyl = Predict.syllables(en);
        verifySpans(en, enSyl, "EN");
        check(enSyl.length >= 6, "EN splits multi-syllable words");
        check(!Predict.cjk(en), "EN is not CJK");

        // RU
        final String ru = "Машина едет быстро, знаю!";
        final int[][] ruSyl = Predict.syllables(ru);
        verifySpans(ru, ruSyl, "RU");
        check(ruSyl.length >= 7, "RU splits Cyrillic syllables");

        // CJK
        final String cjk = "東京の夜";
        final int[][] cjkSyl = Predict.syllables(cjk);
        verifySpans(cjk, cjkSyl, "CJK");
        check(cjkSyl.length == 4, "CJK splits 1 sound per char");
        check(Predict.cjk(cjk), "CJK detected");

        // Digits & punctuation & ampersand
        final String nums = "123 & 123456";
        final int[][] numSyl = Predict.syllables(nums);
        verifySpans(nums, numSyl, "digits+amp");
        // 123 -> 3 spans, & -> 1 span, 123456 (>=5 digits) -> 1 atomic span = 5 total
        check(numSyl.length == 5, "digits (<5 split, >=5 atomic) + & produces 5 spans");
    }

    private static void testPredictBoundedLru() {
        Predict.clearGiven();
        for (int i = 0; i < 650; i++) {
            final String key = "line_" + i;
            Predict.give(key, new int[]{0, key.length(), 0});
        }
        check(Predict.givenSize() <= 512, "GIVEN LRU stays <= 512 after 650 inserts");
        check(Predict.givenSize() == 512, "GIVEN LRU fills to 512");
        check(Predict.given("line_0") == null, "oldest entry evicted from GIVEN LRU");
        check(Predict.given("line_649") != null, "newest entry retained in GIVEN LRU");

        // Invalid spans rejected safely
        final int before = Predict.givenSize();
        Predict.give("abc", new int[]{0, 10, 0}); // end > len
        Predict.give("abc", new int[]{0, 2});     // not multiple of 3
        Predict.give("abc", new int[]{2, 3, 0, 1, 2, 1}); // non-monotonic
        check(Predict.given("abc") == null, "invalid spans rejected");
        check(Predict.givenSize() == before, "rejected spans do not grow cache");
        Predict.clearGiven();
    }

    private static void testPredictCurvesAndWindows() {
        // Monotonic non-negative onsets & bounded durations
        final double[][] normal = Predict.curve(6, 2.4);
        check(normal[0].length == 6 && normal[1].length == 6, "curve returns n items");
        for (int i = 0; i < 6; i++) {
            check(normal[0][i] >= 0.0, "onset non-negative");
            check(normal[1][i] >= 0.0, "shown non-negative");
            if (i > 0) {
                check(normal[0][i] >= normal[0][i - 1], "onsets monotonic");
                check(normal[0][i - 1] + normal[1][i - 1] <= normal[0][i] + 1e-9, "no negative overlap");
            }
        }
        check(normal[0][5] + normal[1][5] <= 2.4 + 1e-9, "last syllable within sing");

        // Tight window (sing / n < MIN_SOUND): must still stay within sing without overlap
        final double[][] tight = Predict.curve(10, 0.30);
        for (int i = 0; i < 10; i++) {
            check(tight[0][i] >= 0.0 && tight[1][i] > 0.0, "tight curve positive");
            if (i > 0) {
                check(tight[0][i] >= tight[0][i - 1], "tight onsets monotonic");
                check(tight[0][i - 1] + tight[1][i - 1] <= tight[0][i] + 1e-9, "tight no overlap");
            }
        }
        check(tight[0][9] + tight[1][9] <= 0.30 + 1e-9, "tight curve never exceeds sing");

        // Joined tail-boost curve stays within sing and boosts final syllable relative to normal curve
        final double[][] joined = Predict.curve(6, 2.4, true);
        for (int i = 1; i < 6; i++) {
            check(joined[0][i] >= joined[0][i - 1], "joined onsets monotonic");
            check(joined[0][i - 1] + joined[1][i - 1] <= joined[0][i] + 1e-9, "joined no overlap");
        }
        check(joined[0][5] + joined[1][5] <= 2.4 + 1e-9, "joined stays within sing");
        check(joined[1][5] > normal[1][5], "joined tail boost lengthens tail syllable");

        // Explicit ownEnd capping (E1-E2)
        checkClose(Predict.effectiveWindow(10.0, 25.0, 12.2, 6), 2.2, 1e-9, "ownEnd caps trailing silence");
        checkClose(Predict.effectiveWindow(10.0, 25.0, 0.0, 6), 15.0, 1e-9, "no ownEnd uses inter-line window");
        checkClose(Predict.effectiveWindow(100.0, -1.0, 103.5, 6), 3.5, 1e-9, "last line uses explicit ownEnd");
        checkClose(Predict.effectiveWindow(100.0, -1.0, 0.0, 6), Predict.LAST_WINDOW, 1e-9, "last line default window");
        check(Predict.effectiveWindow(10.0, 25.0, 10.001, 6) >= 0.05, "tiny corrupt ownEnd safely clamped");
        check(Predict.effectiveWindow(100.0, -1.0, 500.0, 4) <= 12.0 + 1e-9, "huge last-line ownEnd clamped");
    }

    private static void testPredictJoinAndRhyme() {
        // Multi-hop JOIN borrowing across 2 donors
        final int[] syls = {12, 4, 4};
        final double[] wins = {0.40, 1.00, 1.60};
        final double[] mins = {0.10, 0.10, 0.10};
        final boolean[] want = {true, true, true};
        // Line 0 needs 1.20 - 0.40 = 0.80. Donor 1 can give min(0.5, 0.6) = 0.50. Donor 2 gives remaining 0.30.
        final Predict.JoinPlan jp = Predict.joinPlan(syls, wins, mins, want, 0, 3);
        check(jp.joined[0], "line 0 marked joined");
        checkClose(jp.borrow[0], 0.80, 1e-6, "multi-hop borrow sums across 2 donors");
        checkClose(jp.donate[1], 0.50, 1e-6, "donor 1 capped at 50% of window");
        checkClose(jp.donate[2], 0.30, 1e-6, "donor 2 covers remaining deficit");

        // Rhyme keys EN & RU
        check(Predict.rhymeKey("Through the dark night").equals(Predict.rhymeKey("Hold the bright light")),
                "EN rhyme night/light");
        check(Predict.rhymeKey("Running out of time!").equals(Predict.rhymeKey("Every single rhyme (yeah)")),
                "EN rhyme time/rhyme with parenthetical");
        check(!Predict.rhymeKey("Black cat").equals(Predict.rhymeKey("Small dog")),
                "EN non-rhyme cat/dog");
        check(Predict.rhymeKey("Тёмной ночи").equals(Predict.rhymeKey("Закрываю очи")),
                "RU rhyme ночи/очи");
        check(Predict.rhymeKey("Моя любовь").equals(Predict.rhymeKey("Кипит кровь")),
                "RU rhyme любовь/кровь");

        // Rhyme-pair tempo stabilization: off leaves array untouched
        final String[] texts = {"Through the dark night", "Walking on the street", "Hold the bright light"};
        final int[] rSyl = {5, 5, 5};
        final double[] rWin = {2.0, 2.0, 2.0};
        final double[] rSing = {1.0, 1.5, 1.2}; // rates 0.20 and 0.24 -> diff 16.7% <= 30%
        final boolean[] rWant = {true, true, true};

        final double[] off = Predict.stabilizeRhymeTempo(texts, rSyl, rWin, rSing, rWant, 0, 3, false);
        checkClose(off[0], 1.0, 1e-9, "rhymeSync=false keeps line 0 unchanged");
        checkClose(off[2], 1.2, 1e-9, "rhymeSync=false keeps line 2 unchanged");

        final double[] on = Predict.stabilizeRhymeTempo(texts, rSyl, rWin, rSing, rWant, 0, 3, true);
        checkClose(on[0], 1.1, 1e-6, "alternate rhyme pair line 0 normalized to avg rate");
        checkClose(on[2], 1.1, 1e-6, "alternate rhyme pair line 2 normalized to avg rate");
        checkClose(on[1], 1.5, 1e-9, "unpaired line 1 unchanged");

        // Rates diverging > 30% must NOT be merged
        final double[] farSing = {0.5, 1.5, 1.5}; // 0.10 vs 0.30 -> 66% diff > 30%
        final double[] farOut = Predict.stabilizeRhymeTempo(texts, rSyl, rWin, farSing, rWant, 0, 3, true);
        checkClose(farOut[0], 0.5, 1e-9, "divergent rhyme rates (>30%) not merged (line 0)");
        checkClose(farOut[2], 1.5, 1e-9, "divergent rhyme rates (>30%) not merged (line 2)");
    }

    public static void main(String[] args) {
        testSpring();
        testLyricsConfig();
        testPredictSyllables();
        testPredictBoundedLru();
        testPredictCurvesAndWindows();
        testPredictJoinAndRhyme();
        System.out.println("EngineTests OK (" + passed + " assertions passed)");
    }
}
