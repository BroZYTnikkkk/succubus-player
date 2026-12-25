// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.PixelCopy;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.Window;
import android.view.animation.PathInterpolator;

/**
 * The theme editor's stage (sculpt/themes_edit.py): a plate over the whole screen with a window in it, and in the
 * window the player itself, made smaller, playing on. The editor is a window of its own above the player's, so a tap
 * comes here and not to the player: it picks the part under the finger, and a frame goes over to that part.
 *
 * A block dragged up or down, or a button of the tools' row dragged sideways, changes its place among the others
 * (P-263): for that time a picture of the player is cut into cards, and only the cards move (Slots). The theme changes
 * once, when the card is on its place; the cards fade when the player stands in its new order.
 */
public final class Stage extends View {
    private static final long MOVE_MS = 260, HINT_MS = 1600, WAIT_MS = 1500;
    private static final int IDLE = 0, TOUCHED = 1, DRAGGED = 2, SETTLING = 3, SAVING = 4, FADING = 5;
    private static final int NO_SHOT = 0, SHOOTING = 1, SHOT = 2, FAILED = 3;
    private static final PathInterpolator EASE = new PathInterpolator(0.2f, 0f, 0f, 1f);

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path plate = new Path();
    private final RectF hole = new RectF(), frame = new RectF(), from = new RectF(), to = new RectF(), tmp = new RectF();
    private final float dp;
    private int color, accent;
    private float radius, frameAlpha;
    private float[] parts = new float[0];  // left, top, right, bottom of each, on the screen of the player as it is when open
    private Runnable onTap;
    private int tapped = -1;
    private float downX, downY;
    private long hintAt;
    private ValueAnimator moving, fitting;
    private View player;
    private float scale = 1f;
    private float originX, originY;  // where the player's parent stands in this view

    private Runnable onDrop;
    private Window window;  // the player's
    private float[] blocks = new float[0], tools = new float[0];  // what can be dragged, as in parts
    private int mode = IDLE, block, tool, pointer;
    private boolean dead;  // this touch is neither a tap nor a drag any more
    private VelocityTracker tracker;
    private float[] cards;  // those of blocks or tools that change places now
    private boolean across;  // the tools: from side to side
    private Slots slots;
    private Spring1D mark;  // the place that waits for the card in the hand
    private float lockX, lockY, grabbed, far;
    private float shown, lifted;  // 0..1: the cards over the player, the held one over the others
    private long stepAt;
    private int shotState = NO_SHOT, shotNumber;
    private Bitmap shot;
    private BitmapShader shader;
    private float shotLeft, shotTop;
    private final RectF card = new RectF();

    private Stage(Context context) {
        super(context);
        dp = context.getResources().getDisplayMetrics().density;
    }

    /** Python holds only the holder: after a plugin reload it cannot wrap a view of a class it knew from the old DEX. */
    public static void attach(ViewGroup holder, int color, int accent, Runnable onTap, Runnable onDrop) {
        Stage view = new Stage(holder.getContext());
        view.color = color;
        view.accent = accent;
        view.onTap = onTap;
        view.onDrop = onDrop;
        holder.addView(view, 0, new ViewGroup.LayoutParams(-1, -1));
    }

    private static Stage of(ViewGroup holder) {
        return (Stage) holder.getChildAt(0);
    }

    public static void colors(ViewGroup holder, int color, int accent) {
        Stage stage = of(holder);
        stage.color = color;
        stage.accent = accent;
        stage.invalidate();
    }

    /** The part a tap picked last: its place in parts(), -1 for none of them. */
    public static int tapped(ViewGroup holder) {
        return (of(holder)).tapped;
    }

    /** Four numbers a part, in the player's own px; an earlier one wins where two lie over each other. */
    public static void parts(ViewGroup holder, float[] rects) {
        (of(holder)).parts = rects;
    }

