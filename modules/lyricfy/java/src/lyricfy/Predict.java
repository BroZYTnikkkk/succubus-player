// LyricFy for Succubus Player. Word and syllable timings guessed for lines that only have a start: LFy Predict's
// embedded tokenizer and timing model, rewritten with the author's leave. Its server tokenizer, rhyme groups, back-vocal
// curves and evaluator are left out: they need LyricFy's server or only served its own tuning.
package lyricfy;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Locale;

final class Predict {
    static final double MIN_SOUND = 0.07;      // the shortest sound, seconds
    static final double GLOBAL_SOUND = 0.30;   // a sound's usual length: how full a line's window is
    static final double PAUSE_COEF = 0.6;      // share of the free part of a window left silent after the line
    static final double CURVE_POWER = 0.5;     // later sounds of a line last longer
    static final double BLOCK_GAP = 2.5;       // a longer gap between lines starts a new block
    static final double LAST_WINDOW = 2.5;     // the last line's window
    static final double SOUND_GAP_SHARE = 0.0; // E5 disabled: uniform inter-sound micro-gaps hurt perceptual timing
    static final int MIN_BLOCK_LINES = 4;
    static final double JOIN_MAX_BORROW_SHARE = 0.5;
    static final double JOIN_TAIL_BOOST = 2.0;
    static final double RHYME_RATE_TOLERANCE = 0.30;
    static final int RHYME_MIN_GROUP = 2;

    private Predict() {
    }

    // -- the tokenizer: {from, to, word} for every syllable; punctuation sticks to the syllable beside it

    private static final String VOWELS = "aeiouyàáâãäåæèéêëìíîïòóôõöøùúûüýÿœāēīōūăĕĭŏŭąęįųəаеёиоуыэюяіїєүұө";
    private static final String DIAERESIS = "ïëüÿ";
    private static final String SOFT = "йьъ";
    private static final String[] ONSETS = {"bl", "br", "cl", "cr", "dr", "fl", "fr", "gl", "gr", "pl", "pr", "sc", "sk",
            "sl", "sm", "sn", "sp", "st", "sw", "tr", "tw", "th", "ch", "sh", "ph", "wh", "wr", "qu", "kn"};

    // LyricFy's own tokenizer (the module's lyricfy_py/tokens.py) for the lines of the songs it found, by text.
    // Bounded LRU so long listening sessions never grow unboundedly in JVM heap.
    private static final int GIVEN_MAX = 512;
    private static final java.util.Map<String, int[][]> GIVEN =
            java.util.Collections.synchronizedMap(new java.util.LinkedHashMap<String, int[][]>(64, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(java.util.Map.Entry<String, int[][]> eldest) {
                    return size() > GIVEN_MAX;
                }
            });

    static void give(String text, int[] spans) {
        if (text == null || spans == null || spans.length < 3 || spans.length % 3 != 0) {
            return;
        }
        final int[][] cut = new int[spans.length / 3][];
        int last = 0;
        for (int k = 0; k < cut.length; k++) {
            final int start = spans[3 * k];
            final int end = spans[3 * k + 1];
            if (start < last || end < start || end > text.length()) {
                return;  // not this text's cuts
            }
            cut[k] = new int[]{start, end, spans[3 * k + 2]};
            last = end;
        }
        GIVEN.put(text, cut);
    }

    static int[][] given(String text) {
        return GIVEN.get(text);
    }

    static int givenSize() {
        return GIVEN.size();
    }

    static void clearGiven() {
        GIVEN.clear();
    }

