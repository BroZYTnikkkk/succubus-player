// LyricFy for Succubus Player. Pure Java deterministic layout and animation math.
package lyricfy;

/** Deterministic layout and animation calculations, independent of Android. */
final class LyricsMath {
    static final int ALIGN_LEFT = 0, ALIGN_CENTER = 1, ALIGN_RIGHT = 2;
    static final float INACTIVE_SPACING_RATIO = 0.015f;
    static final int SCRIPT_DEFAULT = 0;
    static final int SCRIPT_LATIN = 1;
    static final int SCRIPT_CYRILLIC = 2;
    static final int SCRIPT_DIGITS_SYMBOLS = 3;
    static final int SCRIPT_CJK = 4;
    static final int SCRIPT_ARABIC = 5;
    static final int SCRIPT_COUNT = 6;

    private LyricsMath() {}

    static float clamp01(float x) {
        return x <= 0f ? 0f : (x >= 1f ? 1f : x);
    }

    static float smoothstep(float t) {
        float c = clamp01(t);
        return c * c * (3f - 2f * c);
    }

    /** Visible content height of a row without inter-line gap. */
    static float effectiveContentHeight(float mainHeight, float bgFullHeight, float bgGapPx,
                                        float subHeight, float bgFactor, float fullHeight,
                                        float heightFactor, boolean collapsible) {
        return collapsible ? clamp01(heightFactor) * fullHeight
                : mainHeight + clamp01(bgFactor) * (bgFullHeight + bgGapPx) + subHeight;
    }

    /** Vertical cursor contribution of a row including inter-line gap. */
    static float heightContribution(float mainHeight, float bgFullHeight, float bgGapPx,
                                    float subHeight, float bgFactor, float fullHeight,
                                    float heightFactor, boolean collapsible, float gapPx) {
        return collapsible ? clamp01(heightFactor) * (fullHeight + gapPx)
                : mainHeight + clamp01(bgFactor) * (bgFullHeight + bgGapPx) + subHeight + gapPx;
    }

    /** Writes layoutY positions in place; total height is returned in totalHeight[0]; returns anchor deltaY. */
    static float recomputeLayoutY(float[] layoutY, float[] mainHeight, float[] bgFullHeight,
                                  float[] subHeight, float[] fullHeight, float[] heightFactor,
                                  float[] bgFactor, boolean[] collapsible, int count,
                                  float gapPx, float bgGapPx, int anchorIdx, float[] totalHeight) {
        float old = anchorIdx >= 0 && anchorIdx < count ? layoutY[anchorIdx] : 0f;
        float y = 0f;
        for (int i = 0; i < count; i++) {
            layoutY[i] = y;
            y += heightContribution(mainHeight[i], bgFullHeight[i],
                    bgFullHeight[i] > 0f ? bgGapPx : 0f, subHeight[i], bgFactor[i],
                    fullHeight[i], heightFactor[i], collapsible[i], gapPx);
        }
        totalHeight[0] = y;
        return anchorIdx >= 0 && anchorIdx < count ? layoutY[anchorIdx] - old : 0f;
    }

    static boolean isActive(boolean divider, boolean plain, boolean noWords, double start,
                            double vocalEnd, double end, double holdTail, double p) {
        return !divider && !plain && p >= start
                && (p < vocalEnd + holdTail || (noWords && p < end));
    }

    /**
     * Locates the current song slice [start, end) in an Endless lyrics list.
     * Excludes previous-song rows (past == true), leading dividers, and next-song rows after the next divider.
     */
    static void findCurrentSongRange(boolean[] past, boolean[] divider, int count, int[] outRange) {
        findCurrentSongRange(past, divider, null, count, outRange);
    }

    static void findCurrentSongRange(boolean[] past, boolean[] divider, boolean[] blank,
                                     int count, int[] outRange) {
        int lastPast = -1;
        for (int i = 0; i < count; i++) {
            if (past[i]) {
                lastPast = i;
            }
        }
        int start = lastPast >= 0 ? lastPast + 1 : 0;
        if (lastPast >= 0 && blank != null) {
            int probe = start;
            while (probe < count && blank[probe] && !divider[probe]) {
                probe++;
            }
            if (probe < count && divider[probe]) {
                start = probe;
            }
        }
        while (start < count && divider[start]) {
            start++;
        }
        if (start >= count) {
            outRange[0] = 0;
            outRange[1] = 0;
            return;
        }
        int end = start;
        while (end < count && !divider[end]) {
            end++;
        }
        outRange[0] = start;
        outRange[1] = end;
    }

    static void computeActiveRange(double p, double holdTail, double[] start, double[] vocalEnd,
                                   double[] end, boolean[] divider, boolean[] plain,
                                   boolean[] noWords, int count, int[] range) {
        computeActiveRange(p, holdTail, start, vocalEnd, end, divider, plain, noWords, 0, count, range);
    }

