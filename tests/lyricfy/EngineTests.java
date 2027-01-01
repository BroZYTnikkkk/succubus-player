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

    private static void testSpringOffsetPreservesVelocity() {
        final Spring s = Spring.forScroll();
        s.snap(10f);
        s.setTarget(50f);
        s.step(1f / 60f);
        final float value = s.getValue();
        final float target = s.getTarget();
        final float velocity = s.getVelocity();
        check(Math.abs(velocity) > 1e-4f, "spring gained velocity before offset");
        s.offset(7.5f);
        checkClose(s.getValue(), value + 7.5f, 1e-6, "offset shifts value");
        checkClose(s.getTarget(), target + 7.5f, 1e-6, "offset shifts target");
        checkClose(s.getVelocity(), velocity, 1e-6, "offset preserves velocity");
    }

    private static void testDynamicCollapseZeroDoubleGap() {
        final float[] mainHeight = {20f, 10f, 20f, 20f};
        final float[] bgFullHeight = {0f, 0f, 0f, 0f};
        final float[] subHeight = {0f, 0f, 0f, 0f};
        final float[] fullHeight = {20f, 10f, 10f, 20f};
        final float[] bgFactor = {0f, 0f, 0f, 0f};
        final boolean[] collapsible = {false, true, true, false};
        final float[] layoutY = new float[4];
        final float[] totalHeight = new float[1];
        final float gapPx = 8f;
        final float bgGapPx = 4f;

        final float[] factors0 = {1f, 0f, 0f, 1f};
        LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factors0, bgFactor, collapsible, 4, gapPx, bgGapPx, -1, totalHeight);
        checkClose(layoutY[0], 0.0, 1e-6, "collapsed layout row0");
        checkClose(layoutY[1], 28.0, 1e-6, "collapsed layout row1");
        checkClose(layoutY[2], 28.0, 1e-6, "collapsed layout row2");
        checkClose(layoutY[3], 28.0, 1e-6, "collapsed layout row3");
        checkClose(layoutY[3] - (layoutY[0] + mainHeight[0]), gapPx, 1e-6, "single gap when adjacent pauses collapsed");
        checkClose(totalHeight[0], 56.0, 1e-6, "total height when adjacent pauses collapsed");

        final float[] factorsMid = {1f, 0.5f, 0.5f, 1f};
        LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factorsMid, bgFactor, collapsible, 4, gapPx, bgGapPx, -1, totalHeight);
        checkClose(layoutY[3], 46.0, 1e-6, "mid-collapse layout row3");
        checkClose(LyricsMath.heightContribution(10f, 0f, 0f, 0f, 0f, 10f, 0.5f, true, gapPx), 9.0, 1e-6, "collapsible mid contribution");

        final float[] factors1 = {1f, 1f, 1f, 1f};
        LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factors1, bgFactor, collapsible, 4, gapPx, bgGapPx, -1, totalHeight);
        checkClose(layoutY[3], 64.0, 1e-6, "expanded layout row3");
        checkClose(LyricsMath.heightContribution(10f, 0f, 0f, 0f, 0f, 10f, 0f, true, gapPx), 0.0, 1e-6, "collapsible zero contribution");
        checkClose(LyricsMath.heightContribution(10f, 0f, 0f, 0f, 0f, 10f, 1f, true, gapPx), 18.0, 1e-6, "collapsible full contribution");
    }

    private static void testAnchorCompensationAboveAndBelow() {
        final float[] mainHeight = {20f, 10f, 20f};
        final float[] bgFullHeight = {0f, 0f, 0f};
        final float[] subHeight = {0f, 0f, 0f};
        final float[] fullHeight = {20f, 10f, 20f};
        final float[] bgFactor = {0f, 0f, 0f};
        final boolean[] collapsible = {false, true, false};
        final float[] layoutY = {0f, 28f, 46f};
        final float[] totalHeight = new float[1];
        final float[] factorsCollapsed = {1f, 0f, 1f};
        final float[] factorsExpanded = {1f, 1f, 1f};
        final float gapPx = 8f;
        final float bgGapPx = 4f;

        final float deltaAbove = LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factorsCollapsed, bgFactor, collapsible, 3, gapPx, bgGapPx, 2, totalHeight);
        checkClose(deltaAbove, -18.0, 1e-6, "anchor delta when row above collapses");
        checkClose(layoutY[2], 28.0, 1e-6, "anchor row moved up after collapse");

        layoutY[0] = 0f;
        layoutY[1] = 28f;
        layoutY[2] = 46f;
        final float deltaBelow = LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factorsCollapsed, bgFactor, collapsible, 3, gapPx, bgGapPx, 0, totalHeight);
        checkClose(deltaBelow, 0.0, 1e-6, "anchor delta when row below collapses");
        checkClose(layoutY[0], 0.0, 1e-6, "anchor row stays when row below collapses");

        layoutY[0] = 0f;
        layoutY[1] = 28f;
        layoutY[2] = 28f;
        final float deltaExpand = LyricsMath.recomputeLayoutY(layoutY, mainHeight, bgFullHeight, subHeight, fullHeight, factorsExpanded, bgFactor, collapsible, 3, gapPx, bgGapPx, 2, totalHeight);
        checkClose(deltaExpand, 18.0, 1e-6, "anchor delta when row above expands");
    }

    private static void testMultiActiveOverlapAndDuetFocus() {
        final double[] start = {1.0, 2.0, 10.0};
        final double[] vocalEnd = {6.0, 6.0, 11.0};
        final double[] end = {6.0, 6.0, 11.0};
        final boolean[] divider = {false, false, false};
        final boolean[] plain = {false, false, false};
        final boolean[] noWords = {false, false, false};
        final int[] range = {-1, -1};
        LyricsMath.computeActiveRange(5.0, 0.5, start, vocalEnd, end, divider, plain, noWords, 3, range);
        check(range[0] == 0 && range[1] == 1, "computeActiveRange includes overlapping active lines");
        LyricsMath.computeActiveRange(20.0, 0.5, start, vocalEnd, end, divider, plain, noWords, 3, range);
        check(range[0] == -1 && range[1] == -1, "computeActiveRange empty when no active lines");

        final double[] duetStart = {1.0, 1.02, 5.0};
        final double[] duetVocalEnd = {2.0, 2.0, 6.0};
        final double[] duetEnd = {2.0, 2.0, 6.0};
        final int focus = LyricsMath.selectFocusIndex(1.2, 0.0, 0.5, duetStart, duetVocalEnd, duetEnd, divider, plain, noWords, 3);
        check(focus == 0, "selectFocusIndex anchors duet pair to earlier row");
        final int partner = LyricsMath.findDuetPartner(0, 1.2, 0.0, 0.5, duetStart, duetVocalEnd, duetEnd, divider, plain, noWords, 3);
        check(partner == 1, "findDuetPartner finds adjacent duet row");
        check(LyricsMath.findDuetPartner(1, 1.2, 0.0, 0.5, duetStart, duetVocalEnd, duetEnd, divider, plain, noWords, 3) == 0, "findDuetPartner symmetric");

        final float[] laidY = {100f, 140f, 300f};
        final float[] effHeight = {30f, 30f, 30f};
        checkClose(LyricsMath.computeFocusCenterY(0, 1, laidY, effHeight, 3), 135.0, 1e-6, "duet focus centers on pair midpoint");
        checkClose(LyricsMath.computeFocusCenterY(2, -1, laidY, effHeight, 3), 315.0, 1e-6, "single focus centers on row");

        final double[] gapStart = {1.0, 10.0};
        final double[] gapVocalEnd = {2.0, 11.0};
        final double[] gapEnd = {2.0, 11.0};
        final boolean[] gapDivider = {false, false};
        final boolean[] gapPlain = {false, false};
        final boolean[] gapNoWords = {false, false};
        final int held = LyricsMath.selectFocusIndex(5.0, 0.0, 0.5, gapStart, gapVocalEnd, gapEnd, gapDivider, gapPlain, gapNoWords, 2);
        check(held == 0, "selectFocusIndex holds last started line during instrumental gap");

        final double[] duetGapStart = {1.0, 1.02};
        final double[] duetGapEnd = {2.0, 2.0};
        final int heldDuet = LyricsMath.selectFocusIndex(5.0, 0.0, 0.5, duetGapStart, duetGapEnd, duetGapEnd, gapDivider, gapPlain, gapNoWords, 2);
        check(heldDuet == 0, "selectFocusIndex holds earlier duet row during gap");
    }

    private static void testBlurDistanceAndSmoothFactor() {
        check(LyricsMath.blurDistanceToRange(0, 2, 3) == 2, "blur distance before range");
        check(LyricsMath.blurDistanceToRange(2, 2, 3) == 0, "blur distance inside range");
        check(LyricsMath.blurDistanceToRange(5, 2, 3) == 2, "blur distance after range");
        check(LyricsMath.blurDistanceToRange(1, -1, -1) == 0, "blur distance with no active range");

        check(LyricsMath.blurStepForRow(2, 2, 3, 1.0f, 10) == 0, "active row has no blur");
        check(LyricsMath.blurStepForRow(1, 2, 3, 1.0f, 10) == 0, "adjacent row has no blur");
        check(LyricsMath.blurStepForRow(0, 2, 3, 1.0f, 10) == 2, "distance 2 uses smooth factor curve");
        check(LyricsMath.blurStepForRow(0, 2, 3, 0.0f, 10) == 0, "blurFactor 0 disables blur");
        check(LyricsMath.blurStepForRow(0, 2, 3, 0.5f, 10) == 1, "blurFactor scales blur");
        check(LyricsMath.blurStepForRow(0, 2, 3, 1.0f, 10) >= LyricsMath.blurStepForRow(0, 2, 3, 0.5f, 10), "blur monotonic with blurFactor");
        check(LyricsMath.blurStepForRow(0, 2, 3, 0.5f, 10) >= LyricsMath.blurStepForRow(0, 2, 3, 0.0f, 10), "blur monotonic from zero");
    }

    private static void testPivotXAndSweepEdge() {
        checkClose(LyricsMath.computePivotX(LyricsMath.ALIGN_LEFT, 10f, 100f), 10.0, 1e-6, "pivot left");
        checkClose(LyricsMath.computePivotX(LyricsMath.ALIGN_CENTER, 10f, 100f), 60.0, 1e-6, "pivot center");
        checkClose(LyricsMath.computePivotX(LyricsMath.ALIGN_RIGHT, 10f, 100f), 110.0, 1e-6, "pivot right");

        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 0.0f, 10f, false), 40.0, 1e-6, "ltr sweep start");
        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 0.5f, 10f, false), 95.0, 1e-6, "ltr sweep mid");
        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 1.0f, 10f, false), 150.0, 1e-6, "ltr sweep end");

        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 0.0f, 10f, true), 150.0, 1e-6, "rtl sweep start");
        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 0.5f, 10f, true), 95.0, 1e-6, "rtl sweep mid");
        checkClose(LyricsMath.computeSweepEdge(50f, 100f, 1.0f, 10f, true), 40.0, 1e-6, "rtl sweep end");
    }

    private static void testIdleSleepScheduler() {
        check(LyricsMath.computeNextWakeMs(false, true, false, false, false, false, 100L) == -1L, "paused settled returns -1");
        check(LyricsMath.computeNextWakeMs(true, false, false, false, false, false, 100L) == 33L, "unsynced playing returns 33ms smooth wheel tick");
        check(LyricsMath.computeNextWakeMs(false, false, false, false, false, false, 100L) == -1L, "unsynced paused returns -1");
        check(LyricsMath.computeNextWakeMs(true, true, true, false, false, false, 100L) == 0L, "animating returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, true, false, false, 100L) == 0L, "moving springs returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, true, false, 100L) == 0L, "touching returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, true, 100L) == 0L, "active sweep while playing returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 5L) == 0L, "near event <=16ms wakes on next VSync (0)");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 16L) == 0L, "boundary 16ms wakes on next VSync (0)");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 100L) == 100L, "next wake keeps mid value");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 500L) == 200L, "next wake clamps to max");

        // Exact-timing cluster look-ahead & speed scaling
        check(LyricsMath.computeClusterEventDelayMs(1.0, 1.08, 2.0, 1.0f) == 80L, "normal gap wakes on exact event ms");
        check(LyricsMath.computeClusterEventDelayMs(1.0, 1.08, 2.0, 2.0f) == 40L, "2x speed halves wall-clock wait");
        check(LyricsMath.computeClusterEventDelayMs(1.0, 1.08, 1.12, 1.0f) == 20L, "tight cluster (<100ms) caps wake at gap/2");
        check(LyricsMath.computeClusterEventDelayMs(1.0, 1.08, 1.09, 1.0f) == 8L, "ultra-tight cluster respects 8ms floor");
        check(LyricsMath.computeClusterEventDelayMs(1.0, Double.POSITIVE_INFINITY, Double.POSITIVE_INFINITY, 1.0f) == 200L, "no future event defaults to 200ms");

        // Adaptive clock reconciliation: deadband <18ms vs instant snap >=18ms
        checkClose(LyricsMath.computeAdaptiveClock(1000.0, 1010.0, true, true), 1003.5, 1e-6, "small jitter smoothed gently");
        checkClose(LyricsMath.computeAdaptiveClock(1000.0, 1045.0, true, true), 1045.0, 1e-6, "real shift >=18ms snaps immediately");
        checkClose(LyricsMath.computeAdaptiveClock(1000.0, 950.0, true, true), 950.0, 1e-6, "backward shift snaps immediately");
        checkClose(LyricsMath.computeAdaptiveClock(-1.0, 500.0, true, true), 500.0, 1e-6, "uninitialized clock snaps to raw");

        // Step-aware clock: stale rawMs never pulls clock backwards across discrete player steps
        checkClose(LyricsMath.computeAdaptiveClock(10032.0, 10000.0, 10000.0, 32.0, 1.0f, true, true),
                10032.0, 1e-6, "stale rawMs at 32ms keeps monotonic extrapolation without rollback");
        checkClose(LyricsMath.computeAdaptiveClock(10280.0, 10000.0, 10000.0, 280.0, 1.0f, true, true),
                10280.0, 1e-6, "stale rawMs at 280ms keeps monotonic extrapolation without rollback");
        checkClose(LyricsMath.computeAdaptiveClock(11500.0, 10000.0, 10000.0, 1500.0, 1.0f, true, true),
                11050.0, 1e-6, "stale rawMs caps overshoot at MAX_STALE_EXTRAPOLATION_MS");
        checkClose(LyricsMath.computeAdaptiveClock(12000.0, 10000.0, 10000.0, 1200.0, 1.5f, true, true),
                11575.0, 1e-6, "stale rawMs cap scales with playback speed");
        checkClose(LyricsMath.computeAdaptiveClock(200.0, 0.0, 0.0, 200.0, 1.0f, true, true),
                0.0, 1e-6, "stale zero before track starts advancing does not run ahead");
        checkClose(LyricsMath.computeAdaptiveClock(10280.0, 10300.0, 10000.0, 280.0, 1.0f, true, true),
                10300.0, 1e-6, "fresh step tick >=18ms snaps immediately");
        checkClose(LyricsMath.computeAdaptiveClock(10290.0, 10300.0, 10000.0, 290.0, 1.0f, true, true),
                10293.5, 1e-6, "fresh step tick <18ms blends smoothly");
        checkClose(LyricsMath.computeAdaptiveClock(10250.0, 10000.0, 10000.0, 250.0, 1.0f, true, false),
                10000.0, 1e-6, "pause immediately snaps back to rawMs");
    }

    private static void testP268ParityMathAndPredict() {
        // Morph curves 0..6 endpoints & monotonicity
        for (int m = 0; m <= 6; m++) {
            checkClose(LyricsMath.applyMorphCurve(0f, m), 0.0, 1e-5, "morph curve 0 at 0 mode=" + m);
            checkClose(LyricsMath.applyMorphCurve(1f, m), 1.0, 1e-5, "morph curve 1 at 1 mode=" + m);
            checkClose(LyricsMath.applyMorphCurve(0.5f, m), 0.5, 1e-4, "morph curve symmetric at 0.5 mode=" + m);
        }
        // OnlySweep reveal/dim curves 0..6 & word easing 0..4
        for (int m = 0; m <= 6; m++) {
            checkClose(LyricsMath.sweepCurveOut(0f, m), 0.0, 1e-4, "sweepOut 0 mode=" + m);
            checkClose(LyricsMath.sweepCurveOut(1f, m), 1.0, 1e-4, "sweepOut 1 mode=" + m);
            checkClose(LyricsMath.sweepCurveIn(0f, m), 0.0, 1e-4, "sweepIn 0 mode=" + m);
            checkClose(LyricsMath.sweepCurveIn(1f, m), 1.0, 1e-4, "sweepIn 1 mode=" + m);
        }
        for (int wm = 0; wm <= 4; wm++) {
            checkClose(LyricsMath.sweepWordEase(0f, wm, false, 0), 0.0, 1e-4, "sweepWord 0 mode=" + wm);
            checkClose(LyricsMath.sweepWordEase(1f, wm, true, 0), 1.0, 1e-4, "sweepWord 1 mode=" + wm);
        }
        final float[] rd = new float[2];
        LyricsMath.computeLineSweepFracs(1.5, 1.0, 3.0, 10f, 60f, 6, rd);
        check(rd[0] > 0.25f && rd[0] < 0.35f, "classic sweep reveal progresses with earlyPct");
        checkClose(rd[1], 0.0, 1e-5, "classic sweep dim stays 0 before outStartPct");
        LyricsMath.computeLineSweepFracs(2.6, 1.0, 3.0, 10f, 60f, 6, rd);
        check(rd[0] >= 0.85f && rd[1] > 0.4f && rd[1] <= rd[0], "classic sweep trailing dim follows reveal");

        // charRamp toggle & custom pct
        final float noRampFirst = LyricsMath.glyphWaveProgress(1.25, 1.0, 2.0, 0, 5, false, 0.6f);
        final float noRampLast = LyricsMath.glyphWaveProgress(1.25, 1.0, 2.0, 4, 5, false, 0.6f);
        checkClose(noRampFirst, noRampLast, 1e-6, "charRamp=false lights all glyphs of word together");

        // 3D Wheel (Mill / Barrel / Flat)
        final float[] wFlat = new float[4];
        LyricsMath.computeWheelTransform(600f, 400f, 800f, 2, 150f, wFlat);
        checkClose(wFlat[0], 1.0, 1e-5, "wheel flat sx=1");
        checkClose(wFlat[1], 1.0, 1e-5, "wheel flat sy=1");
        checkClose(wFlat[2], 0.0, 1e-5, "wheel flat ty=0");
        checkClose(wFlat[3], 1.0, 1e-5, "wheel flat alpha=1");

        final float[] wCenter = new float[4];
        LyricsMath.computeWheelTransform(400f, 400f, 800f, 0, 150f, wCenter);
        checkClose(wCenter[0], 1.0, 1e-5, "wheel center scale=1");
        checkClose(wCenter[3], 1.0, 1e-5, "wheel center alpha=1");

        final float[] wMill = new float[4];
        final float[] wBarrel = new float[4];
        LyricsMath.computeWheelTransform(760f, 400f, 800f, 0, 150f, wMill);
        LyricsMath.computeWheelTransform(760f, 400f, 800f, 1, 150f, wBarrel);
        check(wMill[0] < 1.0f && wMill[0] > 0.5f, "wheel mill shrinks off-center");
        checkClose(wMill[0], wMill[1], 1e-5, "wheel mill uniform scale");
        check(wBarrel[1] < wBarrel[0], "wheel barrel squashes vertically");
        check(wMill[3] < 1.0f && wMill[3] >= 0.35f, "wheel dims off-center");

        // Predict trailing bracket backing curve
        final String brText = "Sing it loud (yeah yeah)";
        final int[][] brSyl = Predict.syllables(brText);
        final double[][] brCurve = Predict.curveForLine(brText, brSyl, 3.0, 3.5, false);
        check(brCurve[0].length == brSyl.length, "curveForLine preserves syllable count");
        for (int i = 1; i < brCurve[0].length; i++) {
            check(brCurve[0][i] >= brCurve[0][i - 1] - 1e-9, "curveForLine monotonic onsets idx=" + i);
        }
        // Main phrase finishes before backing starts with gap
        int splitIdx = -1;
        for (int i = 0; i < brSyl.length; i++) {
            if (brSyl[i][0] >= brText.indexOf('(')) {
                splitIdx = i;
                break;
            }
        }
        check(splitIdx > 0 && brCurve[0][splitIdx] > brCurve[0][splitIdx - 1] + brCurve[1][splitIdx - 1] + 0.05,
                "curveForLine inserts tail gap before trailing parenthetical backing");
    }

    private static void testGlyphWaveRiseAndHold() {
        final double start = 1.0;
        final double end = 2.0;
        final int count = 5;

        checkClose(LyricsMath.glyphWaveProgress(1.00005, 1.0, 1.00005, 0, 1), 1.0, 1e-6, "tiny positive duration completes on time");
        checkClose(LyricsMath.glyphWaveProgress(1.01, 1.0, 1.0, 0, 1), 1.0, 1e-6, "zero duration completes immediately");
        checkClose(LyricsMath.glyphWaveProgress(1.01, 1.0, 0.9, 0, 1), 1.0, 1e-6, "negative duration completes immediately");
        final float g0Early = LyricsMath.glyphWaveProgress(1.10, start, end, 0, count);
        final float g4Early = LyricsMath.glyphWaveProgress(1.10, start, end, 4, count);
        check(g0Early > g4Early, "glyph 0 rises before last glyph");
        check(g0Early > 0f && g0Early <= 1f, "early glyph 0 in (0,1]");
        check(g4Early >= 0f && g4Early < 1f, "early last glyph not finished before first");

        for (int i = 0; i < count; i++) {
            checkClose(LyricsMath.glyphWaveProgress(3.0, start, end, i, count), 1.0, 1e-6, "glyph hold at 3.0 idx=" + i);
            checkClose(LyricsMath.glyphWaveProgress(10.0, start, end, i, count), 1.0, 1e-6, "glyph hold at 10.0 idx=" + i);
        }

        checkClose(LyricsMath.glyphHoldFactor(1f, 1.0f), 1.0, 1e-6, "hold factor full at activeMix 1");
        checkClose(LyricsMath.glyphHoldFactor(1f, 0.5f), 0.5, 1e-6, "hold factor tracks activeMix 0.5");
        checkClose(LyricsMath.glyphHoldFactor(1f, 0.0f), 0.0, 1e-6, "hold factor tracks activeMix 0");
        float prev = 1.0f;
        for (int k = 10; k >= 0; k--) {
            final float mix = k / 10f;
            final float v = LyricsMath.glyphHoldFactor(1f, mix);
            check(v >= 0f && v <= 1f, "hold factor bounded mix=" + mix);
            check(v <= prev + 1e-6f, "hold factor decays with lineActiveMix");
            checkClose(v, mix, 1e-6, "hold factor equals activeMix when rise is 1");
            prev = v;
        }
    }

    private static void testGlyphLiftScaleAndLongSyllable() {
        checkClose(LyricsMath.longSyllableFloat(1.0, 1.0, 2.0, false, 1.0f), 0.0, 1e-6, "longSyllableFloat zero when !isLong");
        checkClose(LyricsMath.longSyllableFloat(0.5, 1.0, 2.0, true, 1.0f), 0.0, 1e-6, "longSyllableFloat zero before wordStart");

        final double s = 1.0;
        final double e = 1.8; // 0.8s long syllable (>= 0.60s)
        final float fMid = LyricsMath.longSyllableFloat(1.4, s, e, true, 1.0f);
        final float fEnd = LyricsMath.longSyllableFloat(1.8, s, e, true, 1.0f);
        check(fMid > 0f && fMid < 1f, "longSyllableFloat rises smoothly mid-way for long syllable");
        checkClose(fEnd, 1.0, 1e-4, "longSyllableFloat reaches 1 at end for long syllable");
        check(fEnd >= fMid - 1e-6f, "longSyllableFloat monotonic over progress");

        final float atFull = LyricsMath.longSyllableFloat(1.8, s, e, true, 1.0f);
        final float atHalf = LyricsMath.longSyllableFloat(1.8, s, e, true, 0.5f);
        final float atZero = LyricsMath.longSyllableFloat(1.8, s, e, true, 0.0f);
        checkClose(atHalf, atFull * 0.5f, 1e-6, "longSyllableFloat decays linearly with lineActiveMix");
        checkClose(atZero, 0.0, 1e-6, "longSyllableFloat zero when lineActiveMix is 0");
        check(atFull >= atHalf && atHalf >= atZero, "longSyllableFloat monotonic with lineActiveMix");

        float prevLift = -1f;
        float prevScale = 0f;
        for (int k = 0; k <= 10; k++) {
            final float h = k / 10f;
            final float lift = LyricsMath.glyphLiftPx(h, h, 2.0f, 1.5f);
            final float scale = LyricsMath.glyphScale(h, h, 0.06f, 0.04f);
            check(lift >= 0f && lift <= 3.5f + 1e-6f, "glyphLiftPx bounded");
            check(scale >= 1f && scale <= 1.1f + 1e-6f, "glyphScale bounded");
            check(lift >= prevLift - 1e-6f, "glyphLiftPx monotonic with factors");
            check(scale >= prevScale - 1e-6f, "glyphScale monotonic with factors");
            prevLift = lift;
            prevScale = scale;
        }
        checkClose(LyricsMath.glyphLiftPx(0f, 0f, 2.0f, 1.5f), 0.0, 1e-6, "glyphLiftPx zero at rest");
        checkClose(LyricsMath.glyphScale(0f, 0f, 0.06f, 0.04f), 1.0, 1e-6, "glyphScale 1 at rest");
    }

    private static void testExtraLetterSpacingCompensation() {
        final int count = 5;
        final float extra = 2.0f;
        for (int i = 0; i < count; i++) {
            checkClose(LyricsMath.glyphExtraSpacingOffset(i, count, LyricsMath.ALIGN_LEFT, extra, 1.0f), 0.0, 1e-6, "extra spacing zero at activeMix 1 left idx=" + i);
            checkClose(LyricsMath.glyphExtraSpacingOffset(i, count, LyricsMath.ALIGN_CENTER, extra, 1.0f), 0.0, 1e-6, "extra spacing zero at activeMix 1 center idx=" + i);
            checkClose(LyricsMath.glyphExtraSpacingOffset(i, count, LyricsMath.ALIGN_RIGHT, extra, 1.0f), 0.0, 1e-6, "extra spacing zero at activeMix 1 right idx=" + i);
        }

        checkClose(LyricsMath.glyphExtraSpacingOffset(0, count, LyricsMath.ALIGN_LEFT, extra, 0.0f), 0.0, 1e-6, "ALIGN_LEFT anchors glyph 0");
        checkClose(LyricsMath.glyphExtraSpacingOffset(4, count, LyricsMath.ALIGN_LEFT, extra, 0.0f), 8.0, 1e-6, "ALIGN_LEFT grows to the right");

        checkClose(LyricsMath.glyphExtraSpacingOffset(4, count, LyricsMath.ALIGN_RIGHT, extra, 0.0f), 0.0, 1e-6, "ALIGN_RIGHT anchors last glyph");
        checkClose(LyricsMath.glyphExtraSpacingOffset(0, count, LyricsMath.ALIGN_RIGHT, extra, 0.0f), -8.0, 1e-6, "ALIGN_RIGHT grows to the left");

        checkClose(LyricsMath.glyphExtraSpacingOffset(2, count, LyricsMath.ALIGN_CENTER, extra, 0.0f), 0.0, 1e-6, "ALIGN_CENTER anchors middle glyph");
        final float left = LyricsMath.glyphExtraSpacingOffset(0, count, LyricsMath.ALIGN_CENTER, extra, 0.0f);
        final float right = LyricsMath.glyphExtraSpacingOffset(4, count, LyricsMath.ALIGN_CENTER, extra, 0.0f);
        checkClose(left, -4.0, 1e-6, "ALIGN_CENTER left offset");
        checkClose(right, 4.0, 1e-6, "ALIGN_CENTER right offset");
        checkClose(left + right, 0.0, 1e-6, "ALIGN_CENTER symmetric around middle");

        final float midMix = LyricsMath.glyphExtraSpacingOffset(4, count, LyricsMath.ALIGN_LEFT, extra, 0.25f);
        checkClose(midMix, 6.0, 1e-6, "extra spacing closes proportionally to activeMix");
    }

    private static void testMergeZeroAdvanceClusters() {
        // Simulate "fi" ligature: 'f' (idx 0, adv 5) + 'i' (idx 1, adv 0) -> merged into one cluster.
        int[] charStarts = {0, 1, 2, 3, 4};
        int[] charCounts = {1, 1, 1, 1, 1};
        float[] advances = {5.0f, 0.0f, 6.0f, 0.0f, 7.0f};
        boolean[] isWhitespace = {false, false, false, true, false};
        int merged = LyricsMath.mergeZeroAdvanceClusters(charStarts, charCounts, advances, isWhitespace, 5);
        check(merged == 4, "mergeZeroAdvanceClusters merges zero-advance continuation into preceding glyph");
        check(charStarts[0] == 0 && charCounts[0] == 2, "merged cluster keeps base start and extends charCount");
        checkClose(advances[0], 5.0, 1e-6, "merged cluster keeps base advance (no zero added)");
        check(charStarts[1] == 2 && charCounts[1] == 1 && Math.abs(advances[1] - 6.0f) < 1e-6f, "normal non-zero glyph stays separate");
        check(charStarts[2] == 3 && charCounts[2] == 1 && isWhitespace[2], "whitespace stays separate (not merged)");
        check(charStarts[3] == 4 && charCounts[3] == 1 && Math.abs(advances[3] - 7.0f) < 1e-6f, "glyph after whitespace preserved");

        // Multi-glyph ligature: three chars collapse into one cluster.
        int[] cs2 = {0, 1, 2, 3};
        int[] cc2 = {1, 1, 1, 1};
        float[] ad2 = {8.0f, 0.0f, 0.0f, 5.0f};
        boolean[] ws2 = {false, false, false, false};
        int m2 = LyricsMath.mergeZeroAdvanceClusters(cs2, cc2, ad2, ws2, 4);
        check(m2 == 2, "multi-zero-advance ligature folds into one cluster");
        check(cs2[0] == 0 && cc2[0] == 3, "multi-merge extends charCount to cover all ligature chars");
        check(cs2[1] == 3 && cc2[1] == 1, "glyph after ligature remains intact");

        // No-op case: all normal advances.
        int[] cs3 = {0, 1, 2};
        int[] cc3 = {1, 1, 1};
        float[] ad3 = {4.0f, 5.0f, 6.0f};
        boolean[] ws3 = {false, false, false};
        int m3 = LyricsMath.mergeZeroAdvanceClusters(cs3, cc3, ad3, ws3, 3);
        check(m3 == 3, "no merge when all advances are non-zero");

        // Empty / single safety.
        check(LyricsMath.mergeZeroAdvanceClusters(new int[0], new int[0], new float[0], new boolean[0], 0) == 0, "merge empty returns 0");
        int[] cs1 = {0};
        int[] cc1 = {1};
        float[] ad1 = {5.0f};
        boolean[] ws1 = {false};
        check(LyricsMath.mergeZeroAdvanceClusters(cs1, cc1, ad1, ws1, 1) == 1, "merge single returns 1");
    }

    private static void testComputeGlowAlpha() {
        checkClose(LyricsMath.computeGlowAlpha(0.0f, 1.0f, 1.0f, 1.0f), 0.0, 1e-6, "glow zero when configGlow <= 0");
        checkClose(LyricsMath.computeGlowAlpha(-1.0f, 1.0f, 1.0f, 1.0f), 0.0, 1e-6, "glow zero when configGlow negative");
        checkClose(LyricsMath.computeGlowAlpha(1.0f, 0.0f, 0.0f, 1.0f), 0.0, 1e-6, "glow zero when inactive (no hold/long float)");
        checkClose(LyricsMath.computeGlowAlpha(1.0f, 1.0f, 1.0f, 0.0f), 0.0, 1e-6, "glow zero when row alpha is zero");

        final float active = LyricsMath.computeGlowAlpha(1.0f, 1.0f, 0.0f, 1.0f);
        check(active > 0f, "glow positive on active glyphs");
        check(active <= 0.85f + 1e-6f, "glow bounded <= 0.85");

        final float longSyll = LyricsMath.computeGlowAlpha(1.0f, 1.0f, 1.0f, 1.0f);
        check(longSyll > active, "glow higher on long syllables (longFloatFactor > 0)");
        check(longSyll <= 0.85f + 1e-6f, "glow bounded on long syllables");

        final float strongerConfig = LyricsMath.computeGlowAlpha(2.0f, 0.5f, 0.0f, 1.0f);
        final float weakerConfig = LyricsMath.computeGlowAlpha(0.5f, 0.5f, 0.0f, 1.0f);
        check(strongerConfig >= weakerConfig, "glow increases with configGlow");

        final float partialAlpha = LyricsMath.computeGlowAlpha(1.0f, 1.0f, 0.0f, 0.5f);
        final float fullAlpha = LyricsMath.computeGlowAlpha(1.0f, 1.0f, 0.0f, 1.0f);
        checkClose(partialAlpha, fullAlpha * 0.5f, 1e-5, "glow scales with rowAlpha");

        // Bounded for extreme inputs.
        final float extreme = LyricsMath.computeGlowAlpha(99.0f, 1.0f, 1.0f, 1.0f);
        check(extreme <= 0.85f + 1e-6f && extreme >= 0f, "glow clamped for extreme config");
    }

    private static void testEdgeFadeAlpha() {
        final float viewH = 1000f;
        final float topFade = 100f;
        final float bottomFade = 120f;

        // Edges fade to 0.
        checkClose(LyricsMath.edgeFadeAlpha(0f, viewH, topFade, bottomFade), 0.0, 1e-6, "edge fade is 0 at top edge");
        checkClose(LyricsMath.edgeFadeAlpha(viewH, viewH, topFade, bottomFade), 0.0, 1e-6, "edge fade is 0 at bottom edge");

        // Middle is fully opaque.
        checkClose(LyricsMath.edgeFadeAlpha(500f, viewH, topFade, bottomFade), 1.0, 1e-6, "edge fade is 1 in middle");
        checkClose(LyricsMath.edgeFadeAlpha(200f, viewH, topFade, bottomFade), 1.0, 1e-6, "edge fade is 1 just past top fade");
        checkClose(LyricsMath.edgeFadeAlpha(800f, viewH, topFade, bottomFade), 1.0, 1e-6, "edge fade is 1 just before bottom fade");

        // Monotonic toward middle from top.
        float prev = -1f;
        for (int i = 0; i <= 10; i++) {
            float y = topFade * i / 10f;
            float a = LyricsMath.edgeFadeAlpha(y, viewH, topFade, bottomFade);
            check(a >= -1e-6f && a <= 1f + 1e-6f, "top fade bounded at y=" + y);
            check(a + 1e-6f >= prev, "top fade monotonic toward middle at y=" + y);
            prev = a;
        }
        checkClose(prev, 1.0, 1e-6, "top fade reaches 1 at fade boundary");

        // Monotonic toward middle from bottom.
        prev = -1f;
        for (int i = 0; i <= 10; i++) {
            float y = viewH - bottomFade * i / 10f;
            float a = LyricsMath.edgeFadeAlpha(y, viewH, topFade, bottomFade);
            check(a >= -1e-6f && a <= 1f + 1e-6f, "bottom fade bounded at y=" + y);
            check(a + 1e-6f >= prev, "bottom fade monotonic toward middle at y=" + y);
            prev = a;
        }
        checkClose(prev, 1.0, 1e-6, "bottom fade reaches 1 at fade boundary");

        // No fade configured.
        checkClose(LyricsMath.edgeFadeAlpha(0f, viewH, 0f, 0f), 1.0, 1e-6, "no fade when fade px are zero");
        checkClose(LyricsMath.edgeFadeAlpha(0f, 0f, 100f, 100f), 1.0, 1e-6, "no fade when viewH <= 0");
    }

    private static void testUnclampedGlyphWave() {
        // Fast 0.05s word: no 0.18s floor, all glyphs finish by word end
        final double fastStart = 1.0;
        final double fastEnd = 1.05;
        final int count = 5;
        for (int i = 0; i < count; i++) {
            checkClose(LyricsMath.glyphWaveProgress(fastEnd, fastStart, fastEnd, i, count), 1.0, 1e-4,
                    "fast 0.05s glyph finishes by word end idx=" + i);
            checkClose(LyricsMath.glyphWaveProgress(fastEnd + 0.01, fastStart, fastEnd, i, count), 1.0, 1e-6,
                    "fast 0.05s glyph holds after word end idx=" + i);
        }
        // Last glyph starts late but must still be mid-rise before word end (no 0.18s floor delay).
        final float lastMid = LyricsMath.glyphWaveProgress(1.04, fastStart, fastEnd, count - 1, count);
        check(lastMid > 0f && lastMid < 1f, "fast 0.05s last glyph mid-rise before word end");

        // Slow 3.0s word: no 0.26s ceiling, rises proportionally across full duration
        final double slowStart = 10.0;
        final double slowEnd = 13.0; // 3.0s
        final float at026 = LyricsMath.glyphWaveProgress(slowStart + 0.26, slowStart, slowEnd, 0, 1);
        check(at026 > 0f && at026 < 0.5f, "slow 3.0s word still rising at 0.26s (no 0.26s ceiling)");
        // Multi-glyph: stagger spans full duration, last glyph still rising late.
        final float lastAt20 = LyricsMath.glyphWaveProgress(slowStart + 2.0, slowStart, slowEnd, 4, 5);
        check(lastAt20 > 0f && lastAt20 < 1.0f, "slow 3.0s last glyph still rising at 2.0s (proportional)");
        final float firstDone = LyricsMath.glyphWaveProgress(slowStart + 1.95, slowStart, slowEnd, 0, 5);
        checkClose(firstDone, 1.0, 1e-3, "slow 3.0s first glyph finishes proportionally (65% of duration)");
        checkClose(LyricsMath.glyphWaveProgress(slowEnd, slowStart, slowEnd, 4, 5), 1.0, 1e-4,
                "slow 3.0s last glyph finishes at word end");
        checkClose(LyricsMath.glyphWaveProgress(slowEnd + 5.0, slowStart, slowEnd, 4, 5), 1.0, 1e-6,
                "slow 3.0s word holds after word end");
    }

    private static void testProportionalWeightEntrance() {
        checkClose(LyricsMath.glyphWaveProgress(1.5, 1, 2, 0, 1), 0.5, 1e-6, "single glyph half duration");
        checkClose(LyricsMath.glyphWaveProgress(1.18, 1, 2, 0, 1), 0.085536, 1e-6, "single glyph gentle start");
        checkClose(LyricsMath.glyphWaveProgress(1.4, 1, 2, 0, 2), 0.5, 1e-6, "two glyph rise fraction");
        checkClose(LyricsMath.glyphWaveProgress(1.6, 1, 2, 1, 2), 0.5, 1e-6, "two glyph stagger");
        checkClose(LyricsMath.lineSyncProgress(1, 1, 3, 1f), 0, 1e-6, "line start");
        checkClose(LyricsMath.lineSyncProgress(1.35, 1, 3, 0.8f), 0.4, 1e-6, "line proportional midpoint");
        checkClose(LyricsMath.lineSyncProgress(2, 1, 3, 0.8f), 0.8, 1e-6, "line hold and exit mix");
        checkClose(LyricsMath.lineSyncProgress(1, 1, 1, 0.4f), 0.4, 1e-6, "invalid line duration");
        checkClose(LyricsMath.lineSyncProgress(1.35, 1, 3, 0f), 0, 1e-6, "inactive line");
    }

    private static void testEndlessCurrentSongRange() {
        final boolean[] past =    {true,  true,  false, false, false, false, false, false};
        final boolean[] divider = {false, false, false, false, false, true,  false, false};
        final int[] range = {-1, -1};
        LyricsMath.findCurrentSongRange(past, divider, 8, range);
        check(range[0] == 2, "current song range starts after past rows");
        check(range[1] == 5, "current song range ends before divider/next song (exclusive)");

        final boolean[] blanksPast = {true, false, false, false, false, false};
        final boolean[] blanksDivider = {false, false, false, true, false, true};
        final boolean[] blank = {false, true, true, false, false, false};
        LyricsMath.findCurrentSongRange(blanksPast, blanksDivider, blank, 6, range);
        check(range[0] == 4 && range[1] == 5, "blank rows between past and divider are skipped");

        final boolean[] past2 = {false, false, false};
        final boolean[] div2 =  {true,  false, false};
        final int[] r2 = {-1, -1};
        LyricsMath.findCurrentSongRange(past2, div2, 3, r2);
        check(r2[0] == 1 && r2[1] == 3, "range skips leading divider when no past rows");

        final boolean[] past3 = {true, true};
        final boolean[] div3 =  {false, false};
        final int[] r3 = {5, 5};
        LyricsMath.findCurrentSongRange(past3, div3, 2, r3);
        check(r3[0] == 0 && r3[1] == 0, "all-past yields empty range");

        final double[] start =    {10.0, 10.0, 20.0, 99.0, 10.0};
        final double[] vocalEnd = {11.0, 11.0, 21.0, 99.0, 11.0};
        final double[] endArr =   {11.0, 11.0, 21.0, 99.0, 11.0};
        final boolean[] divA =    {false, false, false, true, false};
        final boolean[] plain =   {false, false, false, false, false};
        final boolean[] noWords = {false, false, false, false, false};
        final boolean[] pastA =   {true,  false, false, false, false};
        final int[] songRange = {-1, -1};
        LyricsMath.findCurrentSongRange(pastA, divA, 5, songRange);
        check(songRange[0] == 1 && songRange[1] == 3, "song range excludes past and next song");

        final int[] active = {-1, -1};
        LyricsMath.computeActiveRange(10.5, 0.5, start, vocalEnd, endArr, divA, plain, noWords,
                songRange[0], songRange[1], active);
        check(active[0] == 1 && active[1] == 1, "slice-aware active range matches only current song row");

        final int focus = LyricsMath.selectFocusIndex(10.5, 0.0, 0.5, start, vocalEnd, endArr,
                divA, plain, noWords, songRange[0], songRange[1]);
        check(focus == 1, "slice-aware focus selects current song row, not past/next duplicate");

        final boolean[] bg = {false, false, true, false, false};
        final double[] overlapStart = {0, 10, 10.1, 99, 99};
        final double[] overlapEnd = {1, 12, 12, 99, 99};
        check(LyricsMath.selectFocusIndex(10.5, 0, 0, overlapStart, overlapEnd, overlapEnd,
                divA, plain, noWords, bg, 1, 3) == 1, "active main vocal takes precedence over backing vocal");

        final int partner = LyricsMath.findDuetPartner(1, 10.5, 0.0, 0.5, start, vocalEnd, endArr,
                divA, plain, noWords, songRange[0], songRange[1]);
        check(partner == -1, "slice-aware duet partner ignores duplicate timestamp outside slice");
    }

    private static void testBlurAllAboveWhenFocusHigh() {
        final int stepAbove = LyricsMath.blurStepForRow(4, 5, 6, 1.0f, 10, true);
        check(stepAbove > 0, "blurAllAbove=true blurs idx==firstActive-1 (dist==1)");

        check(LyricsMath.blurStepForRow(4, 5, 6, 1.0f, 8, true) >= 3,
                "adjacent row above has visible blur at eight steps");

        final int stepBelow = LyricsMath.blurStepForRow(7, 5, 6, 1.0f, 10, true);
        check(stepBelow == 0, "blurAllAbove=true keeps idx==lastActive+1 at 0");

        final int stepAboveOff = LyricsMath.blurStepForRow(4, 5, 6, 1.0f, 10, false);
        check(stepAboveOff == 0, "blurAllAbove=false keeps dist==1 above at 0");

        check(LyricsMath.blurStepForRow(5, 5, 6, 1.0f, 10, true) == 0, "active row not blurred (blurAllAbove=true)");
        check(LyricsMath.blurStepForRow(6, 5, 6, 1.0f, 10, true) == 0, "last active row not blurred (blurAllAbove=true)");
    }

    private static void testClassifyScript() {
        check(LyricsMath.classifyScript('A') == LyricsMath.SCRIPT_LATIN, "classify Latin A");
        check(LyricsMath.classifyScript('e') == LyricsMath.SCRIPT_LATIN, "classify Latin e");
        check(LyricsMath.classifyScript('\u042F') == LyricsMath.SCRIPT_CYRILLIC, "classify Cyrillic Ya");
        check(LyricsMath.classifyScript('7') == LyricsMath.SCRIPT_DIGITS_SYMBOLS, "classify digit 7");
        check(LyricsMath.classifyScript('!') == LyricsMath.SCRIPT_DIGITS_SYMBOLS, "classify symbol !");
        check(LyricsMath.classifyScript('?') == LyricsMath.SCRIPT_DIGITS_SYMBOLS, "classify symbol ?");
        check(LyricsMath.classifyScript('\u4E2D') == LyricsMath.SCRIPT_CJK, "classify CJK Han");
        check(LyricsMath.classifyScript('\u3042') == LyricsMath.SCRIPT_CJK, "classify CJK Hiragana");
        check(LyricsMath.classifyScript('\uD55C') == LyricsMath.SCRIPT_CJK, "classify CJK Hangul");
        check(LyricsMath.classifyScript('\u0634') == LyricsMath.SCRIPT_ARABIC, "classify Arabic Sheen");
        check(LyricsMath.classifyScript('\u0645') == LyricsMath.SCRIPT_ARABIC, "classify Arabic Meem");
        check(LyricsMath.classifyScript(' ') == LyricsMath.SCRIPT_DEFAULT, "classify whitespace -> DEFAULT");
    }

    private static void testWeightAndContours() {
        check(LyricsMath.clampWeight(-1) == 0 && LyricsMath.clampWeight(1) == 100
                && LyricsMath.clampWeight(1000) == 900, "weight bounds");
        check(LyricsMath.weightStepIndex(-1f, 13) == 0 && LyricsMath.weightStepIndex(.5f, 13) == 6
                && LyricsMath.weightStepIndex(2f, 13) == 12, "weight steps");
        check(LyricsMath.interpolatedWeight(200, 800, .5f) == 500, "weight interpolation");
        float[] p = {2, 2, 2, 0, 0, 0, 0, 2};
        checkClose(LyricsMath.signedContourArea(p, 0, 4), -4, 1e-6, "negative winding");
        LyricsMath.normalizeContourOrder(p, 0, 4, new float[8]);
        checkClose(LyricsMath.signedContourArea(p, 0, 4), 4, 1e-6, "positive winding");
        check(p[0] == 0 && p[1] == 0 && p[2] == 2 && p[3] == 0, "top-left start and direction");
        float[] q = {2, 4, 6, 8}, out = new float[4];
        LyricsMath.lerpContour(new float[]{0, 0, 0, 0}, q, out, 4, .5f);
        check(Arrays.equals(out, new float[]{1, 2, 3, 4}), "contour interpolation");
        LyricsMath.lerpContour(new float[]{0, 0, 0, 0}, q, out, 4, 2f);
        check(Arrays.equals(out, q), "contour interpolation clamped");
    }

    private static byte[] buildSyntheticVf(boolean asTtc, int minW, int defW, int maxW, boolean includeFvar) {
        final java.io.ByteArrayOutputStream baos = new java.io.ByteArrayOutputStream();
        try (java.io.DataOutputStream dos = new java.io.DataOutputStream(baos)) {
            final int base = asTtc ? 16 : 0;
            if (asTtc) {
                dos.writeInt(0x74746366); // 'ttcf'
                dos.writeInt(0x00010000);
                dos.writeInt(1);          // numFonts
                dos.writeInt(base);       // offset of font 0
            }
            dos.writeInt(0x00010000);
            dos.writeShort(includeFvar ? 1 : 0);
            dos.writeShort(0);
            dos.writeShort(0);
            dos.writeShort(0);
            if (includeFvar) {
                final int fvarOff = base + 28;
                final int fvarLen = 36;
                dos.writeInt(0x66766172); // 'fvar'
                dos.writeInt(0);
                dos.writeInt(fvarOff);
                dos.writeInt(fvarLen);
                // fvar header (16 bytes)
                dos.writeShort(1);
                dos.writeShort(0);
                dos.writeShort(16);
                dos.writeShort(2);
                dos.writeShort(1);
                dos.writeShort(20);
                dos.writeShort(0);
                dos.writeShort(0);
                // wght axis record (20 bytes)
                dos.writeInt(0x77676874); // 'wght'
                dos.writeInt(minW << 16);
                dos.writeInt(defW << 16);
                dos.writeInt(maxW << 16);
                dos.writeShort(0);
                dos.writeShort(256);
            }
        } catch (java.io.IOException e) {
            throw new RuntimeException(e);
        }
        return baos.toByteArray();
    }

    private static float[] parseAxisBytes(byte[] bytes) {
        java.io.File tmp = null;
        try {
            tmp = java.io.File.createTempFile("lfy_fvar_", ".bin");
            try (java.io.FileOutputStream fos = new java.io.FileOutputStream(tmp)) {
                fos.write(bytes);
            }
            try (java.io.RandomAccessFile raf = new java.io.RandomAccessFile(tmp, "r")) {
                return LyricsMath.parseWeightAxis(raf);
            }
        } catch (java.io.IOException e) {
            throw new RuntimeException(e);
        } finally {
            if (tmp != null) tmp.delete();
        }
    }

    private static void testCjkMorphGuardAndWeightAxis() {
        check(LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_DEFAULT), "outline morph allowed for DEFAULT");
        check(LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_LATIN), "outline morph allowed for LATIN");
        check(LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_CYRILLIC), "outline morph allowed for CYRILLIC");
        check(LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_DIGITS_SYMBOLS), "outline morph allowed for DIGITS");
        check(!LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_CJK), "outline morph disabled for CJK/Hangul");
        check(!LyricsMath.allowOutlineMorph(LyricsMath.SCRIPT_ARABIC), "outline morph disabled for ARABIC");

        final String firestarterHangul = "\uAE34\uC5B4\uB460\uB05D\uBD88\uBC1D\uD600\uAECA\uB290\uAEF4\uBD10\uBD89\uC21C\uAC04";
        for (int i = 0; i < firestarterHangul.length(); i++) {
            final int slot = LyricsMath.classifyScript(firestarterHangul.charAt(i));
            check(slot == LyricsMath.SCRIPT_CJK && !LyricsMath.allowOutlineMorph(slot),
                    "Firestarter Hangul char routes to CJK without outline morph");
        }

        final float[] ttfAxis = parseAxisBytes(buildSyntheticVf(false, 100, 400, 900, true));
        check(ttfAxis != null && Math.abs(ttfAxis[0] - 100f) < 1e-3f && Math.abs(ttfAxis[1] - 900f) < 1e-3f,
                "parseWeightAxis reads TTF fvar [100, 900]");

        final float[] ttcAxis = parseAxisBytes(buildSyntheticVf(true, 200, 400, 800, true));
        check(ttcAxis != null && Math.abs(ttcAxis[0] - 200f) < 1e-3f && Math.abs(ttcAxis[1] - 800f) < 1e-3f,
                "parseWeightAxis reads TTC ('ttcf') fvar [200, 800]");

        check(parseAxisBytes(buildSyntheticVf(false, 400, 400, 400, true)) == null,
                "parseWeightAxis rejects degenerate lo == hi axis");
        check(parseAxisBytes(buildSyntheticVf(false, 100, 400, 900, false)) == null,
                "parseWeightAxis returns null for static TTF without fvar");
        check(parseAxisBytes(buildSyntheticVf(true, 100, 400, 900, false)) == null,
                "parseWeightAxis returns null for static TTC without fvar");
    }

    public static void main(String[] args) {
        testWeightAndContours();
        testCjkMorphGuardAndWeightAxis();
        testSpring();
        testLyricsConfig();
        testPredictSyllables();
        testPredictBoundedLru();
        testPredictCurvesAndWindows();
        testPredictJoinAndRhyme();
        testSpringOffsetPreservesVelocity();
        testDynamicCollapseZeroDoubleGap();
        testAnchorCompensationAboveAndBelow();
        testMultiActiveOverlapAndDuetFocus();
        testBlurDistanceAndSmoothFactor();
        testPivotXAndSweepEdge();
        testIdleSleepScheduler();
        testP268ParityMathAndPredict();
        testGlyphWaveRiseAndHold();
        testGlyphLiftScaleAndLongSyllable();
        testExtraLetterSpacingCompensation();
        testMergeZeroAdvanceClusters();
        testComputeGlowAlpha();
        testEdgeFadeAlpha();
        testUnclampedGlyphWave();
        testProportionalWeightEntrance();
        testEndlessCurrentSongRange();
        testBlurAllAboveWhenFocusHigh();
        testClassifyScript();
        System.out.println("EngineTests OK (" + passed + " assertions passed)");
    }
}
