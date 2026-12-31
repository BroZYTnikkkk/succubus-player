// LyricFy for Succubus Player. Zero-allocation-per-row StaticLayout & WordBox pre-computation.
package lyricfy;

import android.content.Context;
import android.content.Intent;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.net.Uri;
import android.text.Html;
import android.text.Layout;
import android.text.Spanned;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.text.style.URLSpan;
import android.util.Log;

import com.exteragram.messenger.player.lyrics.Lyrics;

import java.util.ArrayList;

/**
 * Owns pre-allocated reusable TextPaints and builds StaticLayouts, pre-computed WordBoxes,
 * row coordinates, and clickable credit layouts once per load / width / config change.
 */
final class LyricsLayout {

    static final float PLAIN_RATIO = 18f / 22f;
    static final float DIVIDER_RULE_DP = 40f;
    static final float DIVIDER_PAD_DP = 18f;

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
                int color, int baseAlign, float density) {
        laidWidth = width;
        lastPad = pad;
        final int inner = Math.max(1, width - pad * 2);

        if (normalFaceFor != face) {
            normalFaceFor = face;
            normalFace = Typeface.create(face, Typeface.NORMAL);
        }

        mainPaint.setTypeface(face);
        mainPaint.setTextSize(size);
        mainPaint.setColor(color);

        dividerPaint.set(mainPaint);
        dividerPaint.setTypeface(normalFace);
        dividerPaint.setTextSize(size * 0.5f);

        plainPaint.set(mainPaint);
        plainPaint.setTextSize(size * PLAIN_RATIO);

        backingPaint.set(mainPaint);
        backingPaint.setTextSize(size * LyricsConfig.backingScale());

        subPaint.set(mainPaint);
        subPaint.setTypeface(normalFace);
        subPaint.setTextSize(size * 0.62f);

        creditPaint.setTypeface(normalFace);
        creditPaint.setTextSize(13f * density);
        creditPaint.setColor(color);

        final ArrayList<LyricsModel.Row> rows = model.rows;
        final boolean synced = model.synced;
        final boolean duetSetting = LyricsConfig.duet();
        final float gapPx = LyricsConfig.gapDp() * density;

        int firstCount = 0;
        boolean duet = false;
        float cursorY = 0f;

        for (int at = 0; at < rows.size(); at++) {
            final LyricsModel.Row row = rows.get(at);
            if (at == 0 || row.divider) {
                firstCount = 0;
                int secondCount = 0;
                for (int i = row.divider ? at + 1 : at; i < rows.size() && !rows.get(i).divider; i++) {
                    final LyricsModel.Row one = rows.get(i);
                    if (one.blank || one.group || one.voice >= 2) {
                        continue;
                    }
                    if (one.voice == Lyrics.VOICE_SECOND) {
                        secondCount++;
                    } else {
                        firstCount++;
                    }
                }
                duet = duetSetting && firstCount >= 2 && secondCount >= 2;
            }

            int rowAlign = baseAlign;
            if (synced && duetSetting) {
                if (row.group || row.voice >= 2) {
                    if (duet || firstCount >= 2) {
                        rowAlign = 1;
                    }
                } else if (duet) {
                    rowAlign = row.voice == Lyrics.VOICE_SECOND ? 2 : 0;
                }
            }
            if (!synced) {
                rowAlign = baseAlign;
            }
            final int effectiveAlign = row.divider ? 1 : rowAlign;

            row.x = pad;
            row.pivot = effectiveAlign == 1 ? inner * 0.5f : (effectiveAlign == 2 ? inner : 0f);

            if (row.kept && row.laidSize == size && row.align == effectiveAlign
                    && (row.blank || row.layout != null)) {
                row.kept = false;
                if (row.wordStart != null && row.wordBoxes == null && row.layout != null) {
                    row.wordBoxes = computeWordBoxes(row.layout, row.wordFrom, row.wordTo);
                }
                if (row.bgStart != null && row.bgBoxes == null && row.backingLayout != null) {
                    row.bgBoxes = computeWordBoxes(row.backingLayout, row.bgFrom, row.bgTo);
                }
            } else {
                row.kept = false;
                row.laidSize = size;
                row.align = effectiveAlign;
                final Layout.Alignment alignment = effectiveAlign == 1
                        ? Layout.Alignment.ALIGN_CENTER
                        : (effectiveAlign == 2 ? Layout.Alignment.ALIGN_OPPOSITE : Layout.Alignment.ALIGN_NORMAL);

                row.backingLayout = null;
                row.subLayout = null;
                row.wordBoxes = null;
                row.bgBoxes = null;

                if (row.divider) {
                    final int room = Math.max(1, inner - Math.round(2f * DIVIDER_RULE_DP * density));
                    final int wanted = (int) Math.ceil(Layout.getDesiredWidth(row.text, dividerPaint));
                    row.layout = StaticLayout.Builder.obtain(row.text, 0, row.text.length(), dividerPaint,
                                    Math.max(1, Math.min(wanted, room)))
                            .setAlignment(Layout.Alignment.ALIGN_CENTER)
                            .setIncludePad(false)
                            .setMaxLines(1)
                            .setEllipsize(TextUtils.TruncateAt.END)
                            .build();
                    row.height = row.layout.getHeight() + 2f * DIVIDER_PAD_DP * density;
                } else if (row.blank) {
                    row.layout = null;
                    row.height = 24f * density;
                } else if (row.plain) {
                    final String shown = row.displayText != null ? row.displayText : row.text;
                    row.layout = StaticLayout.Builder.obtain(shown, 0, shown.length(), plainPaint, inner)
                            .setAlignment(alignment)
                            .setIncludePad(false)
                            .build();
                    row.height = row.layout.getHeight();
                } else {
                    final String shown = row.displayText != null ? row.displayText : row.text;
                    row.layout = StaticLayout.Builder.obtain(shown, 0, shown.length(), mainPaint, inner)
                            .setAlignment(alignment)
                            .setIncludePad(false)
                            .build();
                    row.height = row.layout.getHeight();
                    if (row.wordStart != null) {
                        row.wordBoxes = computeWordBoxes(row.layout, row.wordFrom, row.wordTo);
                    }
                }

                if (row.backing != null) {
                    final String shownBg = row.backingDisplay != null ? row.backingDisplay : row.backing;
                    row.backingLayout = StaticLayout.Builder.obtain(shownBg, 0, shownBg.length(), backingPaint, inner)
                            .setAlignment(alignment)
                            .setIncludePad(false)
                            .build();
                    row.height += row.backingLayout.getHeight() + 2f * density;
                    if (row.bgStart != null) {
                        row.bgBoxes = computeWordBoxes(row.backingLayout, row.bgFrom, row.bgTo);
                    }
                }

                if (row.sub != null && !row.sub.isEmpty()) {
                    row.subLayout = StaticLayout.Builder.obtain(row.sub, 0, row.sub.length(), subPaint, inner)
                            .setAlignment(alignment)
                            .setIncludePad(false)
                            .build();
                    row.height += row.subLayout.getHeight() + 3f * density;
                }

                row.recorded = false;
                row.blurStep = -1;
            }

            row.laidY = cursorY;
            if (!row.springsInit) {
                row.y = cursorY;
                row.targetY = cursorY;
                row.prevTargetY = cursorY;
            }
            cursorY += row.height + gapPx;
        }
        totalHeight = Math.max(0f, cursorY - (rows.isEmpty() ? 0f : gapPx));
        layoutCredits(model, inner, baseAlign, color, density);
    }

    /**
     * Pre-computes visual bounding boxes for every word (and every wrapped line segment of a multi-line word)
     * so LyricsRenderer NEVER calls Layout.getPrimaryHorizontal() in onDraw().
     */
    static LyricsModel.WordBox[] computeWordBoxes(StaticLayout layout, int[] fromArr, int[] toArr) {
        if (layout == null || fromArr == null || toArr == null || fromArr.length == 0) {
            return null;
        }
        final int textLen = layout.getText().length();
        final int count = Math.min(fromArr.length, toArr.length);
        final ArrayList<LyricsModel.WordBox> boxes = new ArrayList<>(count + 4);

        for (int w = 0; w < count; w++) {
            final int a = Math.max(0, Math.min(textLen, fromArr[w]));
            final int b = Math.max(a, Math.min(textLen, toArr[w]));
            if (b <= a) {
                continue;
            }
            final int startLine = layout.getLineForOffset(a);
            final int endLine = layout.getLineForOffset(Math.max(a, b - 1));
            if (startLine == endLine) {
                final float[] lr = measureSegment(layout, startLine, a, b);
                final float width = Math.max(1f, lr[1] - lr[0]);
                final boolean rtl = layout.isRtlCharAt(a);
                boxes.add(new LyricsModel.WordBox(
                        w, a, b, startLine,
                        lr[0], lr[1],
                        layout.getLineTop(startLine), layout.getLineBottom(startLine),
                        rtl, 0f, width));
            } else {
                // Multi-line wrapped word: measure each line segment and sum total width
                final int segCount = endLine - startLine + 1;
                final int[] segFrom = new int[segCount];
                final int[] segTo = new int[segCount];
                final float[] segLeft = new float[segCount];
                final float[] segRight = new float[segCount];
                final boolean[] segRtl = new boolean[segCount];
                float totalW = 0f;
                for (int s = 0; s < segCount; s++) {
                    final int line = startLine + s;
                    final int sf = s == 0 ? a : layout.getLineStart(line);
                    final int st = s == segCount - 1 ? b : Math.min(b, layout.getLineVisibleEnd(line));
                    segFrom[s] = sf;
                    segTo[s] = Math.max(sf, st);
                    final float[] lr = measureSegment(layout, line, segFrom[s], segTo[s]);
                    segLeft[s] = lr[0];
                    segRight[s] = lr[1];
                    segRtl[s] = sf < textLen && layout.isRtlCharAt(sf);
                    totalW += Math.max(0f, lr[1] - lr[0]);
                }
                if (totalW < 1f) {
                    totalW = 1f;
                }
                float acc = 0f;
                for (int s = 0; s < segCount; s++) {
                    final int line = startLine + s;
                    final float segW = Math.max(0f, segRight[s] - segLeft[s]);
                    if (segW > 0f || segCount == 1) {
                        boxes.add(new LyricsModel.WordBox(
                                w, segFrom[s], segTo[s], line,
                                segLeft[s], segRight[s],
                                layout.getLineTop(line), layout.getLineBottom(line),
                                segRtl[s], acc, totalW));
                    }
                    acc += segW;
                }
            }
        }
        return boxes.isEmpty() ? null : boxes.toArray(new LyricsModel.WordBox[0]);
    }

    private static float[] measureSegment(StaticLayout layout, int line, int segFrom, int segTo) {
        final int lineVisEnd = layout.getLineVisibleEnd(line);
        final int lineEnd = layout.getLineEnd(line);
        final boolean rtl = segFrom < layout.getText().length() && layout.isRtlCharAt(segFrom);
        final float x1 = layout.getPrimaryHorizontal(segFrom);
        final float x2;
        if (segTo >= lineVisEnd || segTo >= lineEnd) {
            x2 = rtl ? layout.getLineLeft(line) : layout.getLineRight(line);
        } else {
            x2 = layout.getPrimaryHorizontal(segTo);
        }
        float left = Math.min(x1, x2);
        float right = Math.max(x1, x2);
        final float lineL = layout.getLineLeft(line);
        final float lineR = layout.getLineRight(line);
        if (left < lineL) {
            left = lineL;
        }
        if (right > lineR) {
            right = lineR;
        }
        if (right < left) {
            right = left;
        }
        return new float[]{left, right};
    }

    void layoutCredits(LyricsModel model, int inner, int baseAlign, int color, float density) {
        creditTop = Float.NaN;
        pastTop = Float.NaN;
        creditPaint.setTextSize(13f * density);
        creditPaint.setColor(color);
        final Layout.Alignment align = baseAlign == 1 ? Layout.Alignment.ALIGN_CENTER : Layout.Alignment.ALIGN_NORMAL;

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
            final float from = above.y + above.height * above.scale;
            final float gap = rows.get(end).y + DIVIDER_PAD_DP * density - from - layout.getHeight();
            return from + Math.max(0f, gap * 0.3f);
        }
        final LyricsModel.Row last = rows.get(rows.size() - 1);
        return last.y + last.height * last.scale + 28f * density;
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
        final int line = layout.getLineForVertical(Math.round(LyricsConfig.clamp(in, 0f, Math.max(0f, layout.getHeight() - 1f))));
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
