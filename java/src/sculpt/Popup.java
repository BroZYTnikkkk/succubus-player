// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ArgbEvaluator;
import android.animation.ValueAnimator;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Insets;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.view.WindowMetrics;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;
import org.telegram.ui.Components.BackupImageView;

import java.util.Collections;

/**
 * The popup player: a small card over every app (a TYPE_APPLICATION_OVERLAY window), a third of the screen wide and
 * as tall as Telegram's own strip with the song. The cover at the left, previous / pause / next at its right.
 *
 * Touched, it is in focus: it grows to twice the height, the cover with it, and the hairline along its bottom edge turns into a seek bar with the times.
 * A touch outside or a few seconds alone take the focus away. Dragged, it goes where the finger goes and rests at the
 * left, the middle or the right; pulled by an edge or a corner while in focus, it changes its size, and near the size
 * it had before the pull it sticks to it, so an accidental pull is undone by going back; let go over the cross at the bottom of the screen, it closes. A tap on the cover
 * while in focus goes back to the player.
 *
 * Static-only API: Python never holds an object of this DEX. It makes the cover's view (Telegram's BackupImageView)
 * and fills it when the song changes; everything else is read from MediaController here, twice a second at rest.
 */
public final class Popup extends FrameLayout {
    private static final String TAG = "SculptPlayer";
    private static final String PREFS = "succubus_popup";

    private static final float HEIGHT = 48f;  // dp at rest, at the size it is born with; twice as much in focus
    private static final float MARGIN = 8f;  // dp from the screen's edges
    private static final float COVER = 36f;
    private static final float COVER_BIG = 52f;  // in focus
    private static final float BAR = 32f;  // dp of the seek bar's part in focus
    private static final float RADIUS = 16f;
    private static final float TIMES = 36f;  // dp at each end of the seek bar
    private static final float MIN_WIDE = 136f;  // dp
    private static final float MIN_TALL = 72f;  // dp, in focus
    private static final float MAX_TALL = 200f;
    private static final float EDGE_OUT = 12f;  // dp around the card in focus where an edge is caught
    private static final float EDGE_IN = 6f;
    private static final float CORNER = 20f;  // dp along an edge that still count as its corner
    private static final float MAGNET = 14f;  // dp around the size before the pull where the edge sticks to it
    private static final long FOCUS_MS = 4000;
    private static final long GONE_MS = 3000;  // no song for this long: the popup closes

    private static final int NONE = 0;
    private static final int PRESS = 1;
    private static final int DRAG = 2;
    private static final int SEEK = 3;
    private static final int EDGE = 4;  // on an edge, not moved yet
    private static final int RESIZE = 5;
    private static final int OUTSIDE = -2;  // on the rim around the card
    private static final int COVER_PART = 3;  // after the three buttons: 0 previous, 1 pause, 2 next

    private static Popup active;

    private final WindowManager windows;
    private final WindowManager.LayoutParams params;
    private final SharedPreferences prefs;
    private final PowerManager power;
    private final BackupImageView cover;
    private final Runnable open;
    private final Runnable ended;
    private final float dp;
    private final int slop;

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint edge = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pulled = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Path clip = new Path();
    private final Rect exclude = new Rect();
    private final Drawable previous = Glyph.create(Glyph.PREVIOUS, 22f);
    private final Drawable play = Glyph.create(Glyph.PLAY, 26f);
    private final Drawable pause = Glyph.create(Glyph.PAUSE, 26f);
    private final Drawable next = Glyph.create(Glyph.NEXT, 22f);

    private int back = 0xFF1C1B1F;
    private int accent = 0xFFFFFFFF;
    private int colorsOf;  // identity of the cover's bitmap the colors were read from
    private ValueAnimator recolor;

    private float focus;  // 0 at rest .. 1 in focus
    private boolean focused;
    private ValueAnimator focusing;
    private ValueAnimator moving;
    private float sideways = 1f;  // where it rests, as parts of the free room
    private float down = 0.2f;  // under Telegram's own strip with the song

    // the card in the room() frame; the window is larger than it in focus (a rim to catch the edges by) and as large as
    // the room while it is resized: the card is drawn by the view then, no window has to keep up with the finger
    private float cardX;
    private float cardY;
    private float wide;
    private float tall;  // in focus; half of it at rest
    private boolean stage;
    private boolean opened;  // the window has the focused size