    static int[][] syllables(String text) {
        final int[][] given = GIVEN.get(text);
        if (given != null) {
            final int[][] copy = new int[given.length][];  // the caller may change them: the kept ones stay
            for (int k = 0; k < given.length; k++) {
                copy[k] = given[k].clone();
            }
            return copy;
        }
        final ArrayList<int[]> out = new ArrayList<>();
        final int length = text.length();
        int word = -1;
        int i = 0;
        boolean inWord = false;
        while (i < length) {
            final char c = text.charAt(i);
            if (Character.isWhitespace(c)) {
                inWord = false;
                i++;
                continue;
            }
            if (wide(c)) {
                word++;
                out.add(new int[]{i, i + 1, word});
                inWord = false;
                i++;
                continue;
            }
            if (!Character.isLetterOrDigit(c)) {
                if (c == '&') {
                    word++;
                    out.add(new int[]{i, i + 1, word});
                    inWord = false;
                }
                i++;
                continue;
            }
            if (!inWord) {
                word++;
                inWord = true;
            }
            // one segment: letters and apostrophes, or digits
            int j = i;
            final boolean digits = Character.isDigit(c);
            while (j < length) {
                final char d = text.charAt(j);
                if (digits ? Character.isDigit(d) : (Character.isLetter(d) && !wide(d) || (d == '\'' || d == '’') && j + 1 < length && Character.isLetter(text.charAt(j + 1)))) {
                    j++;
                } else {
                    break;
                }
            }
            if (digits) {
                if (j - i >= 5) {
                    out.add(new int[]{i, j, word});
                } else {
                    for (int k = i; k < j; k++) {
                        out.add(new int[]{k, k + 1, word});
                    }
                }
            } else {
                split(text, i, j, word, out);
            }
            i = j;
            // a hyphen or a dash between letters keeps the word going ("rock-n-roll" lights as one)
            if (i < length && (text.charAt(i) == '-' || text.charAt(i) == '‐') && i + 1 < length && Character.isLetter(text.charAt(i + 1))) {
                i++;
            } else {
                inWord = false;
            }
        }
        // cover the gaps: punctuation before the first syllable and between syllables of no space joins them
        for (int k = 0; k < out.size(); k++) {
            final int[] s = out.get(k);
            final int next = k + 1 < out.size() ? out.get(k + 1)[0] : length;
            int end = s[1];
            while (end < next && !Character.isWhitespace(text.charAt(end))) {
                end++;
            }
            s[1] = end;
        }
        // and punctuation that opens a word ("(yeah") goes with its first syllable
        for (int k = 0; k < out.size(); k++) {
            final int[] s = out.get(k);
            final int floor = k > 0 ? out.get(k - 1)[1] : 0;
            int start = s[0];
            while (start > floor && !Character.isWhitespace(text.charAt(start - 1))) {
                start--;
            }
            s[0] = start;
        }
        return out.toArray(new int[0][]);
    }

    /** CJK, kana and hangul: one sound a character. */
    private static boolean wide(char c) {
        return c >= 0x1100 && c <= 0x11FF || c >= 0x2E80 && c <= 0x9FFF || c >= 0xAC00 && c <= 0xD7AF
                || c >= 0xF900 && c <= 0xFAFF || c >= 0xFF66 && c <= 0xFF9F;
    }

    private static boolean vowel(String s, int k) {
        final char c = Character.toLowerCase(s.charAt(k));
        if (c == 'y') {
            // "you", "beyond", "player": y before a vowel, at the start or after a vowel, is a consonant
            final boolean beforeVowel = k + 1 < s.length() && Character.toLowerCase(s.charAt(k + 1)) != 'y'
                    && VOWELS.indexOf(Character.toLowerCase(s.charAt(k + 1))) >= 0;
            final boolean afterVowel = k > 0 && Character.toLowerCase(s.charAt(k - 1)) != 'y'
                    && VOWELS.indexOf(Character.toLowerCase(s.charAt(k - 1))) >= 0;
            return !(beforeVowel && (k == 0 || afterVowel));
        }
        return VOWELS.indexOf(c) >= 0;
    }

