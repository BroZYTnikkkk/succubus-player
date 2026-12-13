// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.LinearInterpolator;

import java.lang.reflect.Array;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;

/**
 * The player's endless text: one song's lines, a line with the next song's name, the next song's lines, in one list
 * on one clock. Ahead of a change it is on the playing song's clock (the next song's lines where they will be heard);
 * once the next song plays, on its clock (the old lines where they were heard). The same lines in the same order
 * both times, so the list does not jump when the song changes. Each text's times go through its own map:
 * t -> base + rate * (t - from).
 *
 * overlap (LyricFy's pane, which lights every line by its own time): the old song's lines go on to the end of the
 * fade while the next one already sings, and both are lit. Without it (the client's own lyrics screen, one current
 * line found by a binary search) the times only grow: the old lines end where the next song's name comes.
 *
 * Built by reflection, for both clients: exteraGram 13.2 (Line with words, background, voice, translation,
 * romanization; Lyrics with a translation language) and 13.1 (Line is time and text only). Static calls only.
 */
public final class LyricsJoin {

    private static final long LEAVE_MS = 8000;  // slow, as LyricFy scrolls a text without timings (BroNik 2026-12-13)
    private static final float LEAVE_RISE = 0.6f;  // of the lyrics view's height

    /**
     * The last song's lines drift up and away (the new song has no text, and their last line has ended): the text
     * rises slowly, evenly, and fades, the buttons over it (full screen, LyricFy's) only fade where they stand; then
     * done runs (the client shows its own state) and the views get their place back. A finger on the text stops it
     * (past(), stop()): the views come back softly and done does not run.
     */
    public static void leave(final ViewGroup host, final Runnable done) {
        leaveIn(host, done, LEAVE_MS, LEAVE_RISE);
    }

    /**
     * As leave(host, done), in ms, rising by rise of the view's height. A quick leave (under LEAVE_MS) speeds up as
     * it goes: the lines someone looked at fly off the screen once the look is over (BroNik 2026-12-13).
     */
    public static void leaveIn(final ViewGroup host, final Runnable done, final long ms, final float riseOf) {
        final List<View> moved = new ArrayList<>();
        final List<float[]> was = new ArrayList<>();
        final List<Boolean> rises = new ArrayList<>();
        for (int i = 0; i < host.getChildCount(); i++) {
            final View child = host.getChildAt(i);
            if (child.getVisibility() == View.VISIBLE && child.getAlpha() > 0.01f && child.getHeight() > 0) {
                moved.add(child);
                was.add(new float[]{child.getTranslationY(), child.getAlpha()});
                rises.add(child.getHeight() >= host.getHeight() * 0.5f);  // the text; a button is small
            }
        }
        if (moved.isEmpty()) {
            done.run();
            return;
        }
        final float rise = host.getHeight() * riseOf;
        final ValueAnimator animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(ms);
        animator.setInterpolator(ms < LEAVE_MS ? new android.view.animation.AccelerateInterpolator(1.5f)
                : new LinearInterpolator());
        animator.addUpdateListener(a -> {
            final float f = (float) a.getAnimatedValue();
            for (int i = 0; i < moved.size(); i++) {
                if (rises.get(i)) {
                    moved.get(i).setTranslationY(was.get(i)[0] - rise * f);
                }
                moved.get(i).setAlpha(was.get(i)[1] * (1f - f * f));  // clear at first, gone at the end
            }
        });
        animator.addListener(new AnimatorListenerAdapter() {
            private boolean cancelled;

            @Override
            public void onAnimationCancel(Animator animation) {
                cancelled = true;
            }

            @Override
            public void onAnimationEnd(Animator animation) {
                if (leaving == animation) {
                    leaving = null;
                }
                if (cancelled) {  // held: the text comes back, the last song's lines stay
                    for (int i = 0; i < moved.size(); i++) {
                        moved.get(i).animate().translationY(was.get(i)[0]).alpha(was.get(i)[1]).setDuration(COME_BACK_MS)
                                .setInterpolator(new DecelerateInterpolator()).start();
                    }
                    return;
                }
                try {
                    done.run();
                } finally {
                    for (int i = 0; i < moved.size(); i++) {
                        moved.get(i).setTranslationY(was.get(i)[0]);
                        moved.get(i).setAlpha(was.get(i)[1]);
                    }
                }
            }
        });
        leaving = animator;
        animator.start();
    }

    private static final long COME_BACK_MS = 400;
    private static final long BACK_MS = 3000;  // a let-go text is still looked at (LyricFy's pane waits as long)
    private static ValueAnimator leaving;
    private static boolean fingerDown;
    private static long backUntil;

