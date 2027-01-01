// LyricFy for Succubus Player. Lyric data model, endless-text reconciliation, Predict, and O(log N) lookup.
package lyricfy;

import android.os.SystemClock;
import android.text.StaticLayout;

import com.exteragram.messenger.player.lyrics.Lyrics;

import org.json.JSONArray;
import org.json.JSONException;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Locale;
import java.util.Objects;
import java.util.WeakHashMap;

/**
 * Pure lyric data model holding rows, VisualRow/WordNode/GlyphNode trees, spring states,
 * endless-text reconciliation, AyuGram 13.1 / exteraGram 13.2 extras, Predict integration,
 * and O(log N) active-line search.
 */
final class LyricsModel {

    // Endless-text invisible markers (Succubus Player lyrics_next.py contract)
    static final String DIVIDER = "\u2063";
    static final String PLAIN = "\u2064";
    static final String PAST = "\u2062";
    static final double MUSIC_GAP = 5.0;

    static final boolean RICH = hasField(Lyrics.Line.class, "voice");
    static final boolean HAS_GET_END = hasMethod(Lyrics.Line.class, "getEnd");

    // AyuGram 13.1 words/voices/backing and exteraGram 13.2 3rd-voice/ensemble metadata
    private static final WeakHashMap<Object, String> EXTRAS = new WeakHashMap<>();

    static final class GlyphNode {
        int charStart;
        int charCount;
        int rowGlyphIdx;
        byte scriptSlot;
        float baseX;
        float advance;
        float inactiveShiftX;
        float activeShiftX;
        float liftPx;
        float scale = 1f;
    }

    static final class WordNode {
        int charStart;
        int charEnd;
        int wordIdx;
        byte scriptSlot;
        double startSec;
        double endSec;
        boolean timed;
        boolean isLong;
        boolean rtl;
        float left;
        float width;
        float segOffset;
        float totalWidth;
        GlyphNode[] glyphs;
    }

    static final class VisualRow {
        int charStart;
        int charEnd;
        int glyphCount;
        float baselineY;
        float topY;
        float bottomY;
        float rowLeft;
        float width;
        float height;
        boolean isRtl;
        WordNode[] words;
    }

    /** One lyric line (or synthetic pause / standalone backing / endless divider). */
    static final class Row {
        String text;
        String displayText;
        boolean blank;
        boolean synthetic;
        boolean divider;
        boolean plain;
        boolean past;
        boolean group;
        boolean predicted;
        int voice;

        double start;
        double end;
        double ownEnd;
        double vocalEnd;

        double[] wordStart;
        double[] wordEnd;
        int[] wordFrom;
        int[] wordTo;

        String backing;
        String backingDisplay;
        double[] bgStart;
        double[] bgEnd;
        int[] bgFrom;
        int[] bgTo;
        double bgStartSec;
        double bgEndSec;

        String sub;

        boolean kept;
        long came;

        // Visual tree (Stage 1+)
        char[] chars;
        char[] bgChars;
        VisualRow[] visualRows;
        VisualRow[] bgVisualRows;
        boolean isComplexOrRtl;
        boolean bgComplexOrRtl;
        boolean collapsible;
        boolean isPause;
        boolean isBg;

        // StaticLayout ONLY for plain/divider/credit and translation/romanization subtext
        StaticLayout plainLayout;
        StaticLayout subLayout;

        // Layout metrics
        float laidY;
        float laidSize;
        float x;
        int align;
        float pivotX;
        float pivotY;
        float mainHeight;
        float bgFullHeight;
        float subHeight;
        float fullHeight;
        float effHeight;

        // Discrete blur RenderNode pool slot (API 31+)
        float blurLevel = -1f;
        int blurNodeSlot = -1;
        boolean recorded;
        int blurStep = -1;
        float recordedBgFactor = -1f;

        // Fluid spring motion
        final Spring heightSpring = new Spring(180f, 27f);
        final Spring bgHeightSpring = new Spring(180f, 27f);
        final Spring activeMixSpring = Spring.forAlpha();
        final Spring springY = Spring.forScroll();
        final Spring springScale = Spring.forScale();
        final Spring springAlpha = Spring.forAlpha();
        float targetY;
        long cascadeDelayMs;
        long cascadeStartMs;
        float prevTargetY;
        boolean springsInit;
        long lastVisitedFrame;

        // Frame state for hit-testing, dividerGone, and scrub pill
        float y;
        float scale = 1f;
        float alpha = 1f;
        float activeMix;
    }

    final ArrayList<Row> rows = new ArrayList<>();
    float totalHeight;
    float[] scratchY = new float[0];
    float[] scratchMain = new float[0];
    float[] scratchBg = new float[0];
    float[] scratchSub = new float[0];
    float[] scratchFull = new float[0];
    float[] scratchHeightFactor = new float[0];
    float[] scratchBgFactor = new float[0];
    float[] scratchEffHeight = new float[0];
    final float[] scratchTotal = new float[1];
    boolean[] scratchCollapsible = new boolean[0];
    double[] scratchStart = new double[0];
    double[] scratchVocalEnd = new double[0];
    double[] scratchEnd = new double[0];
    boolean[] scratchDivider = new boolean[0];
    boolean[] scratchPast = new boolean[0];
    boolean[] scratchPlain = new boolean[0];
    boolean[] scratchNoWords = new boolean[0];
    boolean[] scratchBlank = new boolean[0];
    boolean[] scratchIsBg = new boolean[0];
    final int[] scratchRange = new int[2];
    final int[] scratchSongRange = new int[2];

