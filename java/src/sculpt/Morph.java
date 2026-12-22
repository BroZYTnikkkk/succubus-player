// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.PixelCopy;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.PathInterpolator;

import java.lang.reflect.Field;
import java.util.Arrays;
import java.util.Comparator;

/**
 * A bar with the song grows into the player under the finger (BroNik 2026-12-18): its card becomes the screen; its
 * cover, words and buttons fly to their places in the player; the rest of the player comes in one after another behind
 * the finger. Drawn over everything in the window's overlay, so nothing is laid out for it.
 *
 * What the player looks like is a picture of its views taken when it last stood open (keep): MorphScene.
 *
 * Building the player holds the UI thread for a while. Let go (or after a tap), the rest of the way is drawn by a thread
 * of its own in a window over this one (MorphStage), and the player is built under it at the same time; it fades in
 * when both are ready. Without that window the old way: the player comes after the picture has arrived. One at a time.
 *
 * Folding is the same picture on its way back (shrink, BroNik 2026-12-19): it takes the player's place in the first
 * moment of the drag, and from then on the tab and its mini player stand under it.
 */
public final class Morph extends View implements MorphStage.Painter {
    private static final float FILL_AT = 0.03f;  // of the way: by here the card hides the bar under it
    private static final float WIDE_AT = 0.45f;  // and by here it is as wide as the screen
    private static final float SHADE_AT = 0.5f;  // and by here it has the player's color instead of the bar's
    private static final long LEAVE_MS = 180;  // picture to player: fast smooth handoff into Canvas and live cover
    private static final long LOST_MS = 2500;  // no player came: the picture does not stay over Telegram
    private static final float SWAP_MS = 32f, CATCH_MS = 80f;  // folding: the picture comes in over the player and catches up with the finger
    private static final long READ_MS = 250;  // it waits so long for its files

    private static final PathInterpolator TAP = new PathInterpolator(0.35f, 0f, 0.1f, 1f);

    private static Morph now;

    // what the next one grows into, told by Python (dress)
    private static String picture;
    private static int wantedBack, wantedAccent, wantedBar, wantedKind;
    private static float wantedBlur;
    private static int wantedPage;
    private static boolean wantedTab;  // the player opens on another tab: no picture of that is kept
    private static float[] wantedMini;  // the cover of that tab's mini player on the screen: left, top, side; or null
    private static String head, song, title, artist;
    private static View[] buttons;
    private static float corner = -1f;  // of the small cover, px; -1: as on Telegram's bar

    private static Bitmap lastTab;  // the sheet as it looked when it was closed on another tab than the player's
    private static int lastTabOf;

    private final ViewGroup host;
    private final boolean up;  // from the bottom: the top edge follows the finger, else the bottom one
    private final RectF from = new RectF(), coverFrom = new RectF(), card = new RectF(), cover = new RectF();
    private final RectF coverTo = new RectF();
    private final MorphScene scene;
    private final float fromRadius, coverRadius, coverToRadius, density, floor;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final int SHADE = 64;  // a bit beside the backdrop's kind
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Matrix matrix = new Matrix();
    private final RectF square = new RectF();
    private final Path shape = new Path();
    private final Object lock = new Object();  // both threads draw with the same paints
    private final int kind;
    private final boolean shade;  // the design lays its dark shade over the backdrop
    private Paint[] shades;
    private final boolean tab, melts;  // melts: the cover has nowhere to fly to
    private int back, barColor;
    private Bitmap bitmap;
    private BitmapShader shader;
    private Bitmap behind;  // the player's blurred cover
    private Bitmap page;  // the tab the player opens on
    private LinearGradient deep;
    private float share;
    private ValueAnimator animator;
    // the stage's own way, from where the finger left the picture
    private MorphStage stage;
    private float base, gone;
    private long begun, melted;  // the frame's time it started at, 0: not yet
    private boolean melting, arrived, near, closed;
    private Runnable whenNear, whenArrived;
    private boolean typing;  // a keyboard stood on the screen: it needs the UI thread to slide away
    // folding: the player's own views, and what comes out from under them
    private View[] leaving, coming;
    private boolean read, swapped;
    private long started, frame;  // ms
    private float veil, caught;  // 0..1: how far the picture covers the player, and follows the finger
    private ValueAnimator waits;  // the rest of the way, until the picture is whole
    private Runnable landing;