    private static final View.OnTouchListener WATCH = (view, event) -> {
        final int action = event.getActionMasked();
        if (action == android.view.MotionEvent.ACTION_DOWN) {
            fingerDown = true;
            stop();
        } else if (action == android.view.MotionEvent.ACTION_UP || action == android.view.MotionEvent.ACTION_CANCEL) {
            fingerDown = false;
            backUntil = android.os.SystemClock.elapsedRealtime() + BACK_MS;
        }
        return false;  // the text scrolls as always
    };

    /**
     * The last song's lines are all the screen shows (the playing song has no text of its own, or not yet): a finger
     * on them stops their leave (BroNik 2026-12-13), and busy() says they are looked at till a while after it.
     */
    public static void past(final ViewGroup host, final boolean on) {
        for (int i = 0; i < host.getChildCount(); i++) {
            final View child = host.getChildAt(i);
            if (child.getHeight() >= host.getHeight() * 0.5f) {  // the text; a button is small
                child.setOnTouchListener(on ? WATCH : null);
            }
        }
        if (!on) {
            fingerDown = false;
            backUntil = 0;
        }
    }

    /** A finger is on the last song's lines, or was a moment ago. */
    public static boolean busy() {
        return fingerDown || android.os.SystemClock.elapsedRealtime() < backUntil;
    }

    /** The last song's lines are leaving (leave()). */
    public static boolean leaving() {
        return leaving != null;
    }

    /** The leave stops: the text comes back, done does not run. */
    public static void stop() {
        final ValueAnimator was = leaving;
        leaving = null;
        if (was != null) {
            was.cancel();
        }
    }

    private static final long BEFORE_FIRST_MS = 400;  // the name line comes at least this long before the next song sings

    private LyricsJoin() {
    }

    /**
     * A text without timings as a timed one for the endless text, or null: its lines spread evenly over the song
     * (as LyricFy scrolls such a text with the song's progress), each marked so LyricFy's pane never lights it.
     */
    public static Object spread(Object plain, long durationMs, String mark) {
        try {
            Class<?> lyricsClass = plain.getClass();
            Class<?> lineClass = Class.forName(lyricsClass.getName() + "$Line", false, lyricsClass.getClassLoader());
            Field textField = lineClass.getField("text");
            Constructor<?> make = lineClass.getDeclaredConstructor(long.class, String.class);
            make.setAccessible(true);
            List<?> lines = (List<?>) lyricsClass.getField("lines").get(plain);
            int count = lines.size();
            if (count == 0 || durationMs <= 0) {
                return null;
            }
            ArrayList<Object> out = new ArrayList<>();
            for (int i = 0; i < count; i++) {
                String text = (String) textField.get(lines.get(i));
                text = text == null ? "" : text;
                out.add(make.newInstance(durationMs * i / count, mark + text));  // blank lines too: the flow goes on
            }
            return build(lyricsClass, out, plain);
        } catch (Throwable error) {
            android.util.Log.w("SculptPlayer", "lyrics spread: " + error);
            return null;
        }
    }

    /**
     * Where the last line not starting with skip ends, ms on the text's clock: its last word's end where words are
     * timed, else its start and the text's usual gap between lines (at most 4 s). Long.MIN_VALUE: no such line.
     */
    public static long endOf(Object lyrics, String skip) {
        try {
            Class<?> lyricsClass = lyrics.getClass();
            Class<?> lineClass = Class.forName(lyricsClass.getName() + "$Line", false, lyricsClass.getClassLoader());
            Field timeField = lineClass.getField("time");
            Field textField = lineClass.getField("text");
            Field wordsField = null;
            try {
                wordsField = lineClass.getField("words");
            } catch (Throwable ignored) {
                // 13.1: no words
            }
            List<?> lines = (List<?>) lyricsClass.getField("lines").get(lyrics);
            Object last = null;
            long firstTime = Long.MIN_VALUE;
            int spoken = 0;
            for (Object line : lines) {
                String text = (String) textField.get(line);
                if (text == null || text.trim().isEmpty() || text.startsWith(skip)) {
                    continue;
                }
                if (firstTime == Long.MIN_VALUE) {
                    firstTime = timeField.getLong(line);
                }
                spoken++;
                last = line;
            }
            if (last == null) {
                return Long.MIN_VALUE;
            }
            long start = timeField.getLong(last);
            Object words = wordsField != null ? wordsField.get(last) : null;
            if (words != null && Array.getLength(words) > 0) {
                Object word = Array.get(words, Array.getLength(words) - 1);
                return word.getClass().getField("end").getLong(word);
            }
            long gap = spoken > 1 ? (start - firstTime) / (spoken - 1) : 4000;
            return start + Math.max(1000, Math.min(4000, gap));
        } catch (Throwable error) {
            android.util.Log.w("SculptPlayer", "lyrics end: " + error);
            return Long.MIN_VALUE;
        }
    }