    void ensureScratch(int count) {
        if (scratchY.length >= count) {
            return;
        }
        scratchY = new float[count];
        scratchMain = new float[count];
        scratchBg = new float[count];
        scratchSub = new float[count];
        scratchFull = new float[count];
        scratchHeightFactor = new float[count];
        scratchBgFactor = new float[count];
        scratchEffHeight = new float[count];
        scratchCollapsible = new boolean[count];
        scratchStart = new double[count];
        scratchVocalEnd = new double[count];
        scratchEnd = new double[count];
        scratchDivider = new boolean[count];
        scratchPast = new boolean[count];
        scratchPlain = new boolean[count];
        scratchNoWords = new boolean[count];
        scratchBlank = new boolean[count];
        scratchIsBg = new boolean[count];
    }

    boolean synced;
    Lyrics lyrics;

    static void putExtras(Object lyrics, String json) {
        if (lyrics == null) {
            return;
        }
        synchronized (EXTRAS) {
            if (json == null) {
                EXTRAS.remove(lyrics);
            } else {
                EXTRAS.put(lyrics, json);
            }
        }
    }

    static String getExtras(Object lyrics) {
        if (lyrics == null) {
            return null;
        }
        synchronized (EXTRAS) {
            return EXTRAS.get(lyrics);
        }
    }

    /** [[start ms, text]...] of client lines as JSON. */
    static String textsJson(Object lyricsObj) {
        final JSONArray all = new JSONArray();
        final Lyrics lyr = (Lyrics) lyricsObj;
        if (lyr != null && lyr.lines != null) {
            for (Lyrics.Line line : lyr.lines) {
                all.put(new JSONArray().put(line.time).put(line.text == null ? "" : line.text));
            }
        }
        return all.toString();
    }

    static String shownText(String text) {
        if (text == null) {
            return "";
        }
        if (text.startsWith(PAST + PLAIN)) {
            return PAST + text.substring(PAST.length() + PLAIN.length());
        }
        if (text.startsWith(PLAIN)) {
            return text.substring(PLAIN.length());
        }
        return text.startsWith(DIVIDER) ? text.substring(DIVIDER.length()).replace("\u2500", "").trim() : text;
    }

    static String unpast(String text) {
        return text != null && text.startsWith(PAST) ? text.substring(PAST.length()) : (text == null ? "" : text);
    }

    /** 1:1 char-preserving case transform so wordFrom/wordTo indices never shift. */
    static String applyCase(String text, boolean isBacking) {
        if (text == null || text.isEmpty()) {
            return text;
        }
        final boolean allCaps = LyricsConfig.allCaps() && !(isBacking && LyricsConfig.allCapsNoBg());
        final boolean capFirst = LyricsConfig.capFirst();
        if (!allCaps && !capFirst) {
            return text;
        }
        final int len = text.length();
        char[] buf = null;
        if (allCaps) {
            for (int i = 0; i < len; i++) {
                final char ch = text.charAt(i);
                final char up = Character.toUpperCase(ch);
                if (up != ch) {
                    if (buf == null) {
                        buf = text.toCharArray();
                    }
                    buf[i] = up;
                }
            }
            return buf != null ? new String(buf) : text;
        }
        for (int i = 0; i < len; i++) {
            final char ch = text.charAt(i);
            if (Character.isLetter(ch)) {
                final char up = Character.toUpperCase(ch);
                if (up != ch) {
                    buf = text.toCharArray();
                    buf[i] = up;
                    return new String(buf);
                }
                break;
            }
        }
        return text;
    }

    static boolean isSeekable(Row r) {
        return r != null && !r.blank && !r.divider && !r.plain && !r.past;
    }

    void clear() {
        discardAll();
        rows.clear();
        lyrics = null;
        synced = false;
    }

    void discardAll() {
        for (int i = 0; i < rows.size(); i++) {
            discard(rows.get(i));
        }
    }

    static void discard(Row row) {
        row.blurNodeSlot = -1;
        row.recorded = false;
        row.blurStep = -1;
        row.recordedBgFactor = -1f;
    }

    void markUnrecorded() {
        for (int i = 0; i < rows.size(); i++) {
            rows.get(i).recorded = false;
        }
    }

    void resetBlurSteps() {
        for (int i = 0; i < rows.size(); i++) {
            rows.get(i).blurStep = -1;
        }
    }

    int countRawBefore(int rowIndex) {
        int raw = 0;
        final int limit = Math.min(rowIndex, rows.size());
        for (int i = 0; i < limit; i++) {
            if (!rows.get(i).synthetic) {
                raw++;
            }
        }
        return raw;
    }

    int rowIndexForRaw(int rawIndex, boolean preferSynthBefore) {
        if (rawIndex < 0) {
            return -1;
        }
        int seen = 0;
        for (int i = 0; i < rows.size(); i++) {
            if (rows.get(i).synthetic) {
                continue;
            }
            if (seen == rawIndex) {
                return preferSynthBefore && i > 0 && rows.get(i - 1).synthetic ? i - 1 : i;
            }
            seen++;
        }
        return -1;
    }

    boolean sameLines(ArrayList<Lyrics.Line> lines, int lit) {
        if (rows.isEmpty() || lines == null) {
            return false;
        }
        int same = 0;
        int rawLit = -1;
        int totalRaw = 0;
        boolean matched = true;
        for (int r = 0; r < rows.size(); r++) {
            if (r == lit) {
                rawLit = totalRaw;
            }
            final Row row = rows.get(r);
            if (row.synthetic) {
                continue;
            }
            totalRaw++;
            if (matched) {
                if (same < lines.size() && unpast(shownText(lines.get(same).text)).equals(unpast(row.text))) {
                    same++;
                } else {
                    matched = false;
                }
            }
        }
        return totalRaw > 0 && (same == totalRaw || (rawLit >= 0 && same > rawLit + 1));
    }