    /** One word segment [a, b) cut between its vowel groups. */
    private static void split(String text, int a, int b, int word, ArrayList<int[]> out) {
        final String seg = text.substring(a, b);
        final String low = seg.toLowerCase(Locale.ROOT);
        final int n = seg.length();
        final boolean latin = isAscii(low);
        final ArrayList<int[]> groups = new ArrayList<>();  // [start, end) of each vowel group
        for (int k = 0; k < n; k++) {
            if (!vowel(seg, k)) {
                continue;
            }
            // Latin vowels side by side are mostly one sound ("you", "rain"); Cyrillic ones are not ("зна-ю")
            final boolean breaks = !latin && low.charAt(k) > 0x7F || DIAERESIS.indexOf(low.charAt(k)) >= 0 && k > 0;
            if (!groups.isEmpty() && groups.get(groups.size() - 1)[1] == k && !breaks) {
                groups.get(groups.size() - 1)[1] = k + 1;
            } else {
                groups.add(new int[]{k, k + 1});
            }
        }
        if (latin && groups.size() > 1) {
            // the silent e of English: "make", "loved" (not "little", "wanted", "boxes")
            final int[] last = groups.get(groups.size() - 1);
            final boolean single = last[1] - last[0] == 1 && low.charAt(last[0]) == 'e';
            if (single) {
                final int before = last[0] - 1;
                final char prev = before >= 0 ? low.charAt(before) : ' ';
                final boolean endE = last[1] == n && n >= 3 && !(prev == 'l' && before >= 1 && !vowel(seg, before - 1));
                final boolean endEd = last[1] == n - 1 && low.charAt(n - 1) == 'd' && prev != 't' && prev != 'd';
                final boolean endEs = last[1] == n - 1 && low.charAt(n - 1) == 's' && "sxzcg".indexOf(prev) < 0
                        && !(prev == 'h' && before >= 1 && "cs".indexOf(low.charAt(before - 1)) >= 0);
                if (endE || endEd || endEs) {
                    groups.remove(groups.size() - 1);
                }
            }
        }
        if (groups.size() <= 1) {
            out.add(new int[]{a, b, word});
            return;
        }
        int from = 0;
        for (int g = 0; g + 1 < groups.size(); g++) {
            final int ve = groups.get(g)[1];
            final int vs = groups.get(g + 1)[0];
            final int consonants = vs - ve;
            int cut;
            if (consonants == 0) {
                cut = vs;
            } else if (!latin) {
                // ма-ши-на, кош-ка: one consonant goes on; й, ь and ъ stay with the vowel before
                cut = vs - 1;
                while (cut < vs && SOFT.indexOf(low.charAt(cut)) >= 0) {
                    cut++;
                }
            } else if (consonants == 1) {
                cut = ve;
            } else {
                final String pair = low.substring(vs - 2, vs);
                final boolean onset = Arrays.asList(ONSETS).contains(pair) && !(consonants == 2 && "ck".equals(pair));
                cut = Math.max(ve, vs - (onset ? 2 : 1));
                if (onset && consonants == 2 && "st".equals(pair)) {
                    cut = ve + 1;  // "mas-ter", not "ma-ster"
                }
            }
            if (cut > from) {
                out.add(new int[]{a + from, a + cut, word});
                from = cut;
            }
        }
        out.add(new int[]{a + from, b, word});
    }

    private static boolean isAscii(String s) {
        for (int k = 0; k < s.length(); k++) {
            if (s.charAt(k) > 0x7F) {
                return false;
            }
        }
        return true;
    }

    static boolean cjk(String text) {
        for (int k = 0; k < text.length(); k++) {
            if (wide(text.charAt(k))) {
                return true;
            }
        }
        return false;
    }

    /** A line's text as LFy Predict compares repeats: lower case, letters and digits, single spaces. */
    static String repeatKey(String text) {
        final StringBuilder out = new StringBuilder();
        boolean space = false;
        for (int k = 0; k < text.length(); k++) {
            final char c = Character.toLowerCase(text.charAt(k));
            if (Character.isLetterOrDigit(c)) {
                if (space && out.length() > 0) {
                    out.append(' ');
                }
                out.append(c);
                space = false;
            } else {
                space = true;
            }
        }
        return out.toString();
    }

    // -- the timing model