    /**
     * The joined text, or null when this client's Lyrics cannot be built. second is the next song's text, or null
     * when it has none: then only the old lines are kept, up to the end of the fade, so the last of them stays.
     * switchAt and fadeEnd: where the songs change and where the old one is silent, on the result's clock.
     * firstMark goes before each of first's lines ("" for none): the last song's lines, which LyricFy's pane does not
     * let a tap go back to.
     */
    public static Object join(Object first, Object second, String divider,
                              long firstBase, long firstFrom, float firstRate,
                              long secondBase, long secondFrom, float secondRate,
                              long switchAt, long fadeEnd, boolean overlap, String firstMark) {
        try {
            Class<?> lyricsClass = first.getClass();
            ClassLoader loader = lyricsClass.getClassLoader();
            Class<?> lineClass = Class.forName(lyricsClass.getName() + "$Line", false, loader);
            Class<?> wordClass = null;
            try {
                wordClass = Class.forName(lyricsClass.getName() + "$Word", false, loader);
            } catch (ClassNotFoundException ignored) {
                // 13.1: no words
            }
            Field linesField = lyricsClass.getField("lines");
            Field timeField = lineClass.getField("time");
            Field textField = lineClass.getField("text");
            Constructor<?> full = widest(lineClass.getDeclaredConstructors(), long.class);
            Constructor<?> plain = lineClass.getDeclaredConstructor(long.class, String.class);
            plain.setAccessible(true);
            Copier copier = new Copier(lineClass, wordClass, full, plain, timeField, textField);
            float a = sane(firstRate);
            float b = secondRate > 0.25f && secondRate < 4f ? secondRate : 1f;

            List<?> nextLines = second != null ? (List<?>) linesField.get(second) : null;
            long dividerAt = -1;
            if (nextLines != null) {
                long sings = Long.MAX_VALUE;
                for (Object line : nextLines) {
                    if (!((String) textField.get(line)).isEmpty()) {
                        sings = secondBase + (long) (b * (timeField.getLong(line) - secondFrom));
                        break;
                    }
                }
                // halfway through the fade the old song is about as loud as the new one
                long half = switchAt + Math.max(0, fadeEnd - switchAt) / 2;
                dividerAt = Math.max(0, Math.min(half, overlap ? sings : sings - BEFORE_FIRST_MS));
            }
            long limit = fadeEnd;
            if (dividerAt >= 0 && !overlap) {
                limit = Math.min(limit, dividerAt);
            }

            ArrayList<Object> out = new ArrayList<>();
            long last = Long.MIN_VALUE;
            for (Object line : (List<?>) linesField.get(first)) {
                long time = timeField.getLong(line);
                long mapped = firstBase + (long) (a * (time - firstFrom));
                if (mapped >= limit && !out.isEmpty()) {
                    break;
                }
                // lines long before the switch keep their times, below 0: sung already. Folded onto 0 they all sang
                // at once in the new song's first moment, a flash down the old lines (BroNik 2026-12-13)
                // (with overlap a list joined before keeps its own order of times: the earlier change's overlap stays)
                if (!overlap) {
                    mapped = Math.max(last, mapped);
                }
                out.add(copier.moved(line, mapped, firstBase, firstFrom, a, firstMark));
                last = mapped;
            }
            if (nextLines != null) {
                long at = overlap ? dividerAt : Math.max(last, dividerAt);
                last = Math.max(last, at);
                out.add(plain.newInstance(at, divider));
                long floor = overlap ? 0 : at;
                for (Object line : nextLines) {
                    long mapped = Math.max(floor, secondBase + (long) (b * (timeField.getLong(line) - secondFrom)));
                    out.add(copier.moved(line, mapped, secondBase, secondFrom, b, ""));
                }
            }
            return build(lyricsClass, out, second != null ? second : first);
        } catch (Throwable error) {
            android.util.Log.w("SculptPlayer", "lyrics join: " + error);
            return null;
        }
    }

    private static float sane(float rate) {
        return rate > 0.25f && rate < 4f ? rate : 1f;
    }

    /** The constructor with the most parameters whose first one is first. */
    private static Constructor<?> widest(Constructor<?>[] constructors, Class<?> first) {
        Constructor<?> found = null;
        for (Constructor<?> c : constructors) {
            Class<?>[] types = c.getParameterTypes();
            if (types.length > 0 && types[0] == first && (found == null || types.length > found.getParameterTypes().length)) {
                found = c;
            }
        }
        if (found != null) {
            found.setAccessible(true);
        }
        return found;
    }

