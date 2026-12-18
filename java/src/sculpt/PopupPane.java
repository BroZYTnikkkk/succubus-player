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
    private final Paint rub = new Paint();
    private final Matrix matrix = new Matrix();

    PopupPane(Popup host, float dp) {
        this.host = host;
        this.dp = dp;
        fling = new OverScroller(host.getContext());
        rub.setShader(new LinearGradient(0f, 0f, 0f, 1f, 0xFF000000, 0, Shader.TileMode.CLAMP));
        rub.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_OUT));
    }

    /** Draws what it holds, clipped to its place; alpha 0..1. True while it wants the next frame. */
    final boolean draw(Canvas canvas, float alpha) {
        if (at.height() < 8f * dp || at.width() < 8f * dp || alpha < 0.02f) {
            lastFrame = 0;
            return false;
        }
        long now = SystemClock.uptimeMillis();
        float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
        lastFrame = now;
        int saved = canvas.saveLayer(at, null);
        measure();
        boolean moving = false;
        if (fling.computeScrollOffset()) {
            scroll = fling.getCurrY();
            moving = true;
        } else if (now - heldAt > HOLD_MS) {
            float target = Math.max(0f, Math.min(most, wanted()));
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
        paint(canvas, alpha);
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
        float edge = Math.min(16f * dp, at.height() / 6f);
        float above = Math.min(1f, scroll / edge);
        float below = Math.min(1f, (most - scroll) / edge);
        if (above > 0.01f) {
            matrix.setScale(1f, edge);
            matrix.postTranslate(0f, at.top);
            strip(canvas, at.top, at.top + edge, above);
        }
        if (below > 0.01f) {
            matrix.setScale(1f, -edge);
            matrix.postTranslate(0f, at.bottom);
            strip(canvas, at.bottom - edge, at.bottom, below);
        }
    }

    private void strip(Canvas canvas, float top, float bottom, float strength) {
        rub.getShader().setLocalMatrix(matrix);
        rub.setAlpha(Math.round(255 * strength));
        canvas.drawRect(at.left, top, at.right, bottom, rub);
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

    abstract void paint(Canvas canvas, float alpha);

    abstract void tap(float x, float y);

    // -- the lyrics

    static final class Words extends PopupPane {
        private static final int NONE = 0;
        private static final int LOOKING = 1;
        private static final int READY = 2;
        private static final int MISSING = 3;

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
        private long paintedAt;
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
                }
                if (what.isEmpty()) {
                    return;
                }
                times = new long[when.size()];
                for (int i = 0; i < times.length; i++) {
                    times[i] = when.get(i);
                }
                lines = what.toArray(new String[0]);
                lit = new float[lines.length];
                laidWidth = 0;
                state = READY;
            } catch (Throwable error) {
                android.util.Log.w("SculptPlayer", "popup lyrics: " + error, error);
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
            return tops[line] + laid[line].getHeight() / 2f;
        }

        private float top(int line) {
            return at.top + at.height() * 0.44f + tops[line] - scroll;
        }

        @Override
        void paint(Canvas canvas, float alpha) {
            if (state != READY) {
                message(canvas, Popup.word(state == MISSING ? "no_lyrics" : "looking"), alpha);
                return;
            }
            long now = SystemClock.uptimeMillis();
            float ease = Math.min(1f, (now - paintedAt) / 160f);
            paintedAt = now;
            boolean turning = false;
            text.setTextSize(laidSize);
            text.setFakeBoldText(true);
            for (int i = 0; i < laid.length; i++) {
                float target = plain ? 0.75f : i == current ? 1f : 0f;
                if (Math.abs(target - lit[i]) > 0.01f) {
                    lit[i] += (target - lit[i]) * ease;
                    turning = true;
                } else {
                    lit[i] = target;
                }
                float y = top(i);
                float height = laid[i].getHeight();
                if (y > at.bottom || y + height < at.top) {
                    continue;
                }
                text.setColor(Popup.white(alpha * (0.4f + 0.6f * lit[i])));
                int saved = canvas.save();
                canvas.translate(at.left, y);
                laid[i].draw(canvas);
                canvas.restoreToCount(saved);
            }
            if (turning) {
                host.postInvalidateOnAnimation();
            }
        }

        @Override
        void tap(float x, float y) {
            if (state != READY || plain) {
                return;
            }
            for (int i = 0; i < laid.length; i++) {
                float top = top(i) - laidSize * 0.25f;
                if (y >= top && y < top + laid[i].getHeight() + laidSize * 0.5f) {
                    host.seekMs(times[i]);
                    follow();
                    return;
                }
            }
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
        void paint(Canvas canvas, float alpha) {
            if (count == 0) {
                message(canvas, Popup.word("no_queue"), alpha);
                return;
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
        }

        @Override
        void tap(float x, float y) {
            int row = (int) ((y - at.top + scroll) / row());
            if (row >= 0 && row < count && row != playing) {
                host.send(Popup.JUMP, place(row), 0);
                follow();
            }
        }
    }
}