    private int pullX;  // the edge that is pulled: -1 left, 1 right, 0 none
    private int pullY;
    private float startWide;
    private float startTall;
    private boolean heldWide;  // stuck to the size it had before the pull
    private boolean heldTall;
    private float lagWide;  // what is left of the jump out of the magnet or into it
    private float lagTall;
    private float lag;
    private float aimWide;
    private float aimTall;
    private ValueAnimator catching;

    private int gesture = NONE;
    private int part = -1;
    private float downX;
    private float downY;
    private float startX;
    private float startY;
    private VelocityTracker velocity;
    private Cross cross;
    private boolean overCross;

    private float progress;
    private float seekTo;
    private boolean paused;
    private boolean music = true;
    private long songGone;
    private boolean closed;
    private String shownTimes = "";
    private String left = "0:00";
    private String right = "0:00";

    private final Runnable rest = new Runnable() {
        @Override
        public void run() {
            setFocus(false);
        }
    };

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            if (closed) {
                return;
            }
            long wait = 500;
            try {
                if (power != null && !power.isInteractive()) {
                    wait = 2000;
                } else {
                    read();
                    wait = focused ? 200 : 500;
                }
            } catch (Throwable e) {
                Log.w(TAG, "popup: " + e, e);
            }
            if (!closed) {
                postDelayed(this, wait);
            }
        }
    };

    // -- called from Python, on the UI thread

    /** Puts the popup on the screen. cover: a BackupImageView. False when the window was not let in. */
    public static boolean show(Context context, View cover, Runnable open, Runnable ended) {
        hide();
        try {
            Popup popup = new Popup(context, (BackupImageView) cover, open, ended);
            popup.windows.addView(popup, popup.params);
            active = popup;
            popup.enter();
            return true;
        } catch (Throwable e) {
            Log.w(TAG, "popup: not shown: " + e, e);
            return false;
        }
    }

    /** Takes the popup away at once, without calling ended. */
    public static void hide() {
        Popup popup = active;
        if (popup != null) {
            popup.closed = true;
            popup.animate().cancel();
            popup.detach();
        }
    }

    private Popup(Context context, BackupImageView cover, Runnable open, Runnable ended) {
        super(context);
        this.cover = cover;
        this.open = open;
        this.ended = ended;
        dp = getResources().getDisplayMetrics().density;
        slop = ViewConfiguration.get(context).getScaledTouchSlop();
        windows = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
        power = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sideways = prefs.getFloat("x", sideways);
        down = prefs.getFloat("y", down);
        setWillNotDraw(false);
        edge.setStyle(Paint.Style.STROKE);
        edge.setStrokeWidth(Math.max(1f, dp));
        edge.setColor(0x24FFFFFF);
        pulled.setStyle(Paint.Style.STROKE);
        pulled.setStrokeWidth(2f * dp);
        text.setFontFeatureSettings("tnum");
        text.setTextAlign(Paint.Align.CENTER);

        addView(cover, new LayoutParams(1, 1));
        cover.setPivotX(0f);
        cover.setPivotY(0f);

        params = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.setTitle("Succubus popup");
        standStill(params);
        toRest();
        fitCover();
    }

    // -- the window

    private int px(float value) {
        return Math.round(value * dp);
    }

    /** The screen without the system bars: the frame the window is placed in. */
    private Point room() {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowMetrics metrics = windows.getMaximumWindowMetrics();
            Insets bars = metrics.getWindowInsets().getInsetsIgnoringVisibility(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            return new Point(metrics.getBounds().width() - bars.left - bars.right,
                    metrics.getBounds().height() - bars.top - bars.bottom);
        }
        DisplayMetrics metrics = getResources().getDisplayMetrics();
        return new Point(metrics.widthPixels, metrics.heightPixels);
    }

    /** Its kept size and place; a third of the screen's shorter side wide until it is resized. */
    private void toRest() {
        Point room = room();
        float width = prefs.getFloat("wide", 0f) * dp;
        float height = prefs.getFloat("tall", 0f) * dp;
        wide = between(width > 0f ? width : Math.min(room.x, room.y) / 3f, MIN_WIDE * dp, room.x - 2 * px(MARGIN));
        tall = between(height > 0f ? height : 2f * HEIGHT * dp, MIN_TALL * dp, maxTall(room));
        cardX = px(MARGIN) + Math.round(sideways * sideRoom(room));
        cardY = px(MARGIN) + Math.round(down * downRoom(room));
        placeWindow();
    }

    private static float between(float value, float low, float high) {
        return Math.max(low, Math.min(high, value));
    }

    private float maxTall(Point room) {
        return Math.max(MIN_TALL * dp, Math.min(MAX_TALL * dp, room.y - 2 * px(MARGIN)));
    }

    private float sideRoom(Point room) {
        return Math.max(1f, room.x - wide - 2 * px(MARGIN));
    }

    /** How far down it may rest: in focus it must still fit. */
    private float downRoom(Point room) {
        return Math.max(1f, room.y - tall - 2 * px(MARGIN));
    }

    /** The window around the card, as large as the moment needs. */
    private void placeWindow() {
        Point room = room();
        float rim = opened ? EDGE_OUT * dp : 0f;
        float height = opened ? tall : tall / 2f;
        int left = stage ? 0 : Math.max(0, Math.round(cardX - rim));
        int top = stage ? 0 : Math.max(0, Math.round(cardY - rim));
        params.x = left;
        params.y = top;
        params.width = stage ? room.x : Math.min(room.x, Math.round(cardX + wide + rim)) - left;
        params.height = stage ? room.y : Math.min(room.y, Math.round(cardY + height + rim)) - top;
        update();
        placeCover();
        invalidate();
    }

    /** The picture is laid out at the size it has in focus and only scaled down at rest. */
    private void fitCover() {
        int size = Math.round(COVER_BIG * big() * dp);
        LayoutParams place = (LayoutParams) cover.getLayoutParams();
        if (place.width != size) {
            place.width = size;
            place.height = size;
            cover.setLayoutParams(place);
            cover.setRoundRadius(size / 4);
        }
        placeCover();
    }

    /**
     * The system slides a window to its new place on its own. Here the window moves only to keep the card where it
     * is (the rim, the resizing), so the slide would throw the card aside for a moment.
     */
    private static void standStill(WindowManager.LayoutParams params) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                WindowManager.LayoutParams.class.getMethod("setCanPlayMoveAnimation", boolean.class).invoke(params, false);
            } else {
                java.lang.reflect.Field flags = WindowManager.LayoutParams.class.getField("privateFlags");
                flags.setInt(params, flags.getInt(params) | 0x40);  // PRIVATE_FLAG_NO_MOVE_ANIMATION
            }
        } catch (Throwable e) {
            Log.w(TAG, "popup: the window will slide: " + e);
        }
    }

    private void update() {
        if (!closed && isAttachedToWindow()) {
            windows.updateViewLayout(this, params);
            if (Build.VERSION.SDK_INT >= 29) {
                // it stands at the screen's edge: without this a pull on that edge is the system's "back"
                exclude.set(0, 0, params.width, params.height);
                setSystemGestureExclusionRects(opened && !stage ? Collections.singletonList(exclude)
                        : Collections.<Rect>emptyList());
            }
        }
    }

    private void enter() {
        setAlpha(0f);
        setScaleX(0.85f);
        setScaleY(0.85f);
        animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(220)
                .setInterpolator(new DecelerateInterpolator(1.8f)).start();
        // it comes in focus, what it can do is seen at once; the window is already laid out by then
        post(new Runnable() {
            @Override
            public void run() {
                setFocus(true);
            }
        });
        post(tick);
    }

    private void leave(Runnable after) {
        if (closed) {
            return;
        }
        closed = true;
        animate().alpha(0f).scaleX(0.7f).scaleY(0.7f).setDuration(150).withEndAction(new Runnable() {
            @Override
            public void run() {
                detach();
            }
        }).start();
        if (after != null) {
            after.run();
        }
    }

    private void detach() {
        if (active == this) {
            active = null;
        }
        removeCallbacks(tick);
        removeCallbacks(rest);
        for (ValueAnimator animator : new ValueAnimator[]{recolor, focusing, moving, catching}) {
            if (animator != null) {
                animator.cancel();
            }
        }
        dropCross();
        try {
            if (getParent() != null) {
                windows.removeViewImmediate(this);
            }
        } catch (Throwable e) {
            Log.w(TAG, "popup: not removed: " + e);
        }
    }

    @Override
    protected void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        if (moving != null) {
            moving.cancel();
        }
        if (catching != null) {
            catching.cancel();
        }
        lagWide = 0f;
        lagTall = 0f;
        stage = false;
        gesture = NONE;
        dropCross();
        post(new Runnable() {
            @Override
            public void run() {
                toRest();
                fitCover();
            }
        });
    }

    // -- the song

    private void read() {
        MediaController controller = MediaController.getInstance();
        MessageObject song = controller.getPlayingMessageObject();
        long now = SystemClock.uptimeMillis();
        if (song == null) {
            if (songGone == 0) {
                songGone = now;
            } else if (now - songGone > GONE_MS) {
                leave(ended);
            }
            return;
        }
        songGone = 0;
        boolean isMusic = song.isMusic();
        if (isMusic != music) {
            music = isMusic;  // a voice message plays meanwhile: the card waits unseen
            setVisibility(music ? VISIBLE : GONE);
        }
        if (!music) {
            return;
        }
        boolean stands = controller.isMessagePaused();
        float at = gesture == SEEK ? seekTo : Math.max(0f, Math.min(1f, song.audioProgress));
        double length = song.getDuration();
        String from = clock(length * at);
        String to = clock(length);
        String times = from + " / " + to;
        if (stands != paused || Math.abs(at - progress) * wide > 0.4f
                || (focus > 0f && !times.equals(shownTimes))) {
            paused = stands;
            progress = at;
            shownTimes = times;
            left = from;
            right = to;
            invalidate();
        }
        readColors();
    }

    private static String clock(double seconds) {
        int all = (int) Math.max(0, seconds);
        String tail = (all % 60 < 10 ? ":0" : ":") + all % 60;
        int minutes = all / 60;
        if (minutes < 60) {
            return minutes + tail;
        }
        return minutes / 60 + (minutes % 60 < 10 ? ":0" : ":") + minutes % 60 + tail;
    }

    /** The card takes a dark shade of the cover's own main color, the bar a light one. */
    private void readColors() {
        ImageReceiver receiver = cover.getImageReceiver();
        Bitmap bitmap = receiver != null ? receiver.getBitmap() : null;
        if (bitmap == null || bitmap.isRecycled() || System.identityHashCode(bitmap) == colorsOf) {
            return;
        }
        colorsOf = System.identityHashCode(bitmap);
        final ArgbEvaluator colors = new ArgbEvaluator();
        int main = Bars.vividParts(Bars.coverPalette(bitmap))[1] | 0xFF000000;
        final int fromBack = back;
        final int fromAccent = accent;
        final int toBack = mix(main, 0xFF121214, 0.72f);
        final int toAccent = mix(main, 0xFFFFFFFF, 0.45f);
        if (recolor != null) {
            recolor.cancel();
        }
        recolor = ValueAnimator.ofFloat(0f, 1f);
        recolor.setDuration(300);
        recolor.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float t = (Float) animator.getAnimatedValue();
                back = (Integer) colors.evaluate(t, fromBack, toBack);
                accent = (Integer) colors.evaluate(t, fromAccent, toAccent);
                invalidate();
            }
        });
        recolor.start();
    }

    /** A plain mix: ArgbEvaluator's goes through light and leaves the card too bright. */
    private static int mix(int from, int to, float part) {
        int color = 0xFF;
        for (int shift = 16; shift >= 0; shift -= 8) {
            int a = from >> shift & 0xFF;
            int b = to >> shift & 0xFF;
            color = color << 8 | Math.round(a + (b - a) * part);
        }
        return color;
    }

    // -- focus

    private void setFocus(boolean on) {
        removeCallbacks(rest);
        if (closed) {
            return;
        }
        if (on) {
            postDelayed(rest, FOCUS_MS);
        }
        if (on == focused) {
            return;
        }
        focused = on;
        if (focusing != null) {
            focusing.cancel();
        }
        if (on) {
            opened = true;  // the window first, the card grows inside it
            placeWindow();
        }
        focusing = ValueAnimator.ofFloat(focus, on ? 1f : 0f);
        focusing.setDuration(on ? 240 : 200);
        focusing.setInterpolator(new DecelerateInterpolator(1.8f));
        focusing.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                focus = (Float) animator.getAnimatedValue();
                placeCover();
                invalidate();
            }
        });
        focusing.addListener(new AnimatorListenerAdapter() {
            private boolean cancelled;

            @Override
            public void onAnimationCancel(Animator animator) {
                cancelled = true;
            }

            @Override
            public void onAnimationEnd(Animator animator) {
                if (!cancelled && !focused) {
                    opened = false;  // what is under the closed part gets its touches back
                    placeWindow();
                }
            }
        });
        focusing.start();
        if (on) {
            removeCallbacks(tick);
            post(tick);
        }
    }

    // -- drawing

    // All of it follows from the card's size: `high` and `broad` are how many times it is larger than when it was born.

    private float high() {
        return tall / (2f * HEIGHT * dp);
    }

    /** How many times larger the contents are in focus: as the height says, while they fit the width. */
    private float big() {
        return Math.min(high(), wide / (156f * dp));
    }

    private float small() {
        return Math.min(high(), wide / (136f * dp));
    }

    /** From rest to focus. */
    private float grown(float from, float to) {
        return from + (to - from) * focus;
    }

    private float cardHeight() {
        return grown(tall / 2f, tall);
    }

    /** The seek bar's part: grows less than the rest of the contents. */
    private float bar() {
        return between(big(), 0.85f, 1.4f);
    }

    private float rowMiddle() {
        return grown(tall / 4f, (tall - (BAR * bar() - 4f * Math.min(1f, big())) * dp) / 2f);
    }

    private float coverSize() {
        return grown(COVER * small(), COVER_BIG * big()) * dp;
    }

    private float coverLeft() {
        return grown(6f * small(), 8f * big()) * dp;
    }

    private void placeCover() {
        float size = coverSize();
        float scale = size / Math.max(1, cover.getLayoutParams().width);
        cover.setScaleX(scale);
        cover.setScaleY(scale);
        cover.setTranslationX(cardX - params.x + coverLeft());
        cover.setTranslationY(cardY - params.y + rowMiddle() - size / 2f);
    }

    /** One button's room: a wide card keeps them together in the middle of what the cover leaves. */
    private float slot() {
        return Math.min(buttonsRoom() / 3f, 64f * grown(small(), big()) * dp);
    }

    private float buttonsRoom() {
        return wide - coverLeft() - coverSize() - 6f * dp;
    }

    private float buttonsLeft() {
        return coverLeft() + coverSize() + 2f * dp + (buttonsRoom() - 3f * slot()) / 2f;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float width = wide;
        float height = cardHeight();
        float radius = RADIUS * between(high(), 0.85f, 1.5f) * dp;
        float bar = bar();
        float scale = grown(small(), big());
        float ends = TIMES * bar * dp;
        int whole = canvas.save();
        canvas.translate(cardX - params.x, cardY - params.y);
        box.set(0, 0, width, height);
        fill.setColor(back);
        canvas.drawRoundRect(box, radius, radius, fill);
        if (focus < 1f) {
            clip.reset();
            clip.addRoundRect(box, radius, radius, Path.Direction.CW);
        }

        float slot = slot();
        float middle = rowMiddle();
        for (int i = 0; i < 3; i++) {
            float x = buttonsLeft() + slot * (i + 0.5f);
            if (gesture == PRESS && part == i) {
                fill.setColor(0x26FFFFFF);
                canvas.drawCircle(x, middle, Math.min(slot / 2f, 19f * scale * dp), fill);
            }
            glyph(canvas, i == 0 ? previous : i == 2 ? next : paused ? play : pause, x, middle, (i == 1 ? 26f : 22f) * scale * dp);
        }

        // the hairline along the bottom edge and the seek bar are one line: focus carries it from one to the other
        float from = ends * focus;
        float to = width - from;
        float thick = grown(2.5f, 4f * bar) * dp;
        float restY = height - thick / 2f;
        float y = restY + (height - 17f * bar * dp - restY) * focus;
        float at = from + (to - from) * progress;
        float round = thick / 2f * focus;
        int saved = canvas.save();
        if (focus < 1f) {
            canvas.clipPath(clip);
        }
        box.set(from, y - thick / 2f, to, y + thick / 2f);
        fill.setColor(0x30FFFFFF);
        canvas.drawRoundRect(box, round, round, fill);
        box.right = at;
        fill.setColor(accent);
        canvas.drawRoundRect(box, round, round, fill);
        canvas.restoreToCount(saved);
        if (focus > 0f) {
            canvas.drawCircle(at, y, (gesture == SEEK ? 8f : 5.5f) * bar * dp * focus, fill);
            text.setColor(0xFFFFFF | (Math.round(190 * focus) << 24));
            text.setTextSize(10.5f * bar * dp);
            float base = y - (text.ascent() + text.descent()) / 2f;
            canvas.drawText(left, ends / 2f, base, text);
            canvas.drawText(right, width - ends / 2f, base, text);
        }

        float half = edge.getStrokeWidth() / 2f;
        box.set(half, half, width - half, height - half);
        canvas.drawRoundRect(box, radius - half, radius - half, edge);
        if (gesture == RESIZE) {
            // the size it would go back to: its line is lit while the edge sticks to it
            pulled.setColor(accent);
            pulled.setAlpha(heldWide && heldTall ? 255 : 110);
            canvas.drawRoundRect(box, radius - half, radius - half, pulled);
        }
        canvas.restoreToCount(whole);
    }

    private static void glyph(Canvas canvas, Drawable icon, float x, float y, float size) {
        int half = Math.round(size / 2f);
        int cx = Math.round(x);
        int cy = Math.round(y);
        icon.setBounds(cx - half, cy - half, cx + half, cy + half);
        icon.draw(canvas);
    }

    // -- touch

    @Override
    public boolean onInterceptTouchEvent(MotionEvent event) {
        return true;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (closed) {
            return false;
        }
        float rawX = event.getRawX();
        float rawY = event.getRawY();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_OUTSIDE:
                setFocus(false);
                return true;
            case MotionEvent.ACTION_DOWN:
                if (moving != null) {
                    moving.cancel();
                }
                downX = rawX;
                downY = rawY;
                startX = cardX;
                startY = cardY;
                float x = event.getX() - (cardX - params.x);
                float y = event.getY() - (cardY - params.y);
                part = partAt(x, y);
                removeCallbacks(rest);
                velocity = VelocityTracker.obtain();
                track(event);
                if (focus > 0.5f && edgeAt(x, y)) {
                    gesture = EDGE;
                } else if (focus > 0.5f && y > cardHeight() - BAR * bar() * dp) {
                    gesture = SEEK;
                    seek(x);
                } else {
                    gesture = PRESS;
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                track(event);
                if (gesture == SEEK) {
                    seek(event.getX() - (cardX - params.x));
                } else if (gesture == EDGE && Math.hypot(rawX - downX, rawY - downY) > slop) {
                    // along the edge, not across it: the card is taken by its side and carried
                    boolean across = pullX != 0 && pullY != 0
                            || Math.abs(rawX - downX) > Math.abs(rawY - downY) == (pullX != 0);
                    if (across) {
                        startResize();
                    } else {
                        startDrag();
                    }
                } else if (gesture == PRESS && Math.hypot(rawX - downX, rawY - downY) > slop) {
                    startDrag();
                }
                if (gesture == RESIZE) {
                    resize(rawX, rawY);
                }
                if (gesture == DRAG) {
                    drag(rawX, rawY);
                }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                track(event);
                release(event.getActionMasked() == MotionEvent.ACTION_UP);
                return true;
            default:
                return true;
        }
    }

    /** The finger is up; lifted is false when the system took the touch away: nothing is done then. */
    private void release(boolean lifted) {
        int was = gesture;
        gesture = NONE;
        boolean outside = false;
        if (was == EDGE && lifted && part == OUTSIDE) {
            outside = true;  // a tap beside the card
        } else if ((was == PRESS || was == EDGE) && lifted) {
            press();
        } else if (was == RESIZE) {
            endResize();
        } else if (was == SEEK && lifted) {
            MediaController controller = MediaController.getInstance();
            MessageObject song = controller.getPlayingMessageObject();
            if (song != null) {
                controller.seekToProgress(song, seekTo);
            }
        } else if (was == DRAG) {
            if (overCross && lifted) {
                leave(ended);
            } else {
                settle(true);
            }
        }
        dropCross();
        if (velocity != null) {
            velocity.recycle();
            velocity = null;
        }
        if (!closed) {
            setFocus(!outside && (was != DRAG || focused));
            invalidate();
        }
    }

    /** The window moves under the finger: the speed is measured on the screen, not in the view. */
    private void track(MotionEvent event) {
        if (velocity == null) {
            return;
        }
        MotionEvent copy = MotionEvent.obtain(event);
        copy.setLocation(event.getRawX(), event.getRawY());
        velocity.addMovement(copy);
        copy.recycle();
    }

    private int partAt(float x, float y) {
        if (x < 0 || y < 0 || x > wide || y > cardHeight()) {
            return OUTSIDE;
        }
        if (y > cardHeight() - BAR * bar() * dp * focus) {
            return -1;
        }
        if (x < coverLeft() + coverSize() + dp) {
            return COVER_PART;
        }
        return (int) between((x - buttonsLeft()) / slot(), 0f, 2f);
    }

    /** Whether the finger is on the card's rim; pullX and pullY say which edge or corner it took. */
    private boolean edgeAt(float x, float y) {
        float in = EDGE_IN * dp;
        float height = cardHeight();
        pullX = x < in ? -1 : x > wide - in ? 1 : 0;
        pullY = y < in ? -1 : y > height - in ? 1 : 0;
        if (pullX == 0 && pullY == 0) {
            return false;
        }
        float corner = CORNER * dp;
        if (pullX == 0) {
            pullX = x < corner ? -1 : x > wide - corner ? 1 : 0;
        } else if (pullY == 0) {
            pullY = y < corner ? -1 : y > height - corner ? 1 : 0;
        }
        return true;
    }

    // -- another size

    private void startResize() {
        gesture = RESIZE;
        startWide = wide;
        startTall = tall;
        heldWide = true;
        heldTall = true;
        lagWide = 0f;
        lagTall = 0f;
        stage = true;
        placeWindow();
    }

    /**
     * The pulled edge follows the finger, the opposite one stands. Within MAGNET of the size the card had before the
     * pull it takes that size, with a tick under the finger; it goes into the magnet and out of it smoothly.
     */
    private void resize(float rawX, float rawY) {
        Point room = room();
        int margin = px(MARGIN);
        float width = startWide;
        float height = startTall;
        if (pullX != 0) {
            float most = pullX > 0 ? room.x - margin - startX : startX + startWide - margin;
            width = between(startWide + pullX * (rawX - downX), MIN_WIDE * dp, Math.max(MIN_WIDE * dp, most));
        }
        if (pullY != 0) {
            float most = Math.min(maxTall(room), pullY > 0 ? room.y - margin - startY : startY + startTall - margin);
            height = between(startTall + pullY * (rawY - downY), MIN_TALL * dp, Math.max(MIN_TALL * dp, most));
        }
        boolean holdWide = Math.abs(width - startWide) < MAGNET * dp;
        boolean holdTall = Math.abs(height - startTall) < MAGNET * dp;
        if (holdWide) {
            width = startWide;
        }
        if (holdTall) {
            height = startTall;
        }
        if (holdWide != heldWide || holdTall != heldTall) {
            if (holdWide && !heldWide || holdTall && !heldTall) {
                performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            }
            heldWide = holdWide;
            heldTall = holdTall;
            catchUp(wide - width, tall - height);
        }
        aimWide = width;
        aimTall = height;
        applySize();
    }

    /** The size on the screen: the one aimed at and what is left of the jump to it. */
    private void applySize() {
        wide = aimWide + lagWide * lag;
        tall = aimTall + lagTall * lag;
        if (pullX < 0) {
            cardX = startX + startWide - wide;
        }
        if (pullY < 0) {
            cardY = startY + startTall - tall;
        }
        placeCover();
        invalidate();
    }

    private void catchUp(float fromWide, float fromTall) {
        if (catching != null) {
            catching.cancel();
        }
        lagWide = fromWide;
        lagTall = fromTall;
        lag = 1f;
        catching = ValueAnimator.ofFloat(1f, 0f);
        catching.setDuration(140);
        catching.setInterpolator(new DecelerateInterpolator(1.6f));
        catching.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                lag = (Float) animator.getAnimatedValue();
                if (stage) {
                    applySize();
                }
            }
        });
        catching.start();
    }

    private void endResize() {
        if (catching != null) {
            catching.cancel();
        }
        lag = 0f;
        applySize();
        stage = false;
        if (!heldWide || !heldTall) {
            prefs.edit().putFloat("wide", wide / dp).putFloat("tall", tall / dp).apply();
        }
        placeWindow();
        fitCover();
        settle(false);
    }

    private void press() {
        MediaController controller = MediaController.getInstance();
        MessageObject song = controller.getPlayingMessageObject();
        if (part == COVER_PART) {
            if (focused) {  // the first touch only wakes it: a stray one over another app opens nothing
                leave(open);
            }
            return;
        }
        if (song == null || part < 0) {
            return;
        }
        if (part == 0) {
            controller.playPreviousMessage();
        } else if (part == 2) {
            controller.playNextMessage();
        } else if (controller.isMessagePaused()) {
            controller.playMessage(song);
        } else {
            controller.pauseMessage(song);
        }
        read();
    }

    private void seek(float x) {
        float from = TIMES * bar() * dp;
        seekTo = between((x - from) / Math.max(1f, wide - 2f * from), 0f, 1f);
        read();
        invalidate();
    }

    private void startDrag() {
        gesture = DRAG;
        raiseCross();
        invalidate();
    }

    private void drag(float rawX, float rawY) {
        Point room = room();
        cardX = between(startX + rawX - downX, 0f, room.x - wide);
        cardY = between(startY + rawY - downY, 0f, room.y - cardHeight());
        placeWindow();
        boolean over = cross != null && cross.near(rawX, rawY);
        if (over != overCross) {
            overCross = over;
            cross.hold(over);
            performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            animate().scaleX(over ? 0.8f : 1f).scaleY(over ? 0.8f : 1f).alpha(over ? 0.6f : 1f).setDuration(140).start();
        }
    }

    /** Let go: on to the left, the middle or the right, wherever the throw would carry it; its height stays. */
    private void settle(boolean thrown) {
        Point room = room();
        float speedX = 0f;
        float speedY = 0f;
        if (thrown && velocity != null) {
            velocity.computeCurrentVelocity(1000);
            speedX = velocity.getXVelocity();
            speedY = velocity.getYVelocity();
        }
        animate().scaleX(1f).scaleY(1f).alpha(1f).setDuration(140).start();
        int margin = px(MARGIN);
        float x = (cardX - margin + speedX * 0.12f) / sideRoom(room);
        sideways = Math.round(Math.max(0f, Math.min(1f, x)) * 2f) / 2f;
        down = Math.max(0f, Math.min(1f, (cardY - margin + speedY * 0.08f) / downRoom(room)));
        prefs.edit().putFloat("x", sideways).putFloat("y", down).apply();
        final float fromX = cardX;
        final float fromY = cardY;
        final int toX = margin + Math.round(sideways * sideRoom(room));
        final int toY = margin + Math.round(down * downRoom(room));
        moving = ValueAnimator.ofFloat(0f, 1f);
        moving.setDuration(260);
        moving.setInterpolator(new DecelerateInterpolator(2f));
        moving.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float t = (Float) animator.getAnimatedValue();
                cardX = fromX + (toX - fromX) * t;
                cardY = fromY + (toY - fromY) * t;
                placeWindow();
            }
        });
        moving.start();
    }

    // -- the cross at the bottom of the screen while the card is dragged

    private void raiseCross() {
        dropCross();
        Cross target = new Cross(getContext(), dp);
        WindowManager.LayoutParams place = new WindowManager.LayoutParams(px(72f), px(72f),
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        place.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
        place.y = px(28f);
        try {
            windows.addView(target, place);
            cross = target;
            target.setAlpha(0f);
            target.animate().alpha(1f).setDuration(160).start();
        } catch (Throwable e) {
            Log.w(TAG, "popup cross: " + e);
        }
    }

    private void dropCross() {
        overCross = false;
        Cross old = cross;
        cross = null;
        if (old != null) {
            try {
                windows.removeViewImmediate(old);
            } catch (Throwable e) {
                Log.w(TAG, "popup cross: " + e);
            }
        }
    }

    private static final class Cross extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float dp;
        private final int[] at = new int[2];
        private boolean held;

        Cross(Context context, float dp) {
            super(context);
            this.dp = dp;
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeWidth(2.4f * dp);
        }

        boolean near(float rawX, float rawY) {
            if (getWidth() == 0) {
                return false;
            }
            getLocationOnScreen(at);
            return Math.hypot(rawX - at[0] - getWidth() / 2f, rawY - at[1] - getHeight() / 2f) < 60f * dp;
        }

        void hold(boolean held) {
            this.held = held;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float x = getWidth() / 2f;
            float y = getHeight() / 2f;
            float arm = 7.5f * dp;
            paint.setColor(held ? 0xF0D0393B : 0xD01C1B1F);
            canvas.drawCircle(x, y, (held ? 34f : 28f) * dp, paint);
            paint.setColor(0xFFFFFFFF);
            canvas.drawLine(x - arm, y - arm, x + arm, y + arm, paint);
            canvas.drawLine(x - arm, y + arm, x + arm, y - arm, paint);
        }
    }
}
