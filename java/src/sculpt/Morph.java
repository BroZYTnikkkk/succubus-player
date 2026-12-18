// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;

import java.lang.reflect.Field;

/**
 * A bar with the song grows into the player under the finger (BroNik 2026-12-18): its card becomes the screen; its
 * cover, words and buttons fly to their places in the player; the rest of the player comes in one after another behind
 * the finger. Drawn over everything in the window's overlay, so nothing is laid out for it.
 *
 * What the player looks like is a picture of its views taken when it last stood open (keep): MorphScene.
 *
 * The player itself takes its time to be built, so it comes only after the picture has arrived and stands still: the
 * cover is then where the real one will be, and the player fades in around it. One at a time; UI thread only.
 */
public final class Morph extends View {
    private static final float FILL_AT = 0.03f;  // of the way: by here the card hides the bar under it
    private static final float WIDE_AT = 0.45f;  // and by here it is as wide as the screen
    private static final long LOST_MS = 2500;  // no player came: the picture does not stay over Telegram

    private static Morph now;

    // what the next one grows into, told by Python (dress)
    private static String picture;
    private static int wantedBack, wantedAccent;
    private static String head, song, title, artist;
    private static View[] buttons;

    private final ViewGroup host;
    private final boolean up;  // from the bottom: the top edge follows the finger, else the bottom one
    private final RectF from = new RectF(), coverFrom = new RectF(), card = new RectF(), cover = new RectF();
    private final RectF coverTo = new RectF();
    private final MorphScene scene;
    private final float fromRadius, coverRadius, coverToRadius, density, floor;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Matrix matrix = new Matrix();
    private int back;
    private Bitmap bitmap;
    private BitmapShader shader;
    private float share;
    private ValueAnimator animator;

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
        coverRadius = Math.min(coverFrom.width() / 2f, 8f * density);
        scene = new MorphScene(this, head, song, title, artist, wantedAccent);
        int[] at = new int[2];
        host.getLocationOnScreen(at);
        if (scene.read(at[0], at[1])) {
            coverTo.set(scene.cover);
            coverToRadius = scene.radius;
        } else {  // never opened yet: about where it is in most designs
            float side = Math.min(host.getWidth() * 0.9f, host.getHeight() * 0.45f);
            float left = (host.getWidth() - side) / 2f;
            coverTo.set(left, host.getHeight() * 0.185f, left + side, host.getHeight() * 0.185f + side);
            coverToRadius = 20f * density;
        }
        floor = up && scene.dock > 0f ? scene.dock : host.getHeight();  // the player's tabs stand where they are
        scene.start(bar, buttons, from, coverFrom, coverTo, up);
        back = wantedBack != 0 ? wantedBack | 0xFF000000 : shade(bitmap);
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
        bitmap = made;
        shader = new BitmapShader(made, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        paint.setShader(shader);
    }

    // -- from Python

    /** file: the cover's own, or null; color and accent: the player's with this song (0: from the cover, not known);
     *  look: which design and screen the kept picture must be of; small: the previous, play and next buttons of the bar,
     *  or null to look for them. */
    public static void dress(String file, int color, int accent, String look, String key, String name, String author,
                             View[] small) {
        picture = file;
        wantedBack = color;
        wantedAccent = accent;
        head = look;
        song = key;
        title = name;
        artist = author;
        buttons = small;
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
        made.scene.load();
        final String file = picture;
        if (file != null) {
            Thread reader = new Thread("succubus-morph") {
                @Override
                public void run() {
                    final Bitmap read = BitmapFactory.decodeFile(file);
                    made.post(new Runnable() {
                        @Override
                        public void run() {
                            if (read != null && now == made) {
                                made.take(read);
                                made.invalidate();
                            }
                        }
                    });
                }
            };
            reader.start();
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
        final float begin = it.share;
        final float end = open ? 1f : 0f;
        ValueAnimator run = ValueAnimator.ofFloat(0f, 1f);
        run.setDuration((long) ((open ? 400f : 280f) * Math.max(0.35f, Math.sqrt(Math.abs(end - begin)))));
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

    /** The player stands under the picture: it melts away. */
    public static void leave() {
        final Morph it = now;
        if (it == null) {
            return;
        }
        frames(it, 2, new Runnable() {
            @Override
            public void run() {
                it.animate().alpha(0f).setDuration(200).withEndAction(new Runnable() {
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

    /** A sheet about to be shown over the picture: its content comes in by fading, its dim shadow after it. */
    public static void rise(final View content, final Drawable dim) {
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
                frames(content, 2, new Runnable() {
                    @Override
                    public void run() {
                        content.animate().alpha(1f).setDuration(200).withLayer().withEndAction(new Runnable() {
                            @Override
                            public void run() {
                                if (dim != null) {
                                    dim.setAlpha(dark);
                                }
                                drop();
                            }
                        });
                    }
                });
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
        }, 1500);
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
            try {
                it.host.getOverlay().remove(it);
            } catch (Throwable e) {
                Log.w("SculptPlayer", "morph: " + e);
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

    @Override
    protected void onDraw(Canvas canvas) {
        float s = share;
        if (s <= 0f) {
            return;
        }
        float seen = Math.min(1f, s / FILL_AT);
        fill.setColor((int) (110 * s) << 24);
        canvas.drawRect(0f, 0f, getWidth(), floor, fill);
        float w = Math.min(1f, s / WIDE_AT);
        w = 1f - (1f - w) * (1f - w);
        card.set(mid(from.left, 0f, w), mid(from.top, 0f, s), mid(from.right, getWidth(), w), mid(from.bottom, floor, s));
        float radius = mid(fromRadius, 28f * density, Math.min(1f, s * 3f)) * Math.min(1f, (1f - s) / 0.1f);
        fill.setColor(back);
        fill.setAlpha((int) (255 * seen));
        canvas.drawRoundRect(card, radius, radius, fill);
        canvas.save();
        canvas.clipRect(card);
        cover.set(mid(coverFrom.left, coverTo.left, s), mid(coverFrom.top, coverTo.top, s),
                mid(coverFrom.right, coverTo.right, s), mid(coverFrom.bottom, coverTo.bottom, s));
        scene.drawRest(canvas, s);
        if (shader != null) {
            drawCover(canvas, s);
        }
        scene.drawFlying(canvas, s, seen, cover);
        canvas.restore();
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
