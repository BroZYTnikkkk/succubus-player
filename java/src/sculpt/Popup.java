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

/**
 * The popup player: a small card over every app (a TYPE_APPLICATION_OVERLAY window), a third of the screen wide and
 * as tall as Telegram's own strip with the song. The cover at the left, previous / pause / next at its right.
 *
 * Touched, it is in focus: it grows to twice the height, the cover with it, and the hairline along its bottom edge turns into a seek bar with the times.
 * A touch outside or a few seconds alone take the focus away. Dragged, it goes where the finger goes and rests at the
 * left, the middle or the right; let go over the cross at the bottom of the screen, it closes. A tap on the cover
 * while in focus goes back to the player.
 *
 * Static-only API: Python never holds an object of this DEX. It makes the cover's view (Telegram's BackupImageView)
 * and fills it when the song changes; everything else is read from MediaController here, twice a second at rest.
 */
public final class Popup extends FrameLayout {
    private static final String TAG = "SculptPlayer";
    private static final String PREFS = "succubus_popup";

    private static final float HEIGHT = 48f;  // dp, at rest
    private static final float MORE = 48f;  // dp it grows by in focus
    private static final float ROW = 64f;  // dp of it over the seek bar in focus
    private static final float MARGIN = 8f;  // dp from the screen's edges
    private static final float COVER = 36f;
    private static final float COVER_BIG = 52f;  // in focus
    private static final float RADIUS = 16f;
    private static final float TIMES = 36f;  // dp at each end of the seek bar
    private static final long FOCUS_MS = 4000;
    private static final long GONE_MS = 3000;  // no song for this long: the popup closes

    private static final int NONE = 0;
    private static final int PRESS = 1;
    private static final int DRAG = 2;
    private static final int SEEK = 3;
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
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Path clip = new Path();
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

    private int gesture = NONE;
    private int part = -1;
    private float downX;
    private float downY;
    private int startX;
    private int startY;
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
        text.setTextSize(10.5f * dp);
        text.setFontFeatureSettings("tnum");
        text.setTextAlign(Paint.Align.CENTER);

        // laid out at its big size and scaled down at rest: the picture is sharp in both
        addView(cover, new LayoutParams(px(COVER_BIG), px(COVER_BIG)));
        cover.setPivotX(0f);
        cover.setPivotY(0f);
        placeCover();

        params = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.setTitle("Succubus popup");
        toRest();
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

    /** A third of the screen's shorter side, so a phone lying on its side keeps the same card. */
    private void toRest() {
        Point room = room();
        params.width = Math.min(room.x, room.y) / 3;
        params.height = px(focus > 0f ? HEIGHT + MORE : HEIGHT);
        params.x = px(MARGIN) + Math.round(sideways * sideRoom(room));
        params.y = px(MARGIN) + Math.round(down * downRoom(room));
    }

    private int sideRoom(Point room) {
        return Math.max(1, room.x - params.width - 2 * px(MARGIN));
    }

    /** How far down it may rest: in focus it must still fit. */
    private int downRoom(Point room) {
        return Math.max(1, room.y - px(HEIGHT + MORE) - 2 * px(MARGIN));
    }

