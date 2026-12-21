// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.media.AudioManager;
import android.os.SystemClock;
import android.util.Log;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewParent;

/**
 * The media volume as a thin line under the transport (the Apple Music design): a small speaker at the start, a loud
 * one at the end, the line between them in the text's color. A finger moves it from where it is (not where it lands),
 * the line swells while held, and the phone's volume keys move it too. Python makes a plain View and calls attach();
 * the drawable, the touch and the receiver stay in Java (Python cannot hold objects of this DEX). It draws only when
 * the volume or the touch changes: nothing per frame.
 */
public final class VolumeLine extends Drawable implements View.OnTouchListener, View.OnAttachStateChangeListener {
    private static final String TAG = "SculptPlayer";
    private static final int STREAM = AudioManager.STREAM_MUSIC;
    private static final String CHANGED = "android.media.VOLUME_CHANGED_ACTION";

    private final View view;
    private final float dp;
    private final float slop;
    private final AudioManager audio;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF arc = new RectF();
    private int color = 0xffffffff;
    private float level = -1f;  // 0..1, the line drawn
    private float grab;  // 0..1, how much it is held
    private boolean held;
    private boolean dragged;
    private float downX, downLevel;
    private long lastFrame;
    private BroadcastReceiver receiver;

    private VolumeLine(View view) {
        this.view = view;
        this.dp = view.getResources().getDisplayMetrics().density;
        this.slop = ViewConfiguration.get(view.getContext()).getScaledTouchSlop();
        this.audio = (AudioManager) view.getContext().getSystemService(Context.AUDIO_SERVICE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
    }

    /** Makes view the volume line in color (the player's text color), or only gives it the new color. */
    public static void attach(View view, int color) {
        if (view == null) {
            return;
        }
        try {
            Drawable current = view.getBackground();
            VolumeLine line;
            if (current != null && current.getClass().getName().equals(VolumeLine.class.getName())
                    && current instanceof VolumeLine) {
                line = (VolumeLine) current;
            } else {
                line = new VolumeLine(view);  // a reloaded DEX makes a new one
                view.setBackground(line);
                view.setOnTouchListener(line);
                view.addOnAttachStateChangeListener(line);
                if (view.isAttachedToWindow()) {
                    line.onViewAttachedToWindow(view);
                }
            }
            if (line.color != color) {
                line.color = color;
                line.invalidateSelf();
            }
        } catch (Throwable e) {
            Log.w(TAG, "volume line: " + e, e);
        }
    }

    /** The plugin goes away: the receiver is let go. */
    public static void detach(View view) {
        if (view == null) {
            return;
        }
        Drawable current = view.getBackground();
        if (current instanceof VolumeLine) {
            VolumeLine line = (VolumeLine) current;
            line.stopListening();
            view.removeOnAttachStateChangeListener(line);
            view.setOnTouchListener(null);
            view.setBackground(null);
        }
    }

    private float actual() {
        try {
            int max = audio.getStreamMaxVolume(STREAM);
            return max > 0 ? audio.getStreamVolume(STREAM) / (float) max : 0f;
        } catch (Throwable e) {
            return 0f;
        }
    }

    @Override
    public void onViewAttachedToWindow(View v) {
        level = actual();
        if (receiver == null) {
            receiver = new BroadcastReceiver() {
                @Override
                public void onReceive(Context context, Intent intent) {
                    if (!held) {
                        level = actual();
                        invalidateSelf();
                    }
                }
            };
            try {
                Context context = view.getContext().getApplicationContext();
                if (android.os.Build.VERSION.SDK_INT >= 33) {
                    context.registerReceiver(receiver, new IntentFilter(CHANGED), Context.RECEIVER_EXPORTED);  // sent by the system
                } else {
                    context.registerReceiver(receiver, new IntentFilter(CHANGED));
                }
            } catch (Throwable e) {
                receiver = null;
                Log.w(TAG, "volume line receiver: " + e);
            }
        }
        invalidateSelf();
    }

    @Override
    public void onViewDetachedFromWindow(View v) {
        stopListening();
    }

    private void stopListening() {
        if (receiver != null) {
            try {
                view.getContext().getApplicationContext().unregisterReceiver(receiver);
            } catch (Throwable ignored) {
            }
            receiver = null;
        }
    }

    private float trackStart() {
        return getBounds().left + 30f * dp;
    }

    private float trackEnd() {
        return getBounds().right - 30f * dp;
    }

    @Override
    public boolean onTouch(View v, MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                for (ViewParent parent = v.getParent(); parent != null; parent = parent.getParent()) {
                    parent.requestDisallowInterceptTouchEvent(true);  // not the sheet's drag, not the tabs' swipe
                }
                held = true;
                dragged = false;
                downX = event.getX();
                downLevel = level < 0f ? actual() : level;
                invalidateSelf();
                return true;
            }
            case MotionEvent.ACTION_MOVE: {
                float x = event.getX();
                if (!dragged && Math.abs(x - downX) > slop) {
                    dragged = true;
                }
                if (dragged) {
                    float width = Math.max(1f, trackEnd() - trackStart());
                    level = Math.max(0f, Math.min(1f, downLevel + (x - downX) / width));
                    set(level);
                    invalidateSelf();
                }
                return true;
            }
            case MotionEvent.ACTION_UP: {
                if (!dragged) {
                    float x = event.getX();
                    float start = trackStart();
                    float end = trackEnd();
                    if (x < start - 6f * dp) {
                        step(-1);
                    } else if (x > end + 6f * dp) {
                        step(1);
                    } else {
                        float width = Math.max(1f, end - start);
                        float share = Math.max(0f, Math.min(1f, (x - start) / width));
                        level = share;
                        set(share);
                    }
                }
                held = false;
                dragged = false;
                level = actual();  // the line settles on the step the phone took
                invalidateSelf();
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                held = false;
                dragged = false;
                level = actual();  // the line settles on the step the phone took
                invalidateSelf();
                return true;
            default:
                return true;
        }
    }