    /**
     * Explicit end-based window capping (E1-E2): when ownEnd > start is present, caps the vocal
     * window by ownEnd - start (safely clamped) instead of stretching across trailing silences.
     */
    static double effectiveWindow(double start, double nextStart, double ownEnd, int syllables) {
        final int n = Math.max(1, syllables);
        final boolean hasNext = nextStart > start + 1e-6;
        final double raw = hasNext ? Math.max(0.05, nextStart - start) : LAST_WINDOW;
        if (ownEnd > start + 1e-6) {
            final double explicit = ownEnd - start;
            final double maxReasonable = Math.max(6.0, n * 3.0);
            final double clamped = Math.max(0.05, Math.min(maxReasonable, explicit));
            return hasNext ? Math.min(raw, clamped) : clamped;
        }
        return raw;
    }

    /** Multi-hop JOIN tempo-borrowing plan for a contiguous block of lines. */
    static final class JoinPlan {
        final double[] borrow;
        final double[] donate;
        final boolean[] joined;

        JoinPlan(int size) {
            this.borrow = new double[size];
            this.donate = new double[size];
            this.joined = new boolean[size];
        }
    }

    /**
     * Multi-hop JOIN borrowing inside a contiguous block [blockStart, blockEnd).
     * Densely packed lines (window < n * minSound - 0.05) borrow spare tempo from subsequent
     * surplus donors in the same block (capped at JOIN_MAX_BORROW_SHARE of each donor's window).
     */
    static JoinPlan joinPlan(int[] sylCounts, double[] windows, double[] minSounds, boolean[] want,
                             int blockStart, int blockEnd) {
        final int len = sylCounts.length;
        final JoinPlan plan = new JoinPlan(len);
        final int start = Math.max(0, blockStart);
        final int end = Math.min(len, blockEnd);
        for (int i = start; i < end; i++) {
            if (!want[i] || sylCounts[i] <= 0) {
                continue;
            }
            final double deficit = sylCounts[i] * minSounds[i] - windows[i];
            if (deficit <= 0.05) {
                continue;
            }
            double rem = deficit;
            double totalBorrow = 0.0;
            for (int j = i + 1; j < end && rem > 1e-6; j++) {
                if (!want[j] || sylCounts[j] <= 0) {
                    break;
                }
                final double donorMin = sylCounts[j] * minSounds[j];
                if (windows[j] < donorMin) {
                    break;
                }
                final double capByShare = JOIN_MAX_BORROW_SHARE * windows[j] - plan.donate[j];
                final double capByFloor = windows[j] - donorMin - plan.donate[j];
                final double avail = Math.min(capByShare, capByFloor);
                if (avail <= 1e-6) {
                    break;
                }
                final double take = Math.min(rem, avail);
                plan.donate[j] += take;
                totalBorrow += take;
                rem -= take;
            }
            if (totalBorrow > 0.05) {
                plan.borrow[i] = totalBorrow;
                plan.joined[i] = true;
            }
        }
        return plan;
    }

    /** Singing time of a line of n sounds in its window, before repeats are considered. */
    static double singing(int n, double window, double minSound) {
        if (n * minSound >= window) {
            return window;
        }
        final double occ = Math.min(1.0, n * GLOBAL_SOUND / window);
        final double pause = window * Math.min(1.0, PAUSE_COEF * (1.0 - occ));
        return Math.max(n * minSound, window - pause);
    }

    private static void applyMinFloor(double[] d) {
        final int n = d.length;
        for (int pass = 0; pass < n; pass++) {
            double deficit = 0;
            double spare = 0;
            for (double x : d) {
                deficit += Math.max(0, MIN_SOUND - x);
                spare += Math.max(0, x - MIN_SOUND);
            }
            if (deficit < 1e-9 || spare <= deficit) {
                break;
            }
            for (int i = 0; i < n; i++) {
                d[i] = d[i] < MIN_SOUND ? MIN_SOUND : d[i] - (d[i] - MIN_SOUND) / spare * deficit;
            }
        }
    }

    /** Onsets (seconds from the line's start) and shown durations of n sounds over sing seconds. */
    static double[][] curve(int n, double sing) {
        return curve(n, sing, false);
    }

