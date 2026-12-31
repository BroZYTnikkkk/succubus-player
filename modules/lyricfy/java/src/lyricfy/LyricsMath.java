// LyricFy for Succubus Player. Pure Java deterministic layout and animation math.
package lyricfy;

/** Deterministic layout and animation calculations, independent of Android. */
final class LyricsMath {
    static final int ALIGN_LEFT = 0, ALIGN_CENTER = 1, ALIGN_RIGHT = 2;
    static final float INACTIVE_SPACING_RATIO = 0.015f;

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

    static void computeActiveRange(double p, double holdTail, double[] start, double[] vocalEnd,
                                   double[] end, boolean[] divider, boolean[] plain,
                                   boolean[] noWords, int count, int[] range) {
        int first = -1, last = -1;
        for (int i = 0; i < count; i++) {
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
        double time = p + scrollOffsetSec;
        int best = -1;
        int lastStarted = -1;
        for (int i = 0; i < count; i++) {
            if (!divider[i] && !plain[i] && time >= start[i]) {
                lastStarted = i;
            }
            if (isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)
                    && (best < 0 || start[i] >= start[best])) {
                best = i;
            }
        }
        if (best >= 0) {
            for (int i = Math.max(0, best - 1); i <= Math.min(count - 1, best + 1); i++) {
                if (i != best && Math.abs(start[i] - start[best]) <= 0.05
                        && isActive(divider[i], plain[i], noWords[i], start[i], vocalEnd[i], end[i], holdTail, time)) {
                    return Math.min(i, best);
                }
            }
            return best;
        }
        if (lastStarted >= 0) {
            double refStart = start[lastStarted];
            while (lastStarted > 0 && !divider[lastStarted - 1] && !plain[lastStarted - 1]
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
        if (focusIdx < 0 || focusIdx >= count) return -1;
        double time = p + scrollOffsetSec;
        double refStart = start[focusIdx];
        for (int i = Math.max(0, focusIdx - 1); i <= Math.min(count - 1, focusIdx + 1); i++) {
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
        int dist = blurDistanceToRange(idx, firstActive, lastActive);
        return dist <= 1 ? 0 : Math.round(clamp01((dist - 1) / 5.0f)
                * clamp01(blurFactor) * Math.max(0, maxSteps));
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
     * Rises smoothly with an ease-out curve (~180-260ms) and HOLDS at 1f (never drops mid-line).
     */
    static float glyphWaveProgress(double timeSec, double wordStart, double wordEnd,
                                   int glyphIdx, int glyphCount) {
        if (timeSec <= wordStart) {
            return 0f;
        }
        final int count = Math.max(1, glyphCount);
        final int idx = glyphIdx < 0 ? 0 : (glyphIdx >= count ? count - 1 : glyphIdx);
        final double dur = wordEnd > wordStart + 1e-4 ? (wordEnd - wordStart) : 0.22;
        final double riseDur = Math.max(0.18, Math.min(0.26, dur * 0.45));
        final double staggerSpan = count <= 1 ? 0.0 : Math.max(dur * 0.55, dur - riseDur);
        final double glyphStart = count <= 1
                ? wordStart
                : wordStart + (idx / (double) (count - 1)) * staggerSpan;
        if (timeSec <= glyphStart) {
            return 0f;
        }
        final float u = clamp01((float) ((timeSec - glyphStart) / riseDur));
        final float inv = 1f - u;
        return 1f - inv * inv * inv;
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

    static long computeNextWakeMs(boolean playing, boolean synced, boolean animating,
                                  boolean springsMoving, boolean touching,
                                  boolean activeSweepOrPause, long nextEventDelayMs) {
        if (animating || springsMoving || touching || (playing && activeSweepOrPause)) return 0L;
        if (playing && synced) return Math.max(16L, Math.min(200L, nextEventDelayMs));
        return -1L;
    }
}
