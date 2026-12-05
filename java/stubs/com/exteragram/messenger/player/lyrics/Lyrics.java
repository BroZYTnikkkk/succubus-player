// Compile-time stand-in for exteraGram 13.2's Lyrics: only the public fields the lyrics module reads. Never packed.
// The fields are neither final nor initialized: javac would fold a final constant into the caller instead of reading it.
// Fields are neither final nor initialized: javac would fold a final constant into the caller instead of reading it.
package com.exteragram.messenger.player.lyrics;

import java.util.ArrayList;

public final class Lyrics {
    public static final int VOICE_MAIN = 0;
    public static final int VOICE_SECOND = 1;

    public static final class Word {
        public long start;
        public long end;
        public int from;
        public int to;
    }

    public static final class Line {
        public long time;
        public String text;
        public Word[] words;
        public Line background;
        public int voice;
        public String translation;
        public String romanization;

        public long getEnd() {
            return 0;
        }
    }

    public ArrayList<Line> lines;
    public boolean synced;
    public boolean timedWords;
    public boolean instrumental;
    public String provider;
}
