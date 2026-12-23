// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.RecordingCanvas;
import android.graphics.RenderNode;
import android.os.Build;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Everything of a Morph but its card and cover. The player's views are kept as one transparent picture and a line of
 * text saying where each one is in it; words are drawn as words, since the song is another one by then.
 */
final class MorphScene {
    // what a kept view is (Python: morph.KINDS)
    private static final int REST = 0, CONTROLS = 1, TITLE = 2, ARTIST = 3, OF_SONG = 4, ACCENT = 5, DOCK = 6;
    private static final float REST_FROM = 0.32f, REST_TO = 0.74f, REST_TAKES = 0.26f;  // of the way
    private static final float REST_FROM_UP = 0.6f;  // going up, the words fly over where the rest stands: it waits

    private static String kept;  // the last description; the picture itself stays in its file
    private static String keptFile;
    private static TextPaint titlePaint, artistPaint;

    private static final class Part {
        final Rect source = new Rect();
        final RectF place = new RectF();
        int kind;
        float begins;  // of the way: when it starts to come in
        RenderNode live;  // the view itself as it is now, instead of its place in the kept picture
        float seen = 1f;  // its own alpha
    }

    private static final class Words {
        String full, text;  // text: as much of it as there is room for
        float size, line, anchor, room;  // in the player; line: what they stand on, anchor: their left edge, or their middle
        int color;
        boolean centered;
        // in the bar
        float fromSize, fromLine, fromLeft;
        int fromColor;
        TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        boolean born;  // the bar has no words (it is the round button): they come on the way
    }

    private static final class Button {
        Bitmap small;
        final RectF from = new RectF();
        Part big;
    }

    private final Morph owner;
    private final String look, song;
    private final int accent;
    private final float density;
    private final List<Part> rest = new ArrayList<>();
    private final Part[] controls = new Part[3];
    private final Button[] buttons = new Button[3];
    private final Words title = new Words(), artist = new Words();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final RectF box = new RectF(), coverFrom = new RectF(), coverTo = new RectF();
    private ColorMatrixColorFilter recolor;
    private volatile Bitmap sheet;
    private boolean up, living;
    private float shaded;

    final RectF cover = new RectF();
    float radius, dock;  // the top of the player's tabs, 0: not known

    MorphScene(Morph owner, String look, String song, String title, String artist, int accent) {
        this.owner = owner;
        this.look = look;
        this.song = song;
        this.accent = accent;
        this.title.full = this.title.text = title;
        this.artist.full = this.artist.text = artist;
        density = owner.getResources().getDisplayMetrics().density;
    }

    // -- keeping the player

    static void keep(ViewGroup layout, View[] views, int[] kinds, String file, String look, String song, int accent,
                     float left, float top, float side, float radius) {
        if (keeping != null) {
            keeping.stopped = true;
        }
        keeping = null;
        int[] at = new int[2];
        layout.getLocationOnScreen(at);
        int width = layout.getResources().getDisplayMetrics().widthPixels, height = layout.getRootView().getHeight();
        if (at[1] != 0 || width <= 0 || height < width) {  // being dragged, or on its side
            return;
        }
        Keeping made = keeping = new Keeping(layout, views, kinds, file, width, height);
        made.text.append(look).append('\n').append(song).append('\n');
        made.text.append(String.format(Locale.US, "%d %.1f %.1f %.1f %.1f\n", accent, left + at[0], top, side, radius));
        aside(made::begin);
    }

    private static void aside(Runnable work) {
        Thread thread = new Thread(work, "succubus-morph-keep");
        thread.setPriority(Thread.MIN_PRIORITY);
        thread.start();
    }

    private static Keeping keeping;

    /**
     * The picture being taken, a view or two in each frame. All of them in one go stopped the player for 30 to 140 ms, two
     * seconds into every song (P-221).
     */
    private static final class Keeping implements Runnable {
        private static final long FRAME_NS = 3_000_000L;  // of a frame: a view begun within it is the last one