    /**
     * Onsets and shown durations of n sounds over sing seconds.
     * When joined is true and n >= 3, applies conservative v2 tail boost within sing so words never
     * exceed the line boundary or overlap negatively.
     */
    static double[][] curve(int n, double sing, boolean joined) {
        if (n <= 0) {
            return new double[][]{new double[0], new double[0]};
        }
        sing = Math.max(0.0, sing);
        final double[] onset = new double[n];
        final double[] shown = new double[n];
        final double[] d = new double[n];
        if (sing / n < MIN_SOUND) {
            Arrays.fill(d, sing / n);
        } else {
            double sum = 0;
            for (int i = 0; i < n; i++) {
                double w = Math.pow((i + 1) / (double) n, CURVE_POWER);
                if (joined && n >= 3) {
                    final double frac = i / (double) (n - 1);
                    w *= 1.0 + JOIN_TAIL_BOOST * frac * frac;
                }
                d[i] = w;
                sum += w;
            }
            for (int i = 0; i < n; i++) {
                d[i] = d[i] / sum * sing;
            }
            applyMinFloor(d);
        }
        double t = 0;
        for (int i = 0; i < n; i++) {
            onset[i] = t;
            final double floor = Math.min(MIN_SOUND, d[i]);
            shown[i] = i < n - 1 ? Math.min(d[i], Math.max(floor, d[i] * (1.0 - SOUND_GAP_SHARE))) : d[i];
            t += d[i];
        }
        return new double[][]{onset, shown};
    }

    static final double BACK_TAIL_GAP = 0.15;
    static final double BACK_TAIL_SHARE_MIN = 0.20;

    /**
     * Dedicated timing curve for lines containing trailing parenthetical backing vocals
     * (e.g. "Sing along (yeah yeah)" when bracket splitting is disabled):
     * lays out main syllables first, inserts a 15% tail gap when trailing backing takes >= 20%
     * of the syllables, and schedules the backing segment with its own proportional curve.
     */
    static double[][] curveForLine(String text, int[][] syl, double sing, double window, boolean joined) {
        if (syl == null || syl.length == 0) {
            return new double[][]{new double[0], new double[0]};
        }
        if (text == null || text.indexOf('(') < 0 && text.indexOf('（') < 0) {
            return curve(syl.length, sing, joined);
        }
        final int open = Math.max(text.lastIndexOf('('), text.lastIndexOf('（'));
        final int close = Math.max(text.lastIndexOf(')'), text.lastIndexOf('）'));
        if (open <= 0 || close <= open + 1) {
            return curve(syl.length, sing, joined);
        }
        // Check that text after closing parenthesis is whitespace/punctuation only (trailing backing)
        for (int k = close + 1; k < text.length(); k++) {
            if (Character.isLetterOrDigit(text.charAt(k))) {
                return curve(syl.length, sing, joined);
            }
        }
        int split = -1;
        for (int i = 0; i < syl.length; i++) {
            if (syl[i][0] >= open) {
                split = i;
                break;
            }
        }
        final int nMain = split;
        final int nBack = syl.length - split;
        if (nMain <= 0 || nBack <= 0) {
            return curve(syl.length, sing, joined);
        }
        final double budget = Math.max(sing, Math.min(window, sing));
        final double share = nBack / (double) syl.length;
        final double mainSing = budget * (nMain / (double) syl.length);
        final double[][] mainC = curve(nMain, mainSing, joined);
        final double mainEnd = nMain > 0 ? mainC[0][nMain - 1] + mainC[1][nMain - 1] : 0.0;
        final double tailGap = share >= BACK_TAIL_SHARE_MIN
                ? BACK_TAIL_GAP * Math.max(0.0, budget - mainEnd)
                : 0.0;
        final double backStart = Math.min(Math.max(0.0, budget - MIN_SOUND), mainEnd + tailGap);
        final double backBudget = Math.max(0.05, budget - backStart);
        final double[][] backC = curve(nBack, backBudget, false);
        final double[] onset = new double[syl.length];
        final double[] shown = new double[syl.length];
        System.arraycopy(mainC[0], 0, onset, 0, nMain);
        System.arraycopy(mainC[1], 0, shown, 0, nMain);
        for (int k = 0; k < nBack; k++) {
            onset[nMain + k] = backStart + backC[0][k];
            shown[nMain + k] = backC[1][k];
        }
        return new double[][]{onset, shown};
    }