    private static String warmOf;  // what the fold's cover and backdrop were read from, ahead of it
    private static Bitmap warmCover, warmBehind;
    private static boolean warming;

    private Morph(ViewGroup host, View bar, View small, float radius, boolean up) {
        super(host.getContext());
        this.host = host;
        this.up = up;
        density = getResources().getDisplayMetrics().density;
        place(host, bar, from);
        fromRadius = radius;
        if (small != null && small.getWidth() > 0) {
            place(host, small, coverFrom);
            take(shot(small));
        } else {
            float side = from.height() * 0.75f;
            coverFrom.set(from.left + side * 0.2f, from.centerY() - side / 2f, from.left + side * 1.2f, from.centerY() + side / 2f);
        }
        float own = corner >= 0f ? corner : Fab.coverRadius(bar);
        corner = -1f;
        coverRadius = own >= 0f ? own : Math.min(coverFrom.width() / 2f, 8f * density);
        kind = wantedKind & ~SHADE;
        shade = (wantedKind & SHADE) != 0;
        tab = wantedTab;
        barColor = wantedBar != 0 ? wantedBar | 0xFF000000 : 0;
        scene = new MorphScene(this, tab ? null : head, song, title, artist, wantedAccent);
        int[] at = new int[2];
        host.getLocationOnScreen(at);
        if (scene.read(at[0], at[1])) {
            coverTo.set(scene.cover);
            coverToRadius = scene.radius;
        } else if (tab && wantedMini != null) {
            coverTo.set(wantedMini[0] - at[0], wantedMini[1] - at[1], wantedMini[0] - at[0] + wantedMini[2],
                    wantedMini[1] - at[1] + wantedMini[2]);
            coverToRadius = coverRadius;
        } else if (tab) {
            coverTo.set(coverFrom);
            coverToRadius = coverRadius;
        } else {  // never opened yet: about where it is in most designs
            float side = Math.min(host.getWidth() * 0.9f, host.getHeight() * 0.45f);
            float left = (host.getWidth() - side) / 2f;
            coverTo.set(left, host.getHeight() * 0.185f, left + side, host.getHeight() * 0.185f + side);
            coverToRadius = 20f * density;
        }
        melts = tab && wantedMini == null;
        page = tab && lastTabOf == wantedPage ? lastTab : null;
        floor = up && scene.dock > 0f ? scene.dock : host.getHeight();  // the player's tabs stand where they are
        scene.start(bar, buttons, from, coverFrom, coverTo, up);
        back = wantedBack != 0 ? wantedBack | 0xFF000000 : shade(bitmap);
        if (barColor == 0) {
            barColor = up ? MorphScene.blend(back, 0xFFFFFFFF, 0.07f) : back;
        }
    }

    private static void place(View host, View view, RectF into) {
        int[] a = new int[2];
        int[] b = new int[2];
        host.getLocationOnScreen(a);
        view.getLocationOnScreen(b);
        into.set(b[0] - a[0], b[1] - a[1], b[0] - a[0] + view.getWidth(), b[1] - a[1] + view.getHeight());
    }

    private static Bitmap shot(View view) {
        try {
            Bitmap made = Bitmap.createBitmap(view.getWidth(), view.getHeight(), Bitmap.Config.ARGB_8888);
            view.draw(new Canvas(made));
            return made;
        } catch (Throwable e) {  // a hardware bitmap in it does not draw into a plain one
            return null;
        }
    }

    private static int shade(Bitmap bitmap) {
        try {
            float[] hsv = new float[3];  // a near black of the cover's hue, as the client's own player colors are
            Color.colorToHSV(Bars.vividParts(Bars.coverPalette(bitmap))[1], hsv);
            hsv[1] = Math.min(hsv[1], 0.35f);
            hsv[2] = 0.13f;
            return Color.HSVToColor(hsv);
        } catch (Throwable e) {
            return 0xFF1C1B20;
        }
    }