    static void computeActiveRange(double p, double holdTail, double[] start, double[] vocalEnd,
                                   double[] end, boolean[] divider, boolean[] plain,
                                   boolean[] noWords, int fromIdx, int toIdx, int[] range) {
        final int from = Math.max(0, fromIdx);
        final int to = Math.min(start.length, Math.max(from, toIdx));
        int first = -1, last = -1;
        for (int i = from; i < to; i++) {
            if (isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, p)) {
                if (first < 0) first = i;
                last = i;
            }
        }
        range[0] = first;
        range[1] = last;
    }

    /**
     * Picks the scroll focus row at time p + scrollOffsetSec.
     * For simultaneous duet pairs (|startA - startB| <= 0.05s), anchors on the earlier index.
     * Between active lines, keeps the most recently started non-divider line instead of jumping to 0.
     */
    static int selectFocusIndex(double p, double scrollOffsetSec, double holdTail,
                                double[] start, double[] vocalEnd, double[] end,
                                boolean[] divider, boolean[] plain, boolean[] noWords,
                                int count) {
        return selectFocusIndex(p, scrollOffsetSec, holdTail, start, vocalEnd, end,
                divider, plain, noWords, null, 0, count);
    }

    static int selectFocusIndex(double p, double scrollOffsetSec, double holdTail,
                                double[] start, double[] vocalEnd, double[] end,
                                boolean[] divider, boolean[] plain, boolean[] noWords,
                                int fromIdx, int toIdx) {
        return selectFocusIndex(p, scrollOffsetSec, holdTail, start, vocalEnd, end,
                divider, plain, noWords, null, fromIdx, toIdx);
    }

    static int selectFocusIndex(double p, double scrollOffsetSec, double holdTail,
                                double[] start, double[] vocalEnd, double[] end,
                                boolean[] divider, boolean[] plain, boolean[] noWords,
                                boolean[] isBg, int fromIdx, int toIdx) {
        final int from = Math.max(0, fromIdx);
        final int to = Math.min(start.length, Math.max(from, toIdx));
        if (from >= to) return -1;
        double time = p + scrollOffsetSec;
        int bestMain = -1;
        int bestBg = -1;
        int lastStartedMain = -1;
        int lastStartedAny = -1;
        for (int i = from; i < to; i++) {
            final boolean bg = isBg != null && isBg[i];
            if (!divider[i] && !plain[i] && time >= start[i]) {
                lastStartedAny = i;
                if (!bg) {
                    lastStartedMain = i;
                }
            }
            if (isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)) {
                if (!bg) {
                    if (bestMain < 0 || start[i] >= start[bestMain]) {
                        bestMain = i;
                    }
                } else if (bestBg < 0 || start[i] >= start[bestBg]) {
                    bestBg = i;
                }
            }
        }
        if (bestMain >= 0) {
            for (int i = Math.max(from, bestMain - 1); i <= Math.min(to - 1, bestMain + 1); i++) {
                if (i != bestMain && (isBg == null || !isBg[i])
                        && Math.abs(start[i] - start[bestMain]) <= 0.05
                        && isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)) {
                    return Math.min(i, bestMain);
                }
            }
            return bestMain;
        }
        if (bestBg >= 0) {
            for (int i = Math.max(from, bestBg - 1); i <= Math.min(to - 1, bestBg + 1); i++) {
                if (i != bestBg && Math.abs(start[i] - start[bestBg]) <= 0.05
                        && isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)) {
                    return Math.min(i, bestBg);
                }
            }
            return bestBg;
        }
        int lastStarted = lastStartedMain >= 0 ? lastStartedMain : lastStartedAny;
        if (lastStarted >= 0) {
            double refStart = start[lastStarted];
            final boolean mainOnly = lastStartedMain >= 0;
            while (lastStarted > from && !divider[lastStarted - 1] && !plain[lastStarted - 1]
                    && (!mainOnly || isBg == null || !isBg[lastStarted - 1])
                    && Math.abs(start[lastStarted - 1] - refStart) <= 0.05) {
                lastStarted--;
            }
        }
        return lastStarted;
    }

    /** Finds the adjacent duet partner for focusIdx if both lines start within 0.05s and are active. */
    static int findDuetPartner(int focusIdx, double p, double scrollOffsetSec, double holdTail,
                               double[] start, double[] vocalEnd, double[] end,
                               boolean[] divider, boolean[] plain, boolean[] noWords, int count) {
        return findDuetPartner(focusIdx, p, scrollOffsetSec, holdTail, start, vocalEnd, end,
                divider, plain, noWords, 0, count);
    }

    static int findDuetPartner(int focusIdx, double p, double scrollOffsetSec, double holdTail,
                               double[] start, double[] vocalEnd, double[] end,
                               boolean[] divider, boolean[] plain, boolean[] noWords,
                               int fromIdx, int toIdx) {
        final int from = Math.max(0, fromIdx);
        final int to = Math.min(start.length, Math.max(from, toIdx));
        if (focusIdx < from || focusIdx >= to) return -1;
        double time = p + scrollOffsetSec;
        double refStart = start[focusIdx];
        for (int i = Math.max(from, focusIdx - 1); i <= Math.min(to - 1, focusIdx + 1); i++) {
            if (i != focusIdx && Math.abs(start[i] - refStart) <= 0.05
                    && isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)) {
                return i;
            }
        }
        return -1;
    }

    /** Computes the vertical scroll-target center for focusIdx, centering on the pair midpoint for duets. */
    static float computeFocusCenterY(int focusIdx, int partnerIdx, float[] laidY, float[] effHeight, int count) {
        if (focusIdx < 0 || focusIdx >= count) return 0f;
        if (partnerIdx >= 0 && partnerIdx < count && partnerIdx != focusIdx) {
            float top = Math.min(laidY[focusIdx], laidY[partnerIdx]);
            float bot = Math.max(laidY[focusIdx] + effHeight[focusIdx], laidY[partnerIdx] + effHeight[partnerIdx]);
            return (top + bot) * 0.5f;
        }
        return laidY[focusIdx] + effHeight[focusIdx] * 0.5f;
    }

    static int blurDistanceToRange(int idx, int firstActive, int lastActive) {
        if (firstActive < 0 || lastActive < firstActive) return 0;
        return idx < firstActive ? firstActive - idx : Math.max(0, idx - lastActive);
    }

    static int blurStepForRow(int idx, int firstActive, int lastActive, float blurFactor, int maxSteps) {
        return blurStepForRow(idx, firstActive, lastActive, blurFactor, maxSteps, false);
    }

    static int blurStepForRow(int idx, int firstActive, int lastActive, float blurFactor, int maxSteps,
                              boolean blurAllAbove) {
        if (firstActive < 0 || lastActive < firstActive || maxSteps <= 0) {
            return 0;
        }
        if (idx >= firstActive && idx <= lastActive) {
            return 0;
        }
        final float factor = clamp01(blurFactor);
        if (factor <= 0f) {
            return 0;
        }
        if (idx < firstActive) {
            final int dist = firstActive - idx;
            if (blurAllAbove) {
                final float ramp = clamp01((dist + 1.0f) / 4.5f);
                int step = Math.round(ramp * factor * maxSteps);
                if (step < 1 && factor > 0.15f) {
                    step = 1;
                }
                return step;
            }
            return dist <= 1 ? 0 : Math.round(clamp01((dist - 1) / 5.0f) * factor * maxSteps);
        }
        final int dist = idx - lastActive;
        return dist <= 1 ? 0 : Math.round(clamp01((dist - 1) / 5.0f) * factor * maxSteps);
    }

    static float computePivotX(int align, float rowLeft, float innerWidth) {
        return rowLeft + (align == ALIGN_RIGHT ? innerWidth : align == ALIGN_CENTER ? innerWidth * 0.5f : 0f);
    }

    static float computeSweepEdge(float wordLeft, float wordWidth, float progress, float featherPx, boolean rtl) {
        float p = clamp01(progress);
        return rtl ? wordLeft + wordWidth - p * (wordWidth + featherPx)
                : wordLeft + p * (wordWidth + featherPx) - featherPx;
    }

    /**
     * Smooth per-glyph staggered rise progress in [0..1] across a word's glyphs.
     * Strictly proportional to actual word/syllable duration (unclamped), with smoothstep,
     * finishing at wordEnd and holding at 1f until the line exits.
     */
    static float glyphWaveProgress(double timeSec, double wordStart, double wordEnd,
                                   int glyphIdx, int glyphCount) {
        return glyphWaveProgress(timeSec, wordStart, wordEnd, glyphIdx, glyphCount, true, 0.65f);
    }

    static float glyphWaveProgress(double timeSec, double wordStart, double wordEnd,
                                   int glyphIdx, int glyphCount, boolean charRamp, float charRampPct) {
        if (timeSec <= wordStart) {
            return 0f;
        }
        final int count = Math.max(1, glyphCount);
        final int idx = glyphIdx < 0 ? 0 : (glyphIdx >= count ? count - 1 : glyphIdx);
        final double dur = wordEnd - wordStart;
        if (!(dur > 0.0)) return 1f;
        if (!charRamp || count <= 1) {
            return smoothstep(clamp01((float) ((timeSec - wordStart) / dur)));
        }
        final double baseFrac = clamp01(charRampPct) < 0.05f ? 0.05 : clamp01(charRampPct);
        final double riseFrac = count == 2 ? Math.max(baseFrac, 0.80) : baseFrac;
        final double riseDur = Math.max(1e-4, dur * riseFrac);
        final double staggerSpan = Math.max(0.0, dur - riseDur);
        final double glyphStart = wordStart + (idx / (double) (count - 1)) * staggerSpan;
        if (timeSec <= glyphStart) {
            return 0f;
        }
        final float u = clamp01((float) ((timeSec - glyphStart) / riseDur));
        return smoothstep(u);
    }

    /** Smooth proportional weight entrance for line-synced lines. */
    static float lineSyncProgress(double timeSec, double lineStart, double lineEnd, float activeMix) {
        final float mix = clamp01(activeMix);
        if (mix <= 0f) return 0f;
        final double dur = lineEnd - lineStart;
        if (!(dur > 0.0) || timeSec >= lineEnd) return mix;
        if (timeSec <= lineStart) return 0f;
        final float u = clamp01((float) ((timeSec - lineStart) / (dur * 0.35)));
        return smoothstep(u) * mix;
    }

    /** Combines per-glyph rise (holding at 1f) with line activeMix (smoothly returning to 0f on exit). */
    static float glyphHoldFactor(float glyphRise, float lineActiveMix) {
        return clamp01(glyphRise) * clamp01(lineActiveMix);
    }

    /** Computes vertical glyph lift in pixels from hold and long-syllable float factors. */
    static float glyphLiftPx(float holdFactor, float longFloatFactor,
                             float baseLiftPx, float longExtraLiftPx) {
        return Math.max(0f, baseLiftPx) * clamp01(holdFactor)
                + Math.max(0f, longExtraLiftPx) * clamp01(longFloatFactor);
    }

    /** Computes glyph scale factor from hold and long-syllable float boosts. */
    static float glyphScale(float holdFactor, float longFloatFactor,
                            float baseBoost, float longExtraBoost) {
        return 1f + Math.max(0f, baseBoost) * clamp01(holdFactor)
                + Math.max(0f, longExtraBoost) * clamp01(longFloatFactor);
    }

    /** Smooth sustained float factor in [0..1] for long syllables (>= 0.60s), decaying with lineActiveMix. */
    static float longSyllableFloat(double timeSec, double wordStart, double wordEnd,
                                   boolean isLong, float lineActiveMix) {
        if (!isLong || timeSec <= wordStart) {
            return 0f;
        }
        final float mix = clamp01(lineActiveMix);
        if (mix <= 0f) {
            return 0f;
        }
        final double dur = wordEnd > wordStart + 1e-4 ? (wordEnd - wordStart) : 0.60;
        final float u = clamp01((float) ((timeSec - wordStart) / dur));
        return smoothstep(u) * mix;
    }

    /** Horizontal offset for inactive extra letterSpacing closing smoothly to 0 as activeMix -> 1. */
    static float glyphExtraSpacingOffset(int rowGlyphIdx, int rowGlyphCount, int align,
                                         float extraPx, float activeMix) {
        if (rowGlyphCount <= 1 || Math.abs(extraPx) < 1e-6f) {
            return 0f;
        }
        final float anchorIdx;
        if (align == ALIGN_RIGHT) {
            anchorIdx = rowGlyphCount - 1;
        } else if (align == ALIGN_CENTER) {
            anchorIdx = (rowGlyphCount - 1) * 0.5f;
        } else {
            anchorIdx = 0f;
        }
        return (rowGlyphIdx - anchorIdx) * extraPx * (1f - clamp01(activeMix));
    }

    /**
     * Merges any non-whitespace glyph with advance <= 0.01f into the preceding glyph cluster
     * (extending its charCount while keeping baseX and advance intact) so custom fonts that
     * still fuse adjacent characters into a ligature are animated as one indivisible glyph.
     */
    static int mergeZeroAdvanceClusters(int[] charStarts, int[] charCounts, float[] advances,
                                        boolean[] isWhitespace, int count) {
        if (count <= 0) {
            return 0;
        }
        int out = 0;
        for (int i = 0; i < count; i++) {
            if (out > 0 && !isWhitespace[i] && !isWhitespace[out - 1]
                    && advances[i] <= 0.01f
                    && charStarts[i] == charStarts[out - 1] + charCounts[out - 1]) {
                charCounts[out - 1] += charCounts[i];
                if (advances[i] > 0f) {
                    advances[out - 1] += advances[i];
                }
            } else {
                if (out != i) {
                    charStarts[out] = charStarts[i];
                    charCounts[out] = charCounts[i];
                    advances[out] = advances[i];
                    isWhitespace[out] = isWhitespace[i];
                }
                out++;
            }
        }
        return out;
    }

    /**
     * Subtle Apple Music-style active and long-syllable bloom intensity in [0..0.85].
     * Returns 0 when configGlow <= 0.01f or the syllable/row is inactive.
     */
    static float computeGlowAlpha(float configGlow, float holdFactor,
                                  float longFloatFactor, float rowAlpha) {
        if (configGlow <= 0.01f || rowAlpha <= 0.004f) {
            return 0f;
        }
        final float hold = clamp01(holdFactor);
        final float lng = clamp01(longFloatFactor);
        if (hold <= 0.005f && lng <= 0.005f) {
            return 0f;
        }
        final float strength = Math.min(2.0f, configGlow);
        final float base = 0.24f * hold + 0.26f * lng;
        return Math.min(0.85f, base * strength * clamp01(rowAlpha));
    }

    /**
     * Smooth top/bottom viewport edge fade multiplier in [0..1] based on vertical center.
     * Returns 1f in the middle safe area and eases smoothly to 0f at the viewport edges.
     */
    static float edgeFadeAlpha(float centerY, float viewH, float topFadePx, float bottomFadePx) {
        if (viewH <= 0f) {
            return 1f;
        }
        float alpha = 1f;
        if (topFadePx > 0.5f && centerY < topFadePx) {
            alpha *= smoothstep(centerY / topFadePx);
        }
        if (bottomFadePx > 0.5f && centerY > viewH - bottomFadePx) {
            alpha *= smoothstep((viewH - centerY) / bottomFadePx);
        }
        return clamp01(alpha);
    }

    /** Classifies a Unicode code point into a multi-script custom font slot (0..SCRIPT_COUNT-1). */
    static int classifyScript(int cp) {
        if (Character.isWhitespace(cp) || Character.isSpaceChar(cp)) {
            return SCRIPT_DEFAULT;
        }
        if ((cp >= 0x0600 && cp <= 0x06FF)
                || (cp >= 0x0750 && cp <= 0x077F)
                || (cp >= 0x08A0 && cp <= 0x08FF)
                || (cp >= 0xFB50 && cp <= 0xFDFF)
                || (cp >= 0xFE70 && cp <= 0xFEFF)) {
            return SCRIPT_ARABIC;
        }
        if ((cp >= 0x0400 && cp <= 0x052F)
                || (cp >= 0x2DE0 && cp <= 0x2DFF)
                || (cp >= 0xA640 && cp <= 0xA69F)
                || (cp >= 0x1C80 && cp <= 0x1C8F)) {
            return SCRIPT_CYRILLIC;
        }
        if ((cp >= 0x3040 && cp <= 0x309F)
                || (cp >= 0x30A0 && cp <= 0x30FF)
                || (cp >= 0x3000 && cp <= 0x303F)
                || (cp >= 0x1100 && cp <= 0x11FF)
                || (cp >= 0x3130 && cp <= 0x318F)
                || (cp >= 0x3400 && cp <= 0x4DBF)
                || (cp >= 0x4E00 && cp <= 0x9FFF)
                || (cp >= 0xAC00 && cp <= 0xD7AF)
                || (cp >= 0xF900 && cp <= 0xFAFF)
                || (cp >= 0xFF00 && cp <= 0xFFEF)
                || (cp >= 0x20000 && cp <= 0x2FA1F)) {
            return SCRIPT_CJK;
        }
        if ((cp >= 'A' && cp <= 'Z')
                || (cp >= 'a' && cp <= 'z')
                || (cp >= 0x00C0 && cp <= 0x00D6)
                || (cp >= 0x00D8 && cp <= 0x00F6)
                || (cp >= 0x00F8 && cp <= 0x024F)
                || (cp >= 0x1E00 && cp <= 0x1EFF)) {
            return SCRIPT_LATIN;
        }
        if ((cp >= '0' && cp <= '9')
                || (cp >= 0x21 && cp <= 0x7E)
                || (cp >= 0x2000 && cp <= 0x206F)
                || (cp >= 0x20A0 && cp <= 0x20CF)
                || (cp >= 0x2100 && cp <= 0x27BF)
                || Character.isDigit(cp)) {
            return SCRIPT_DIGITS_SYMBOLS;
        }
        final int type = Character.getType(cp);
        if (type == Character.CONNECTOR_PUNCTUATION
                || type == Character.DASH_PUNCTUATION
                || type == Character.START_PUNCTUATION
                || type == Character.END_PUNCTUATION
                || type == Character.INITIAL_QUOTE_PUNCTUATION
                || type == Character.FINAL_QUOTE_PUNCTUATION
                || type == Character.OTHER_PUNCTUATION
                || type == Character.MATH_SYMBOL
                || type == Character.CURRENCY_SYMBOL
                || type == Character.MODIFIER_SYMBOL
                || type == Character.OTHER_SYMBOL) {
            return SCRIPT_DIGITS_SYMBOLS;
        }
        return SCRIPT_DEFAULT;
    }

    static long computeNextWakeMs(boolean playing, boolean synced, boolean animating,
                                  boolean springsMoving, boolean touching,
                                  boolean activeSweepOrPause, long nextEventDelayMs) {
        if (animating || springsMoving || touching || (playing && activeSweepOrPause)) return 0L;
        if (playing && synced) {
            if (nextEventDelayMs <= 16L) return 0L;
            return Math.min(200L, nextEventDelayMs);
        }
        if (playing) return 33L;
        return -1L;
    }

    /**
     * Exact-timing event sleep calculator matching legacy Python _next_tick_delay:
     * wakes on the exact millisecond of firstEventSec (scaled by playback speed) and
     * halves tight cluster gaps (< 0.10 s between first and second event) so short
     * backing vocals and rapid lines are never overshot.
     */
    static long computeClusterEventDelayMs(double p, double firstEventSec, double secondEventSec,
                                           float playbackSpeed) {
        if (!Double.isFinite(firstEventSec) || firstEventSec == Double.POSITIVE_INFINITY) {
            return 200L;
        }
        double remainingSec = firstEventSec - p;
        if (remainingSec <= 0.0) {
            return 0L;
        }
        if (Double.isFinite(secondEventSec) && secondEventSec > firstEventSec) {
            final double gapAfter = secondEventSec - firstEventSec;
            if (gapAfter > 0.0 && gapAfter < 0.10) {
                remainingSec = Math.min(remainingSec, Math.max(0.008, gapAfter * 0.5));
            }
        }
        final double effSpeed = Math.max(0.25, Double.isFinite(playbackSpeed) ? playbackSpeed : 1.0);
        return Math.max(0L, Math.round((remainingSec / effSpeed) * 1000.0));
    }

    static final double MAX_STALE_EXTRAPOLATION_MS = 1050.0;

    /**
     * Reconciles raw MediaController progress against interpolated clockBase:
     * preserves smooth monotonic progression inside a tiny 18 ms jitter deadband,
     * and snaps immediately on any real shift >= 18 ms (eliminating slow drift convergence lag).
     */
    static double computeAdaptiveClock(double predictedMs, double rawMs,
                                       boolean playing, boolean nowPlaying) {
        return computeAdaptiveClock(predictedMs, rawMs, Double.NaN, 0.0, 1.0f, playing, nowPlaying);
    }

    /**
     * Step-aware playback clock reconciliation matching legacy Python get_current_progress_sec:
     * - While rawMs equals lastRawMs (player position updates in discrete steps), never snaps
     *   backwards to the stale step; keeps monotonic extrapolation capped at MAX_STALE_EXTRAPOLATION_MS
     *   (except at rawMs == 0 before audio has actually started advancing).
     * - On a genuine tick (rawMs != lastRawMs), smooths sub-18 ms jitter and snaps >= 18 ms shifts.
     */
    static double computeAdaptiveClock(double predictedMs, double rawMs,
                                       double lastRawMs, double staleWallMs,
                                       float speed, boolean playing, boolean nowPlaying) {
        if (predictedMs < 0.0 || !playing || !nowPlaying) {
            return rawMs;
        }
        if (Double.isFinite(lastRawMs) && Math.abs(rawMs - lastRawMs) < 0.5) {
            if (rawMs <= 0.0) {
                return 0.0;
            }
            final double effSpeed = Math.max(0.1, Double.isFinite(speed) ? speed : 1.0);
            final double maxExtrapolated = rawMs + MAX_STALE_EXTRAPOLATION_MS * effSpeed;
            if (predictedMs >= rawMs) {
                return Math.min(predictedMs, maxExtrapolated);
            }
            return rawMs;
        }
        final double drift = rawMs - predictedMs;
        if (Math.abs(drift) < 18.0) {
            return predictedMs + drift * 0.35;
        }
        return rawMs;
    }

    /** Smootherstep C2 polynomial t^3 * (t * (6t - 15) + 10) matching OnlySweep. */
    static float smootherstep(float t) {
        final float c = clamp01(t);
        return c * c * c * (c * (6f * c - 15f) + 10f);
    }

    /** AnimFeatures morph curve modes 0..6: 0 linear, 1 sine, 2 smoothstep, 3 quad, 4 cubic, 5 quart, 6 circ. */
    static float applyMorphCurve(float u, int mode) {
        final float t = clamp01(u);
        switch (mode) {
            case 0:
                return t;
            case 2:
                return t * t * (3f - 2f * t);
            case 3:
                return t < 0.5f ? 2f * t * t : 1f - 0.5f * (-2f * t + 2f) * (-2f * t + 2f);
            case 4: {
                final float m = -2f * t + 2f;
                return t < 0.5f ? 4f * t * t * t : 1f - 0.5f * m * m * m;
            }
            case 5: {
                final float m = -2f * t + 2f;
                return t < 0.5f ? 8f * t * t * t * t : 1f - 0.5f * m * m * m * m;
            }
            case 6: {
                if (t < 0.5f) {
                    final float x = 2f * t;
                    return 0.5f * (1f - (float) Math.sqrt(Math.max(0f, 1f - x * x)));
                }
                final float x = -2f * t + 2f;
                return 0.5f * ((float) Math.sqrt(Math.max(0f, 1f - x * x)) + 1f);
            }
            case 1:
            default:
                return 0.5f * (1f - (float) Math.cos(Math.PI * t));
        }
    }

    /** OnlySweep reveal curves 0..6: 0 circ, 1 quad, 2 cubic, 3 quart, 4 expo, 5 sine, 6 linear. */
    static float sweepCurveOut(float t, int mode) {
        final float c = clamp01(t);
        switch (mode) {
            case 0: {
                final float x = c - 1f;
                return (float) Math.sqrt(Math.max(0f, 1f - x * x));
            }
            case 1: {
                final float m = 1f - c;
                return 1f - m * m;
            }
            case 2: {
                final float m = 1f - c;
                return 1f - m * m * m;
            }
            case 3: {
                final float m = 1f - c;
                return 1f - m * m * m * m;
            }
            case 4: {
                final double norm = 1.0 - Math.pow(2.0, -10.0);
                return clamp01((float) ((1.0 - Math.pow(2.0, -10.0 * c)) / norm));
            }
            case 5:
                return (float) Math.sin(c * (Math.PI * 0.5));
            case 6:
            default:
                return c;
        }
    }

    /** OnlySweep trailing dim-out curves 0..6: 0 circ, 1 quad, 2 cubic, 3 quart, 4 expo, 5 sine, 6 linear. */
    static float sweepCurveIn(float t, int mode) {
        final float c = clamp01(t);
        switch (mode) {
            case 0:
                return 1f - (float) Math.sqrt(Math.max(0f, 1f - c * c));
            case 1:
                return c * c;
            case 2:
                return c * c * c;
            case 3:
                return c * c * c * c;
            case 4: {
                final double base = Math.pow(2.0, -10.0);
                final double norm = 1.0 - base;
                return clamp01((float) ((Math.pow(2.0, 10.0 * (c - 1.0)) - base) / norm));
            }
            case 5:
                return 1f - (float) Math.cos(c * (Math.PI * 0.5));
            case 6:
            default:
                return c;
        }
    }

    /** OnlySweep word-level easing 0..4: 0 vocal, 1 linear, 2 smootherstep, 3 easeOut, 4 inherit line curve. */
    static float sweepWordEase(float t, int wordCurveMode, boolean pauseAfter, int lineCurveMode) {
        final float c = clamp01(t);
        switch (wordCurveMode) {
            case 1:
                return c;
            case 2:
                return smootherstep(c);
            case 3:
                return clamp01(c + (float) ((0.75 / Math.PI) * Math.sin(Math.PI * c)));
            case 4:
                return sweepCurveOut(c, lineCurveMode);
            case 0:
            default:
                if (pauseAfter) {
                    return clamp01(c + (float) ((0.75 / Math.PI) * Math.sin(Math.PI * c)));
                }
                return clamp01(c + (float) ((0.75 / (2.0 * Math.PI)) * Math.sin(2.0 * Math.PI * c)));
        }
    }

    /**
     * Computes Classic Sweep (P_BRIGHTNESS == 1) line reveal & trailing dim fractions in [0..1]
     * respecting P_SWEEP_EARLY, P_SWEEP_OUT, and P_SWEEP_CURVE. Writes [reveal, dim] to outRevealDim.
     */
    static void computeLineSweepFracs(double p, double lineStart, double lineEnd,
                                      float earlyPct, float outStartPct, int curveMode,
                                      float[] outRevealDim) {
        final double dur = Math.max(0.10, lineEnd - lineStart);
        final double elapsed = p - lineStart;
        if (elapsed <= 0.0) {
            outRevealDim[0] = 0f;
            outRevealDim[1] = 0f;
            return;
        }
        final double revealDur = Math.max(0.06, dur * (1.0 - clamp01(earlyPct / 100f)));
        final float reveal = sweepCurveOut((float) (elapsed / revealDur), curveMode);
        float dim = 0f;
        final float outShare = clamp01(outStartPct / 100f);
        if (outShare > 0.001f && outShare < 0.999f) {
            final double dimDelay = dur * outShare;
            final double dimDur = Math.max(0.06, dur * (1.0 - outShare));
            if (elapsed > dimDelay) {
                dim = Math.min(reveal, sweepCurveIn((float) ((elapsed - dimDelay) / dimDur), curveMode));
            }
        }
        outRevealDim[0] = reveal;
        outRevealDim[1] = dim;
    }

    /**
     * AnimFeatures 3D "Wheel" (Мельница / Бочка / Плоско) projection for untimed lyrics.
     * wheelMode: 0 = Mill (uniform 3D scale), 1 = Barrel (3D scale + vertical cosine squash), 2 = Flat.
     * Writes [scaleX, scaleY, translateY, alphaMult] into out4.
     */
    static void computeWheelTransform(float rowCenterY, float viewCenterY, float viewHeight,
                                      int wheelMode, float radiusPct, float[] out4) {
        if (wheelMode == 2 || viewHeight <= 1f) {
            out4[0] = 1f;
            out4[1] = 1f;
            out4[2] = 0f;
            out4[3] = 1f;
            return;
        }
        final float r = Math.max(0.05f, viewHeight * Math.max(50f, Math.min(800f, radiusPct)) / 100f);
        final float d = rowCenterY - viewCenterY;
        final float theta = Math.max(-1.45f, Math.min(1.45f, d / r));
        final float cosT = (float) Math.cos(theta);
        final float sinT = (float) Math.sin(theta);
        final float s = 2.0f / (3.0f - cosT);
        final float ty = r * sinT * s - d;
        final float sy = wheelMode == 1 ? Math.max(0.35f, s * cosT) : s;
        final float alpha = 1.0f - 0.65f * Math.min(1.0f, Math.abs(theta) / 1.2f);
        out4[0] = s;
        out4[1] = sy;
        out4[2] = ty;
        out4[3] = clamp01(alpha);
    }
    static int clampWeight(int w) {
        return w <= 0 ? 0 : Math.max(100, Math.min(900, w));
    }

    static int weightStepIndex(float progress, int steps) {
        return Math.round(clamp01(progress) * Math.max(0, steps - 1));
    }

    static int interpolatedWeight(int minWeight, int maxWeight, float progress) {
        int a = clampWeight(minWeight), b = clampWeight(maxWeight);
        return Math.round(a + (b - a) * clamp01(progress));
    }

    static float signedContourArea(float[] pts, int offset, int pointCount) {
        float sum = 0f;
        for (int i = 0; i < pointCount; i++) {
            int a = offset + i * 2, b = offset + ((i + 1) % pointCount) * 2;
            sum += pts[a] * pts[b + 1] - pts[b] * pts[a + 1];
        }
        return sum * 0.5f;
    }

    static void normalizeContourOrder(float[] pts, int offset, int pointCount, float[] scratch) {
        if (pointCount <= 0) return;
        boolean reverse = signedContourArea(pts, offset, pointCount) < 0f;
        int first = 0;
        for (int i = 1; i < pointCount; i++) {
            int a = offset + i * 2, b = offset + first * 2;
            if (pts[a + 1] < pts[b + 1] || (pts[a + 1] == pts[b + 1] && pts[a] < pts[b])) first = i;
        }
        for (int i = 0; i < pointCount; i++) {
            int index = (first + (reverse ? pointCount - i : i)) % pointCount;
            scratch[i * 2] = pts[offset + index * 2];
            scratch[i * 2 + 1] = pts[offset + index * 2 + 1];
        }
        System.arraycopy(scratch, 0, pts, offset, pointCount * 2);
    }

    static void lerpContour(float[] a, float[] b, float[] out, int floatCount, float t) {
        float f = clamp01(t);
        for (int i = 0; i < floatCount; i++) out[i] = a[i] + (b[i] - a[i]) * f;
    }

    /** CJK/Hangul and Arabic glyphs have multi-component or overlapping strokes that break under PathMeasure morphing. */
    static boolean allowOutlineMorph(int scriptSlot) {
        return scriptSlot != SCRIPT_CJK && scriptSlot != SCRIPT_ARABIC;
    }

    /** Reads the OpenType 'fvar' 'wght' axis [min, max] from a TTF, OTF, or TTC ('ttcf') stream, or null if static. */
    static float[] parseWeightAxis(java.io.RandomAccessFile f) {
        try {
            final long length = f.length();
            if (length < 12) return null;
            f.seek(0);
            final int magic = f.readInt();
            long base = 0L;
            if (magic == 0x74746366) { // 'ttcf' TrueType/OpenType Collection
                if (length < 16) return null;
                f.seek(8);
                final long numFonts = Integer.toUnsignedLong(f.readInt());
                if (numFonts < 1L) return null;
                base = Integer.toUnsignedLong(f.readInt());
                if (base + 12L > length) return null;
            }
            f.seek(base + 4L);
            final int tables = f.readUnsignedShort();
            if (base + 12L + tables * 16L > length) return null;
            for (int i = 0; i < tables; i++) {
                f.seek(base + 12L + i * 16L);
                final int tag = f.readInt();
                f.readInt();
                final long off = Integer.toUnsignedLong(f.readInt());
                final long size = Integer.toUnsignedLong(f.readInt());
                if (tag != 0x66766172 || size < 16 || off > length - size) continue; // 'fvar'
                f.seek(off + 4L);
                final int axisOffset = f.readUnsignedShort();
                f.skipBytes(2);
                final int count = f.readUnsignedShort();
                final int axisSize = f.readUnsignedShort();
                if (axisSize < 20 || axisOffset + (long) count * axisSize > size) return null;
                for (int j = 0; j < count; j++) {
                    f.seek(off + axisOffset + (long) j * axisSize);
                    if (f.readInt() == 0x77676874) { // 'wght'
                        final float lo = f.readInt() / 65536f;
                        f.readInt();
                        final float hi = f.readInt() / 65536f;
                        return lo < hi ? new float[]{lo, hi} : null;
                    }
                }
            }
        } catch (Exception ignored) { }
        return null;
    }

}