    /**
     * What can be dragged: the blocks top to bottom and the tools' buttons left to right, four numbers each as in
     * parts(). False while something is being dragged: what was given before still counts.
     */
    public static boolean cards(ViewGroup holder, float[] blocks, float[] tools, Window window) {
        Stage stage = of(holder);
        if (stage.mode == TOUCHED || stage.mode == DRAGGED || stage.mode == SETTLING) {
            return false;
        }
        stage.blocks = blocks;
        stage.tools = tools;
        stage.window = window;
        if (stage.mode == SAVING) {
            stage.mode = FADING;
            stage.invalidate();
        }
        return true;
    }

    /** What was dropped: 1 for the tools and 0 for the blocks, the one that was dragged, then who stands on each place. */
    public static int[] dropped(ViewGroup holder) {
        Stage stage = of(holder);
        if (stage.slots == null) {
            return new int[0];
        }
        int[] order = stage.slots.order(), said = new int[order.length + 2];
        said[0] = stage.across ? 1 : 0;
        said[1] = stage.slots.held();
        System.arraycopy(order, 0, said, 2, order.length);
        return said;
    }

    /** All parts light up for a moment: this is what can be tapped. */
    public static void hint(ViewGroup holder) {
        Stage stage = of(holder);
        stage.hintAt = android.os.SystemClock.uptimeMillis();
        stage.invalidate();
    }

    /** The frame goes to a part; with no size it fades. px of the player. */
    public static void pick(ViewGroup holder, float left, float top, float right, float bottom) {
        Stage stage = of(holder);
        boolean shown = right > left && bottom > top;
        if (shown && Math.abs(stage.to.left - left) + Math.abs(stage.to.top - top) + Math.abs(stage.to.right - right)
                + Math.abs(stage.to.bottom - bottom) < 1f && stage.frameAlpha == 1f) {
            return;
        }
        if (stage.moving != null) {
            stage.moving.cancel();
        }
        float alpha = stage.frameAlpha;
        if (shown) {
            stage.to.set(left, top, right, bottom);
            stage.from.set(alpha > 0f ? stage.frame : stage.to);
        } else {
            stage.from.set(stage.frame);
            stage.to.set(stage.frame);
        }
        stage.moving = ValueAnimator.ofFloat(0f, 1f);
        stage.moving.setDuration(MOVE_MS);
        stage.moving.setInterpolator(EASE);
        stage.moving.addUpdateListener(a -> {
            float at = (float) a.getAnimatedValue();
            stage.frame.set(mix(stage.from.left, stage.to.left, at), mix(stage.from.top, stage.to.top, at),
                    mix(stage.from.right, stage.to.right, at), mix(stage.from.bottom, stage.to.bottom, at));
            stage.frameAlpha = mix(alpha, shown ? 1f : 0f, at);
            stage.invalidate();
        });
        stage.moving.start();
    }

    /**
     * The player goes from where it stands to this scale with its top left corner here (px of this view); the window
     * and panel (which comes from below by its height) go with it. done runs at the end, once, also when it is cut short.
     */
    public static void fit(ViewGroup holder, View player, View panel, float scale, float left, float top, float radius, long ms, Runnable done) {
        Stage stage = of(holder);
        if (stage.fitting != null) {
            stage.fitting.cancel();
        }
        stage.player = player;
        int[] mine = new int[2], theirs = new int[2];
        stage.getLocationOnScreen(mine);
        ((View) player.getParent()).getLocationOnScreen(theirs);
        stage.originX = theirs[0] - mine[0] + player.getLeft();
        stage.originY = theirs[1] - mine[1] + player.getTop();
        player.setPivotX(0f);
        player.setPivotY(0f);
        float scale0 = player.getScaleX(), x0 = player.getTranslationX(), y0 = player.getTranslationY(), radius0 = stage.radius;
        boolean whole = scale == 1f;
        float x1 = whole ? 0f : left - stage.originX, y1 = whole ? 0f : top - stage.originY;
        float panel0 = panel == null ? 0f : panel.getTranslationY(), panel1 = whole && panel != null ? panel.getHeight() : 0f;
        ValueAnimator animator = ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(ms);
        animator.setInterpolator(EASE);
        animator.addUpdateListener(a -> {
            float at = (float) a.getAnimatedValue();
            stage.scale = mix(scale0, scale, at);
            player.setScaleX(stage.scale);
            player.setScaleY(stage.scale);
            player.setTranslationX(mix(x0, x1, at));
            player.setTranslationY(mix(y0, y1, at));
            stage.radius = mix(radius0, radius, at);
            if (panel != null) {
                panel.setTranslationY(mix(panel0, panel1, at));
            }
            stage.place();
        });
        animator.addListener(new AnimatorListenerAdapter() {
            private boolean said;

            @Override
            public void onAnimationEnd(Animator a) {
                if (stage.fitting == animator) {
                    stage.fitting = null;
                }
                if (!said && done != null) {
                    said = true;
                    done.run();
                }
            }
        });
        stage.fitting = animator;
        animator.start();
    }