    private void take(Bitmap made) {
        if (made == null) {
            return;
        }
        synchronized (lock) {
            bitmap = made;
            shader = new BitmapShader(made, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
            paint.setShader(shader);
        }
    }

    /** Something of the picture has been read, on any thread. */
    void changed() {
        postInvalidate();
        MorphStage on;
        synchronized (lock) {
            on = begun != 0 && !closed ? stage : null;
        }
        if (on != null) {
            on.play();  // not under lock: the stage draws under its own and then takes this one
        }
    }

    /** The bar's own color, off the screen: glass or plain, the card begins as it looks. */
    private void readBar(View bar) {
        Context context = bar.getContext();
        while (context instanceof ContextWrapper && !(context instanceof Activity)) {
            context = ((ContextWrapper) context).getBaseContext();
        }
        if (up || bar instanceof Fab || !(context instanceof Activity) || Build.VERSION.SDK_INT < 26) {
            return;
        }
        final Bitmap small = Bitmap.createBitmap(24, 5, Bitmap.Config.ARGB_8888);
        Rect area = new Rect(Math.round(from.left), Math.round(from.top), Math.round(from.right), Math.round(from.bottom));
        try {
            PixelCopy.request(((Activity) context).getWindow(), area, small, new PixelCopy.OnPixelCopyFinishedListener() {
                @Override
                public void onPixelCopyFinished(int result) {
                    if (result != PixelCopy.SUCCESS) {
                        return;
                    }
                    int[] pixels = new int[24 * 5];
                    small.getPixels(pixels, 0, 24, 0, 0, 24, 5);
                    Integer[] all = new Integer[pixels.length];
                    for (int i = 0; i < all.length; i++) {
                        all[i] = pixels[i];
                    }
                    Arrays.sort(all, new Comparator<Integer>() {  // the middle one: neither the words nor the cover
                        @Override
                        public int compare(Integer a, Integer b) {
                            return light(a) - light(b);
                        }
                    });
                    synchronized (lock) {
                        barColor = all[all.length / 2] | 0xFF000000;
                    }
                    invalidate();
                }
            }, new Handler(Looper.getMainLooper()));
        } catch (Throwable e) {
            Log.w("SculptPlayer", "morph: " + e);
        }
    }

    private static int light(int color) {
        return Color.red(color) * 3 + Color.green(color) * 6 + Color.blue(color);
    }

    // -- from Python

    /** file: the cover's own, or null; color and accent: the player's with this song (0: from the cover, not known);
     *  look: which design and screen the kept picture must be of; small: the previous, play and next buttons of the bar,
     *  or null to look for them; barColor: the bar's in the theme; backdrop, blur: a kind of Backdrop (0: none), SHADE with it, and its
     *  strength; tab: the other tab the player opens on (-1: its own), where mini is the cover of its mini player. */
    public static void dress(String file, int color, int accent, String look, String key, String name, String author,
                             View[] small, int barColor, int backdrop, float blur, int tab, float[] mini) {
        wantedBar = barColor;
        wantedKind = backdrop;
        wantedBlur = blur;
        wantedTab = tab >= 0;
        wantedPage = tab;
        wantedMini = mini;
        picture = file;
        wantedBack = color;
        wantedAccent = accent;
        head = look;
        song = key;
        title = name;
        artist = author;
        buttons = small;
    }

    /** The small cover's corners in the next one. */
    public static void corner(float radius) {
        corner = radius;
    }

    /** The picture an earlier run of the app kept, and what is in it. */
    public static void use(String file, String text) {
        MorphScene.use(file, text);
    }

    /** The player stands open and quiet: its picture for the next time. See MorphScene.keep. */
    public static void keep(ViewGroup layout, View[] views, int[] kinds, String file, String look, String key, int accent,
                            float left, float top, float side, float radius) {
        if (now == null) {
            MorphScene.keep(layout, views, kinds, file, look, key, accent, left, top, side, radius);
        }
    }

    public static boolean active() {
        return now != null;
    }

    /** Whether the tab's page stands at its beginning, the way it opens again. */
    public static boolean atTop(View view) {
        if (view.getVisibility() != View.VISIBLE) {
            return true;
        }
        if (view.canScrollVertically(-1)) {
            return false;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                if (!atTop(group.getChildAt(i))) {
                    return false;
                }
            }
        }
        return true;
    }

