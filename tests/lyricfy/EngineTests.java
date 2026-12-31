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
        check(LyricsMath.computeNextWakeMs(true, false, false, false, false, false, 100L) == -1L, "unsynced settled returns -1");
        check(LyricsMath.computeNextWakeMs(true, true, true, false, false, false, 100L) == 0L, "animating returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, true, false, false, 100L) == 0L, "moving springs returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, true, false, 100L) == 0L, "touching returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, true, 100L) == 0L, "active sweep while playing returns 0");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 5L) == 16L, "next wake clamps to min");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 100L) == 100L, "next wake keeps mid value");
        check(LyricsMath.computeNextWakeMs(true, true, false, false, false, false, 500L) == 200L, "next wake clamps to max");
    }

    private static void testGlyphWaveRiseAndHold() {
        final double start = 1.0;
        final double end = 2.0;
        final int count = 5;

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

    public static void main(String[] args) {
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
        testGlyphWaveRiseAndHold();
        testGlyphLiftScaleAndLongSyllable();
        testExtraLetterSpacingCompensation();
        System.out.println("EngineTests OK (" + passed + " assertions passed)");
    }
}
