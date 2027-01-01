// LyricFy for Succubus Player. HarfBuzz-shaped VisualRow/WordNode/GlyphNode layout engine.
package lyricfy;

import android.content.Context;
import android.content.Intent;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.text.Html;
import android.text.Layout;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.text.style.TypefaceSpan;
import android.text.style.URLSpan;
import android.util.Log;

import com.exteragram.messenger.player.lyrics.Lyrics;

import java.text.Bidi;
import java.util.ArrayList;
import java.util.Locale;

/**
 * Owns pre-allocated reusable TextPaints and builds HarfBuzz-shaped VisualRow / WordNode / GlyphNode
 * trees for synced rows, StaticLayout only for plain/divider/credit/subtext, dynamic Y coordinates,
 * and clickable credit layouts once per load / width / config change.
 */
final class LyricsLayout {

    static final float PLAIN_RATIO = 18f / 22f;
    static final float DIVIDER_RULE_DP = 40f;
    static final float DIVIDER_PAD_DP = 18f;
    static final float BG_GAP_DP = 2f;
    static final String NO_LIGATURES = "'liga' 0, 'clig' 0, 'dlig' 0";

    // Pre-allocated reusable paints: ZERO per-row TextPaint or Typeface.create() allocations
    final TextPaint mainPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final TextPaint backingPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final TextPaint subPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final TextPaint dividerPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final TextPaint plainPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final TextPaint creditPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    final Paint rulePaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private Typeface normalFace;
    private Typeface normalFaceFor;
    private Typeface[] customFonts;
    private FontMorph fontMorph;
    private final Paint.FontMetrics tmpFm = new Paint.FontMetrics();
    private float[] scratchAdv = new float[0];

    void setCustomFonts(Typeface[] faces) {
        this.customFonts = faces;
    }

    void setFontMorph(FontMorph morph) {
        this.fontMorph = morph;
    }

    private Typeface resolveLayoutFont(int slot, boolean isBacking, Typeface baseFace) {
        if (fontMorph != null) {
            if (fontMorph.hasVectorMorph(slot, isBacking, baseFace)) {
                return fontMorph.resolveMorphActiveFace(slot, isBacking, baseFace);
            }
            if (fontMorph.hasCustomWeight(isBacking)) {
                return fontMorph.resolveActiveWeightFace(slot, isBacking, baseFace);
            }
        }
        return resolveFont(slot, baseFace);
    }

    static Typeface resolveFont(Typeface[] customFonts, int slot, Typeface fallback) {
        if (customFonts != null) {
            if (slot >= 0 && slot < customFonts.length && customFonts[slot] != null) {
                return customFonts[slot];
            }
            if (customFonts.length > LyricsMath.SCRIPT_DEFAULT
                    && customFonts[LyricsMath.SCRIPT_DEFAULT] != null) {
                return customFonts[LyricsMath.SCRIPT_DEFAULT];
            }
        }
        return fallback;
    }

    private Typeface resolveFont(int slot, Typeface fallback) {
        return resolveFont(customFonts, slot, fallback);
    }

    private boolean hasDefaultCustomFont() {
        return customFonts != null
                && customFonts.length > LyricsMath.SCRIPT_DEFAULT
                && customFonts[LyricsMath.SCRIPT_DEFAULT] != null;
    }