    private void update() {
        if (!closed && isAttachedToWindow()) {
            windows.updateViewLayout(this, params);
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
        for (ValueAnimator animator : new ValueAnimator[]{recolor, focusing, moving}) {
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
        gesture = NONE;
        dropCross();
        toRest();
        post(new Runnable() {
            @Override
            public void run() {
                update();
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
        if (stands != paused || Math.abs(at - progress) * getWidth() > 0.4f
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
            params.height = px(HEIGHT + MORE);  // the window first, the card grows inside it
            update();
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
                    params.height = px(HEIGHT);  // what is under the closed part gets its touches back
                    update();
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

    /** Between its size at rest and the one in focus, in pixels. */
    private float grown(float small, float big) {
        return (small + (big - small) * focus) * dp;
    }

    private float coverInset() {
        return grown((HEIGHT - COVER) / 2f, 8f);
    }

    private void placeCover() {
        float scale = grown(COVER, COVER_BIG) / (COVER_BIG * dp);
        cover.setScaleX(scale);
        cover.setScaleY(scale);
        cover.setTranslationX(coverInset());
        cover.setTranslationY(coverInset());
    }

    private float buttonsLeft() {
        return coverInset() + grown(COVER, COVER_BIG) + 2f * dp;
    }

    private float slot() {
        return (getWidth() - buttonsLeft() - 4f * dp) / 3f;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float width = getWidth();
        float height = (HEIGHT + MORE * focus) * dp;
        float radius = RADIUS * dp;
        box.set(0, 0, width, height);
        fill.setColor(back);
        canvas.drawRoundRect(box, radius, radius, fill);
        if (focus < 1f) {
            clip.reset();
            clip.addRoundRect(box, radius, radius, Path.Direction.CW);
        }

        float slot = slot();
        float middle = coverInset() + grown(COVER, COVER_BIG) / 2f;
        for (int i = 0; i < 3; i++) {
            float x = buttonsLeft() + slot * (i + 0.5f);
            if (gesture == PRESS && part == i) {
                fill.setColor(0x26FFFFFF);
                canvas.drawCircle(x, middle, Math.min(slot / 2f, 19f * dp), fill);
            }
            glyph(canvas, i == 0 ? previous : i == 2 ? next : paused ? play : pause, x, middle);
        }

        // the hairline along the bottom edge and the seek bar are one line: focus carries it from one to the other
        float from = TIMES * dp * focus;
        float to = width - from;
        float thick = (2.5f + 1.5f * focus) * dp;
        float restY = height - thick / 2f;
        float y = restY + (height - 17f * dp - restY) * focus;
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
            canvas.drawCircle(at, y, (gesture == SEEK ? 8f : 5.5f) * dp * focus, fill);
            text.setColor(0xFFFFFF | (Math.round(190 * focus) << 24));
            float base = y - (text.ascent() + text.descent()) / 2f;
            canvas.drawText(left, TIMES / 2f * dp, base, text);
            canvas.drawText(right, width - TIMES / 2f * dp, base, text);
        }

        float half = edge.getStrokeWidth() / 2f;
        box.set(half, half, width - half, height - half);
        canvas.drawRoundRect(box, radius - half, radius - half, edge);
    }

    private static void glyph(Canvas canvas, Drawable icon, float x, float y) {
        int half = icon.getIntrinsicWidth() / 2;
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
                startX = params.x;
                startY = params.y;
                part = partAt(event.getX(), event.getY());
                removeCallbacks(rest);
                velocity = VelocityTracker.obtain();
                track(event);
                if (focus > 0.5f && event.getY() > ROW * dp) {
                    gesture = SEEK;
                    seek(event.getX());
                } else {
                    gesture = PRESS;
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                track(event);
                if (gesture == SEEK) {
                    seek(event.getX());
                } else if (gesture == PRESS && Math.hypot(rawX - downX, rawY - downY) > slop) {
                    gesture = DRAG;
                    raiseCross();
                    invalidate();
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
        if (was == PRESS && lifted) {
            press();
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
                settle();
            }
        }
        dropCross();
        if (velocity != null) {
            velocity.recycle();
            velocity = null;
        }
        if (!closed) {
            setFocus(was != DRAG || focused);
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
        if (y > grown(HEIGHT, ROW)) {
            return -1;
        }
        return x < buttonsLeft() ? COVER_PART : Math.min(2, (int) ((x - buttonsLeft()) / slot()));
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
        float from = TIMES * dp;
        seekTo = Math.max(0f, Math.min(1f, (x - from) / Math.max(1f, getWidth() - 2f * from)));
        read();
        invalidate();
    }

    private void drag(float rawX, float rawY) {
        Point room = room();
        params.x = Math.max(0, Math.min(room.x - params.width, startX + Math.round(rawX - downX)));
        params.y = Math.max(0, Math.min(room.y - params.height, startY + Math.round(rawY - downY)));
        update();
        boolean over = cross != null && cross.near(rawX, rawY);
        if (over != overCross) {
            overCross = over;
            cross.hold(over);
            performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            animate().scaleX(over ? 0.8f : 1f).scaleY(over ? 0.8f : 1f).alpha(over ? 0.6f : 1f).setDuration(140).start();
        }
    }

    /** Let go: on to the left, the middle or the right, wherever the throw would carry it; its height stays. */
    private void settle() {
        Point room = room();
        float speedX = 0f;
        float speedY = 0f;
        if (velocity != null) {
            velocity.computeCurrentVelocity(1000);
            speedX = velocity.getXVelocity();
            speedY = velocity.getYVelocity();
        }
        animate().scaleX(1f).scaleY(1f).alpha(1f).setDuration(140).start();
        int margin = px(MARGIN);
        float x = (params.x - margin + speedX * 0.12f) / sideRoom(room);
        sideways = Math.round(Math.max(0f, Math.min(1f, x)) * 2f) / 2f;
        down = Math.max(0f, Math.min(1f, (params.y - margin + speedY * 0.08f) / downRoom(room)));
        prefs.edit().putFloat("x", sideways).putFloat("y", down).apply();
        final int fromX = params.x;
        final int fromY = params.y;
        final int toX = margin + Math.round(sideways * sideRoom(room));
        final int toY = margin + Math.round(down * downRoom(room));
        moving = ValueAnimator.ofFloat(0f, 1f);
        moving.setDuration(260);
        moving.setInterpolator(new DecelerateInterpolator(2f));
        moving.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float t = (Float) animator.getAnimatedValue();
                params.x = Math.round(fromX + (toX - fromX) * t);
                params.y = Math.round(fromY + (toY - fromY) * t);
                update();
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