        final ViewGroup layout;
        final View[] views;
        final int[] kinds;
        final String file;
        final int width, height;
        final StringBuilder text = new StringBuilder();
        final List<int[]> found = new ArrayList<>();
        final int[] at = new int[2];
        volatile boolean stopped;
        private Bitmap made;
        private Canvas canvas;
        private int next;

        Keeping(ViewGroup layout, View[] views, int[] kinds, String file, int width, int height) {
            this.layout = layout;
            this.views = views;
            this.kinds = kinds;
            this.file = file;
            this.width = width;
            this.height = height;
        }

        /** On a thread of its own: ten megabytes to clear. */
        void begin() {
            try {
                made = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
            } catch (OutOfMemoryError e) {
                return;
            }
            canvas = new Canvas(made);
            layout.postOnAnimation(this);
        }

        @Override
        public void run() {
            layout.getLocationOnScreen(at);
            if (stopped || Morph.active() || !layout.isAttachedToWindow() || at[1] != 0) {  // it moves, or closed
                made.recycle();
                return;
            }
            long started = System.nanoTime();
            while (next < views.length && System.nanoTime() - started < FRAME_NS) {
                add(views[next], kinds[next]);
                next++;
            }
            if (next < views.length) {
                layout.postOnAnimation(this);
                return;
            }
            keeping = null;
            aside(() -> write(made, found, text, file));
        }

        private void add(View view, int kind) {
            if (view == null || view.getVisibility() != View.VISIBLE || view.getAlpha() < 0.05f || view.getWidth() <= 0
                    || view.getHeight() <= 0 || view.getHeight() > height / 2) {
                return;
            }
            int x = Math.round(at[0] + view.getLeft() + view.getTranslationX());
            int y = Math.round(view.getTop() + view.getTranslationY());
            if (kind == TITLE || kind == ARTIST) {
                TextView words = words(view);
                if (words != null) {
                    float[] stands = line(view, words);
                    text.append(String.format(Locale.US, "%d %.1f %.1f %.1f %.1f %d %d\n", kind, words.getTextSize(),
                            y + stands[0], x + stands[1], (float) view.getWidth(), words.getCurrentTextColor(), (int) stands[2]));
                    if (kind == TITLE) {
                        titlePaint = new TextPaint(words.getPaint());
                    } else {
                        artistPaint = new TextPaint(words.getPaint());
                    }
                }
                return;
            }
            boolean seek = false;
            int over = kind == CONTROLS ? Math.round(12 * layout.getResources().getDisplayMetrics().density) : 0;  // the glow
            int layer = canvas.saveLayerAlpha(x, y - over, x + view.getWidth(), y + view.getHeight() + over, (int) (255 * Math.min(1f, view.getAlpha())));
            canvas.translate(x - view.getScrollX(), y - view.getScrollY());  // centered words are scrolled to their middle
            try {
                view.draw(canvas);
                found.add(new int[]{kind, Math.max(0, x), Math.max(0, y - over), Math.min(width, x + view.getWidth()),
                        Math.min(height, y + view.getHeight() + over), over});
                seek = kind == ACCENT;
            } catch (Throwable e) {  // a hardware bitmap in it: the player shows it itself when it comes
                Log.w("SculptPlayer", "morph keep: " + e);
            }
            canvas.restoreToCount(layer);
            if (seek) {  // its view is much taller than its line, and the album's name stands in it: only the line
                int[] part = found.get(found.size() - 1);
                int[] tight = tight(made, part[1], part[2], part[3], part[4], 8);
                if (tight != null) {
                    System.arraycopy(tight, 0, part, 1, 4);
                }
            }
        }
    }