    private CharSequence applyScriptFontSpans(String text, Typeface basePaintFace, Typeface fallbackFace) {
        if (customFonts == null || text == null || text.isEmpty() || Build.VERSION.SDK_INT < 28) {
            return text;
        }
        SpannableString span = null;
        final int len = text.length();
        int runStart = 0;
        Typeface runFace = null;
        byte prevSlot = (byte) LyricsMath.SCRIPT_DEFAULT;
        for (int i = 0; i < len;) {
            final int cp = text.codePointAt(i);
            final int step = Character.charCount(cp);
            final boolean ws = Character.isWhitespace(cp) || Character.isSpaceChar(cp);
            final byte slot = ws ? prevSlot : (byte) LyricsMath.classifyScript(cp);
            if (!ws) prevSlot = slot;
            final Typeface tf = resolveFont(slot, fallbackFace);
            if (i == 0) {
                runFace = tf;
            } else if (tf != runFace) {
                if (runFace != null && runFace != basePaintFace) {
                    if (span == null) span = new SpannableString(text);
                    span.setSpan(new TypefaceSpan(runFace), runStart, i, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                }
                runStart = i;
                runFace = tf;
            }
            i += step;
        }
        if (runFace != null && runFace != basePaintFace) {
            if (span == null) span = new SpannableString(text);
            span.setSpan(new TypefaceSpan(runFace), runStart, len, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        return span != null ? span : text;
    }

    int laidWidth = -1;
    int lastPad;
    float totalHeight;

    // Credit state
    String plainCredit;
    CharSequence linked;
    CharSequence pastLinked;
    StaticLayout creditLayout;
    StaticLayout pastLayout;
    int ownEnd = -1;
    int pastEnd = -1;
    float creditTop = Float.NaN;
    float pastTop = Float.NaN;
    float creditFrom = Float.NaN;
    long creditMoveAt;

    void invalidateLayout() {
        laidWidth = -1;
    }

    void clearCredits() {
        plainCredit = null;
        linked = null;
        pastLinked = null;
        creditLayout = null;
        pastLayout = null;
        ownEnd = -1;
        pastEnd = -1;
        creditTop = Float.NaN;
        pastTop = Float.NaN;
        creditFrom = Float.NaN;
        creditMoveAt = 0;
    }

    static CharSequence parseHtml(String text) {
        return text == null || text.isEmpty() ? null : Html.fromHtml(text, Html.FROM_HTML_MODE_LEGACY);
    }

    void updateColors(int color) {
        mainPaint.setColor(color);
        backingPaint.setColor(color);
        subPaint.setColor(color);
        dividerPaint.setColor(color);
        plainPaint.setColor(color);
        creditPaint.setColor(color);
    }

    void layout(LyricsModel model, int width, int pad, float size, Typeface face,
                int color, int baseAlign, float density, boolean compact) {
        laidWidth = width;
        lastPad = pad;
        final int inner = Math.max(1, width - 2 * pad);
        final Typeface baseFace = resolveFont(LyricsMath.SCRIPT_DEFAULT, face);
        if (normalFaceFor != baseFace) {
            normalFaceFor = baseFace;
            normalFace = Typeface.create(baseFace, Typeface.NORMAL);
        }

        mainPaint.setTypeface(baseFace);
        mainPaint.setTextSize(size);
        mainPaint.setColor(color);
        mainPaint.setShader(null);
        mainPaint.setAlpha(255);
        mainPaint.setFontFeatureSettings(null);

        dividerPaint.set(mainPaint);
        dividerPaint.setTypeface(normalFace);
        dividerPaint.setTextSize(size * 0.5f);
        dividerPaint.setFontFeatureSettings(null);

        plainPaint.set(mainPaint);
        plainPaint.setTextSize(size * PLAIN_RATIO);
        plainPaint.setFontFeatureSettings(null);

        backingPaint.set(mainPaint);
        backingPaint.setTextSize(size * LyricsConfig.backingScale());
        backingPaint.setFontFeatureSettings(null);

        subPaint.set(mainPaint);
        subPaint.setTypeface(hasDefaultCustomFont() ? baseFace : normalFace);
        subPaint.setTextSize(size * 0.62f);
        subPaint.setFontFeatureSettings(null);

        creditPaint.setTypeface(normalFace);
        creditPaint.setTextSize(13f * density);
        creditPaint.setColor(color);
        creditPaint.setFontFeatureSettings(null);

        int first = 0;
        int second = 0;
        boolean duet = false;
        final float bgGapPx = BG_GAP_DP * density;
        final ArrayList<LyricsModel.Row> rows = model.rows;

        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (i == 0 || row.divider) {
                first = 0;
                second = 0;
                for (int j = row.divider ? i + 1 : i; j < rows.size() && !rows.get(j).divider; j++) {
                    final LyricsModel.Row r = rows.get(j);
                    if (r.blank || r.group || r.voice >= 2) {
                        continue;
                    }
                    if (r.voice == Lyrics.VOICE_SECOND) {
                        second++;
                    } else {
                        first++;
                    }
                }
                duet = LyricsConfig.duet() && first >= 2 && second >= 2;
            }

            int align = baseAlign;
            if (model.synced && LyricsConfig.duet()) {
                if ((row.group || row.voice >= 2) && (duet || first >= 2)) {
                    align = LyricsMath.ALIGN_CENTER;
                } else if (duet) {
                    align = row.voice == Lyrics.VOICE_SECOND ? LyricsMath.ALIGN_RIGHT : LyricsMath.ALIGN_LEFT;
                }
            }
            if (row.divider) {
                align = LyricsMath.ALIGN_CENTER;
            }

            row.align = align;
            row.x = pad;
            row.pivotX = LyricsMath.computePivotX(align, 0f, inner);

            final Layout.Alignment alignment = align == LyricsMath.ALIGN_CENTER
                    ? Layout.Alignment.ALIGN_CENTER
                    : align == LyricsMath.ALIGN_RIGHT ? Layout.Alignment.ALIGN_OPPOSITE : Layout.Alignment.ALIGN_NORMAL;

            row.isPause = row.synthetic;
            row.collapsible = row.isPause || row.isBg;

            // Preserve spring states across width/font relayout instead of resetting active rows to 0
            if (!row.springsInit) {
                row.heightSpring.snap(row.collapsible ? 0f : 1f);
                row.bgHeightSpring.snap(0f);
                row.springScale.snap(1f);
                row.activeMixSpring.snap(0f);
            } else if (!row.collapsible) {
                row.heightSpring.snap(1f);
            }

            row.chars = null;
            row.bgChars = null;
            row.visualRows = null;
            row.bgVisualRows = null;
            row.isComplexOrRtl = false;
            row.bgComplexOrRtl = false;
            row.plainLayout = null;
            row.subLayout = null;
            row.mainHeight = 0f;
            row.bgFullHeight = 0f;
            row.subHeight = 0f;

            if (row.isPause) {
                row.mainHeight = 26f * density;
            } else if (row.isBg && compact) {
                final String shown = row.backingDisplay != null ? row.backingDisplay
                        : row.backing != null ? row.backing : row.text != null ? row.text : "";
                final CharSequence styled = applyScriptFontSpans(shown, backingPaint.getTypeface(), baseFace);
                row.plainLayout = StaticLayout.Builder.obtain(styled, 0, styled.length(), backingPaint, inner)
                        .setAlignment(alignment).setIncludePad(false).setMaxLines(1)
                        .setEllipsize(TextUtils.TruncateAt.END).build();
                row.mainHeight = row.plainLayout.getHeight();
            } else if (row.isBg) {
                if (row.backing != null && !row.backing.trim().isEmpty()) {
                    row.bgChars = (row.backingDisplay != null ? row.backingDisplay : row.backing).toCharArray();
                    row.bgComplexOrRtl = isComplexOrRtl(row.bgChars);
                    row.bgVisualRows = buildVisualRows(row.bgChars, row.bgFrom, row.bgTo,
                            row.bgStart, row.bgEnd, backingPaint, inner, align, row.bgComplexOrRtl, true);
                    row.bgFullHeight = visualRowsHeight(row.bgVisualRows);
                } else if (row.text != null && !row.text.trim().isEmpty()) {
                    row.chars = (row.displayText != null ? row.displayText : row.text).toCharArray();
                    row.isComplexOrRtl = isComplexOrRtl(row.chars);
                    row.visualRows = buildVisualRows(row.chars, row.wordFrom, row.wordTo,
                            row.wordStart, row.wordEnd, backingPaint, inner, align, row.isComplexOrRtl, true);
                    row.mainHeight = visualRowsHeight(row.visualRows);
                }
            } else if (row.blank) {
                row.mainHeight = 24f * density;
            } else if (row.divider) {
                final int room = Math.max(1, inner - Math.round(2f * DIVIDER_RULE_DP * density));
                final int wanted = (int) Math.ceil(Layout.getDesiredWidth(row.text, dividerPaint));
                row.plainLayout = StaticLayout.Builder
                        .obtain(row.text, 0, row.text.length(), dividerPaint, Math.max(1, Math.min(wanted, room)))
                        .setAlignment(Layout.Alignment.ALIGN_CENTER)
                        .setIncludePad(false)
                        .setMaxLines(1)
                        .setEllipsize(TextUtils.TruncateAt.END)
                        .build();
                row.mainHeight = row.plainLayout.getHeight() + 2f * DIVIDER_PAD_DP * density;
            } else if (row.plain || !model.synced || compact) {
                final String shown = row.displayText != null ? row.displayText : (row.text != null ? row.text : "");
                row.chars = shown.toCharArray();
                final TextPaint textPaint = compact && model.synced ? mainPaint : plainPaint;
                final CharSequence styled = applyScriptFontSpans(shown, textPaint.getTypeface(), baseFace);
                final StaticLayout.Builder builder = StaticLayout.Builder.obtain(styled, 0, styled.length(), textPaint, inner)
                        .setAlignment(alignment).setIncludePad(false);
                if (compact) builder.setMaxLines(1).setEllipsize(TextUtils.TruncateAt.END);
                row.plainLayout = builder.build();
                row.mainHeight = row.plainLayout.getHeight();
            } else {
                final String shown = row.displayText != null ? row.displayText : (row.text != null ? row.text : "");
                row.chars = shown.toCharArray();
                row.isComplexOrRtl = isComplexOrRtl(row.chars);
                row.visualRows = buildVisualRows(row.chars, row.wordFrom, row.wordTo,
                        row.wordStart, row.wordEnd, mainPaint, inner, align, row.isComplexOrRtl, false);
                row.mainHeight = visualRowsHeight(row.visualRows);
                if (row.backing != null && !row.backing.trim().isEmpty()) {
                    row.bgChars = (row.backingDisplay != null ? row.backingDisplay : row.backing).toCharArray();
                    row.bgComplexOrRtl = isComplexOrRtl(row.bgChars);
                    row.bgVisualRows = buildVisualRows(row.bgChars, row.bgFrom, row.bgTo,
                            row.bgStart, row.bgEnd, backingPaint, inner, align, row.bgComplexOrRtl, true);
                    row.bgFullHeight = visualRowsHeight(row.bgVisualRows);
                } else {
                    row.bgHeightSpring.snap(0f);
                }
            }

            if (!compact && row.sub != null && !row.sub.isEmpty()) {
                final CharSequence styledSub = applyScriptFontSpans(row.sub, subPaint.getTypeface(), subPaint.getTypeface());
                row.subLayout = StaticLayout.Builder.obtain(styledSub, 0, styledSub.length(), subPaint, inner)
                        .setAlignment(alignment)
                        .setIncludePad(false)
                        .build();
                row.subHeight = row.subLayout.getHeight() + 3f * density;
            }

            final float bgExtra = row.bgFullHeight > 0f
                    ? row.bgFullHeight + (row.mainHeight > 0f ? bgGapPx : 0f)
                    : 0f;
            row.fullHeight = row.mainHeight + bgExtra + row.subHeight;
            row.pivotY = (row.mainHeight > 0f ? row.mainHeight : row.fullHeight) * 0.5f;
            row.laidSize = size;
            row.recorded = false;
            row.blurStep = -1;
            row.recordedBgFactor = -1f;
        }

        model.ensureScratch(rows.size());
        recomputeDynamicY(model, -1, LyricsConfig.gapDp() * density, bgGapPx);
        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (!row.springsInit) {
                row.y = row.laidY;
                row.targetY = row.laidY;
                row.prevTargetY = row.laidY;
            }
        }
        layoutCredits(model, inner, baseAlign, color, density);
    }

    float recomputeDynamicY(LyricsModel model, int anchorIdx, float gapPx, float bgGapPx) {
        final int count = model.rows.size();
        model.ensureScratch(count);
        for (int i = 0; i < count; i++) {
            final LyricsModel.Row r = model.rows.get(i);
            model.scratchY[i] = r.laidY;
            model.scratchMain[i] = r.mainHeight;
            model.scratchBg[i] = r.bgFullHeight;
            model.scratchSub[i] = r.subHeight;
            model.scratchFull[i] = r.fullHeight;
            model.scratchHeightFactor[i] = r.heightSpring.getValue();
            model.scratchBgFactor[i] = r.bgHeightSpring.getValue();
            model.scratchCollapsible[i] = r.collapsible;
        }
        final float delta = LyricsMath.recomputeLayoutY(
                model.scratchY, model.scratchMain, model.scratchBg,
                model.scratchSub, model.scratchFull, model.scratchHeightFactor, model.scratchBgFactor,
                model.scratchCollapsible, count, gapPx, bgGapPx, anchorIdx, model.scratchTotal);
        for (int i = 0; i < count; i++) {
            final LyricsModel.Row r = model.rows.get(i);
            r.laidY = model.scratchY[i];
            final float effBgGap = (r.bgFullHeight > 0f && r.mainHeight > 0f) ? bgGapPx : 0f;
            r.effHeight = LyricsMath.effectiveContentHeight(
                    r.mainHeight, r.bgFullHeight, effBgGap,
                    r.subHeight, r.bgHeightSpring.getValue(), r.fullHeight,
                    r.heightSpring.getValue(), r.collapsible);
            model.scratchEffHeight[i] = r.effHeight;
        }
        model.totalHeight = model.scratchTotal[0];
        totalHeight = model.totalHeight;
        return delta;
    }

    private static float visualRowsHeight(LyricsModel.VisualRow[] rows) {
        return rows == null || rows.length == 0 ? 0f : rows[rows.length - 1].bottomY;
    }

    private static boolean isComplexOrRtl(char[] chars) {
        if (chars == null || chars.length == 0) {
            return false;
        }
        if (Bidi.requiresBidi(chars, 0, chars.length)) {
            return true;
        }
        for (int i = 0; i < chars.length;) {
            final int cp = Character.codePointAt(chars, i);
            if ((cp >= 0x0590 && cp <= 0x0DFF)
                    || (cp >= 0xFB1D && cp <= 0xFDFF)
                    || (cp >= 0xFE70 && cp <= 0xFEFF)) {
                return true;
            }
            i += Character.charCount(cp);
        }
        return false;
    }

    private static int[] boundaries(String text, boolean character) {
        final ArrayList<Integer> out = new ArrayList<>();
        try {
            final android.icu.text.BreakIterator it = character
                    ? android.icu.text.BreakIterator.getCharacterInstance(Locale.getDefault())
                    : android.icu.text.BreakIterator.getLineInstance(Locale.getDefault());
            it.setText(text);
            for (int p = it.first(); p != android.icu.text.BreakIterator.DONE; p = it.next()) {
                out.add(p);
            }
        } catch (Throwable e) {
            final java.text.BreakIterator it = character
                    ? java.text.BreakIterator.getCharacterInstance(Locale.getDefault())
                    : java.text.BreakIterator.getLineInstance(Locale.getDefault());
            it.setText(text);
            for (int p = it.first(); p != java.text.BreakIterator.DONE; p = it.next()) {
                if (character && p > 0 && p < text.length()) {
                    final int cp = text.codePointAt(p);
                    final int prev = text.codePointBefore(p);
                    final int type = Character.getType(cp);
                    if (type == Character.NON_SPACING_MARK
                            || type == Character.COMBINING_SPACING_MARK
                            || type == Character.ENCLOSING_MARK
                            || cp == 0x200D
                            || prev == 0x200D
                            || (cp >= 0xFE00 && cp <= 0xFE0F)) {
                        continue;
                    }
                }
                out.add(p);
            }
        }
        final int[] result = new int[out.size()];
        for (int i = 0; i < result.length; i++) {
            result[i] = out.get(i);
        }
        return result;
    }

    private void ensureScratchAdv(int len) {
        if (scratchAdv.length < len) {
            scratchAdv = new float[len];
        }
    }

    /**
     * Measures exact HarfBuzz glyph advances for chars[runStart..runEnd) in shaping context
     * chars[ctxStart..ctxEnd) into scratchAdv[0..runLen-1]. Never calls measureText(singleChar).
     */
    private void measureRunAdvances(char[] chars, int runStart, int runEnd,
                                    int ctxStart, int ctxEnd, boolean isRtl,
                                    int[] graphemes, int gFrom, int gTo, TextPaint paint) {
        final int runLen = runEnd - runStart;
        if (runLen <= 0) {
            return;
        }
        ensureScratchAdv(runLen);
        if (Build.VERSION.SDK_INT >= 29) {
            paint.getTextRunAdvances(chars, runStart, runLen, ctxStart, ctxEnd - ctxStart, isRtl, scratchAdv, 0);
            return;
        }
        for (int i = 0; i < runLen; i++) {
            scratchAdv[i] = 0f;
        }
        float prevX = 0f;
        for (int g = gFrom; g < gTo; g++) {
            final int a = Math.max(runStart, graphemes[g]);
            final int b = Math.min(runEnd, graphemes[g + 1]);
            if (b <= a) {
                continue;
            }
            final float nextX = paint.getRunAdvance(chars, runStart, runEnd, ctxStart, ctxEnd, isRtl, b);
            scratchAdv[a - runStart] = Math.max(0f, nextX - prevX);
            prevX = nextX;
        }
    }

    /**
     * Groups contiguous graphemes resolving to the same Typeface (and script slot on non-complex LTR rows)
     * into sub-runs and measures HarfBuzz advances into scratchAdv[0..runLen-1], restoring paint's base Typeface.
     */
    private void measureRunAdvancesByFont(char[] chars, int runStart, int runEnd,
                                          int ctxStart, int ctxEnd, boolean isRtl,
                                          boolean splitByScript, boolean isBacking,
                                          int[] graphemes, byte[] gScript, int gFrom, int gTo,
                                          TextPaint paint, Typeface baseFace) {
        final int runLen = runEnd - runStart;
        if (runLen <= 0) {
            return;
        }
        final boolean hasPerScriptFaces = customFonts != null
                || (fontMorph != null && (fontMorph.hasCustomWeight(isBacking) || fontMorph.isVectorOrWeightBridgeActive(isBacking)));
        if ((!splitByScript && !hasPerScriptFaces) || gFrom >= gTo) {
            measureRunAdvances(chars, runStart, runEnd, ctxStart, ctxEnd, isRtl, graphemes, gFrom, gTo, paint);
            return;
        }
        ensureScratchAdv(runLen);
        for (int i = 0; i < runLen; i++) {
            scratchAdv[i] = 0f;
        }
        final Typeface savedFace = paint.getTypeface();
        try {
            int g = gFrom;
            while (g < gTo) {
                final byte runScript = gScript[g];
                final Typeface runFace = hasPerScriptFaces ? resolveLayoutFont(runScript, isBacking, baseFace) : baseFace;
                int gNext = g + 1;
                while (gNext < gTo) {
                    if (splitByScript && gScript[gNext] != runScript) {
                        break;
                    }
                    final Typeface nextFace = hasPerScriptFaces
                            ? resolveLayoutFont(gScript[gNext], isBacking, baseFace) : baseFace;
                    if (nextFace != runFace) {
                        break;
                    }
                    gNext++;
                }
                final int segStart = Math.max(runStart, graphemes[g]);
                final int segEnd = Math.min(runEnd, graphemes[gNext]);
                if (segEnd > segStart) {
                    if (paint.getTypeface() != runFace) {
                        paint.setTypeface(runFace);
                    }
                    final int segLen = segEnd - segStart;
                    final int segCtxStart = splitByScript
                            ? segStart
                            : ((g == gFrom && gNext == gTo) ? ctxStart : segStart);
                    final int segCtxEnd = splitByScript
                            ? segEnd
                            : ((g == gFrom && gNext == gTo) ? ctxEnd : segEnd);
                    if (Build.VERSION.SDK_INT >= 29) {
                        paint.getTextRunAdvances(chars, segStart, segLen,
                                segCtxStart, segCtxEnd - segCtxStart, isRtl,
                                scratchAdv, segStart - runStart);
                    } else {
                        float prevX = 0f;
                        for (int k = g; k < gNext; k++) {
                            final int a = Math.max(segStart, graphemes[k]);
                            final int b = Math.min(segEnd, graphemes[k + 1]);
                            if (b <= a) {
                                continue;
                            }
                            final float nextX = paint.getRunAdvance(
                                    chars, segStart, segEnd, segCtxStart, segCtxEnd, isRtl, b);
                            scratchAdv[a - runStart] = Math.max(0f, nextX - prevX);
                            prevX = nextX;
                        }
                    }
                }
                g = gNext;
            }
        } finally {
            if (paint.getTypeface() != savedFace) {
                paint.setTypeface(savedFace);
            }
        }
    }

    private static int findWordIndex(int charPos, int[] from, int[] to) {
        if (from == null || to == null) {
            return -1;
        }
        final int n = Math.min(from.length, to.length);
        for (int w = 0; w < n; w++) {
            if (charPos >= from[w] && charPos < to[w]) {
                return w;
            }
        }
        return -1;
    }

    private LyricsModel.VisualRow[] buildVisualRows(char[] chars, int[] from, int[] to,
                                                    double[] starts, double[] ends,
                                                    TextPaint paint, int inner, int align,
                                                    boolean complexOrRtl, boolean isBacking) {
        final int len = chars.length;
        if (len == 0) {
            return new LyricsModel.VisualRow[0];
        }
        final String text = new String(chars);
        final int[] graphemes = boundaries(text, true);
        final int gCount = Math.max(0, graphemes.length - 1);
        if (gCount == 0) {
            return new LyricsModel.VisualRow[0];
        }
        final int[] lineBreaks = boundaries(text, false);

        // Mark line-break opportunities at grapheme indices
        final boolean[] canBreak = new boolean[gCount + 1];
        canBreak[0] = true;
        canBreak[gCount] = true;
        int lbIdx = 0;
        for (int g = 0; g <= gCount; g++) {
            final int pos = graphemes[g];
            while (lbIdx < lineBreaks.length && lineBreaks[lbIdx] < pos) {
                lbIdx++;
            }
            if (lbIdx < lineBreaks.length && lineBreaks[lbIdx] == pos) {
                canBreak[g] = true;
            }
        }
        final int[] gWord = new int[gCount];
        final byte[] gScript = new byte[gCount];
        byte prevSlot = (byte) LyricsMath.SCRIPT_DEFAULT;
        for (int g = 0; g < gCount; g++) {
            final int a = graphemes[g];
            gWord[g] = findWordIndex(a, from, to);
            final int cp = Character.codePointAt(chars, a);
            if (Character.isWhitespace(cp) || Character.isSpaceChar(cp)) {
                gScript[g] = prevSlot;
            } else {
                final byte slot = (byte) LyricsMath.classifyScript(cp);
                gScript[g] = slot;
                prevSlot = slot;
            }
        }

        // Disable optional Latin ligatures on non-complex timed text so per-glyph animation never splits fi/fl/ffi
        final String prevFeatures = paint.getFontFeatureSettings();
        final Typeface baseFace = paint.getTypeface();
        paint.setFontFeatureSettings(complexOrRtl ? null : NO_LIGATURES);
        try {
            // Initial HarfBuzz advance pass for greedy line-wrap estimation (measured by active weight/font)
            measureRunAdvancesByFont(chars, 0, len, 0, len, complexOrRtl, !complexOrRtl, isBacking,
                    graphemes, gScript, 0, gCount, paint, baseFace);
            final float[] estAdv = new float[gCount];
            for (int g = 0; g < gCount; g++) {
                float sum = 0f;
                for (int c = graphemes[g]; c < graphemes[g + 1]; c++) {
                    sum += scratchAdv[c];
                }
                estAdv[g] = sum;
            }
            if (!complexOrRtl && fontMorph != null && fontMorph.isVectorOrWeightBridgeActive(isBacking)) {
                for (int g = 0; g < gCount; g++) {
                    final int a = graphemes[g];
                    final int b = graphemes[g + 1];
                    if (b > a && !Character.isWhitespace(chars[a])
                            && fontMorph.hasVectorMorph(gScript[g], isBacking, baseFace)) {
                        final FontMorph.MorphGlyph mg = fontMorph.prepareGlyph(
                                chars, a, b - a, gScript[g], isBacking, paint, baseFace);
                        if (mg != null && mg.cellAdv > 0f) {
                            estAdv[g] = mg.cellAdv;
                        }
                    }
                }
            }

            // Greedy wrapping into VisualRow grapheme slices [sliceStart, sliceEnd),
            // reserving inactive extra letterSpacing margin for non-complex LTR rows so activeMix==0 never clips
            final float extraPx = complexOrRtl ? 0f : LyricsMath.INACTIVE_SPACING_RATIO * paint.getTextSize();
            final ArrayList<int[]> slices = new ArrayList<>();
            int rowStartG = 0;
            float lineW = 0f;
            int g = 0;
            while (g < gCount) {
                final float adv = estAdv[g];
                final float gapExtra = g > rowStartG ? extraPx : 0f;
                final boolean isSpace = Character.isWhitespace(chars[graphemes[g]]);
                if (g > rowStartG && !isSpace && lineW + gapExtra + adv > inner) {
                    int split = -1;
                    for (int k = g; k > rowStartG; k--) {
                        if (canBreak[k]) {
                            split = k;
                            break;
                        }
                    }
                    if (split <= rowStartG) {
                        split = g;
                    }
                    slices.add(new int[]{rowStartG, split});
                    rowStartG = split;
                    g = rowStartG;
                    lineW = 0f;
                    continue;
                }
                lineW += adv + gapExtra;
                g++;
            }
            if (rowStartG < gCount) {
                slices.add(new int[]{rowStartG, gCount});
            }

            final Paint.FontMetrics baseFm = paint.getFontMetrics();
            final boolean checkSlotMetrics = customFonts != null
                    || (fontMorph != null && (fontMorph.hasCustomWeight(isBacking) || fontMorph.isVectorOrWeightBridgeActive(isBacking)));
            final LyricsModel.VisualRow[] out = new LyricsModel.VisualRow[slices.size()];
            float cursorY = 0f;

            // Re-shape each VisualRow on its exact wrapped [r.charStart, r.charEnd) slice
            for (int ri = 0; ri < slices.size(); ri++) {
                final int gStart = slices.get(ri)[0];
                final int gEnd = slices.get(ri)[1];
                float rowAscent = baseFm.ascent;
                float rowDescent = baseFm.descent;
                if (checkSlotMetrics && gEnd > gStart) {
                    int seenMask = 0;
                    final Typeface saved = paint.getTypeface();
                    try {
                        for (int k = gStart; k < gEnd; k++) {
                            final int slot = gScript[k];
                            final int bit = 1 << slot;
                            if ((seenMask & bit) != 0) {
                                continue;
                            }
                            seenMask |= bit;
                            final Typeface tf = resolveLayoutFont(slot, isBacking, baseFace);
                            if (tf != saved) {
                                paint.setTypeface(tf);
                                paint.getFontMetrics(tmpFm);
                                if (tmpFm.ascent < rowAscent) rowAscent = tmpFm.ascent;
                                if (tmpFm.descent > rowDescent) rowDescent = tmpFm.descent;
                            }
                            if (fontMorph != null && fontMorph.hasVectorMorph(slot, isBacking, baseFace)) {
                                final Typeface inTf = fontMorph.resolveMorphInactiveFace(slot, isBacking, baseFace);
                                if (inTf != null && inTf != tf && inTf != saved) {
                                    paint.setTypeface(inTf);
                                    paint.getFontMetrics(tmpFm);
                                    if (tmpFm.ascent < rowAscent) rowAscent = tmpFm.ascent;
                                    if (tmpFm.descent > rowDescent) rowDescent = tmpFm.descent;
                                }
                            }
                        }
                    } finally {
                        paint.setTypeface(saved);
                    }
                }
                final float rowHeight = rowDescent - rowAscent;
                out[ri] = shapeVisualRow(chars, graphemes, gWord, gScript, gStart, gEnd,
                        starts, ends, paint, baseFace, inner, align, complexOrRtl, isBacking,
                        rowAscent, rowHeight, cursorY);
                cursorY += rowHeight;
            }

            // Compute wrapped multi-row word continuity (segOffset, totalWidth)
            if (from != null && starts != null && ends != null && from.length > 0) {
                final int wordCount = Math.min(from.length, Math.min(starts.length, ends.length));
                final float[] totals = new float[wordCount];
                for (LyricsModel.VisualRow vr : out) {
                    for (LyricsModel.WordNode w : vr.words) {
                        if (w.wordIdx >= 0 && w.wordIdx < wordCount) {
                            w.segOffset = totals[w.wordIdx];
                            totals[w.wordIdx] += w.width;
                        }
                    }
                }
                for (LyricsModel.VisualRow vr : out) {
                    for (LyricsModel.WordNode w : vr.words) {
                        if (w.wordIdx >= 0 && w.wordIdx < wordCount) {
                            w.totalWidth = totals[w.wordIdx];
                        } else {
                            w.segOffset = 0f;
                            w.totalWidth = w.width;
                        }
                    }
                }
            } else {
                for (LyricsModel.VisualRow vr : out) {
                    for (LyricsModel.WordNode w : vr.words) {
                        w.segOffset = 0f;
                        w.totalWidth = w.width;
                    }
                }
            }
            return out;
        } finally {
            paint.setFontFeatureSettings(prevFeatures);
        }
    }

    private LyricsModel.VisualRow shapeVisualRow(char[] chars, int[] graphemes, int[] gWord,
                                                 byte[] gScript, int gStart, int gEnd,
                                                 double[] starts, double[] ends,
                                                 TextPaint paint, Typeface baseFace,
                                                 int inner, int align,
                                                 boolean complexOrRtl, boolean isBacking,
                                                 float rowAscent, float lineHeight, float topY) {
        final LyricsModel.VisualRow row = new LyricsModel.VisualRow();
        row.charStart = graphemes[gStart];
        row.charEnd = graphemes[gEnd];
        row.height = lineHeight;
        row.topY = topY;
        row.bottomY = topY + lineHeight;
        row.baselineY = topY - rowAscent;
        row.glyphCount = gEnd - gStart;

        if (!complexOrRtl) {
            row.isRtl = false;
            measureRunAdvancesByFont(chars, row.charStart, row.charEnd,
                    row.charStart, row.charEnd, false, true, isBacking,
                    graphemes, gScript, gStart, gEnd, paint, baseFace);
            final boolean vecEnabled = fontMorph != null && fontMorph.isVectorOrWeightBridgeActive(isBacking);

            final ArrayList<LyricsModel.WordNode> wordNodes = new ArrayList<>();
            float cumX = 0f;
            float visibleWidth = 0f;
            int rowGlyphIdx = 0;
            byte prevRowSlot = gStart > 0 ? gScript[gStart - 1] : (byte) LyricsMath.SCRIPT_DEFAULT;
            int g = gStart;
            while (g < gEnd) {
                final int wi = gWord[g];
                int gNext = g + 1;
                while (gNext < gEnd && gWord[gNext] == wi) {
                    gNext++;
                }
                final LyricsModel.WordNode word = new LyricsModel.WordNode();
                word.wordIdx = wi;
                word.charStart = graphemes[g];
                word.charEnd = graphemes[gNext];
                word.rtl = false;
                word.timed = wi >= 0 && starts != null && ends != null && wi < starts.length && wi < ends.length;
                if (word.timed) {
                    word.startSec = starts[wi];
                    word.endSec = ends[wi];
                    word.isLong = word.endSec - word.startSec >= 0.60;
                }
                word.left = cumX;
                final int rawCount = gNext - g;
                final int[] cStarts = new int[rawCount];
                final int[] cCounts = new int[rawCount];
                final float[] cAdvs = new float[rawCount];
                final boolean[] cWs = new boolean[rawCount];
                for (int k = 0; k < rawCount; k++) {
                    final int a = graphemes[g + k];
                    final int b = graphemes[g + k + 1];
                    float adv = 0f;
                    for (int c = a; c < b; c++) {
                        adv += scratchAdv[c - row.charStart];
                    }
                    cStarts[k] = a;
                    cCounts[k] = b - a;
                    cAdvs[k] = adv;
                    cWs[k] = Character.isWhitespace(chars[a]);
                }
                final int mergedCount = LyricsMath.mergeZeroAdvanceClusters(
                        cStarts, cCounts, cAdvs, cWs, rawCount);
                word.glyphs = new LyricsModel.GlyphNode[mergedCount];
                byte wordSlot = prevRowSlot;
                boolean wordSlotSet = false;
                for (int k = 0; k < mergedCount; k++) {
                    final LyricsModel.GlyphNode gn = new LyricsModel.GlyphNode();
                    gn.charStart = cStarts[k];
                    gn.charCount = cCounts[k];
                    gn.rowGlyphIdx = rowGlyphIdx++;
                    gn.baseX = cumX;
                    final int cp = Character.codePointAt(chars, gn.charStart);
                    if (cWs[k] || Character.isSpaceChar(cp)) {
                        gn.scriptSlot = prevRowSlot;
                    } else {
                        gn.scriptSlot = (byte) LyricsMath.classifyScript(cp);
                        prevRowSlot = gn.scriptSlot;
                        if (!wordSlotSet) {
                            wordSlot = gn.scriptSlot;
                            wordSlotSet = true;
                        }
                    }
                    float cellAdv = cAdvs[k];
                    if (vecEnabled && !cWs[k] && fontMorph.hasVectorMorph(gn.scriptSlot, isBacking, baseFace)) {
                        final FontMorph.MorphGlyph mg = fontMorph.prepareGlyph(
                                chars, gn.charStart, gn.charCount, gn.scriptSlot, isBacking, paint, baseFace);
                        if (mg != null && mg.cellAdv > 0f) {
                            cellAdv = mg.cellAdv;
                            gn.inactiveShiftX = (cellAdv - mg.advA) * 0.5f;
                            gn.activeShiftX = (cellAdv - mg.advB) * 0.5f;
                        }
                    }
                    gn.advance = cellAdv;
                    cumX += cellAdv;
                    if (!cWs[k]) {
                        visibleWidth = cumX;
                    }
                    word.glyphs[k] = gn;
                }
                word.scriptSlot = wordSlot;
                word.width = cumX - word.left;
                wordNodes.add(word);
                g = gNext;
            }
            row.words = wordNodes.toArray(new LyricsModel.WordNode[0]);
            row.glyphCount = rowGlyphIdx;
            row.width = visibleWidth > 0f ? visibleWidth : cumX;
            row.rowLeft = align == LyricsMath.ALIGN_RIGHT
                    ? inner - row.width
                    : align == LyricsMath.ALIGN_CENTER ? (inner - row.width) * 0.5f : 0f;
            return row;
        }

        // Complex / Bidi / RTL path: reorder visual runs and shape each run with full VisualRow context
        final int rLen = row.charEnd - row.charStart;
        final Bidi bidi = new Bidi(new String(chars, row.charStart, rLen), Bidi.DIRECTION_DEFAULT_LEFT_TO_RIGHT);
        row.isRtl = !bidi.baseIsLeftToRight();
        final int runCount = Math.max(1, bidi.getRunCount());
        final int[][] runs = new int[runCount][3];
        final byte[] levels = new byte[runCount];
        for (int r = 0; r < runCount; r++) {
            final int rs = row.charStart + bidi.getRunStart(r);
            final int re = row.charStart + bidi.getRunLimit(r);
            final int level = bidi.getRunLevel(r);
            runs[r][0] = rs;
            runs[r][1] = re;
            runs[r][2] = (level & 1) != 0 ? 1 : 0;
            levels[r] = (byte) level;
        }
        if (runCount > 1) {
            Bidi.reorderVisually(levels, 0, runs, 0, runCount);
        }

        final ArrayList<LyricsModel.WordNode> wordNodes = new ArrayList<>();
        float visX = 0f;
        int rowGlyphIdx = 0;

        for (int r = 0; r < runCount; r++) {
            final int runStart = runs[r][0];
            final int runEnd = runs[r][1];
            final boolean runRtl = runs[r][2] != 0;
            if (runEnd <= runStart) {
                continue;
            }
            // Locate graphemes inside [runStart, runEnd)
            int rgStart = gStart;
            while (rgStart < gEnd && graphemes[rgStart + 1] <= runStart) {
                rgStart++;
            }
            int rgEnd = rgStart;
            while (rgEnd < gEnd && graphemes[rgEnd] < runEnd) {
                rgEnd++;
            }
            if (rgEnd <= rgStart) {
                continue;
            }

            measureRunAdvancesByFont(chars, runStart, runEnd,
                    row.charStart, row.charEnd, runRtl, false, isBacking,
                    graphemes, gScript, rgStart, rgEnd, paint, baseFace);

            // Collect logical word segments inside this visual run
            final boolean hasPerScriptFaces = customFonts != null
                    || (fontMorph != null && fontMorph.hasCustomWeight(isBacking));
            final ArrayList<LyricsModel.WordNode> runWords = new ArrayList<>();
            float logX = 0f;
            int g = rgStart;
            while (g < rgEnd) {
                final int wi = gWord[g];
                final Typeface wordFace = hasPerScriptFaces
                        ? resolveLayoutFont(gScript[g], isBacking, baseFace) : null;
                int gNext = g + 1;
                while (gNext < rgEnd && gWord[gNext] == wi
                        && (wordFace == null || resolveLayoutFont(gScript[gNext], isBacking, baseFace) == wordFace)) {
                    gNext++;
                }
                final LyricsModel.WordNode word = new LyricsModel.WordNode();
                word.wordIdx = wi;
                word.charStart = Math.max(runStart, graphemes[g]);
                word.charEnd = Math.min(runEnd, graphemes[gNext]);
                word.rtl = runRtl;
                word.timed = wi >= 0 && starts != null && ends != null && wi < starts.length && wi < ends.length;
                if (word.timed) {
                    word.startSec = starts[wi];
                    word.endSec = ends[wi];
                    word.isLong = word.endSec - word.startSec >= 0.60;
                }
                final float wLogStart = logX;
                word.glyphs = new LyricsModel.GlyphNode[gNext - g];
                byte wordSlot = gScript[g];
                boolean wordSlotSet = false;
                for (int k = g; k < gNext; k++) {
                    final int a = Math.max(runStart, graphemes[k]);
                    final int b = Math.min(runEnd, graphemes[k + 1]);
                    float adv = 0f;
                    for (int c = a; c < b; c++) {
                        adv += scratchAdv[c - runStart];
                    }
                    final LyricsModel.GlyphNode gn = new LyricsModel.GlyphNode();
                    gn.charStart = a;
                    gn.charCount = Math.max(0, b - a);
                    gn.scriptSlot = gScript[k];
                    gn.baseX = logX;
                    gn.advance = adv;
                    if (!wordSlotSet && a < b) {
                        final int cp = Character.codePointAt(chars, a);
                        if (!Character.isWhitespace(cp) && !Character.isSpaceChar(cp)) {
                            wordSlot = gScript[k];
                            wordSlotSet = true;
                        }
                    }
                    logX += adv;
                    word.glyphs[k - g] = gn;
                }
                word.scriptSlot = wordSlot;
                word.left = wLogStart;
                word.width = logX - wLogStart;
                runWords.add(word);
                g = gNext;
            }

            final float runWidth = logX;
            if (runRtl) {
                // Mirror logical offsets into visual left-to-right coordinates within [visX, visX + runWidth]
                for (int i = runWords.size() - 1; i >= 0; i--) {
                    final LyricsModel.WordNode w = runWords.get(i);
                    w.left = visX + (runWidth - (w.left + w.width));
                    for (int k = w.glyphs.length - 1; k >= 0; k--) {
                        final LyricsModel.GlyphNode gn = w.glyphs[k];
                        gn.baseX = visX + (runWidth - (gn.baseX + gn.advance));
                        gn.rowGlyphIdx = rowGlyphIdx++;
                    }
                    wordNodes.add(w);
                }
            } else {
                for (int i = 0; i < runWords.size(); i++) {
                    final LyricsModel.WordNode w = runWords.get(i);
                    w.left = visX + w.left;
                    for (int k = 0; k < w.glyphs.length; k++) {
                        final LyricsModel.GlyphNode gn = w.glyphs[k];
                        gn.baseX = visX + gn.baseX;
                        gn.rowGlyphIdx = rowGlyphIdx++;
                    }
                    wordNodes.add(w);
                }
            }
            visX += runWidth;
        }

        // Order WordNodes logically by charStart while preserving visual w.left / gn.baseX coordinates,
        // so timed state propagation (punctuation/spaces after RTL words) follows singing order.
        for (int i = 1; i < wordNodes.size(); i++) {
            final LyricsModel.WordNode key = wordNodes.get(i);
            int j = i - 1;
            while (j >= 0 && wordNodes.get(j).charStart > key.charStart) {
                wordNodes.set(j + 1, wordNodes.get(j));
                j--;
            }
            wordNodes.set(j + 1, key);
        }

        row.words = wordNodes.toArray(new LyricsModel.WordNode[0]);
        row.glyphCount = rowGlyphIdx;
        row.width = visX;
        row.rowLeft = align == LyricsMath.ALIGN_RIGHT
                ? inner - row.width
                : align == LyricsMath.ALIGN_CENTER ? (inner - row.width) * 0.5f : 0f;
        return row;
    }

    void layoutCredits(LyricsModel model, int inner, int baseAlign, int color, float density) {
        creditTop = Float.NaN;
        pastTop = Float.NaN;
        creditPaint.setTextSize(13f * density);
        creditPaint.setColor(color);
        final Layout.Alignment align = baseAlign == LyricsMath.ALIGN_CENTER
                ? Layout.Alignment.ALIGN_CENTER : Layout.Alignment.ALIGN_NORMAL;

        final CharSequence ownSrc = linked != null ? linked : plainCredit;
        creditLayout = buildCreditLayout(ownSrc, inner, align);

        ownEnd = -1;
        pastEnd = -1;
        boolean seenOwn = false;
        final ArrayList<LyricsModel.Row> rows = model.rows;
        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (row.divider && seenOwn) {
                ownEnd = i;
                break;
            }
            if (row.divider && i > 0) {
                pastEnd = i;
            }
            seenOwn |= !row.divider && !row.past && !row.blank;
        }
        pastLayout = pastEnd > 0 ? buildCreditLayout(pastLinked, inner, align) : null;
    }

