// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import java.lang.reflect.Array;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;

/**
 * One text for a crossfade (AutoMix): the lines of the song that fades out, timed on the clock of the song that
 * comes in, then a line with the next song's name, then the next song's own lines. The client's lyrics screen and
 * LyricFy's pane follow the playing song's position, and at the switch that is already the next song, so the old
 * lines move onto its clock: an old line at oldTime is heard at newAt + rate * (oldTime - oldAt).
 *
 * Built by reflection, for both clients: exteraGram 13.2 (Line with words, background, voice, translation,
 * romanization; Lyrics with a translation language) and 13.1 (Line is time and text only). Static calls only.
 */
public final class LyricsJoin {
    private static final long BEFORE_FIRST_MS = 400;  // the name line comes at least this long before the next song sings

    private LyricsJoin() {
    }

    /**
     * The joined text, or null when this client's Lyrics cannot be built. after is the next song's text, or null
     * when it has none: then only the old lines are kept, up to the end of the fade, so the last of them stays.
     */
    public static Object join(Object before, Object after, String divider, long oldAt, long newAt, float rate, long fadeMs) {
        try {
            Class<?> lyricsClass = before.getClass();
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

            float speed = rate > 0.5f && rate < 2f ? rate : 1f;
            List<?> newLines = after != null ? (List<?>) linesField.get(after) : null;
            long fadeEnd = newAt + (long) (speed * Math.max(0, fadeMs));
            long dividerAt = -1;
            if (newLines != null) {
                long first = Long.MAX_VALUE;
                for (Object line : newLines) {
                    if (!((String) textField.get(line)).isEmpty()) {
                        first = timeField.getLong(line);
                        break;
                    }
                }
                // the old song is about as loud as the new one halfway through the fade
                dividerAt = Math.max(0, Math.min(newAt + (long) (speed * Math.max(0, fadeMs) / 2), first - BEFORE_FIRST_MS));
            }
            long limit = dividerAt >= 0 ? Math.min(dividerAt, fadeEnd) : fadeEnd;

            ArrayList<Object> out = new ArrayList<>();
            long last = 0;
            for (Object line : (List<?>) linesField.get(before)) {
                long time = timeField.getLong(line);
                long mapped = newAt + (long) (speed * (time - oldAt));
                if (mapped >= limit && !out.isEmpty()) {
                    break;
                }
                // lines long before the switch fold onto the start, in their order: only the one sung at the switch
                // is ever current there, and its words are heard after the switch
                mapped = Math.max(last, Math.max(0, mapped));
                out.add(copier.moved(line, mapped, newAt, oldAt, speed));
                last = mapped;
            }
            if (newLines != null) {
                out.add(plain.newInstance(Math.max(last, dividerAt), divider));
                for (Object line : newLines) {
                    long time = timeField.getLong(line);
                    out.add(time >= dividerAt ? line : copier.moved(line, dividerAt, 0, 0, 1f));
                }
            }
            Object source = after != null ? after : before;
            return build(lyricsClass, out, source);
        } catch (Throwable error) {
            android.util.Log.w("SculptPlayer", "lyrics join: " + error);
            return null;
        }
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
         *  A line folded forward keeps its words where they are heard, the first ones before the line itself. */
        Object moved(Object line, long at, long base, long from, float speed) throws Exception {
            String words = (String) text.get(line);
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
                            base + (long) (speed * (wordEnd.getLong(w) - from)), wordFrom.getInt(w), wordTo.getInt(w)));
                }
            }
            Object back = background != null ? background.get(line) : null;
            Object backMoved = null;
            if (back != null) {
                long backAt = Math.max(at, base + (long) (speed * (time.getLong(back) - from)));
                backMoved = moved(back, backAt, base, from, speed);
            }
            return full.newInstance(at, words, moved, backMoved,
                    voice != null ? voice.getInt(line) : 0,
                    translation != null ? translation.get(line) : null,
                    romanization != null ? romanization.get(line) : null);
        }
    }
}
