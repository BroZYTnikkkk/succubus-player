// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.animation.PathInterpolator;

/**
 * The theme editor's stage (sculpt/themes_edit.py): a plate over the whole screen with a window in it, and in the
 * window the player itself, made smaller, playing on. The editor is a window of its own above the player's, so a tap
 * comes here and not to the player: it picks the part under the finger, and a frame goes over to that part.
 */
public final class Stage extends View {
    private static final long MOVE_MS = 260, HINT_MS = 1600;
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

    private Stage(Context context) {
        super(context);
        dp = context.getResources().getDisplayMetrics().density;
    }

    /** Python holds only the holder: after a plugin reload it cannot wrap a view of a class it knew from the old DEX. */
    public static void attach(ViewGroup holder, int color, int accent, Runnable onTap) {
        Stage view = new Stage(holder.getContext());
        view.color = color;
        view.accent = accent;
        view.onTap = onTap;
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
        if (frameAlpha > 0f) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(4f * dp);
            paint.setColor(0xFF000000);
            paint.setAlpha(Math.round(90 * frameAlpha));
            outline(canvas, frame.left, frame.top, frame.right, frame.bottom);
            paint.setStrokeWidth(2f * dp);
            paint.setColor(accent);
            paint.setAlpha(Math.round(255 * frameAlpha));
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

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                downX = event.getX();
                downY = event.getY();
                return true;
            case MotionEvent.ACTION_UP:
                int slop = 2 * ViewConfiguration.get(getContext()).getScaledTouchSlop();
                if (Math.hypot(event.getX() - downX, event.getY() - downY) <= slop && hole.contains(downX, downY) && onTap != null) {
                    tapped = under((downX - pageLeft()) / scale, (downY - hole.top) / scale);
                    performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
                    onTap.run();
                }
                return true;
            default:
                return true;
        }
    }

    /** The part under a finger: first as it stands, then with some room around, since in the small player they are small. */
    private int under(float x, float y) {
        for (float room = 0f; room <= 21f * dp; room += 10f * dp) {
            for (int i = 0; i + 3 < parts.length; i += 4) {
                if (parts[i + 2] > parts[i] && x >= parts[i] - room && x <= parts[i + 2] + room && y >= parts[i + 1] - room && y <= parts[i + 3] + room) {
                    return i / 4;
                }
            }
        }
        return -1;
    }
}