    private StaticLayout buildCreditLayout(CharSequence text, int inner, Layout.Alignment align) {
        if (text == null || text.length() == 0) {
            return null;
        }
        return StaticLayout.Builder.obtain(text, 0, text.length(), creditPaint, Math.max(1, inner))
                .setAlignment(align)
                .build();
    }

    float creditY(LyricsModel model, StaticLayout layout, int end, float density) {
        final ArrayList<LyricsModel.Row> rows = model.rows;
        if (end > 0 && end < rows.size()) {
            final LyricsModel.Row above = rows.get(end - 1);
            final float from = above.y + above.effHeight * above.scale;
            final float gap = rows.get(end).y + DIVIDER_PAD_DP * density - from - layout.getHeight();
            return from + Math.max(0f, gap * 0.3f);
        }
        final LyricsModel.Row last = rows.get(rows.size() - 1);
        return last.y + last.effHeight * last.scale + 28f * density;
    }

    boolean handleCreditTap(Context context, float x, float y, float density) {
        return tryLinkTap(context, linked, creditLayout, creditTop, x, y, density)
                || tryLinkTap(context, pastLinked, pastLayout, pastTop, x, y, density);
    }

    private boolean tryLinkTap(Context context, CharSequence source, StaticLayout layout,
                               float top, float x, float y, float density) {
        if (!(source instanceof Spanned) || layout == null || Float.isNaN(top)) {
            return false;
        }
        final float slack = 10f * density;
        final float in = y - top;
        if (in < -slack || in > layout.getHeight() + slack) {
            return false;
        }
        final int line = layout.getLineForVertical(Math.round(
                LyricsConfig.clamp(in, 0f, Math.max(0f, layout.getHeight() - 1f))));
        final float at = x - lastPad;
        if (at < layout.getLineLeft(line) - slack || at > layout.getLineRight(line) + slack) {
            return false;
        }
        final int offset = layout.getOffsetForHorizontal(line, at);
        final URLSpan[] links = ((Spanned) source).getSpans(offset, offset, URLSpan.class);
        if (links.length == 0) {
            return false;
        }
        try {
            context.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(links[0].getURL()))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (Exception e) {
            Log.d("LyricFyPane", "credit link: " + e);
        }
        return true;
    }
}