    /** The player at its own size and place again, at once: the editor's window is going. */
    public static void release(ViewGroup holder, View player) {
        Stage stage = of(holder);
        if (stage.fitting != null) {
            stage.fitting.cancel();
        }
        if (stage.moving != null) {
            stage.moving.cancel();
        }
        stage.onTap = null;
        stage.onDrop = null;
        stage.window = null;
        stage.forget();
        stage.player = null;
        player.setScaleX(1f);
        player.setScaleY(1f);
        player.setTranslationX(0f);
        player.setTranslationY(0f);
    }

    private static float mix(float a, float b, float at) {
        return a + (b - a) * at;
    }

    /** Where the player's layout itself begins: the parts are counted from there, and the window from its padding on. */
    private float pageLeft() {
        return player == null ? hole.left : hole.left - player.getPaddingLeft() * scale;
    }

    private void place() {
        if (player == null) {
            return;
        }
        float x = originX + player.getTranslationX(), y = originY + player.getTranslationY();
        // the player's layout goes over the screen's edges by its padding, and nothing is drawn there
        hole.set(x + player.getPaddingLeft() * scale, y, x + (player.getWidth() - player.getPaddingRight()) * scale, y + player.getHeight() * scale);
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        if (hole.isEmpty()) {
            return;  // the player still stands whole under this window
        }
        if (slots != null) {
            arrange(canvas);  // under the plate: it cuts what goes over the window's edges
        }
        plate.rewind();
        plate.setFillType(Path.FillType.EVEN_ODD);
        plate.addRect(0f, 0f, getWidth(), getHeight(), Path.Direction.CW);
        plate.addRoundRect(hole, radius, radius, Path.Direction.CW);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(color);
        canvas.drawPath(plate, paint);
        if (radius > 0f) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(dp);
            paint.setColor(accent);
            paint.setAlpha(70);
            canvas.drawRoundRect(hole, radius, radius, paint);
        }
        long since = android.os.SystemClock.uptimeMillis() - hintAt;
        if (hintAt > 0 && since < HINT_MS) {
            float glow = (float) Math.sin(Math.PI * since / HINT_MS);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(1.2f * dp);
            for (int i = 0; i + 3 < parts.length; i += 4) {
                paint.setColor(accent);
                paint.setAlpha(Math.round(170 * glow));
                outline(canvas, parts[i], parts[i + 1], parts[i + 2], parts[i + 3]);
            }
            postInvalidateOnAnimation();
        }
        float framed = frameAlpha * (1f - shown);
        if (framed > 0f) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(4f * dp);
            paint.setColor(0xFF000000);
            paint.setAlpha(Math.round(90 * framed));
            outline(canvas, frame.left, frame.top, frame.right, frame.bottom);
            paint.setStrokeWidth(2f * dp);
            paint.setColor(accent);
            paint.setAlpha(Math.round(255 * framed));
            outline(canvas, frame.left, frame.top, frame.right, frame.bottom);
        }
    }

    /** A part's outline, a little around it and never out of the window. */
    private void outline(Canvas canvas, float left, float top, float right, float bottom) {
        float room = 3f * dp, edge = 2f * dp;
        float page = pageLeft();
        tmp.set(Math.max(hole.left + edge, page + left * scale - room), Math.max(hole.top + edge, hole.top + top * scale - room),
                Math.min(hole.right - edge, page + right * scale + room), Math.min(hole.bottom - edge, hole.top + bottom * scale + room));
        float round = Math.min(Math.min(tmp.width(), tmp.height()) / 2f, 10f * dp);
        canvas.drawRoundRect(tmp, round, round, paint);
    }

    // -- the cards that change places

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
            if (tracker != null) {
                tracker.recycle();
            }
            tracker = VelocityTracker.obtain();
        }
        if (tracker != null) {
            tracker.addMovement(event);
        }
        int index = event.findPointerIndex(pointer);
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                pointer = event.getPointerId(0);
                down(event.getX(), event.getY());
                return true;
            case MotionEvent.ACTION_MOVE:
                if (index >= 0) {
                    move(event.getX(index), event.getY(index));
                }
                return true;
            case MotionEvent.ACTION_POINTER_UP:
                if (event.getPointerId(event.getActionIndex()) == pointer) {
                    up();
                    dead = true;  // the other finger goes on with nothing
                }
                return true;
            case MotionEvent.ACTION_UP:
                up();
                break;
            case MotionEvent.ACTION_CANCEL:
                if (mode == DRAGGED) {
                    let(false);
                } else if (mode == TOUCHED) {
                    forget();
                }
                break;
            default:
                return true;
        }
        if (tracker != null) {
            tracker.recycle();
            tracker = null;
        }
        return true;
    }

    private void down(float x, float y) {
        downX = x;
        downY = y;
        far = 0f;
        dead = false;
        if (mode == SETTLING) {  // a card on its way is caught again
            int found = slots.under(across ? (x - pageLeft()) / scale : (y - hole.top) / scale);
            dead = found < 0 || across && Math.abs((y - hole.top) / scale - (cards[1] + cards[3]) / 2f) > cards[3] - cards[1];
            if (!dead) {
                hold(found, x, y);
            }
            return;
        }
        if (mode == SAVING) {
            dead = true;
            return;
        }
        forget();
        if (hole.contains(x, y) && player != null && onDrop != null) {
            float px = (x - pageLeft()) / scale, py = (y - hole.top) / scale;
            block = blocks.length < 8 ? -1 : under(blocks, px, py, 11f * dp);
            tool = tools.length < 8 ? -1 : under(tools, px, py, 11f * dp);
            if (block >= 0 || tool >= 0) {
                mode = TOUCHED;
                shoot();  // now, so that it is there when the finger has moved
            }
        }
    }

    private void move(float x, float y) {
        int slop = ViewConfiguration.get(getContext()).getScaledTouchSlop();
        float dx = x - downX, dy = y - downY;
        far = Math.max(far, (float) Math.hypot(dx, dy));
        if (mode == TOUCHED && far > slop) {
            across = tool >= 0 && Math.abs(dx) > Math.abs(dy);
            if (!across && (block < 0 || Math.abs(dx) > Math.abs(dy))) {
                forget();  // nothing goes that way
                return;
            }
            cards = across ? tools : blocks;
            int count = cards.length / 4, first = across ? 0 : 1;
            float[] start = new float[count], size = new float[count];
            for (int i = 0; i < count; i++) {
                start[i] = cards[4 * i + first];
                size[i] = cards[4 * i + first + 2] - start[i];
            }
            slots = new Slots(start, size, 4f * dp);
            shown = lifted = 0f;
            stepAt = 0;
            int taken = across ? tool : block;
            mark = Spring1D.create(start[taken], 1f, 700f);
            float now = (float) Math.hypot(dx, dy), part = now > slop ? slop / now : 1f;
            hold(taken, downX + dx * part, downY + dy * part);  // a quick finger is far beyond the slop by now: only that is lost
        }
        if (mode == DRAGGED && slots.drag(grabbed + (across ? x - lockX : y - lockY) / scale)) {
            performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        }
        if (mode == DRAGGED) {
            invalidate();
        }
    }

    /** From here on the card goes with the finger, from where it stands: it never jumps to it. */
    private void hold(int taken, float x, float y) {
        mode = DRAGGED;
        slots.take(taken);
        grabbed = slots.at(taken);
        lockX = x;
        lockY = y;
        performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
        invalidate();
    }

    private void up() {
        boolean tap = !dead && far <= 2 * ViewConfiguration.get(getContext()).getScaledTouchSlop() && hole.contains(downX, downY);
        if (mode == DRAGGED) {
            tap &= !slots.changed();
            let(true);
        } else if (mode == TOUCHED) {
            forget();
        }
        if (tap && onTap != null) {
            tapped = under((downX - pageLeft()) / scale, (downY - hole.top) / scale);
            performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            onTap.run();
        }
    }

    private void let(boolean keep) {
        float speed = 0f;
        if (keep && tracker != null) {
            tracker.computeCurrentVelocity(1000, 5000f * dp);
            speed = (across ? tracker.getXVelocity(pointer) : tracker.getYVelocity(pointer)) / scale;
        }
        slots.let(speed, keep);
        mode = SETTLING;
        invalidate();
    }

    /** The cards are gone, and the picture with them. */
    private void forget() {
        mode = IDLE;
        slots = null;
        cards = null;
        shot = null;
        shader = null;
        shotState = NO_SHOT;
        shotNumber++;
        shown = lifted = 0f;
        invalidate();
    }

    /** A picture of the small player as it is on the screen; without one the cards are plain plates. */
    private void shoot() {
        int number = ++shotNumber;
        shotState = FAILED;
        if (window == null) {
            return;
        }
        int[] mine = new int[2], theirs = new int[2];
        getLocationOnScreen(mine);
        View decor = window.getDecorView();
        decor.getLocationOnScreen(theirs);
        int left = Math.max(0, Math.round(hole.left)), top = Math.max(0, Math.round(hole.top));
        Rect area = new Rect(left, top, Math.round(hole.right), Math.round(hole.bottom));
        area.offset(mine[0] - theirs[0], mine[1] - theirs[1]);
        if (!area.intersect(0, 0, decor.getWidth(), decor.getHeight())) {
            return;
        }
        shotLeft = area.left + theirs[0] - mine[0];
        shotTop = area.top + theirs[1] - mine[1];
        try {
            Bitmap made = Bitmap.createBitmap(area.width(), area.height(), Bitmap.Config.ARGB_8888);
            shotState = SHOOTING;
            PixelCopy.request(window, area, made, result -> {
                if (number != shotNumber) {
                    return;
                }
                shotState = result == PixelCopy.SUCCESS ? SHOT : FAILED;
                if (shotState == SHOT) {
                    shot = made;
                    shader = new BitmapShader(made, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                }
                invalidate();
            }, new Handler(Looper.getMainLooper()));
        } catch (Throwable e) {
            shotState = FAILED;
            Log.w("SculptPlayer", "stage: " + e);
        }
    }

    private static float toward(float value, float to, float step) {
        return value < to ? Math.min(to, value + step) : Math.max(to, value - step);
    }

    private void arrange(Canvas canvas) {
        long now = System.nanoTime();
        float seconds = stepAt == 0 ? 0f : Math.min(0.05f, (now - stepAt) / 1e9f);
        stepAt = now;
        boolean moves = slots.step(seconds);
        if (mark.target != slots.place(slots.held())) {
            mark.setTarget(slots.place(slots.held()));
        }
        mark.step(seconds);
        if (Math.abs(mark.value - mark.target) < 0.4f) {
            mark.snap(mark.target);
        } else {
            moves = true;
        }
        if (mode == SETTLING && !moves) {
            if (slots.changed() && onDrop != null) {
                mode = SAVING;
                int number = shotNumber;
                post(onDrop);
                postDelayed(() -> {  // no answer: the player is as it is
                    if (mode == SAVING && number == shotNumber) {
                        mode = FADING;
                        invalidate();
                    }
                }, WAIT_MS);
            } else {
                mode = FADING;
            }
        }
        float there = mode == FADING || shotState == SHOOTING ? 0f : 1f, up = slots.inHand() ? 1f : 0f;
        shown = toward(shown, there, seconds / 0.16f);
        lifted = toward(lifted, up, seconds / 0.14f);
        if (mode == FADING && shown == 0f) {
            post(() -> {
                if (mode == FADING && shown == 0f) {
                    forget();
                }
            });
            return;
        }
        if (moves || shown != there || lifted != up) {
            postInvalidateOnAnimation();
        } else {
            stepAt = 0;  // the next frame may be long after
        }
        if (shown == 0f) {
            return;
        }
        int saved = shown < 1f ? canvas.saveLayerAlpha(hole, Math.round(255 * shown)) : canvas.save();
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(color);
        if (across) {
            tmp.set(hole.left + 2f * dp, hole.top + cards[1] * scale - 4f * dp, hole.right - 2f * dp, hole.top + cards[3] * scale + 4f * dp);
            canvas.drawRoundRect(tmp, 10f * dp, 10f * dp, paint);
        } else {
            canvas.drawRect(hole, paint);
        }
        int held = slots.held();
        stand(held, mark.value);
        float round = round();
        paint.setColor(accent);
        paint.setAlpha(36);
        canvas.drawRoundRect(card, round, round, paint);
        for (int i = 0; i < slots.count; i++) {
            if (i != held) {
                draw(canvas, i, 0f);
            }
        }
        draw(canvas, held, lifted);
        canvas.restoreToCount(saved);
    }

    /** card: where one stands on this view, with its start at this place of the line. */
    private void stand(int one, float at) {
        float left = cards[4 * one], top = cards[4 * one + 1];
        card.set(pageLeft() + left * scale, hole.top + top * scale, pageLeft() + cards[4 * one + 2] * scale, hole.top + cards[4 * one + 3] * scale);
        card.offset(across ? (at - left) * scale : 0f, across ? 0f : (at - top) * scale);
        float edge = 4f * dp;
        card.left = Math.max(card.left, across ? card.left : hole.left + edge);
        card.right = Math.min(card.right, across ? card.right : hole.right - edge);
    }

    private float round() {
        return Math.min(Math.min(card.width(), card.height()) / 2f, 8f * dp);
    }

    private void draw(Canvas canvas, int one, float up) {
        float at = slots.at(one), start = across ? cards[4 * one] : cards[4 * one + 1], moved = (at - start) * scale;
        stand(one, at);
        float round = round();
        int saved = canvas.save();
        float grown = 1f + 0.05f * up;
        canvas.scale(grown, grown, card.centerX(), card.centerY());
        paint.setStyle(Paint.Style.FILL);
        if (up > 0f) {  // a soft shadow: a few plates, each a little larger
            paint.setColor(0xFF000000);
            for (int i = 4; i > 0; i--) {
                paint.setAlpha(Math.round(26 * up));
                float room = i * 1.6f * dp;
                tmp.set(card.left - room, card.top - room + 2f * dp, card.right + room, card.bottom + room + 2f * dp);
                canvas.drawRoundRect(tmp, round + room, round + room, paint);
            }
        }
        paint.setColor(color);
        canvas.drawRoundRect(card, round, round, paint);
        if (shader != null) {
            float dx = shotLeft + (across ? moved : 0f), dy = shotTop + (across ? 0f : moved);
            canvas.translate(dx, dy);
            card.offset(-dx, -dy);
            paint.setColor(0xFFFFFFFF);
            paint.setShader(shader);
            canvas.drawRoundRect(card, round, round, paint);
            paint.setShader(null);
        } else {
            paint.setColor(accent);
            paint.setAlpha(50);
            canvas.drawRoundRect(card, round, round, paint);
        }
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth((1f + up) * dp);
        paint.setColor(accent);
        paint.setAlpha(Math.round(mix(60, 255, up)));
        canvas.drawRoundRect(card, round, round, paint);
        canvas.restoreToCount(saved);
    }

    /** The part under a finger: first as it stands, then with some room around, since in the small player they are small. */
    private int under(float x, float y) {
        return under(parts, x, y, 21f * dp);
    }

    private int under(float[] boxes, float x, float y, float most) {
        for (float room = 0f; room <= most; room += 10f * dp) {
            for (int i = 0; i + 3 < boxes.length; i += 4) {
                if (boxes[i + 2] > boxes[i] && x >= boxes[i] - room && x <= boxes[i + 2] + room && y >= boxes[i + 1] - room && y <= boxes[i + 3] + room) {
                    return i / 4;
                }
            }
        }
        return -1;
    }
}