    int droppedAbove(ArrayList<Lyrics.Line> lines, int lit) {
        if (lines == null || lines.isEmpty() || rows.size() < 2) {
            return 0;
        }
        final int[] rawIdx = new int[rows.size()];
        int rawCount = 0;
        int rawLit = -1;
        for (int i = 0; i < rows.size(); i++) {
            if (i == lit) {
                rawLit = rawCount;
            }
            if (!rows.get(i).synthetic) {
                rawIdx[rawCount++] = i;
            }
        }
        if (rawCount < 2) {
            return 0;
        }
        final int window = Math.min(4, lines.size());
        for (int rk = 1; rk + window <= rawCount; rk++) {
            final int need = Math.min(Math.min(rawCount - rk, lines.size()), Math.max(window, rawLit - rk + 2));
            boolean match = true;
            boolean hasWords = false;
            for (int m = 0; m < need && match; m++) {
                final String text = unpast(shownText(lines.get(m).text));
                match = text.equals(unpast(rows.get(rawIdx[rk + m]).text));
                hasWords |= !text.trim().isEmpty();
            }
            if (match && hasWords) {
                return rawIdx[rk];
            }
        }
        return 0;
    }

    /** Rebuilds the row list from Lyrics, preserving carried rows when endless text advances. */
    void build(Lyrics lyrics, ArrayList<Row> carryFrom, int carryShift, boolean carryLook) {
        if (carryFrom == null) {
            discardAll();
        }
        rows.clear();
        this.lyrics = lyrics;
        if (lyrics == null || lyrics.lines == null) {
            synced = false;
            return;
        }
        synced = lyrics.synced;
        final ArrayList<Lyrics.Line> lines = lyrics.lines;
        for (int i = 0; i < lines.size(); i++) {
            final Lyrics.Line line = lines.get(i);
            final Row row = new Row();
            row.text = shownText(line.text);
            row.divider = line.text != null && line.text.startsWith(DIVIDER);
            row.past = line.text != null && line.text.startsWith(PAST);
            row.plain = line.text != null && line.text.startsWith(row.past ? PAST + PLAIN : PLAIN);
            row.blank = !row.divider && row.text.trim().isEmpty();
            row.start = line.time / 1000.0;
            if (RICH) {
                applyRich(row, line);
            }
            rows.add(row);
        }
        applyExtras();
        if (!RICH && carryFrom != null) {
            carryWords(carryFrom, carryShift);
        }
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (!row.divider && !row.plain && !row.synthetic
                    && row.backing != null && !row.backing.trim().isEmpty()
                    && (row.text == null || row.text.trim().isEmpty())) {
                row.isBg = true;
                row.blank = false;
            }
        }
        computeRowEnds();
        if (synced && LyricsConfig.autoPause()) {
            insertAutoPauses();
        }
        if (synced) {
            runPredict();
        }
        computeVocalEnds();
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            row.displayText = row.divider || row.blank ? row.text : applyCase(row.text, false);
            row.backingDisplay = row.backing != null ? applyCase(row.backing, true) : null;
        }
        if (carryFrom != null) {
            keepLaid(carryFrom, carryShift, carryLook);
        }
    }

    private void computeRowEnds() {
        final int n = rows.size();
        for (int i = 0; i < n; i++) {
            final Row row = rows.get(i);
            double next = Double.NaN;
            for (int j = i + 1; j < n; j++) {
                if (rows.get(j).start > row.start + 1e-6) {
                    next = rows.get(j).start;
                    break;
                }
                if (rows.get(j).divider) {
                    break;
                }
            }
            double end = !Double.isNaN(next) ? next : row.start + 5.0;
            if (row.ownEnd > end) {
                end = row.ownEnd;
            }
            if (row.wordEnd != null) {
                for (double e : row.wordEnd) {
                    if (e > end) {
                        end = e;
                    }
                }
            }
            if (row.bgEnd != null) {
                for (double e : row.bgEnd) {
                    if (e > end) {
                        end = e;
                    }
                }
            }
            row.end = end;
        }
    }

    private void computeVocalEnds() {
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            double vocal = row.start;
            boolean hasTimed = false;
            if (row.wordEnd != null) {
                hasTimed = true;
                for (double e : row.wordEnd) {
                    if (e > vocal) {
                        vocal = e;
                    }
                }
            }
            double bgMin = Double.POSITIVE_INFINITY;
            double bgMax = -1.0;
            if (row.bgStart != null && row.bgEnd != null && row.bgStart.length > 0) {
                hasTimed = true;
                final int bn = Math.min(row.bgStart.length, row.bgEnd.length);
                for (int k = 0; k < bn; k++) {
                    if (row.bgStart[k] < bgMin) {
                        bgMin = row.bgStart[k];
                    }
                    if (row.bgEnd[k] > bgMax) {
                        bgMax = row.bgEnd[k];
                    }
                    if (row.bgEnd[k] > vocal) {
                        vocal = row.bgEnd[k];
                    }
                }
            }
            row.bgStartSec = bgMin < Double.POSITIVE_INFINITY ? bgMin : row.start;
            row.bgEndSec = bgMax > 0.0 ? bgMax : row.end;
            if (row.ownEnd > vocal) {
                vocal = row.ownEnd;
                hasTimed = true;
            }
            row.vocalEnd = hasTimed && vocal > row.start ? vocal : row.end;
            if (row.vocalEnd > row.end) {
                row.end = row.vocalEnd;
            }
        }
    }

    private void applyExtras() {
        final String json = getExtras(lyrics);
        if (json == null) {
            return;
        }
        try {
            final JSONArray all = new JSONArray(json);
            if (all.length() != rows.size()) {
                return;
            }
            for (int i = 0; i < rows.size(); i++) {
                final JSONArray entry = all.optJSONArray(i);
                if (entry == null) {
                    continue;
                }
                final Row row = rows.get(i);
                final int voice = entry.optInt(0, 0);
                final boolean group = entry.length() > 5 && entry.optInt(5, 0) != 0;
                if (RICH) {
                    if (voice >= 2) {
                        row.voice = voice;
                    }
                    if (group) {
                        row.group = true;
                    }
                    if (row.ownEnd <= row.start && entry.length() > 4 && !entry.isNull(4)) {
                        final double endSec = entry.optDouble(4, 0) / 1000.0;
                        if (endSec > row.start) {
                            row.ownEnd = endSec;
                        }
                    }
                    continue;
                }
                row.voice = voice;
                row.group = group;
                final JSONArray words = entry.optJSONArray(1);
                if (words != null && words.length() > 0) {
                    final int n = words.length();
                    row.wordStart = new double[n];
                    row.wordEnd = new double[n];
                    row.wordFrom = new int[n];
                    row.wordTo = new int[n];
                    fillWords(words, row.text.length(), row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
                }
                final String backing = entry.isNull(2) ? null : entry.optString(2, null);
                if (backing != null && !backing.trim().isEmpty()) {
                    row.backing = backing;
                    final JSONArray bw = entry.optJSONArray(3);
                    if (bw != null && bw.length() > 0) {
                        final int n = bw.length();
                        row.bgStart = new double[n];
                        row.bgEnd = new double[n];
                        row.bgFrom = new int[n];
                        row.bgTo = new int[n];
                        fillWords(bw, backing.length(), row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
                    }
                }
                if (entry.length() > 4 && !entry.isNull(4)) {
                    final double endSec = entry.optDouble(4, 0) / 1000.0;
                    if (endSec > row.start) {
                        row.ownEnd = endSec;
                    }
                }
            }
        } catch (Throwable ignored) {
            // Keep client lines intact on malformed JSON
        }
    }

    private void carryWords(ArrayList<Row> old, int shift) {
        int oldIdx = shift;
        for (int i = 0; i < rows.size(); i++) {
            while (oldIdx < old.size() && old.get(oldIdx).synthetic) {
                oldIdx++;
            }
            if (oldIdx >= old.size()) {
                break;
            }
            final Row row = rows.get(i);
            final Row was = old.get(oldIdx++);
            if (row.divider || was.divider || row.wordStart != null || row.backing != null
                    || (was.wordStart == null && was.backing == null && !was.group && was.voice < 2)
                    || !unpast(row.text).equals(unpast(was.text))) {
                continue;
            }
            final double dt = row.start - was.start;
            final int dc = row.text.length() - was.text.length();
            row.voice = was.voice;
            row.group = was.group;
            if (was.wordStart != null) {
                row.wordStart = shiftTimes(was.wordStart, dt);
                row.wordEnd = shiftTimes(was.wordEnd, dt);
                row.wordFrom = shiftChars(was.wordFrom, dc, row.text.length());
                row.wordTo = shiftChars(was.wordTo, dc, row.text.length());
            }
            if (was.backing != null) {
                row.backing = was.backing;
                row.bgStart = was.bgStart != null ? shiftTimes(was.bgStart, dt) : null;
                row.bgEnd = was.bgEnd != null ? shiftTimes(was.bgEnd, dt) : null;
                row.bgFrom = was.bgFrom;
                row.bgTo = was.bgTo;
            }
            if (was.ownEnd > was.start) {
                row.ownEnd = was.ownEnd + dt;
            }
        }
    }

    private void keepLaid(ArrayList<Row> old, int shift, boolean carryLook) {
        final long now = SystemClock.elapsedRealtime();
        int at = shift;
        int i = 0;
        for (; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (row.synthetic) {
                continue;
            }
            while (at < old.size() && old.get(at).synthetic) {
                at++;
            }
            if (at >= old.size() || !unpast(row.text).equals(unpast(old.get(at).text))) {
                break;
            }
            final Row was = old.get(at++);
            row.came = was.came;
            final boolean hasLaid = was.visualRows != null || was.bgVisualRows != null || was.plainLayout != null;
            if (!carryLook || !hasLaid || row.blank || row.divider != was.divider || row.plain != was.plain
                    || row.isBg != was.isBg
                    || !Objects.equals(row.displayText, was.displayText)
                    || !Objects.equals(row.backingDisplay, was.backingDisplay)
                    || !Objects.equals(row.sub, was.sub)) {
                continue;
            }
            row.kept = true;
            row.chars = was.chars;
            row.bgChars = was.bgChars;
            row.visualRows = was.visualRows;
            row.bgVisualRows = was.bgVisualRows;
            row.isComplexOrRtl = was.isComplexOrRtl;
            row.bgComplexOrRtl = was.bgComplexOrRtl;
            row.plainLayout = was.plainLayout;
            row.subLayout = was.subLayout;
            row.mainHeight = was.mainHeight;
            row.bgFullHeight = was.bgFullHeight;
            row.subHeight = was.subHeight;
            row.fullHeight = was.fullHeight;
            row.effHeight = was.effHeight;
            row.align = was.align;
            row.pivotX = was.pivotX;
            row.pivotY = was.pivotY;
            row.laidSize = was.laidSize;
            row.isPause = was.isPause;
            row.collapsible = was.collapsible;
            if (was.springsInit) {
                row.heightSpring.snap(was.heightSpring.getValue());
                row.heightSpring.setTarget(was.heightSpring.getTarget());
                row.bgHeightSpring.snap(was.bgHeightSpring.getValue());
                row.bgHeightSpring.setTarget(was.bgHeightSpring.getTarget());
                row.activeMixSpring.snap(was.activeMixSpring.getValue());
                row.activeMixSpring.setTarget(was.activeMixSpring.getTarget());
                row.springScale.snap(was.springScale.getValue());
                row.springScale.setTarget(was.springScale.getTarget());
                row.springAlpha.snap(was.springAlpha.getValue());
                row.springAlpha.setTarget(was.springAlpha.getTarget());
                row.springY.snap(was.springY.getValue());
                row.springY.setTarget(was.springY.getTarget());
                row.springsInit = true;
                row.y = was.y;
                row.scale = was.scale;
                row.alpha = was.alpha;
                row.activeMix = was.activeMix;
            }
            row.blurNodeSlot = -1;
            row.recorded = false;
            row.blurStep = -1;
            row.recordedBgFactor = -1f;
        }
        for (; i < rows.size(); i++) {
            rows.get(i).came = now;
        }
        for (int k = 0; k < old.size(); k++) {
            discard(old.get(k));
        }
    }

    /** Inserts synthetic music-gap pause rows when an intro or inter-line silence is >= 5.0 s. */
    void insertAutoPauses() {
        if (rows.isEmpty()) {
            return;
        }
        final ArrayList<Row> out = new ArrayList<>(rows.size() + 8);
        final Row first = rows.get(0);
        if (!first.blank && !first.divider && !first.plain && !first.past && first.start >= MUSIC_GAP) {
            final Row intro = new Row();
            intro.text = "";
            intro.displayText = "";
            intro.blank = true;
            intro.synthetic = true;
            intro.start = 0.0;
            intro.end = first.start;
            intro.vocalEnd = first.start;
            out.add(intro);
        }
        double sangUntil = -1e9;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            out.add(row);
            if (row.divider || row.plain) {
                sangUntil = -1e9;
                continue;
            }
            if (row.blank) {
                sangUntil = Math.max(sangUntil, row.end);
                continue;
            }
            double explicitEnd = row.ownEnd > row.start ? row.ownEnd : -1.0;
            if (row.wordEnd != null) {
                for (double e : row.wordEnd) {
                    if (e > explicitEnd) {
                        explicitEnd = e;
                    }
                }
            }
            if (row.bgEnd != null) {
                for (double e : row.bgEnd) {
                    if (e > explicitEnd) {
                        explicitEnd = e;
                    }
                }
            }
            final double estEnd = explicitEnd > row.start
                    ? explicitEnd
                    : row.start + Math.min(10.0, Math.max(2.0, unpast(row.text).length() / 7.0));
            sangUntil = Math.max(sangUntil, estEnd);
            if (i + 1 >= rows.size()) {
                continue;
            }
            final Row next = rows.get(i + 1);
            if (next.blank || next.divider || next.plain || next.start <= row.start + 0.01) {
                continue;
            }
            if (next.start - sangUntil >= MUSIC_GAP) {
                if (sangUntil > row.start && sangUntil < row.end) {
                    row.end = sangUntil;
                }
                final Row pause = new Row();
                pause.text = "";
                pause.displayText = "";
                pause.blank = true;
                pause.synthetic = true;
                pause.past = row.past && next.past;
                pause.start = sangUntil;
                pause.end = next.start;
                pause.vocalEnd = next.start;
                out.add(pause);
            }
        }
        if (out.size() != rows.size()) {
            rows.clear();
            rows.addAll(out);
        }
    }

    // -- LFy Predict integration

    private void runPredict() {
        runPredict(false);
    }

    void runPredict(boolean rhymeSync) {
        final boolean guess = LyricsConfig.predictEnabled();
        final boolean sounds = LyricsConfig.soundsEnabled();
        if (!guess && !sounds) {
            return;
        }
        final int count = rows.size();
        final int[][][] syl = new int[count][][];
        final int[] sylCounts = new int[count];
        final String[] rowTexts = new String[count];
        final double[] window = new double[count];
        final boolean[] want = new boolean[count];
        final String[] keys = new String[count];
        final ArrayList<Double> trackRates = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            final Row row = rows.get(i);
            rowTexts[i] = row.text;
            if (row.blank || row.divider || row.plain) {
                continue;
            }
            keys[i] = Predict.repeatKey(row.text);
            double nextStart = -1.0;
            for (int j = i + 1; j < count; j++) {
                final Row next = rows.get(j);
                if (next.divider) {
                    break;
                }
                if (next.start > row.start + 1e-6) {
                    nextStart = next.start;
                    break;
                }
            }
            if (guess && row.wordStart == null) {
                syl[i] = Predict.syllables(row.text);
                sylCounts[i] = syl[i].length;
                want[i] = syl[i].length > 0;
            }
            // Explicit ownEnd-based window capping (E1-E2)
            window[i] = Predict.effectiveWindow(row.start, nextStart, row.ownEnd, Math.max(1, sylCounts[i]));
            if (want[i] && !Predict.cjk(row.text)) {
                trackRates.add(window[i] / syl[i].length);
            }
        }
        final double trackMin = Math.max(Predict.MIN_SOUND, Predict.percentile(trackRates, 0.15, 0.28));
        final double[] minSound = new double[count];
        final ArrayList<int[]> blocks = new ArrayList<>();
        int blockStart = 0;
        for (int i = 0; i <= count; i++) {
            final boolean cut = i == count || rows.get(i).blank || rows.get(i).divider
                    || (i > blockStart && rows.get(i).start - rows.get(i - 1).start > Predict.BLOCK_GAP);
            if (!cut) {
                continue;
            }
            if (i > blockStart) {
                blocks.add(new int[]{blockStart, i});
            }
            final ArrayList<Double> rates = new ArrayList<>();
            for (int k = blockStart; k < i; k++) {
                if (want[k] && !Predict.cjk(rows.get(k).text)) {
                    rates.add(window[k] / syl[k].length);
                }
            }
            final double m = rates.size() >= Predict.MIN_BLOCK_LINES
                    ? Math.max(Predict.MIN_SOUND, Predict.percentile(rates, 0.10, trackMin)) : trackMin;
            for (int k = blockStart; k < i; k++) {
                minSound[k] = m;
            }
            blockStart = i < count && rows.get(i).blank ? i + 1 : i;
        }
        double[] sing = new double[count];
        for (int i = 0; i < count; i++) {
            if (want[i]) {
                sing[i] = Predict.singing(syl[i].length, window[i], minSound[i]);
            }
        }
        // Multi-hop JOIN tempo borrowing + optional rhyme-pair tempo stabilization per block
        final boolean[] joined = new boolean[count];
        for (int b = 0; b < blocks.size(); b++) {
            final int bStart = blocks.get(b)[0];
            final int bEnd = blocks.get(b)[1];
            final Predict.JoinPlan jp = Predict.joinPlan(sylCounts, window, minSound, want, bStart, bEnd);
            for (int k = bStart; k < bEnd; k++) {
                if (!want[k]) {
                    continue;
                }
                if (jp.joined[k]) {
                    joined[k] = true;
                    sing[k] = window[k];
                } else if (jp.donate[k] > 1e-6) {
                    final double adjWindow = Math.max(sylCounts[k] * minSound[k], window[k] - jp.donate[k]);
                    sing[k] = Math.min(window[k], Predict.singing(sylCounts[k], adjWindow, minSound[k]));
                }
            }
            sing = Predict.stabilizeRhymeTempo(rowTexts, sylCounts, window, sing, want, bStart, bEnd, rhymeSync);
        }
        final Row[] anchorOf = new Row[count];
        for (ArrayList<Integer> group : Predict.repeats(keys).values()) {
            final ArrayList<Double> spans = new ArrayList<>();
            Row anchor = null;
            for (int i : group) {
                final Row r = rows.get(i);
                if (r.wordStart != null && !r.predicted && r.wordStart.length >= 2) {
                    final double span = r.wordStart[r.wordStart.length - 1] - r.wordStart[0];
                    if (span > 0.05) {
                        spans.add(span);
                        if (anchor == null) {
                            anchor = r;
                        }
                    }
                }
            }
            if (spans.isEmpty()) {
                for (int i : group) {
                    if (want[i] && window[i] >= syl[i].length * minSound[i]) {
                        spans.add(sing[i]);
                    }
                }
            }
            final double medianSpan = Predict.median(spans);
            if (medianSpan <= 0) {
                continue;
            }
            for (int i : group) {
                if (want[i] && !joined[i]) {
                    sing[i] = Math.min(medianSpan, window[i]);
                    anchorOf[i] = anchor;
                }
            }
        }
        for (int i = 0; i < count; i++) {
            final Row row = rows.get(i);
            if (want[i]) {
                final int[][] s = syl[i];
                double[][] timing = anchorOf[i] != null ? transfer(anchorOf[i], s, sing[i], window[i]) : null;
                if (timing == null) {
                    timing = Predict.curveForLine(row.text, s, sing[i], window[i], joined[i]);
                }
                emit(row, s, timing[0], timing[1], sounds);
                row.predicted = true;
            } else if (sounds && row.wordStart != null && !row.blank) {
                splitWords(row);
            }
            if (guess && row.backing != null && row.bgStart == null && !row.blank) {
                final int[][] bgSyl = Predict.syllables(row.backing);
                if (bgSyl.length > 0) {
                    final double bgSing = Predict.singing(bgSyl.length, window[i], minSound[i]);
                    final double[][] bgTiming = Predict.curve(bgSyl.length, bgSing);
                    emitBacking(row, bgSyl, bgTiming[0], bgTiming[1], sounds);
                }
            } else if (sounds && row.backing != null && row.bgStart != null && !row.blank) {
                splitBacking(row);
            }
        }
    }

    private static double[][] transfer(Row anchor, int[][] syl, double sing, double window) {
        final int words = syl[syl.length - 1][2] + 1;
        final int n = anchor.wordStart.length;
        if (words != n || n < 2) {
            return null;
        }
        final double t0 = anchor.wordStart[0];
        final double span = anchor.wordStart[n - 1] - t0;
        if (span <= 1e-6) {
            return null;
        }
        final double[] f = new double[n + 1];
        for (int w = 0; w < n; w++) {
            f[w] = Math.max(w > 0 ? f[w - 1] : 0, (anchor.wordStart[w] - t0) / span);
        }
        f[n] = 1.0 + 1.0 / n;
        final int[] wordFrom = new int[n];
        final int[] wordTo = new int[n];
        Arrays.fill(wordFrom, Integer.MAX_VALUE);
        for (int[] s : syl) {
            wordFrom[s[2]] = Math.min(wordFrom[s[2]], s[0]);
            wordTo[s[2]] = Math.max(wordTo[s[2]], s[1]);
        }
        final double[] onset = new double[syl.length];
        final double[] shown = new double[syl.length];
        final double limit = Math.max(0, window - Predict.MIN_SOUND);
        for (int k = 0; k < syl.length; k++) {
            final int w = syl[k][2];
            final double within = wordTo[w] > wordFrom[w]
                    ? LyricsConfig.clamp((syl[k][0] - wordFrom[w]) / (float) (wordTo[w] - wordFrom[w]), 0f, 1f) : 0;
            onset[k] = Math.min(limit, (f[w] + (f[w + 1] - f[w]) * within) * sing);
            if (k > 0) {
                onset[k] = Math.max(onset[k], onset[k - 1]);
            }
        }
        for (int k = 0; k < syl.length; k++) {
            final double next = k + 1 < syl.length ? onset[k + 1] : Math.min(window, onset[k] + 0.4);
            shown[k] = Math.max(Predict.MIN_SOUND,
                    (next - onset[k]) * (k + 1 < syl.length ? 1 - Predict.SOUND_GAP_SHARE : 1));
        }
        return new double[][]{onset, shown};
    }

    private static void emit(Row row, int[][] syl, double[] onset, double[] shown, boolean sounds) {
        final int n = sounds ? syl.length : syl[syl.length - 1][2] + 1;
        row.wordStart = new double[n];
        row.wordEnd = new double[n];
        row.wordFrom = new int[n];
        row.wordTo = new int[n];
        fillEmit(row.start, syl, onset, shown, sounds, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
    }

    private static void emitBacking(Row row, int[][] syl, double[] onset, double[] shown, boolean sounds) {
        final int n = sounds ? syl.length : syl[syl.length - 1][2] + 1;
        row.bgStart = new double[n];
        row.bgEnd = new double[n];
        row.bgFrom = new int[n];
        row.bgTo = new int[n];
        fillEmit(row.start, syl, onset, shown, sounds, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
    }

    private static void fillEmit(double rowStart, int[][] syl, double[] onset, double[] shown, boolean sounds,
                                 double[] wordStart, double[] wordEnd, int[] wordFrom, int[] wordTo) {
        final int n = wordStart.length;
        if (sounds) {
            for (int k = 0; k < n; k++) {
                wordStart[k] = rowStart + onset[k];
                wordEnd[k] = rowStart + onset[k] + shown[k];
                wordFrom[k] = syl[k][0];
                wordTo[k] = syl[k][1];
            }
            return;
        }
        Arrays.fill(wordStart, -1);
        for (int k = 0; k < syl.length; k++) {
            final int w = syl[k][2];
            if (wordStart[w] < 0) {
                wordStart[w] = rowStart + onset[k];
                wordFrom[w] = syl[k][0];
            }
            wordEnd[w] = rowStart + onset[k] + shown[k];
            wordTo[w] = syl[k][1];
        }
    }

    private static void splitWords(Row row) {
        final ArrayList<double[]> out = splitArrays(row.text, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
        row.wordStart = new double[out.size()];
        row.wordEnd = new double[out.size()];
        row.wordFrom = new int[out.size()];
        row.wordTo = new int[out.size()];
        writeSplit(out, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
    }

    private static void splitBacking(Row row) {
        final ArrayList<double[]> out = splitArrays(row.backing, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
        row.bgStart = new double[out.size()];
        row.bgEnd = new double[out.size()];
        row.bgFrom = new int[out.size()];
        row.bgTo = new int[out.size()];
        writeSplit(out, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
    }

    private static ArrayList<double[]> splitArrays(String text, double[] wordStart, double[] wordEnd,
                                                   int[] wordFrom, int[] wordTo) {
        final ArrayList<double[]> out = new ArrayList<>();
        final int[][] lineGiven = Predict.given(text);
        final int n = wordStart.length;
        for (int w = 0; w < n; w++) {
            final int a = wordFrom[w];
            final int b = wordTo[w];
            final double start = wordStart[w];
            final double next = w + 1 < n ? wordStart[w + 1] : start + 0.3;
            final double end = wordEnd[w] > start ? wordEnd[w] : Math.max(start + 0.1, next);
            final int[][] syl = syllablesForRange(text, lineGiven, a, b);
            if (syl.length <= 1) {
                out.add(new double[]{start, end, a, b});
                continue;
            }
            double t = start;
            for (int k = 0; k < syl.length; k++) {
                final int from = k == 0 ? a : a + syl[k][0];
                final int to = k == syl.length - 1 ? b : a + syl[k + 1][0];
                final double d = (end - start) * (to - from) / (double) (b - a);
                out.add(new double[]{t, t + d, from, to});
                t += d;
            }
        }
        return out;
    }

    private static int[][] syllablesForRange(String text, int[][] lineGiven, int a, int b) {
        if (b <= a) {
            return new int[0][];
        }
        if (lineGiven != null) {
            final ArrayList<int[]> sliced = new ArrayList<>();
            for (int[] s : lineGiven) {
                if (s[0] >= a && s[1] <= b) {
                    sliced.add(new int[]{s[0] - a, s[1] - a, 0});
                }
            }
            if (!sliced.isEmpty()) {
                return sliced.toArray(new int[0][]);
            }
        }
        return Predict.syllables(text.substring(a, b));
    }

    private static void writeSplit(ArrayList<double[]> out, double[] wordStart, double[] wordEnd,
                                   int[] wordFrom, int[] wordTo) {
        for (int k = 0; k < out.size(); k++) {
            final double[] s = out.get(k);
            wordStart[k] = s[0];
            wordEnd[k] = s[1];
            wordFrom[k] = (int) s[2];
            wordTo[k] = (int) s[3];
        }
    }

    // -- O(log N) lookup and simultaneous duet active checks

    /** Binary search for the active row index at playback time p (seconds). Returns -1 if none. */
    int findActiveIndex(double p) {
        final int n = rows.size();
        if (n == 0 || !synced) {
            return -1;
        }
        int lo = 0;
        int hi = n - 1;
        int ans = -1;
        while (lo <= hi) {
            final int mid = (lo + hi) >>> 1;
            if (rows.get(mid).start <= p) {
                ans = mid;
                lo = mid + 1;
            } else {
                hi = mid - 1;
            }
        }
        if (ans < 0) {
            return -1;
        }
        // Skip backwards over divider rows so divider never steals active highlight
        while (ans >= 0 && rows.get(ans).divider) {
            ans--;
        }
        if (ans < 0) {
            return -1;
        }
        // If multiple duet rows share the same start timestamp, anchor on the first non-divider of the pair
        final double t = rows.get(ans).start;
        while (ans > 0 && !rows.get(ans - 1).divider && Math.abs(rows.get(ans - 1).start - t) < 1e-6) {
            ans--;
        }
        return ans;
    }

    /** True if row idx is currently active (supports simultaneous duet and overlapping vocal lines). */
    boolean isRowActive(int idx, double p) {
        if (!synced || idx < 0 || idx >= rows.size()) {
            return false;
        }
        final Row row = rows.get(idx);
        if (row.divider || row.plain) {
            return false;
        }
        if (p < row.start) {
            return false;
        }
        if (row.blank) {
            return p < row.end;
        }
        final double tail = LyricsConfig.fadeOutSec();
        return p < row.vocalEnd + tail * 0.25 || (p < row.end && idx == findActiveIndex(p));
    }

    /** Diagnostic summary matching Pane.describe(host, limit). */
    String describe(int limit, boolean full) {
        int words = 0;
        int guessed = 0;
        final StringBuilder out = new StringBuilder();
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (row.wordStart != null) {
                words++;
            }
            if (row.predicted) {
                guessed++;
            }
            if (i < limit && row.wordStart != null) {
                out.append('\n').append(row.text).append(" |");
                for (int w = 0; w < row.wordStart.length; w++) {
                    out.append(' ').append(row.text, row.wordFrom[w], row.wordTo[w])
                            .append(String.format(Locale.ROOT, "@%.2f", row.wordStart[w]));
                }
            }
        }
        return "rows " + rows.size() + ", with words " + words + ", guessed " + guessed + ", full " + full + out;
    }

    // -- Helpers

    private static void applyRich(Row row, Lyrics.Line line) {
        row.voice = line.voice;
        if (HAS_GET_END) {
            try {
                final long endMs = line.getEnd();
                if (endMs > line.time) {
                    row.ownEnd = endMs / 1000.0;
                }
            } catch (Throwable ignored) {
            }
        }
        row.backing = line.background != null && line.background.text != null && !line.background.text.isEmpty()
                ? line.background.text : null;
        row.sub = line.translation != null ? line.translation : line.romanization;
        if (row.backing != null && line.background.words != null && line.background.words.length > 0) {
            final Lyrics.Word[] bw = line.background.words;
            row.bgStart = new double[bw.length];
            row.bgEnd = new double[bw.length];
            row.bgFrom = new int[bw.length];
            row.bgTo = new int[bw.length];
            for (int w = 0; w < bw.length; w++) {
                row.bgStart[w] = bw[w].start / 1000.0;
                row.bgEnd[w] = bw[w].end / 1000.0;
                row.bgFrom[w] = Math.max(0, Math.min(row.backing.length(), bw[w].from));
                row.bgTo[w] = Math.max(row.bgFrom[w], Math.min(row.backing.length(), bw[w].to));
            }
        }
        final Lyrics.Word[] words = line.words;
        if (words != null && words.length > 0) {
            final int n = words.length;
            row.wordStart = new double[n];
            row.wordEnd = new double[n];
            row.wordFrom = new int[n];
            row.wordTo = new int[n];
            for (int w = 0; w < n; w++) {
                row.wordStart[w] = words[w].start / 1000.0;
                row.wordEnd[w] = words[w].end / 1000.0;
                row.wordFrom[w] = Math.max(0, Math.min(row.text.length(), words[w].from));
                row.wordTo[w] = Math.max(row.wordFrom[w], Math.min(row.text.length(), words[w].to));
            }
        }
    }

    private static void fillWords(JSONArray words, int length, double[] start, double[] end, int[] from, int[] to)
            throws JSONException {
        for (int w = 0; w < words.length(); w++) {
            final JSONArray word = words.getJSONArray(w);
            start[w] = word.getDouble(0) / 1000.0;
            end[w] = word.getDouble(1) / 1000.0;
            from[w] = Math.max(0, Math.min(length, word.getInt(2)));
            to[w] = Math.max(from[w], Math.min(length, word.getInt(3)));
        }
    }

    private static double[] shiftTimes(double[] times, double dt) {
        final double[] out = new double[times.length];
        for (int i = 0; i < times.length; i++) {
            out[i] = times[i] + dt;
        }
        return out;
    }

    private static int[] shiftChars(int[] places, int dc, int length) {
        final int[] out = new int[places.length];
        for (int i = 0; i < places.length; i++) {
            out[i] = Math.max(0, Math.min(length, places[i] + dc));
        }
        return out;
    }

    private static boolean hasField(Class<?> type, String name) {
        try {
            type.getField(name);
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    private static boolean hasMethod(Class<?> type, String name) {
        try {
            type.getMethod(name);
            return true;
        } catch (Throwable e) {
            return false;
        }
    }
}