    /** Normalized EN/RU rhyme suffix key for the last spoken word of a line, or "" when unavailable. */
    static String rhymeKey(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        String src = stripParenthetical(text);
        String word = lastAlphaWord(src);
        if (word.isEmpty()) {
            word = lastAlphaWord(text);
        }
        if (word.isEmpty()) {
            return "";
        }
        final String low = word.toLowerCase(Locale.ROOT);
        if (hasCyrillic(low)) {
            final StringBuilder norm = new StringBuilder(low.length());
            for (int i = 0; i < low.length(); i++) {
                final char c = low.charAt(i);
                if (c == 'ъ' || c == 'ь') {
                    continue;
                }
                switch (c) {
                    case 'ё': norm.append('о'); break;
                    case 'ы': norm.append('и'); break;
                    case 'э': norm.append('е'); break;
                    case 'я': norm.append('а'); break;
                    case 'ю': norm.append('у'); break;
                    default: norm.append(c); break;
                }
            }
            int lastV = -1;
            int prevV = -1;
            for (int i = 0; i < norm.length(); i++) {
                if ("аеиоуіїє".indexOf(norm.charAt(i)) >= 0) {
                    prevV = lastV;
                    lastV = i;
                }
            }
            if (lastV < 0) {
                return "";
            }
            final int cut = (lastV == norm.length() - 1 && prevV >= 0) ? prevV : lastV;
            return "ru:" + norm.substring(cut);
        }
        if (isAscii(low)) {
            String w = low;
            if (w.length() >= 3 && w.charAt(w.length() - 1) == 'e') {
                final char prev = w.charAt(w.length() - 2);
                final boolean syllabicLe = prev == 'l' && w.length() >= 4 && !vowel(w, w.length() - 3);
                if (!syllabicLe) {
                    boolean earlierVowel = false;
                    for (int i = 0; i < w.length() - 1; i++) {
                        if (vowel(w, i)) {
                            earlierVowel = true;
                            break;
                        }
                    }
                    if (earlierVowel) {
                        w = w.substring(0, w.length() - 1);
                    }
                }
            }
            int vs = -1;
            int ve = -1;
            for (int i = w.length() - 1; i >= 0; i--) {
                if (vowel(w, i)) {
                    ve = i + 1;
                    vs = i;
                    while (vs > 0 && vowel(w, vs - 1)) {
                        vs--;
                    }
                    break;
                }
            }
            if (vs < 0) {
                return "";
            }
            String vg = w.substring(vs, ve).replace('y', 'i');
            if ("ea".equals(vg) || "ee".equals(vg) || "ie".equals(vg) || "ei".equals(vg)) {
                vg = "i";
            } else if ("oo".equals(vg)) {
                vg = "u";
            } else if ("ou".equals(vg) || "ow".equals(vg)) {
                vg = "o";
            } else if ("ai".equals(vg) || "ay".equals(vg)) {
                vg = "a";
            }
            final String coda = w.substring(ve).replace("ck", "k");
            return "en:" + vg + coda;
        }
        return "";
    }