    private void step(int dir) {
        try {
            int max = audio.getStreamMaxVolume(STREAM);
            int cur = audio.getStreamVolume(STREAM);
            int delta = Math.max(1, max / 15) * dir;
            int wanted = Math.max(0, Math.min(max, cur + delta));
            if (wanted != cur) {
                audio.setStreamVolume(STREAM, wanted, 0);
            }
        } catch (Throwable e) {
            Log.w(TAG, "volume line step: " + e);
        }
    }

    private void set(float share) {
        try {
            int max = audio.getStreamMaxVolume(STREAM);
            int wanted = Math.round(share * max);
            if (wanted != audio.getStreamVolume(STREAM)) {
                audio.setStreamVolume(STREAM, wanted, 0);
            }
        } catch (Throwable e) {
            Log.w(TAG, "volume line set: " + e);  // the phone refused (do not disturb): the line goes back on release
        }
    }

    @Override
    public void draw(Canvas canvas) {
        if (getBounds().width() <= 0) {
            return;
        }
        if (level < 0f) {
            level = actual();
        }
        long now = SystemClock.uptimeMillis();
        float dt = lastFrame == 0 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
        lastFrame = now;
        grab += ((held ? 1f : 0f) - grab) * Math.min(1f, dt * 14f);
        boolean moving = Math.abs((held ? 1f : 0f) - grab) > 0.01f;
        if (!moving) {
            grab = held ? 1f : 0f;
            lastFrame = 0;
        }
        float cy = getBounds().exactCenterY();
        float start = trackStart() - 3f * dp * grab;
        float end = trackEnd() + 3f * dp * grab;
        float thick = (5f + 5f * grab) * dp;
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(thick);
        paint.setColor(alpha(color, 0.2f));
        canvas.drawLine(start + thick / 2f, cy, end - thick / 2f, cy, paint);
        float head = start + (end - start) * level;
        if (head > start + thick / 2f) {
            paint.setColor(alpha(color, 0.72f + 0.28f * grab));
            canvas.drawLine(start + thick / 2f, cy, Math.max(start + thick / 2f, head - thick / 2f), cy, paint);
        }
        int icons = alpha(color, 0.6f + 0.25f * grab);
        speaker(canvas, getBounds().left + 9f * dp, cy, 0, icons);
        speaker(canvas, getBounds().right - 21f * dp, cy, 2, icons);
        if (moving) {
            invalidateSelf();
        }
    }

    /** A small speaker with waves (0 for none) starting at x, its middle at cy. */
    private void speaker(Canvas canvas, float x, float cy, int waves, int ink) {
        float u = dp;
        paint.setColor(ink);
        paint.setStyle(Paint.Style.FILL);
        path.rewind();
        path.moveTo(x, cy - 2.5f * u);
        path.lineTo(x + 3f * u, cy - 2.5f * u);
        path.lineTo(x + 7f * u, cy - 6f * u);
        path.lineTo(x + 7f * u, cy + 6f * u);
        path.lineTo(x + 3f * u, cy + 2.5f * u);
        path.lineTo(x, cy + 2.5f * u);
        path.close();
        canvas.drawPath(path, paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(1.5f * u);
        for (int i = 1; i <= waves; i++) {
            float r = (2.5f + 3f * i) * u;
            arc.set(x + 7f * u - r, cy - r, x + 7f * u + r, cy + r);
            canvas.drawArc(arc, -45f, 90f, false, paint);
        }
    }

    private static int alpha(int color, float share) {
        int a = Math.round(((color >>> 24) & 0xff) * Math.max(0f, Math.min(1f, share)));
        return (color & 0x00ffffff) | (a << 24);
    }

    @Override
    public void setAlpha(int alpha) {
    }

    @Override
    public void setColorFilter(ColorFilter filter) {
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