    /** Where the words stand in view: their line, their left edge or middle, and 1 when it is the middle. */
    private static float[] line(View view, TextView words) {
        int inside = 0, under = words.getBaseline();
        for (View up = words; up != view; up = (View) up.getParent()) {
            inside += up.getLeft();
            under += up.getTop();
        }
        int gravity = words.getGravity() & Gravity.HORIZONTAL_GRAVITY_MASK;
        boolean centered = gravity == Gravity.CENTER_HORIZONTAL
                || inside > view.getWidth() * 0.06f && words.getWidth() < view.getWidth();
        return new float[]{under, centered ? view.getWidth() / 2f : inside + words.getPaddingLeft(), centered ? 1f : 0f};
    }

    /** The client's one view with three buttons, drawn at left, top .. of made: where each stands, null when not drawn. */
    private static int[][] three(Bitmap made, int l, int t, int r, int b, int over) {
        int width = r - l, height = b - t;
        int third = Math.min(height - 2 * over, width / 3), middle = (l + r) / 2;
        int[] edges = {l, gap(made, middle - third * 6 / 7, middle - third * 5 / 9, t, b),
                gap(made, middle + third * 5 / 9, middle + third * 6 / 7, t, b), r};
        int[][] found = new int[3][];
        for (int i = 0; i < 3; i++) {
            found[i] = tight(made, edges[i], t, edges[i + 1], b, i == 1 ? 8 : 100);
        }
        return found;
    }