    private static String stripParenthetical(String text) {
        final StringBuilder sb = new StringBuilder(text.length());
        int depth = 0;
        for (int i = 0; i < text.length(); i++) {
            final char c = text.charAt(i);
            if (c == '(' || c == '[') {
                depth++;
            } else if ((c == ')' || c == ']') && depth > 0) {
                depth--;
            } else if (depth == 0) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private static String lastAlphaWord(String text) {
        int end = text.length() - 1;
        while (end >= 0 && (!Character.isLetter(text.charAt(end)) || wide(text.charAt(end)))) {
            end--;
        }
        if (end < 0) {
            return "";
        }
        int start = end;
        while (start > 0 && Character.isLetter(text.charAt(start - 1)) && !wide(text.charAt(start - 1))) {
            start--;
        }
        return text.substring(start, end + 1);
    }

    private static boolean hasCyrillic(String s) {
        for (int i = 0; i < s.length(); i++) {
            final char c = s.charAt(i);
            if (c >= 0x0400 && c <= 0x04FF) {
                return true;
            }
        }
        return false;
    }

    /**
     * Rhyme-pair tempo stabilization (optional, default off): normalizes sec/sound tempo between
     * adjacent (i+1) or alternate (i+2) rhyming EN/RU lines inside [blockStart, blockEnd) when
     * their natural rates agree within +/-30%. Never exceeds any line's window.
     */
    static double[] stabilizeRhymeTempo(String[] texts, int[] sylCounts, double[] windows,
                                        double[] sing, boolean[] want,
                                        int blockStart, int blockEnd, boolean rhymeSync) {
        final double[] out = sing.clone();
        if (!rhymeSync || texts == null || sylCounts == null || windows == null || want == null) {
            return out;
        }
        final int start = Math.max(0, blockStart);
        final int end = Math.min(texts.length, blockEnd);
        if (end - start < RHYME_MIN_GROUP) {
            return out;
        }
        final String[] rKeys = new String[end - start];
        for (int i = start; i < end; i++) {
            if (want[i] && sylCounts[i] > 0 && texts[i] != null && !cjk(texts[i])) {
                rKeys[i - start] = rhymeKey(texts[i]);
            } else {
                rKeys[i - start] = "";
            }
        }
        final boolean[] paired = new boolean[end - start];
        for (int i = start; i < end; i++) {
            final int li = i - start;
            if (paired[li] || rKeys[li].isEmpty()) {
                continue;
            }
            int match = -1;
            for (int step = 1; step <= 2; step++) {
                final int j = i + step;
                if (j < end && !paired[j - start] && rKeys[li].equals(rKeys[j - start])) {
                    match = j;
                    break;
                }
            }
            if (match < 0) {
                continue;
            }
            final double r1 = out[i] / sylCounts[i];
            final double r2 = out[match] / sylCounts[match];
            final double maxR = Math.max(r1, r2);
            if (maxR <= 1e-6 || Math.abs(r1 - r2) > RHYME_RATE_TOLERANCE * maxR) {
                continue;
            }
            final double avgRate = 0.5 * (r1 + r2);
            final double floor1 = Math.min(windows[i], sylCounts[i] * MIN_SOUND);
            final double floor2 = Math.min(windows[match], sylCounts[match] * MIN_SOUND);
            out[i] = Math.min(windows[i], Math.max(floor1, avgRate * sylCounts[i]));
            out[match] = Math.min(windows[match], Math.max(floor2, avgRate * sylCounts[match]));
            paired[li] = true;
            paired[match - start] = true;
        }
        return out;
    }

    static double percentile(ArrayList<Double> values, double q, double fallback) {
        if (values.isEmpty()) {
            return fallback;
        }
        final double[] sorted = new double[values.size()];
        for (int i = 0; i < sorted.length; i++) {
            sorted[i] = values.get(i);
        }
        Arrays.sort(sorted);
        final double pos = q * (sorted.length - 1);
        final int lo = (int) Math.floor(pos);
        final int hi = Math.min(sorted.length - 1, lo + 1);
        return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
    }

    static double median(ArrayList<Double> values) {
        return percentile(values, 0.5, -1);
    }

    /** Groups of lines with the same repeat key (two or more), as lists of indices. */
    static HashMap<String, ArrayList<Integer>> repeats(String[] keys) {
        final HashMap<String, ArrayList<Integer>> groups = new HashMap<>();
        for (int i = 0; i < keys.length; i++) {
            if (keys[i] == null || keys[i].isEmpty()) {
                continue;
            }
            ArrayList<Integer> group = groups.get(keys[i]);
            if (group == null) {
                group = new ArrayList<>();
                groups.put(keys[i], group);
            }
            group.add(i);
        }
        groups.values().removeIf(group -> group.size() < 2);
        return groups;
    }
}