    /** The sheet closes with this tab open: its last picture, for a tap that brings it back. */
    public static void leftOn(Window window, final int tab) {
        View decor = window.getDecorView();
        if (Build.VERSION.SDK_INT < 26 || decor.getWidth() <= 0 || decor.getWidth() > decor.getHeight()) {
            return;
        }
        final Bitmap made = Bitmap.createBitmap(decor.getWidth() * 2 / 3, decor.getHeight() * 2 / 3, Bitmap.Config.RGB_565);
        try {
            PixelCopy.request(window, made, new PixelCopy.OnPixelCopyFinishedListener() {
                @Override
                public void onPixelCopyFinished(int result) {
                    lastTab = result == PixelCopy.SUCCESS ? made : null;
                    lastTabOf = tab;
                }
            }, new Handler(Looper.getMainLooper()));
        } catch (Throwable e) {
            lastTab = null;
            Log.w("SculptPlayer", "morph: " + e);
        }
    }

    /** bar: what grows; small: the cover on it, or null. */
    public static void begin(ViewGroup host, View bar, View small, float radius, boolean up) {
        drop();
        if (host.getWidth() <= 0 || bar.getWidth() <= 0 || host.getWidth() > host.getHeight()) {
            return;
        }
        final Morph made = new Morph(host, bar, small, radius, up);
        now = made;
        made.measure(MeasureSpec.makeMeasureSpec(host.getWidth(), MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(host.getHeight(), MeasureSpec.EXACTLY));
        made.layout(0, 0, host.getWidth(), host.getHeight());
        host.getOverlay().add(made);
        made.stage = MorphStage.over(host, made);
        made.readBar(bar);
        made.typing = Keyboard.shown(host);
        Keyboard.hide(host);
        if (!made.tab) {
            made.scene.load();
        }
        final String file = picture;
        final int kind = made.tab ? 0 : made.kind;
        final float blur = wantedBlur;
        Thread reader = new Thread("succubus-morph") {
            @Override
            public void run() {
                Bitmap read = file != null ? BitmapFactory.decodeFile(file) : null;
                made.take(read);
                made.changed();
                Bitmap source = read != null ? read : made.bitmap;
                Bitmap blurred = kind > 0 && source != null ? Backdrop.make(source, kind, blur, false) : null;
                if (blurred != null) {
                    synchronized (made.lock) {
                        made.behind = blurred;
                    }
                    made.changed();
                }
            }
        };
        reader.start();
    }

    /** The cover and the player's backdrop are read while it stands open: the fold has them from its first frame. */
    public static void warm(final String file, final int backdrop, final float blur) {
        final int kind = backdrop & ~SHADE;
        final String of = file + "|" + kind + "|" + blur;
        warming = true;
        if (file == null || of.equals(warmOf)) {
            return;
        }
        Thread reader = new Thread("succubus-morph-warm") {
            @Override
            public void run() {
                final Bitmap read = BitmapFactory.decodeFile(file);
                final Bitmap blurred = kind > 0 && read != null ? Backdrop.make(read, kind, blur, false) : null;
                new Handler(Looper.getMainLooper()).post(new Runnable() {
                    @Override
                    public void run() {
                        if (!warming) {
                            return;
                        }
                        warmOf = of;
                        warmCover = read;
                        warmBehind = blurred;
                    }
                });
            }
        };
        reader.setPriority(Thread.MIN_PRIORITY);
        reader.start();
    }

    /** The player is closed: nothing folds without it. */
    public static void cool() {
        warmOf = null;
        warmCover = warmBehind = null;
        warming = false;
    }

    /** The player folds into bar: player's views leave, tab's come out from under the picture. Then hold and settle.
     *  parts, kinds, place: as keep takes them, for the picture to be of this very moment; null with the lyrics open. */
    public static void shrink(ViewGroup host, View bar, View small, float radius, View[] player, View[] tab, View[] parts,
                              int[] kinds, float[] place) {
        drop();
        if (host.getWidth() <= 0 || bar.getWidth() <= 0 || host.getWidth() > host.getHeight()) {
            return;
        }
        final Morph made = new Morph(host, bar, small, radius, true);
        if (parts != null) {
            made.coverTo.set(place[0], place[1], place[0] + place[2], place[1] + place[2]);
            made.scene.live(host, parts, kinds, made.coverTo);
        }
        made.leaving = player;
        made.coming = tab;
        made.share = 1f;
        made.started = SystemClock.uptimeMillis();
        now = made;
        made.measure(MeasureSpec.makeMeasureSpec(host.getWidth(), MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(host.getHeight(), MeasureSpec.EXACTLY));
        made.layout(0, 0, host.getWidth(), host.getHeight());
        host.getOverlay().add(made);
        made.swap(false);
        if (!made.scene.ready()) {
            made.scene.load();
        }
        final String file = picture;
        final int kind = made.kind;
        final float blur = wantedBlur;
        if ((file + "|" + kind + "|" + blur).equals(warmOf)) {
            made.take(warmCover);
            made.behind = warmBehind;
            made.read = true;
            return;
        }
        Thread reader = new Thread("succubus-morph") {
            @Override
            public void run() {
                Bitmap read = file != null ? BitmapFactory.decodeFile(file) : null;
                made.take(read);
                Bitmap source = read != null ? read : made.bitmap;
                Bitmap blurred = kind > 0 && source != null ? Backdrop.make(source, kind, blur, false) : null;
                synchronized (made.lock) {
                    made.behind = blurred;
                    made.read = true;
                }
                made.changed();
            }
        };
        reader.start();
    }

    /** One frame of the fold's beginning. It moves from the first one, slowly while it comes in, so hardly anything is seen
     *  twice: standing still till then, it answered the finger late (P-212). A frame that took long does not skip it: the tab
     *  under it is drawn for the first time just then. */
    private void enter() {
        long now = SystemClock.uptimeMillis();
        if (frame == 0) {
            if (!(read && scene.ready()) && now - started < READ_MS) {
                postInvalidateOnAnimation();
                return;
            }
            frame = now - 8;
        }
        float passed = Math.min(20f, now - frame);
        frame = now;
        veil = Math.min(1f, veil + passed / SWAP_MS);
        caught = Math.min(1f, caught + passed / CATCH_MS);
        if (veil >= 1f && !swapped) {
            swapped = true;
            post(new Runnable() {  // not while the window is being drawn
                @Override
                public void run() {
                    if (Morph.now == Morph.this) {
                        swap(true);
                        if (waits != null) {
                            waits.start();
                            waits = null;
                        }
                    }
                }
            });
        }
        if (caught < 1f) {
            postInvalidateOnAnimation();
        }
    }

    /** Under the picture: the player until it is covered whole, then the tab. */
    private void swap(boolean out) {
        for (View view : leaving) {
            view.setTransitionAlpha(out ? 0f : 1f);
        }
        for (View view : coming) {
            view.setTransitionAlpha(out ? 1f : 0f);
        }
        Glass.refresh();
    }

    /** The folding picture at this point of the way, 1: the player. */
    public static void hold(float value) {
        Morph it = now;
        if (it != null && it.leaving != null && it.animator == null) {
            it.set(value);
        }
    }

    /** A fold still on its way lands at once. */
    public static void land() {
        Morph it = now;
        if (it != null && it.leaving != null && it.animator != null) {
            drop();
        }
    }

    private void fold(final boolean back, Runnable done) {
        landing = done;
        final float begin = share, end = back ? 1f : 0f;
        ValueAnimator run = ValueAnimator.ofFloat(begin, end);
        boolean tap = begin > 0.98f && !back;
        run.setDuration(tap ? 300L : (long) (260f * Math.max(0.4f, Math.sqrt(Math.abs(end - begin)))));
        run.setInterpolator(tap ? TAP : new DecelerateInterpolator(1.6f));
        run.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animation) {
                set((Float) animation.getAnimatedValue());
            }
        });
        run.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (now != Morph.this) {
                    return;
                }
                if (!back) {
                    drop();
                    return;
                }
                swap(false);  // over the player again, it melts: what moves behind the player is not in it
                animate().alpha(0f).setDuration(80).withEndAction(new Runnable() {
                    @Override
                    public void run() {
                        if (now == Morph.this) {
                            drop();
                        }
                    }
                });
            }
        });
        animator = run;
        if (swapped) {
            run.start();
        } else {
            waits = run;
            invalidate();
        }
    }

    /** The finger is dy px from where it began. */
    public static void follow(float dy) {
        Morph it = now;
        if (it != null && it.animator == null) {
            float way = it.up ? it.from.top : it.floor - it.from.bottom;
            it.set((it.up ? -dy : dy) / Math.max(1f, way));
        }
    }

    /** Let go: the rest of the way (then done, the picture stays until leave or drop), or back into the bar. */
    public static void settle(final boolean open, final Runnable done) {
        final Morph it = now;
        if (it == null) {
            if (open && done != null) {
                done.run();
            }
            return;
        }
        if (it.leaving != null) {
            it.fold(open, done);
            return;
        }
        if (open && it.stage != null) {
            final boolean[] started = new boolean[1];
            it.stage.ready(new Runnable() {
                @Override
                public void run() {
                    if (now == it && !started[0]) {
                        started[0] = true;
                        it.perform(done);
                    }
                }
            });
            it.host.postDelayed(new Runnable() {  // its window did not come
                @Override
                public void run() {
                    if (now == it && !started[0]) {
                        started[0] = true;
                        it.stage.close();
                        it.stage = null;
                        settle(true, done);
                    }
                }
            }, 150);
            return;
        }
        final float begin = it.share;
        final float end = open ? 1f : 0f;
        ValueAnimator run = ValueAnimator.ofFloat(0f, 1f);
        run.setDuration((long) ((open ? 240f : 180f) * Math.max(0.35f, Math.sqrt(Math.abs(end - begin)))));
        run.setInterpolator(new DecelerateInterpolator(1.6f));
        run.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animation) {
                float way = (Float) animation.getAnimatedValue();
                it.set(begin + (end - begin) * way);
                if (open && way > 0.99f && animation.getAnimatedFraction() < 1f) {
                    it.set(1f);
                    animation.end();  // the last pixels take long, and the player waits for them
                }
            }
        });
        run.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (now != it) {
                    return;
                }
                if (!open) {
                    drop();
                    return;
                }
                it.reached();
                // the last picture is drawn first: what comes next holds the thread for a while
                it.postOnAnimation(new Runnable() {
                    @Override
                    public void run() {
                        if (done != null) {
                            done.run();
                        }
                    }
                });
                it.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        if (now == it) {
                            drop();
                        }
                    }
                }, LOST_MS);
            }
        });
        it.animator = run;
        run.start();
    }

    /** The rest of the way on the stage. Over the chats the player is built at once, under the picture; the player's
     *  own mini player waits until the picture hides what changes under it. */
    private void perform(final Runnable done) {
        synchronized (lock) {
            base = gone = share;
            whenNear = up ? done : null;
        }
        stage.play();
        if (!up && done != null) {
            host.postDelayed(done, typing ? 180 : 24);  // the stage's first frame goes before: the two do not meet
        }
        host.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (now == Morph.this) {
                    drop();
                }
            }
        }, LOST_MS);
    }

    @Override
    public boolean paint(Canvas canvas, long nanos) {
        synchronized (lock) {
            if (closed) {
                return false;
            }
            if (begun == 0) {
                begun = nanos;
            }
            boolean tap = base < 0.02f;
            float lasts = tap ? 260f : 240f * (float) Math.max(0.45f, Math.sqrt(1f - base));
            float t = Math.min(1f, (nanos - begun) / 1000000f / lasts);
            float way = tap ? TAP.getInterpolation(t) : 1f - (float) Math.pow(1f - t, 3.2);
            gone = way > 0.996f ? 1f : base + (1f - base) * way;
            float seen = 1f;
            if (melting) {
                if (melted == 0) {
                    melted = nanos;
                }
                seen = 1f - smooth(Math.min(1f, (nanos - melted) / 1000000f / LEAVE_MS));
            }
            if (seen > 0f) {
                int layer = seen < 1f ? canvas.saveLayerAlpha(0f, 0f, getWidth(), getHeight(), (int) (255 * seen)) : -1;
                picture(canvas, gone, base);
                if (layer >= 0) {
                    canvas.restoreToCount(layer);
                }
            }
            if (!near && gone > 0.985f) {
                near = true;
                if (whenNear != null) {
                    host.post(whenNear);
                }
            }
            if (gone >= 1f && !arrived) {
                host.post(new Runnable() {
                    @Override
                    public void run() {
                        reached();
                    }
                });
            }
            if (seen <= 0f) {
                host.post(new Runnable() {
                    @Override
                    public void run() {
                        if (now == Morph.this) {
                            drop();
                        }
                    }
                });
                return false;
            }
            return gone < 1f || melting;
        }
    }

    private void reached() {
        arrived = true;
        Runnable then = whenArrived;
        whenArrived = null;
        if (then != null) {
            then.run();
        }
    }

    /** The player stands under the picture: it melts away. */
    public static void leave() {
        final Morph it = now;
        if (it == null) {
            return;
        }
        if (it.stage != null) {
            it.host.getOverlay().remove(it);
            frames(it.host, 2, new Runnable() {
                @Override
                public void run() {
                    if (now == it) {
                        synchronized (it.lock) {
                            it.melting = true;
                        }
                        it.stage.play();
                    }
                }
            });
            return;
        }
        frames(it, 2, new Runnable() {
            @Override
            public void run() {
                it.animate().alpha(0f).setDuration(130).withEndAction(new Runnable() {
                    @Override
                    public void run() {
                        if (now == it) {
                            drop();
                        }
                    }
                });
            }
        });
    }

    /** A sheet about to be shown over the picture: its content comes in by fading, its dim shadow after it. hold: ms its tab
     *  needs to be put up first. */
    public static void rise(final View content, final Drawable dim, final long hold) {
        content.setAlpha(0.004f);  // not 0: its first, long drawing is to happen before it is seen
        content.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View view) {
                content.removeOnAttachStateChangeListener(this);
                content.setVisibility(View.VISIBLE);  // the client does it as its own animation starts
                final int dark = dim != null ? dim.getAlpha() : 0;
                if (dim != null) {
                    dim.setAlpha(0);
                }
                final Runnable fade = new Runnable() {
                    @Override
                    public void run() {
                        content.animate().alpha(1f).setDuration(LEAVE_MS).withLayer().withEndAction(new Runnable() {
                            @Override
                            public void run() {
                                if (dim != null) {
                                    dim.setAlpha(dark);
                                }
                                drop();
                            }
                        });
                    }
                };
                content.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        frames(content, 2, new Runnable() {
                            @Override
                            public void run() {
                                Morph it = now;
                                if (it != null && !it.arrived) {
                                    it.whenArrived = fade;
                                } else {
                                    fade.run();
                                }
                            }
                        });
                    }
                }, hold);
            }

            @Override
            public void onViewDetachedFromWindow(View view) {
            }
        });
        content.postDelayed(new Runnable() {  // an animation cut off with its view must not leave it unseen
            @Override
            public void run() {
                content.setAlpha(1f);
            }
        }, 2200);
    }

    /** The client's own opening of a sheet, begun right after its first drawing instead of at a fixed 150 ms. */
    public static void hurry(final Object sheet, final View content, final Field waiting) {
        content.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View view) {
                content.removeOnAttachStateChangeListener(this);
                frames(content, 2, new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Runnable start = (Runnable) waiting.get(sheet);
                            if (start != null) {
                                start.run();  // it forgets itself: the delayed one does nothing then
                            }
                        } catch (Throwable e) {
                            Log.w("SculptPlayer", "morph: " + e);
                        }
                    }
                });
            }

            @Override
            public void onViewDetachedFromWindow(View view) {
            }
        });
    }

    private static void frames(final View view, final int count, final Runnable then) {
        view.postOnAnimation(new Runnable() {
            private int left = count;

            @Override
            public void run() {
                if (--left <= 0) {
                    then.run();
                } else {
                    view.postOnAnimation(this);
                }
            }
        });
    }

    public static void drop() {
        Morph it = now;
        now = null;
        if (it != null) {
            if (it.animator != null) {
                it.animator.cancel();
            }
            synchronized (it.lock) {
                it.closed = true;
            }
            if (it.stage != null) {
                it.stage.close();
            }
            try {
                it.host.getOverlay().remove(it);
            } catch (Throwable e) {
                Log.w("SculptPlayer", "morph: " + e);
            }
            if (it.landing != null) {  // a fold cut off by anything lands too
                it.landing.run();
            }
        }
    }

    // -- the picture

    private void set(float value) {
        value = Math.max(0f, Math.min(1f, value));
        if (value != share) {
            share = value;
            invalidate();
        }
    }

    static float mid(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float smooth(float t) {
        t = Math.max(0f, Math.min(1f, t));
        return t * t * (3f - 2f * t);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        if (leaving != null) {
            enter();
            if (veil <= 0f) {
                return;
            }
        }
        synchronized (lock) {
            int layer = leaving != null && veil < 1f ? canvas.saveLayerAlpha(0f, 0f, getWidth(), getHeight(), (int) (255 * veil)) : -1;
            picture(canvas, leaving != null ? 1f - (1f - share) * smooth(caught) : share, 0f);
            if (layer >= 0) {
                canvas.restoreToCount(layer);
            }
        }
    }

    /** s: of the way; under: the same picture lies below, drawn at this point of it. */
    private void picture(Canvas canvas, float s, float under) {
        if (s <= 0f) {
            return;
        }
        float seen = Math.min(1f, s / FILL_AT);
        float dark = 1f - (1f - 0.43f * s) / (1f - 0.43f * under);
        fill.setShader(null);
        fill.setColor((int) (255 * Math.max(0f, dark)) << 24);
        canvas.drawRect(0f, 0f, getWidth(), floor, fill);
        float w = Math.min(1f, s / WIDE_AT);
        w = 1f - (1f - w) * (1f - w);
        card.set(mid(from.left, 0f, w), mid(from.top, 0f, s), mid(from.right, getWidth(), w), mid(from.bottom, floor, s));
        float radius = mid(fromRadius, 28f * density, Math.min(1f, s * 3f)) * Math.min(1f, (1f - s) / 0.1f);
        float shaded = smooth(s / SHADE_AT);
        fill.setColor(MorphScene.blend(barColor, back, shaded));
        fill.setAlpha((int) (255 * seen));
        canvas.drawRoundRect(card, radius, radius, fill);
        canvas.save();
        shape.rewind();
        shape.addRoundRect(card, radius, radius, Path.Direction.CW);
        canvas.clipPath(shape);
        if (behind != null) {
            drawBehind(canvas, smooth((s - 0.1f) / 0.6f));
        }
        cover.set(mid(coverFrom.left, coverTo.left, s), mid(coverFrom.top, coverTo.top, s),
                mid(coverFrom.right, coverTo.right, s), mid(coverFrom.bottom, coverTo.bottom, s));
        if (page != null) {
            float shift = (card.bottom - floor) * 0.25f;
            square.set(0f, shift, getWidth(), getHeight() + shift);
            fill.setColor(0xFF000000);
            fill.setAlpha((int) (255 * smooth((s - 0.2f) / 0.5f)));
            canvas.drawBitmap(page, null, square, fill);
        }
        if (!tab) {
            scene.drawRest(canvas, s, cover, card, floor);
        }
        if (shader != null) {
            paint.setAlpha(melts ? (int) (255 * (1f - smooth(s / 0.4f))) : 255);
            drawCover(canvas, s);
        }
        scene.drawFlying(canvas, s, tab ? 1f - smooth(s / 0.35f) : seen, cover, shaded);
        canvas.restore();
    }

    /** What the player has behind it (Backdrop.paint), coming in on the way. */
    private void drawBehind(Canvas canvas, float seen) {
        if (seen <= 0f) {
            return;
        }
        float width = getWidth(), height = getHeight(), side = Math.max(width, height);
        float shift = (card.centerY() - floor / 2f) * 0.3f;
        square.set((width - side) / 2f, (height - side) / 2f + shift, (width + side) / 2f, (height + side) / 2f + shift);
        fill.setShader(null);
        fill.setColor(0xFF000000);
        fill.setAlpha((int) (255 * seen));
        canvas.drawBitmap(behind, null, square, fill);
        float[] veil = Backdrop.veil(kind);
        int rgb = back & 0xFFFFFF;
        canvas.drawColor(rgb | (int) (255 * veil[0] * seen) << 24);
        if (deep == null) {
            deep = new LinearGradient(0f, height * 0.45f, 0f, height, rgb, rgb | (int) (255 * (veil[1] - veil[0])) << 24,
                    Shader.TileMode.CLAMP);
        }
        fill.setShader(deep);
        canvas.drawRect(0f, height * 0.45f, width, height, fill);
        fill.setShader(null);
        if (shade && Color.luminance(back) < 0.5f) {
            if (shades == null) {
                shades = Backdrop.shadePaints(width, height);
            }
            Backdrop.shade(canvas, shades, width, height, seen);
        }
    }

    private void drawCover(Canvas canvas, float s) {
        float scale = Math.max(cover.width() / bitmap.getWidth(), cover.height() / bitmap.getHeight());
        matrix.setScale(scale, scale);
        matrix.postTranslate(cover.centerX() - bitmap.getWidth() * scale / 2f, cover.centerY() - bitmap.getHeight() * scale / 2f);
        shader.setLocalMatrix(matrix);
        float corner = mid(coverRadius, coverToRadius, s);
        canvas.drawRoundRect(cover, corner, corner, paint);
    }
}
