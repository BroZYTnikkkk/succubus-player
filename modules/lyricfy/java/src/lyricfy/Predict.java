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

    /** Singing time of a line of n sounds in its window, before repeats are considered. */
    static double singing(int n, double window, double minSound) {
        if (n * minSound >= window) {
            return window;
        }
        final double occ = Math.min(1.0, n * GLOBAL_SOUND / window);
        final double pause = window * Math.min(1.0, PAUSE_COEF * (1.0 - occ));
        return Math.max(n * minSound, window - pause);
    }

    /** Onsets (seconds from the line's start) and shown durations of n sounds over sing seconds. */
    static double[][] curve(int n, double sing) {
        final double[] onset = new double[n];
        final double[] shown = new double[n];
        final double[] d = new double[n];
        if (sing / n < MIN_SOUND) {
            Arrays.fill(d, sing / n);
        } else {
            double sum = 0;
            for (int i = 0; i < n; i++) {
                d[i] = Math.pow((i + 1) / (double) n, CURVE_POWER);
                sum += d[i];
            }
            for (int i = 0; i < n; i++) {
                d[i] = d[i] / sum * sing;
            }
            // the floor: a sound under MIN_SOUND takes it from the longest ones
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
        double t = 0;
        for (int i = 0; i < n; i++) {
            onset[i] = t;
            shown[i] = i < n - 1 ? Math.max(MIN_SOUND, d[i] * (1.0 - SOUND_GAP_SHARE)) : d[i];
            t += d[i];
        }
        return new double[][]{onset, shown};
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