    private static void write(Bitmap made, List<int[]> found, StringBuilder text, String file) {
        for (int[] part : found) {
            if (part[3] <= part[1] || part[4] <= part[2]) {
                continue;
            }
            if (part[0] != CONTROLS) {
                line(text, part[0], part[1], part[2], part[3], part[4]);
                continue;
            }
            int[][] three = three(made, part[1], part[2], part[3], part[4], part[5]);
            for (int i = 0; i < 3; i++) {
                int[] tight = three[i];
                if (tight != null) {
                    feather(made, tight);
                    line(text, 10 + i, tight[0], tight[1], tight[2], tight[3]);
                }
            }
        }
        try {
            File ready = new File(file + ".new");
            OutputStream out = new FileOutputStream(ready);
            made.compress(Bitmap.CompressFormat.PNG, 100, out);
            out.close();
            out = new FileOutputStream(file + ".txt");
            out.write(text.toString().getBytes("UTF-8"));
            out.close();
            if (ready.renameTo(new File(file))) {
                kept = text.toString();
                keptFile = file;
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph keep: " + e);
        }
        made.recycle();
    }

    private static void line(StringBuilder text, int kind, int l, int t, int r, int b) {
        text.append(kind).append(' ').append(l).append(' ').append(t).append(' ').append(r).append(' ').append(b).append('\n');
    }

    /** The emptiest column of from..to: between the glow of play and the button beside it. */
    private static int gap(Bitmap made, int from, int to, int top, int bottom) {
        from = Math.max(0, from);
        to = Math.min(made.getWidth() - 1, to);
        int[] column = new int[bottom - top];
        int best = (from + to) / 2, least = Integer.MAX_VALUE;
        for (int x = from; x <= to; x++) {
            made.getPixels(column, 0, 1, x, top, 1, column.length);
            int sum = 0;
            for (int pixel : column) {
                sum += pixel >>> 24;
            }
            if (sum < least) {
                least = sum;
                best = x;
            }
        }
        return best;
    }

    private static int[] tight(Bitmap made, int l, int t, int r, int b, int least) {
        int width = r - l, height = b - t;
        if (width <= 0 || height <= 0) {
            return null;
        }
        int[] pixels = new int[width * height];
        made.getPixels(pixels, 0, width, l, t, width, height);
        int left = width, top = height, right = -1, bottom = -1;
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                if (pixels[y * width + x] >>> 24 > least) {
                    left = Math.min(left, x);
                    right = Math.max(right, x);
                    top = Math.min(top, y);
                    bottom = y;
                }
            }
        }
        return right < 0 ? null : new int[]{l + left, t + top, l + right + 1, t + bottom + 1};
    }

    /** A glow cut off by the piece's edge ends in a straight line: it fades out toward that edge instead. */
    private static void feather(Bitmap made, int[] part) {
        int width = part[2] - part[0], height = part[3] - part[1];
        int reach = Math.min(width, height) / 7;
        if (reach < 2) {
            return;
        }
        int[] pixels = new int[width * height];
        made.getPixels(pixels, 0, width, part[0], part[1], width, height);
        int[] most = new int[4];  // left, top, right, bottom: the least see-through pixel on each edge
        for (int y = 0; y < height; y++) {
            most[0] = Math.max(most[0], pixels[y * width] >>> 24);
            most[2] = Math.max(most[2], pixels[y * width + width - 1] >>> 24);
        }
        for (int x = 0; x < width; x++) {
            most[1] = Math.max(most[1], pixels[x] >>> 24);
            most[3] = Math.max(most[3], pixels[(height - 1) * width + x] >>> 24);
        }
        for (int edge : most) {
            if (edge > 110) {  // the button's own side, not a glow
                return;
            }
        }
        for (int y = 0; y < height; y++) {
            float v = Math.min(1f, Math.min(y, height - 1 - y) / (float) reach);
            for (int x = 0; x < width; x++) {
                float share = v * Math.min(1f, Math.min(x, width - 1 - x) / (float) reach);
                if (share < 1f) {
                    int color = pixels[y * width + x];
                    share = share * share * (3f - 2f * share);
                    pixels[y * width + x] = color & 0xFFFFFF | (int) ((color >>> 24) * share) << 24;
                }
            }
        }
        made.setPixels(pixels, 0, width, part[0], part[1], width, height);
    }

    private static TextView words(View view) {
        if (view instanceof TextView) {
            return view.getVisibility() == View.VISIBLE ? (TextView) view : null;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                TextView inside = group.getChildAt(i).getVisibility() == View.VISIBLE ? words(group.getChildAt(i)) : null;
                if (inside != null) {
                    return inside;
                }
            }
        }
        return null;
    }

    // -- before the way

    static void use(String file, String text) {
        keptFile = file;
        kept = text;
    }

    /** The player stands open: its views are drawn as they are this moment, not as they were when it was kept. */
    void live(ViewGroup host, View[] views, int[] kinds, RectF big) {
        if (Build.VERSION.SDK_INT < 29) {
            return;
        }
        living = true;
        coverTo.set(big);
        List<Part> parts = new ArrayList<>();
        for (int i = 0; i < views.length; i++) {
            View view = views[i];
            if (view.getVisibility() != View.VISIBLE || view.getAlpha() < 0.05f || view.getWidth() <= 0 || view.getHeight() <= 0
                    || view.getHeight() > host.getHeight() / 2) {
                continue;
            }
            float x = view.getLeft() + view.getTranslationX(), y = view.getTop() + view.getTranslationY();
            if (kinds[i] == TITLE || kinds[i] == ARTIST) {
                TextView shown = words(view);
                if (shown != null) {
                    Words words = kinds[i] == TITLE ? title : artist;
                    float[] at = line(view, shown);
                    words.size = shown.getTextSize();
                    words.line = y + at[0];
                    words.anchor = x + at[1];
                    words.centered = at[2] > 0f;
                    words.room = view.getWidth();
                    words.color = shown.getCurrentTextColor();
                    words.paint = new TextPaint(shown.getPaint());
                    fit(words);
                }
                continue;
            }
            if (kinds[i] == CONTROLS) {
                if (controls[1] == null) {
                    find(view, x, y);
                }
                for (Part part : controls) {
                    if (part != null) {
                        record(part, view, x, y);
                    }
                }
                continue;
            }
            Part part = new Part();
            part.kind = kinds[i];
            part.place.set(x, y, x + view.getWidth(), y + view.getHeight());
            record(part, view, x, y);
            parts.add(part);
        }
        rest.clear();
        rest.addAll(parts);
        order();
    }

    /** The three buttons, when no kept picture says where they are. */
    private void find(View view, float x, float y) {
        int over = Math.round(12 * density);
        Bitmap made = Bitmap.createBitmap(view.getWidth(), view.getHeight() + 2 * over, Bitmap.Config.ARGB_8888);
        try {
            Canvas canvas = new Canvas(made);
            canvas.translate(0f, over);
            view.draw(canvas);
            int[][] three = three(made, 0, 0, made.getWidth(), made.getHeight(), over);
            for (int i = 0; i < 3; i++) {
                if (three[i] != null) {
                    controls[i] = new Part();
                    controls[i].kind = 10 + i;
                    controls[i].place.set(three[i][0] + x, three[i][1] + y - over, three[i][2] + x, three[i][3] + y - over);
                }
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph live: " + e);
        }
        made.recycle();
    }

    private static void record(Part part, View view, float x, float y) {
        RenderNode node = new RenderNode("succubus-morph");
        int width = Math.round(part.place.width()), height = Math.round(part.place.height());
        node.setPosition(0, 0, width, height);
        RecordingCanvas canvas = node.beginRecording(width, height);
        try {
            canvas.translate(x - part.place.left - view.getScrollX(), y - part.place.top - view.getScrollY());
            view.draw(canvas);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph live: " + e);
        } finally {
            node.endRecording();
        }
        part.live = node;
        part.seen = view.getAlpha();
    }

    /** One part of the player into box. */
    private void draw(Canvas canvas, Bitmap sheet, Part part, float alpha, boolean colored) {
        if (part.live != null && Build.VERSION.SDK_INT >= 29 && canvas.isHardwareAccelerated()) {
            canvas.save();
            canvas.translate(box.left, box.top);
            canvas.scale(box.width() / part.place.width(), box.height() / part.place.height());
            part.live.setAlpha(alpha * part.seen);
            canvas.drawRenderNode(part.live);
            canvas.restore();
        } else if (sheet != null && !part.source.isEmpty()) {
            paint.setAlpha((int) (255 * alpha));
            paint.setColorFilter(colored ? recolor : null);
            canvas.drawBitmap(sheet, part.source, box, paint);
            paint.setColorFilter(null);
        }
    }

    /** The picture is here, or there is none to wait for. */
    boolean ready() {
        return living || sheet != null || keptFile == null || rest.isEmpty() && controls[1] == null;
    }

    /** Where things are in the player, moved to a host that stands at x, y of the screen. False: where the cover is, is
     *  not known (kept with the lyrics open). */
    boolean read(int x, int y) {
        String text = kept;
        if (text == null || look == null || !text.startsWith(look + "\n")) {
            return false;
        }
        try {
            String[] lines = text.split("\n");
            boolean same = lines[1].equals(song);
            int screen = owner.getResources().getDisplayMetrics().widthPixels;
            String[] base = lines[2].split(" ");
            int was = Integer.parseInt(base[0]);
            float side = Float.parseFloat(base[3]);
            cover.set(0f, 0f, side, side);
            cover.offset(Float.parseFloat(base[1]) - x, Float.parseFloat(base[2]) - y);
            radius = Float.parseFloat(base[4]);
            if (accent != 0 && was != 0 && accent != was) {
                ColorMatrix scale = new ColorMatrix();
                scale.setScale(ratio(Color.red(accent), Color.red(was)), ratio(Color.green(accent), Color.green(was)),
                        ratio(Color.blue(accent), Color.blue(was)), 1f);
                recolor = new ColorMatrixColorFilter(scale);
            }
            for (int i = 3; i < lines.length; i++) {
                String[] v = lines[i].split(" ");
                int kind = Integer.parseInt(v[0]);
                if (kind == TITLE || kind == ARTIST) {
                    Words words = kind == TITLE ? title : artist;
                    words.size = Float.parseFloat(v[1]);
                    words.line = Float.parseFloat(v[2]) - y;
                    words.anchor = Float.parseFloat(v[3]) - x;
                    words.room = Float.parseFloat(v[4]);
                    words.color = Integer.parseInt(v[5]);
                    words.centered = v[6].equals("1");
                    continue;
                }
                Part part = new Part();
                part.kind = kind;
                part.source.set(Integer.parseInt(v[1]), Integer.parseInt(v[2]), Integer.parseInt(v[3]), Integer.parseInt(v[4]));
                part.place.set(part.source);
                part.place.offset(-x, -y);
                if (kind >= 10) {
                    controls[kind - 10] = part;
                } else if (kind != OF_SONG || same) {
                    rest.add(part);
                }
                if (kind == DOCK && part.place.width() > (side > 0f ? 0.9f * side : 0.77f * screen)) {  // the line above the tabs
                    dock = part.place.top;
                }
            }
            return side > 0f;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph read: " + e);
            rest.clear();
            return false;
        }
    }

    private static float ratio(int now, int was) {
        return Math.min(4f, Math.max(0.1f, now / (float) Math.max(16, was)));
    }

    void start(View bar, View[] given, RectF from, RectF small, RectF big, boolean up) {
        this.up = up;
        coverFrom.set(small);
        coverTo.set(big);
        int[] at = new int[2], place = new int[2];
        bar.getLocationOnScreen(at);
        float dx = from.left - at[0], dy = from.top - at[1];
        List<TextView> texts = new ArrayList<>();
        List<View> icons = new ArrayList<>();
        look(bar, texts, icons);
        for (int i = 0; i < 2; i++) {
            Words words = i == 0 ? title : artist;
            if (texts.size() > i) {
                TextView view = texts.get(i);
                view.getLocationOnScreen(place);
                words.fromSize = view.getTextSize();
                words.fromColor = view.getCurrentTextColor();
                words.fromLeft = place[0] + dx + view.getPaddingLeft();
                words.fromLine = place[1] + dy + view.getBaseline();
                words.paint = new TextPaint(view.getPaint());
            } else if (bar instanceof Fab) {
                words.born = true;
                words.fromSize = words.size > 0f ? words.size * 0.6f : (i == 0 ? 14f : 12f) * density;
                words.fromColor = words.size > 0f ? words.color : 0xFFFFFFFF;
                words.fromLeft = from.left;
                words.fromLine = from.bottom;
            }
            TextPaint own = i == 0 ? titlePaint : artistPaint;
            if (own != null) {
                words.paint = new TextPaint(own);
            }
            fit(words);
        }
        if (given == null) {
            given = new View[]{icons.size() > 1 ? icons.get(0) : null,
                    icons.isEmpty() ? null : icons.get(icons.size() > 1 ? 1 : 0), icons.size() > 2 ? icons.get(2) : null};
        }
        if (bar instanceof Fab) {  // the player's buttons come out of its middle
            buttons[1] = new Button();
            buttons[1].from.set(from.centerX() - 1f, from.centerY() - 1f, from.centerX() + 1f, from.centerY() + 1f);
        }
        for (int i = 0; i < 3; i++) {
            View view = given[i];
            if (view == null || view.getWidth() <= 0 || view.getVisibility() != View.VISIBLE) {
                continue;
            }
            Button button = new Button();
            view.getLocationOnScreen(place);
            button.from.set(place[0] + dx, place[1] + dy, place[0] + dx + view.getWidth(), place[1] + dy + view.getHeight());
            try {
                button.small = Bitmap.createBitmap(view.getWidth(), view.getHeight(), Bitmap.Config.ARGB_8888);
                view.draw(new Canvas(button.small));
            } catch (Throwable e) {
                button.small = null;
            }
            buttons[i] = button;
        }
        order();
    }

    private static void fit(Words words) {
        words.paint.setShader(null);
        words.paint.clearShadowLayer();
        words.paint.setSubpixelText(true);
        if (words.size > 0f && words.full != null) {
            words.paint.setTextSize(words.size);
            words.text = TextUtils.ellipsize(words.full, words.paint, words.room, TextUtils.TruncateAt.END).toString();
        }
    }

    private void order() {
        // the rest comes one after another: down the screen behind a finger going down, up it behind one going up
        float first = Float.MAX_VALUE, last = -Float.MAX_VALUE;
        for (Part part : rest) {
            first = Math.min(first, part.place.centerY());
            last = Math.max(last, part.place.centerY());
        }
        for (Part part : rest) {
            float order = last > first ? (part.place.centerY() - first) / (last - first) : 0f;
            if (part.kind == OF_SONG) {
                part.begins = 0.84f;  // the album and the rest stand where the words are still flying
                continue;
            }
            if (part.kind == DOCK) {
                part.begins = 0.87f;  // on the card's edge, which has to pass the last row first
                continue;
            }
            part.begins = up ? Morph.mid(REST_FROM_UP, REST_TO, 1f - order) : Morph.mid(REST_FROM, REST_TO, order);
        }
    }

    private static void look(View view, List<TextView> texts, List<View> icons) {
        if (view.getVisibility() != View.VISIBLE || view.getWidth() <= 0 || view.getAlpha() < 0.05f) {
            return;
        }
        if (view instanceof TextView) {
            if (((TextView) view).length() > 0) {
                texts.add((TextView) view);
            }
        } else if (view instanceof ImageView && view.hasOnClickListeners()) {
            icons.add(view);
        } else if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                look(group.getChildAt(i), texts, icons);
            }
        }
    }

    /** The picture is read while the card begins to grow. */
    void load() {
        final String file = keptFile;
        if (file == null || rest.isEmpty() && controls[1] == null) {
            return;
        }
        Thread reader = new Thread("succubus-morph-scene") {
            @Override
            public void run() {
                Bitmap read = BitmapFactory.decodeFile(file);
                if (read != null) {
                    read.prepareToDraw();
                }
                sheet = read;
                owner.changed();
            }
        };
        reader.start();
    }

    // -- on the way

    private static float ease(float t) {
        t = Math.max(0f, Math.min(1f, t));
        return 1f - (1f - t) * (1f - t) * (1f - t);
    }

    /** Everything rides with the card: what is under the cover follows the cover, the tabs stand on the card's edge. */
    void drawRest(Canvas canvas, float s, RectF cover, RectF card, float floor) {
        Bitmap sheet = this.sheet;
        float behind = cover.bottom - coverTo.bottom;
        for (Part part : rest) {
            if (up && part.kind == DOCK) {
                continue;  // it stands under the card
            }
            float t = ease((s - part.begins) / Math.min(REST_TAKES, 1f - part.begins));
            if (t <= 0f) {
                continue;
            }
            float dy, size;
            if (part.kind == DOCK) {
                dy = card.bottom - floor;
                size = 1f;
            } else {
                boolean under = part.place.centerY() > coverTo.top;
                dy = behind * (under ? 0.45f : 0.12f) + (1f - t) * 20f * density * (up ? 1f : -1f);
                size = Morph.mid(0.9f, 1f, ease((s - part.begins) / (1f - part.begins)));
            }
            float middle = coverTo.centerX();
            box.set(middle + (part.place.left - middle) * size, part.place.centerY() - part.place.height() * size / 2f,
                    middle + (part.place.right - middle) * size, part.place.centerY() + part.place.height() * size / 2f);
            box.offset(0f, dy);
            draw(canvas, sheet, part, t, part.kind != REST);
        }
    }

    /** shaded: how far the card has gone from the bar's color to the player's, and the words with it. */
    void drawFlying(Canvas canvas, float s, float seen, RectF cover, float shaded) {
        this.shaded = shaded;
        drawButtons(canvas, s, seen);
        drawWords(canvas, title, s, seen, cover, 26f);
        drawWords(canvas, artist, s, seen, cover, 48f);
    }

    private void drawButtons(Canvas canvas, float s, float seen) {
        for (int i = 0; i < 3; i++) {
            Button button = buttons[i];
            Part big = controls[i];
            if (button == null && (big == null || buttons[1] == null)) {
                continue;
            }
            boolean born = button == null;  // the bar has no such button: it comes out from behind play
            RectF from = born ? buttons[1].from : button.from;
            float x = big != null ? Morph.mid(from.centerX(), big.place.centerX(), s) : from.centerX();
            float y = big != null ? Morph.mid(from.centerY(), big.place.centerY(), s) : from.centerY();
            Bitmap sheet = this.sheet;
            float turn = big != null && (sheet != null || big.live != null) ? ease((s - 0.1f) / 0.5f) : 0f;
            if (!born && button.small != null && turn < 1f) {
                // without a big one to become it only melts
                float size = 1f + 0.5f * s;
                paint.setAlpha((int) (255 * seen * (big != null ? 1f - turn : 1f - Math.min(1f, s * 2f))));
                box.set(x - from.width() * size / 2f, y - from.height() * size / 2f, x + from.width() * size / 2f, y + from.height() * size / 2f);
                canvas.drawBitmap(button.small, null, box, paint);
            }
            if (turn > 0f) {
                float begin = Math.min(1f, from.height() * 0.55f / big.place.height());
                float size = Morph.mid(begin, 1f, s);
                box.set(x - big.place.width() * size / 2f, y - big.place.height() * size / 2f,
                        x + big.place.width() * size / 2f, y + big.place.height() * size / 2f);
                draw(canvas, sheet, big, turn, true);
            }
        }
    }

    private void drawWords(Canvas canvas, Words words, float s, float seen, RectF cover, float under) {
        if (words.text == null || words.fromSize <= 0f) {
            return;
        }
        float end = words.size > 0f ? words.size : words.fromSize * 1.5f;
        float size = Morph.mid(words.fromSize, end, s);
        words.paint.setTextSize(end);  // one size, scaled: the letters do not shake
        float scale = size / end, width = words.paint.measureText(words.text) * scale;
        boolean known = words.size > 0f;
        float goal = !known ? owner.getWidth() / 2f - width / 2f : words.centered ? words.anchor - width / 2f : words.anchor;
        float line = known ? words.line : coverTo.bottom + under * 2f * density;
        // they leave the place beside the small cover and go under the growing one, never over it
        float turn = Math.min(1f, s / 0.3f);
        turn = turn * turn * (3f - 2f * turn);
        float x = Morph.mid(words.fromLeft, goal, s), y;
        float gap = line - coverTo.bottom;
        if (gap > 0f) {
            float below = Morph.mid(Math.min(under * density, gap), gap, s);
            y = cover.bottom + Morph.mid(words.fromLine - coverFrom.bottom, below, turn);
            x = Morph.mid(Math.max(x, cover.right + words.fromLeft - coverFrom.right), x, turn);
        } else {
            y = Morph.mid(words.fromLine, line, s);
        }
        words.paint.setColor(blend(words.fromColor, known ? words.color : 0xFFFFFFFF, shaded));
        words.paint.setAlpha((int) (words.paint.getAlpha() * seen * (words.born ? ease((s - 0.2f) / 0.5f) : 1f)));
        canvas.save();
        canvas.translate(x, y);
        canvas.scale(scale, scale);
        canvas.drawText(words.text, 0f, 0f, words.paint);
        canvas.restore();
    }

    static int blend(int a, int b, float t) {
        return Color.argb((int) Morph.mid(Color.alpha(a), Color.alpha(b), t), (int) Morph.mid(Color.red(a), Color.red(b), t),
                (int) Morph.mid(Color.green(a), Color.green(b), t), (int) Morph.mid(Color.blue(a), Color.blue(b), t));
    }
}
