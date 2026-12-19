// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.widget.OverScroller;

import org.telegram.messenger.MessageObject;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;

/**
 * What a large popup player (sculpt.Popup) shows under its seek bar: the lyrics or the queue, small,
 * drawn on the card's own canvas. A pane knows its place, scrolls under the finger and goes back to the sung line or
 * the playing song a moment after the finger left it.
 */
abstract class PopupPane {
    private static final long HOLD_MS = 3500;  // after a scroll by hand, before it follows the music again

    final Popup host;
    final float dp;
    final RectF at = new RectF();  // in the card
    final TextPaint text = new TextPaint(TextPaint.ANTI_ALIAS_FLAG);
    float scroll;
    float most;
    private final OverScroller fling;
    private long heldAt;
    private long lastFrame;
    private boolean jump = true;
    float dt;  // seconds since the last frame
    boolean follows;  // it goes by itself now, not under the finger
    private final Paint rub = new Paint();
    private final Matrix matrix = new Matrix();

    PopupPane(Popup host, float dp) {
        this.host = host;
        this.dp = dp;
        fling = new OverScroller(host.getContext());
        // nothing at all is left of the first tenth: a letter cut by the very edge would show as a line of pixels
        rub.setShader(new LinearGradient(0f, 0f, 0f, 1f, new int[]{0xFF000000, 0xFF000000, 0x70000000, 0},
                new float[]{0f, 0.12f, 0.55f, 1f}, Shader.TileMode.CLAMP));
        rub.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_OUT));
    }

    /** Draws what it holds, clipped to its place; alpha 0..1. True while it wants the next frame. */
    final boolean draw(Canvas canvas, float alpha) {
        if (at.height() < 8f * dp || at.width() < 8f * dp || alpha < 0.02f) {
            lastFrame = 0;
            return false;
        }
        long now = SystemClock.uptimeMillis();
        dt = lastFrame == 0 || now - lastFrame > 200 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
        lastFrame = now;
        at.set((float) Math.floor(at.left), (float) Math.floor(at.top), (float) Math.ceil(at.right),
                (float) Math.ceil(at.bottom));
        int saved = canvas.saveLayer(at, null);
        measure();
        boolean moving = false;
        follows = false;
        if (fling.computeScrollOffset()) {
            scroll = fling.getCurrY();
            moving = true;
        } else if (now - heldAt > HOLD_MS) {
            float target = Math.max(0f, Math.min(most, wanted()));
            follows = !jump;
            if (jump) {
                scroll = target;
                jump = false;
            } else if (Math.abs(target - scroll) > 0.5f) {
                scroll += (target - scroll) * (1f - (float) Math.exp(-dt * 8f));
                moving = true;
            } else {
                scroll = target;
            }
        }
        scroll = Math.max(0f, Math.min(most, scroll));
        moving |= paint(canvas, alpha);
        fade(canvas);
        canvas.restoreToCount(saved);
        if (!moving) {
            lastFrame = 0;
        }
        return moving;
    }

    /** Another song or another list: the next frame stands at the right place at once. */
    final void fresh() {
        jump = true;
        heldAt = 0;
        fling.abortAnimation();
    }

    final void hold() {
        fling.abortAnimation();
        heldAt = SystemClock.uptimeMillis();
    }

    final void drag(float dy) {
        scroll = Math.max(0f, Math.min(most, scroll - dy));
        heldAt = SystemClock.uptimeMillis();
    }

    final void thrown(float speed) {
        heldAt = SystemClock.uptimeMillis();
        fling.fling(0, Math.round(scroll), 0, Math.round(-speed), 0, 0, 0, Math.round(most));
    }

    final void follow() {
        heldAt = 0;
    }

    /** What is drawn fades out at the ends where there is more, instead of being cut. */
    private void fade(Canvas canvas) {
        float edge = Math.min(20f * dp, at.height() / 5f);
        fade(canvas, edge, Math.min(1f, scroll / edge), Math.min(1f, (most - scroll) / edge));
    }

    final void fade(Canvas canvas, float edge, float above, float below) {
        if (above > 0.01f) {
            matrix.setScale(1f, edge);
            matrix.postTranslate(0f, at.top);
            strip(canvas, at.top - 2f, at.top + edge, above);
        }
        if (below > 0.01f) {
            matrix.setScale(1f, -edge);
            matrix.postTranslate(0f, at.bottom);
            strip(canvas, at.bottom - edge, at.bottom + 2f, below);
        }
    }

    /** Reaches past the pane: at a fractional place its last row of pixels would be left half erased. */
    private void strip(Canvas canvas, float top, float bottom, float strength) {
        rub.getShader().setLocalMatrix(matrix);
        rub.setAlpha(Math.round(255 * strength));
        canvas.drawRect(at.left - 1f, top, at.right + 1f, bottom, rub);
    }

    final void message(Canvas canvas, String words, float alpha) {
        most = 0f;
        if (words == null) {
            return;
        }
        text.setTextAlign(TextPaint.Align.CENTER);
        text.setTextSize(12f * dp);
        text.setFakeBoldText(false);
        text.setColor(Popup.white(0.6f * alpha));
        CharSequence line = TextUtils.ellipsize(words, text, at.width() - 12f * dp, TextUtils.TruncateAt.END);
        canvas.drawText(line, 0, line.length(), at.centerX(), at.centerY() - (text.ascent() + text.descent()) / 2f, text);
        text.setTextAlign(TextPaint.Align.LEFT);
    }

    /** Lays the contents out for the place it has now and sets `most`. */
    abstract void measure();

    /** Where it would stand by itself. */
    abstract float wanted();

    /** True while something in it moves. */
    abstract boolean paint(Canvas canvas, float alpha);

    /** False when there was nothing to touch. */
    abstract boolean tap(float x, float y);

    // -- the lyrics

    static final class Words extends PopupPane {
        private static final int NONE = 0;
        private static final int LOOKING = 1;
        private static final int READY = 2;
        private static final int MISSING = 3;
        private StaticLayout[] measured;
        private float tallest;  // px, the highest of the lines
        private static final float LINE_AT = 0.44f;  // of the pane's height: where the sung line's middle stands

        private int state = NONE;
        private long[] times = new long[0];
        private String[] lines = new String[0];
        private StaticLayout[] laid = new StaticLayout[0];
        private float[] tops = new float[0];
        private float[] lit = new float[0];  // each line's light, easing to 1 for the sung one
        private boolean plain;  // no timings: the text only goes along with the song
        private int laidWidth;
        private float laidSize;
        private int laidAlign;
        private int current = -1;
        private float[] own = new float[0];  // each line's own scroll: the lower ones come a little later
        private long[][] wordAt = new long[0][];  // start and end of each word, in turn; null: the line has no times
        private int[][] wordIn = new int[0][];  // and its letters, from and to
        private float[][] wordX = new float[0][];  // the row and the two ends of each, found when it is first sung
        private String marked;
        private final Matrix sweep = new Matrix();
        private final LinearGradient lighting = new LinearGradient(0f, 0f, 1f, 0f, 0xFFFFFFFF, 0x66FFFFFF,
                Shader.TileMode.CLAMP);
        float size;  // px of the letters
        int align;  // 0 left, 1 center, 2 right

        Words(Popup host, float dp) {
            super(host, dp);
        }

        boolean wants() {
            return state == NONE;
        }

        void looking() {
            state = LOOKING;
        }

        void forget() {
            state = NONE;
            times = new long[0];
            lines = new String[0];
            laid = new StaticLayout[0];
            current = -1;
            marked = null;
            fresh();
        }

        /** lyrics: the client's Lyrics (its `lines`, each a time and a text) or null. mark: starts an untimed line. */
        void take(Object lyrics, String mark) {
            forget();
            state = MISSING;
            if (lyrics == null) {
                return;
            }
            try {
                List<?> all = (List<?>) lyrics.getClass().getField("lines").get(lyrics);
                ArrayList<Long> when = new ArrayList<>();
                ArrayList<String> what = new ArrayList<>();
                ArrayList<Object> whose = new ArrayList<>();
                Field time = null;
                Field words = null;
                plain = false;
                for (Object line : all) {
                    if (time == null) {
                        time = line.getClass().getField("time");
                        words = line.getClass().getField("text");
                    }
                    String value = (String) words.get(line);
                    if (value == null) {
                        continue;
                    }
                    if (value.startsWith(mark)) {
                        plain = true;
                        value = value.substring(mark.length());
                    }
                    value = value.trim();
                    if (value.isEmpty()) {
                        continue;
                    }
                    when.add(time.getLong(line));
                    what.add(value);
                    whose.add(line);
                }
                if (what.isEmpty()) {
                    return;
                }
                hold(when, what);
                for (int i = 0; i < lines.length; i++) {
                    readWords(i, whose.get(i));
                }
            } catch (Throwable error) {
                android.util.Log.w("SculptPlayer", "popup lyrics: " + error, error);
            }
        }

        /** exteraGram 13.2 has the words' times in its lines; 13.1 has not: LyricFy's text comes by marked(). */
        private void readWords(int index, Object line) {
            try {
                List<?> all = (List<?>) line.getClass().getField("words").get(line);
                if (all == null || all.isEmpty()) {
                    return;
                }
                String whole = (String) line.getClass().getField("text").get(line);
                int cut = whole.indexOf(lines[index]);
                long[] when = new long[all.size() * 2];
                int[] where = new int[all.size() * 2];
                for (int i = 0; i < all.size(); i++) {
                    Object word = all.get(i);
                    Class<?> kind = word.getClass();
                    when[2 * i] = ((Number) kind.getField("start").get(word)).longValue();
                    when[2 * i + 1] = ((Number) kind.getField("end").get(word)).longValue();
                    where[2 * i] = ((Number) kind.getField("from").get(word)).intValue() - cut;
                    where[2 * i + 1] = ((Number) kind.getField("to").get(word)).intValue() - cut;
                }
                putWords(index, when, where);
            } catch (Throwable ignored) {
                // a line without words
            }
        }

        private void putWords(int index, long[] when, int[] where) {
            int size = lines[index].length();
            for (int i = 0; i < where.length; i++) {
                where[i] = Math.max(0, Math.min(size, where[i]));
            }
            wordAt[index] = when;
            wordIn[index] = where;
            wordX[index] = null;
        }

        /**
         * LyricFy's text. Enhanced LRC: "[mm:ss.xx]<mm:ss.xx>word <mm:ss.xx>word<mm:ss.xx>", or "[mm:ss.xx]words" for a
         * line without its words' times. False when nothing can be read from it: what was shown stays.
         */
        boolean marked(String lrc) {
            if (lrc.equals(marked) && state == READY) {
                return true;
            }
            ArrayList<Long> starts = new ArrayList<>();
            ArrayList<String> what = new ArrayList<>();
            ArrayList<ArrayList<long[]>> whole = new ArrayList<>();
            for (String line : lrc.split("\n")) {
                int open = line.indexOf(']');
                long start = open < 0 ? -1 : stamp(line.substring(1, open));
                if (start < 0) {
                    continue;
                }
                ArrayList<Long> when = new ArrayList<>();
                ArrayList<Integer> where = new ArrayList<>();
                StringBuilder words = new StringBuilder();
                int at = open + 1;
                while (at < line.length()) {
                    int mark = line.indexOf('<', at);
                    int end = mark < 0 ? -1 : line.indexOf('>', mark);
                    if (end < 0) {
                        words.append(line, at, line.length());
                        break;
                    }
                    words.append(line, at, mark);
                    long ms = stamp(line.substring(mark + 1, end));
                    if (ms < 0) {
                        words.append(line, mark, end + 1);  // it was not a mark
                    } else {
                        when.add(ms);
                        where.add(words.length());
                    }
                    at = end + 1;
                }
                String bare = words.toString().trim();
                if (bare.isEmpty()) {
                    continue;
                }
                int cut = words.indexOf(bare);
                ArrayList<long[]> all = new ArrayList<>();
                for (int i = 0; i < when.size(); i++) {
                    int a = Math.max(0, where.get(i) - cut);
                    int b = Math.min((i + 1 < where.size() ? where.get(i + 1) : words.length()) - cut, bare.length());
                    while (b > a && bare.charAt(b - 1) == ' ') {
                        b--;
                    }
                    if (b > a) {
                        all.add(new long[]{when.get(i), i + 1 < when.size() ? when.get(i + 1) : when.get(i) + 400, a, b});
                    }
                }
                starts.add(start);
                what.add(bare);
                whole.add(all);
            }
            if (what.isEmpty()) {
                return false;
            }
            forget();
            marked = lrc;
            plain = false;
            hold(starts, what);
            for (int i = 0; i < lines.length; i++) {
                ArrayList<long[]> all = whole.get(i);
                if (all.isEmpty()) {
                    continue;
                }
                long[] one = new long[all.size() * 2];
                int[] two = new int[all.size() * 2];
                for (int k = 0; k < all.size(); k++) {
                    one[2 * k] = all.get(k)[0];
                    one[2 * k + 1] = all.get(k)[1];
                    two[2 * k] = (int) all.get(k)[2];
                    two[2 * k + 1] = (int) all.get(k)[3];
                }
                putWords(i, one, two);
            }
            return true;
        }

        private void hold(ArrayList<Long> when, ArrayList<String> what) {
            times = new long[when.size()];
            for (int i = 0; i < times.length; i++) {
                times[i] = when.get(i);
            }
            lines = what.toArray(new String[0]);
            lit = new float[lines.length];
            own = new float[lines.length];
            wordAt = new long[lines.length][];
            wordIn = new int[lines.length][];
            wordX = new float[lines.length][];
            laidWidth = 0;
            state = READY;
        }

        private static long stamp(String value) {
            try {
                int colon = value.indexOf(':');
                return Math.round((Integer.parseInt(value.substring(0, colon)) * 60
                        + Double.parseDouble(value.substring(colon + 1))) * 1000);
            } catch (RuntimeException e) {
                return -1;
            }
        }

        /** The song is at ms: true when another line is sung now. */
        boolean at(long ms) {
            int found = -1;
            for (int i = 0; i < times.length && times[i] <= ms + 120; i++) {
                found = i;
            }
            if (found == current) {
                return false;
            }
            current = found;
            return true;
        }

        /** Milliseconds of the song until the next line, 0 when there is none. */
        long next(long ms) {
            int after = current + 1;
            return after < times.length ? Math.max(1, times[after] - 120 - ms) : 0;
        }

        @Override
        void measure() {
            int width = Math.max(1, Math.round(at.width()));
            float letters = Math.max(1f, size);
            if (state != READY || laidWidth == width && laidSize == letters && laidAlign == align) {
                return;
            }
            laidWidth = width;
            laidSize = letters;
            laidAlign = align;
            wordX = new float[lines.length][];
            text.setTextSize(letters);
            text.setFakeBoldText(true);  // all lines as bold as the sung one: it gets lit, nothing is laid out again
            laid = new StaticLayout[lines.length];
            tops = new float[lines.length];
            float y = 0f;
            Layout.Alignment side = align == 1 ? Layout.Alignment.ALIGN_CENTER
                    : align == 2 ? Layout.Alignment.ALIGN_OPPOSITE : Layout.Alignment.ALIGN_NORMAL;
            for (int i = 0; i < lines.length; i++) {
                laid[i] = StaticLayout.Builder.obtain(lines[i], 0, lines[i].length(), text, width)
                        .setAlignment(side).setIncludePad(false).setLineSpacing(0f, 1.05f).build();
                tops[i] = y;
                y += laid[i].getHeight() + letters * 0.45f;
            }
            most = Math.max(0f, y - letters * 0.45f);
        }

        /** The sung line stands a little above the middle: what comes next matters more. */
        @Override
        float wanted() {
            if (state != READY || laid.length == 0) {
                return 0f;
            }
            int line = Math.max(0, current);
            float tall = laid[line].getHeight();
            float most = at.height() - 2f * margin();
            if (tall <= most) {
                return tops[line] + tall / 2f;
            }
            // a line taller than the card goes by as it is sung: from its first row at the top to its last at the bottom
            float from = tops[line] + lineAt() - margin();
            return Popup.between(tops[line] + sung(line) * tall, from, from + tall - most);
        }

        /** Where the sung line's middle stands, px from the pane's top: in a low pane right under the edge, else a hole is left there. */
        private float lineAt() {
            if (laid != measured) {
                measured = laid;
                tallest = 0f;
                for (StaticLayout line : laid) {
                    tallest = Math.max(tallest, line == null ? 0f : line.getHeight());
                }
            }
            float usual = at.height() * LINE_AT;
            float high = margin() + tallest / 2f;
            float room = Popup.between((at.height() / dp - 100f) / 80f, 0f, 1f);
            return Math.min(usual, high + (usual - high) * room);
        }

        /** px at the ends of the pane a line that is taller than it keeps clear: the fade is there. */
        private float margin() {
            return Math.min(10f * dp, at.height() / 8f);
        }

        /** How much of the line has been sung, 0..1, by its words' times or by its own. */
        private float sung(int line) {
            if (line != current) {
                return 0f;
            }
            long ms = host.songMs() + 60;
            float[] words = wordAt[line] != null && Popup.opt("lyric_motion", 1) != 0 ? places(line) : null;
            StaticLayout layout = laid[line];
            if (words != null) {
                long[] when = wordAt[line];
                int word = 0;
                for (int i = 0; i < when.length / 2 && when[2 * i] <= ms; i++) {
                    word = i;
                }
                int row = (int) words[3 * word];
                float part = Popup.between(words[3 * word + 1] / Math.max(1f, at.width()), 0f, 1f);
                return (row + part) / layout.getLineCount();
            }
            long room = line + 1 < times.length ? times[line + 1] - times[line] : Long.MAX_VALUE;
            long sings = Math.min(room, 600 + lines[line].length() * 130L);  // a break may follow the line
            return Popup.between((ms - times[line]) / (float) Math.max(1, sings), 0f, 1f);
        }

        /** The sung line does not fit: the pane moves all the time it is sung. */
        private boolean passes() {
            return !plain && current >= 0 && current < laid.length && !host.stands()
                    && laid[current].getHeight() > at.height() - 2f * margin() && sung(current) < 1f;
        }

        private float top(int line) {
            return at.top + lineAt() + tops[line] - own[line];
        }

        /** Where each word of the line stands; null when its letters do not simply go from left to right. */
        private float[] places(int line) {
            if (wordX[line] == null) {
                StaticLayout layout = laid[line];
                int[] where = wordIn[line];
                float[] found = new float[where.length / 2 * 3];
                for (int i = 0; i < where.length / 2; i++) {
                    int row = layout.getLineForOffset(where[2 * i]);
                    int to = where[2 * i + 1];
                    boolean over = to >= layout.getLineVisibleEnd(row);
                    found[3 * i] = layout.getParagraphDirection(row) < 0 ? -1f : row;
                    found[3 * i + 1] = layout.getPrimaryHorizontal(where[2 * i]);
                    found[3 * i + 2] = over ? layout.getLineRight(row) : layout.getPrimaryHorizontal(to);
                }
                wordX[line] = found;
            }
            return wordX[line].length == 0 || wordX[line][0] < 0f ? null : wordX[line];
        }

        /** The sung line with the light going through its words. True while it goes. */
        private boolean sing(Canvas canvas, int line, float alpha, float[] words) {
            StaticLayout layout = laid[line];
            long[] when = wordAt[line];
            long ms = host.songMs() + 60;
            int word = -1;
            for (int i = 0; i < when.length / 2 && when[2 * i] <= ms; i++) {
                word = i;
            }
            float soft = laidSize * 0.9f;
            int sungRow = word < 0 ? 0 : (int) words[3 * word];
            float edge = -soft;
            if (word >= 0) {
                float part = Popup.between((ms - when[2 * word]) / (float) Math.max(60, when[2 * word + 1]
                        - when[2 * word]), 0f, 1f);
                // the soft edge comes in with the row's first word and is gone with its last one
                boolean first = word == 0 || (int) words[3 * word - 3] != sungRow;
                float from = words[3 * word + 1] - (first ? soft : 0f);
                edge = from + (words[3 * word + 2] - from) * part;
            }
            text.setShader(lighting);
            text.setColor(Popup.white(alpha));
            for (int row = 0; row < layout.getLineCount(); row++) {
                float x = row < sungRow ? at.width() + soft : row > sungRow ? -soft : edge;
                sweep.setScale(soft, 1f);
                sweep.postTranslate(x, 0f);
                lighting.setLocalMatrix(sweep);
                int saved = canvas.save();
                canvas.clipRect(-soft, layout.getLineTop(row), at.width() + soft, layout.getLineBottom(row));
                layout.draw(canvas);
                canvas.restoreToCount(saved);
            }
            text.setShader(null);
            return !host.stands() && ms < when[when.length - 1];
        }

        @Override
        boolean paint(Canvas canvas, float alpha) {
            if (state != READY) {
                message(canvas, Popup.word(state == MISSING ? "no_lyrics" : "looking"), alpha);
                return false;
            }
            boolean moves = Popup.opt("lyric_motion", 1) != 0;
            boolean turning = false;
            boolean sings = false;
            text.setTextSize(laidSize);
            text.setFakeBoldText(true);
            for (int i = 0; i < laid.length; i++) {
                float target = plain ? 0.75f : i == current ? 1f : 0f;
                if (moves && Math.abs(target - lit[i]) > 0.01f) {
                    lit[i] += (target - lit[i]) * (1f - (float) Math.exp(-dt * 9f));
                    turning = true;
                } else {
                    lit[i] = target;
                }
                float behind = scroll - own[i];
                if (!moves || !follows || Math.abs(behind) < 0.5f || Math.abs(behind) > at.height() * 1.5f) {
                    own[i] = scroll;
                } else {
                    float late = Math.max(0, Math.min(5, i - current));
                    own[i] += behind * (1f - (float) Math.exp(-dt * 22f / (1f + 0.55f * late)));
                    turning = true;
                }
                float y = top(i);
                float height = laid[i].getHeight();
                if (y > at.bottom || y + height < at.top) {
                    continue;
                }
                int saved = canvas.save();
                canvas.translate(at.left, y);
                if (moves && !plain) {  // the sung line comes nearer
                    float scale = 0.94f + 0.06f * lit[i];
                    float pivot = align == 1 ? at.width() / 2f : align == 2 ? at.width() : 0f;
                    canvas.scale(scale, scale, pivot, height / 2f);
                }
                float[] words = moves && i == current && wordAt[i] != null ? places(i) : null;
                if (words != null) {
                    sings |= sing(canvas, i, alpha, words);
                } else {
                    text.setColor(Popup.white(alpha * (0.4f + 0.6f * lit[i])));
                    laid[i].draw(canvas);
                }
                canvas.restoreToCount(saved);
            }
            if (sings || passes()) {
                host.again();
            }
            return turning;
        }

        @Override
        boolean tap(float x, float y) {
            if (state != READY || plain) {
                return false;
            }
            for (int i = 0; i < laid.length; i++) {
                float top = top(i) - laidSize * 0.25f;
                if (y >= top && y < top + laid[i].getHeight() + laidSize * 0.5f) {
                    host.seekMs(times[i]);
                    follow();
                    return true;
                }
            }
            return false;
        }
    }

    // -- the queue

    static final class Queue extends PopupPane {
        private static final float ROW = 34f;

        private List<?> songs;  // MediaController's own list: it is always as the queue is
        private boolean backwards;  // it is walked towards its start
        private int playing = -1;
        private int count;
        private final HashMap<Object, CharSequence[]> names = new HashMap<>();
        private int namesWidth;

        Queue(Popup host, float dp) {
            super(host, dp);
        }

        boolean wants() {
            return songs == null;
        }

        void take(List<?> songs, boolean backwards) {
            this.songs = songs;
            this.backwards = backwards;
            names.clear();
            find();
            fresh();
        }

        /** The song changed: the list stays, its lit row moves. */
        void find() {
            playing = -1;
            count = songs == null ? 0 : songs.size();
            MessageObject song = host.song();
            if (song == null) {
                return;
            }
            for (int i = 0; i < count; i++) {
                Object row = songs.get(place(i));
                if (row == song || row instanceof MessageObject && ((MessageObject) row).getId() == song.getId()
                        && ((MessageObject) row).getDialogId() == song.getDialogId()) {
                    playing = i;
                    return;
                }
            }
        }

        private int place(int row) {
            return backwards ? count - 1 - row : row;
        }

        private float row() {
            return ROW * dp;
        }

        @Override
        void measure() {
            if (songs != null && songs.size() != count) {
                find();
            }
            most = Math.max(0f, count * row() - at.height());
        }

        /** The playing song at the top with what comes after it, one played song over it when there is room. */
        @Override
        float wanted() {
            float above = at.height() > 4f * row() ? row() : 0f;
            return Math.max(0, playing) * row() - above;
        }

        @Override
        boolean paint(Canvas canvas, float alpha) {
            if (count == 0) {
                message(canvas, Popup.word("no_queue"), alpha);
                return false;
            }
            int width = Math.round(at.width());
            if (namesWidth != width || names.size() > 300) {
                namesWidth = width;
                names.clear();
            }
            int first = Math.max(0, (int) (scroll / row()));
            for (int i = first; i < count; i++) {
                float top = at.top + i * row() - scroll;
                if (top > at.bottom) {
                    break;
                }
                Object song = songs.get(place(i));
                if (!(song instanceof MessageObject)) {
                    continue;
                }
                boolean now = i == playing;
                if (now) {
                    host.plate(canvas, at.left, top + dp, at.right, top + row() - dp, 9f * dp, alpha);
                }
                CharSequence[] name = names.get(song);
                float inside = at.width() - 16f * dp;
                if (name == null) {
                    String title = ((MessageObject) song).getMusicTitle();
                    String artist = ((MessageObject) song).getMusicAuthor();
                    text.setFakeBoldText(true);
                    text.setTextSize(12.5f * dp);
                    CharSequence one = TextUtils.ellipsize(title == null ? "" : title, text, inside, TextUtils.TruncateAt.END);
                    text.setFakeBoldText(false);
                    text.setTextSize(10.5f * dp);
                    CharSequence two = TextUtils.ellipsize(artist == null ? "" : artist, text, inside, TextUtils.TruncateAt.END);
                    name = new CharSequence[]{one, two};
                    names.put(song, name);
                }
                text.setFakeBoldText(true);
                text.setTextSize(12.5f * dp);
                text.setColor(now ? host.lit(alpha) : Popup.white(alpha * (i < playing ? 0.5f : 0.95f)));
                canvas.drawText(name[0], 0, name[0].length(), at.left + 8f * dp, top + 15f * dp, text);
                text.setFakeBoldText(false);
                text.setTextSize(10.5f * dp);
                text.setColor(Popup.white(alpha * (i < playing ? 0.35f : 0.6f)));
                canvas.drawText(name[1], 0, name[1].length(), at.left + 8f * dp, top + 28f * dp, text);
            }
            return false;
        }

        @Override
        boolean tap(float x, float y) {
            int row = (int) ((y - at.top + scroll) / row());
            if (row >= 0 && row < count && row != playing) {
                host.send(Popup.JUMP, place(row), 0);
                follow();
            }
            return row >= 0 && row < count;
        }
    }
}