    /** Lyrics(lines, synced, instrumental, source, provider[, translationLanguage]), as the source text has them. */
    private static Object build(Class<?> lyricsClass, ArrayList<Object> lines, Object source) throws Exception {
        Constructor<?> c = widest(lyricsClass.getDeclaredConstructors(), ArrayList.class);
        if (c == null) {
            return null;
        }
        Class<?>[] types = c.getParameterTypes();
        Object[] args = new Object[types.length];
        args[0] = lines;
        int booleans = 0;
        for (int i = 1; i < types.length; i++) {
            if (types[i] == boolean.class) {
                args[i] = booleans++ == 0;  // synced, then not instrumental
            } else if (types[i] == int.class) {
                args[i] = 0;  // Lyrics.SOURCE_FILE: the joined text is never offered to be saved into a song's file
            } else if (types[i] == String.class) {
                args[i] = i == types.length - 1 && types.length >= 6 ? read(source, "translationLanguage") : read(source, "provider");
            }
        }
        return c.newInstance(args);
    }

    private static Object read(Object target, String name) {
        try {
            return target.getClass().getField(name).get(target);
        } catch (Throwable ignored) {
            return null;
        }
    }

    /** Copies of lines at another time, their words and backing line moved with them. */
    private static final class Copier {
        final Constructor<?> full;
        final Constructor<?> plain;
        final Field time;
        final Field text;
        final Field words;
        final Field background;
        final Field voice;
        final Field translation;
        final Field romanization;
        final Class<?> wordClass;
        Constructor<?> word;
        Field wordStart;
        Field wordEnd;
        Field wordFrom;
        Field wordTo;

        Copier(Class<?> lineClass, Class<?> wordClass, Constructor<?> full, Constructor<?> plain, Field time, Field text) {
            this.full = full != null && full.getParameterTypes().length == 7 ? full : null;
            this.plain = plain;
            this.time = time;
            this.text = text;
            this.wordClass = wordClass;
            this.words = field(lineClass, "words");
            this.background = field(lineClass, "background");
            this.voice = field(lineClass, "voice");
            this.translation = field(lineClass, "translation");
            this.romanization = field(lineClass, "romanization");
            if (wordClass != null) {
                try {
                    word = wordClass.getDeclaredConstructor(long.class, long.class, int.class, int.class);
                    word.setAccessible(true);
                    wordStart = wordClass.getField("start");
                    wordEnd = wordClass.getField("end");
                    wordFrom = wordClass.getField("from");
                    wordTo = wordClass.getField("to");
                } catch (Throwable ignored) {
                    word = null;
                }
            }
        }

        private static Field field(Class<?> c, String name) {
            try {
                return c.getField(name);
            } catch (Throwable ignored) {
                return null;
            }
        }

        /** The line at the new time; its words and backing line on the mapped clock: base + speed * (t - from).
         *  A line moved forward keeps its words where they are heard, the first ones before the line itself. */
        Object moved(Object line, long at, long base, long from, float speed, String mark) throws Exception {
            String words = (String) text.get(line);
            boolean marking = !mark.isEmpty() && words != null && !words.trim().isEmpty() && !words.startsWith(mark);
            if (base == from && speed == 1f && at == time.getLong(line) && !marking) {
                return line;  // on its own clock already
            }
            int shift = marking ? mark.length() : 0;  // the words' places in the text move with the mark
            if (marking) {
                words = mark + words;
            }
            if (full == null || this.words == null) {
                return plain.newInstance(at, words);
            }
            Object old = this.words.get(line);
            Object moved = null;
            if (old != null && word != null) {
                int count = Array.getLength(old);
                moved = Array.newInstance(wordClass, count);
                for (int i = 0; i < count; i++) {
                    Object w = Array.get(old, i);
                    Array.set(moved, i, word.newInstance(base + (long) (speed * (wordStart.getLong(w) - from)),
                            base + (long) (speed * (wordEnd.getLong(w) - from)), wordFrom.getInt(w) + shift,
                            wordTo.getInt(w) + shift));
                }
            }
            Object back = background != null ? background.get(line) : null;
            Object backMoved = null;
            if (back != null) {
                long backAt = Math.max(at, base + (long) (speed * (time.getLong(back) - from)));
                backMoved = moved(back, backAt, base, from, speed, "");
            }
            return full.newInstance(at, words, moved, backMoved,
                    voice != null ? voice.getInt(line) : 0,
                    translation != null ? translation.get(line) : null,
                    romanization != null ? romanization.get(line) : null);
        }
    }
}
